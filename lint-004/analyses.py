"""Lint 004 (2026-12-05): analyses added in revision 2 of the paper. Uses the frozen checker
(diag/), the frozen templates (lint-001/lint.py, lint-002/lint2.py) and the revised coding (lint-003/revisions.py);
none of them is modified, and no earlier result file is rewritten.

1. Per-feature assumption record for the 35 tool configurations (the 37 rows minus the two statement-dependent
   SQL rows). Three features can rest on an assumption that neither code nor documents settle:
     freshness   - a read coded strong is read-after-write consistent (downgrade: read -> lagged)
     attribution - the read identifies this call's effect only by caller-supplied free text that the server
                   does not keep unique (title, body, message text, subject) (downgrade: read -> unattr; a status
                   lookup found through the same list -> status_needs_id)
     duplicates  - a repeat is rejected visibly (downgrade: retry echo -> none)
   Freshness and duplicate flags are those of the first coding (basis "assumed"); attribution is new.
   Sensitivity: verdict under each single downgrade, under all downgrades, and with assumed reads upgraded.
2. In-flight premise of Proposition 3: which configurations answer some probe differently while a request is
   pending (in_progress), and, for those, the DROP verdict under the unbounded model for every static probe subset.
   For the same configurations, one reply-dependent (adaptive) policy is checked on a policy-restricted copy of
   the automaton: after a timeout the agent uses only the keyed retry, after a 5xx only the read and status probes.
3. Worked example and validation (github.run_workflow): witness pairs under the checker's best static probe set,
   and the verdict after the minimum named fix.
Usage: python3 -I lint-004/analyses.py OUT.json"""
import itertools
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for p in ("diag", "lint-001", "lint-002", "lint-003"):
    sys.path.insert(0, str(ROOT / p))
import contracts  # noqa: E402
from revisions import STATEMENT_DEPENDENT, apply  # noqa: E402

apply(contracts.C)
import lint as L  # noqa: E402
import lint2 as L2  # noqa: E402
from checker import active_check, disable_labels  # noqa: E402
from run_feasibility import evaluate  # noqa: E402

# reasons are taken from the evidence field ("assume") of each row in lint-001/contracts.py
ATTRIBUTION = {
    "slack.post_message": "channel history matched by message text (unique-text assumption)",
    "slack.reply_to_thread": "thread replies matched by message text (as post_message)",
    "github.create_issue": "list_issues matched by title (unique-title assumption)",
    "github.add_issue_comment": "get_comments matched by body (unique-body assumption)",
    "notion.post_page": "child_page block matched by title",
    "notion.append_blocks": "block children matched by content",
    "twilio.create_message": "message list matched by To and body; status read from the same list",
    "resend.send_email_key": "list-emails matched by To and Subject; status read from the same list",
    "resend.send_email_nokey": "list-emails matched by To and Subject; status read from the same list",
}
STATUS_VIA_LIST = {"twilio.create_message", "resend.send_email_key", "resend.send_email_nokey"}


def assumptions(c):
    assumed = "assumed" in c["basis"]
    return {"freshness": assumed and c["read"] == "strong",
            "attribution": c["id"] in ATTRIBUTION,
            "duplicates": assumed and c["retry"] == "echo"}


def down(c, feats):
    c = dict(c)
    a = assumptions(c)
    if "attribution" in feats and a["attribution"]:
        c["read"] = "unattr"
        if c["id"] in STATUS_VIA_LIST and c["async_"] == "status":
            c["async_"] = "status_needs_id"
    elif "freshness" in feats and a["freshness"]:
        c["read"] = "lagged"
    if "duplicates" in feats and a["duplicates"]:
        c["retry"] = "none"
    return c


def restrict_policy(g, off_after_timeout, off_after_5xx):
    """Copy of g in which probe labels are removed by branch: the timeout branch (amb_c, amb_n and the pending
    states of the in-flight transform) and the 5xx branch (amb_c5, amb_n5)."""
    h = g.copy()
    def timeout_branch(q):
        return q in ("amb_c", "amb_n") or (isinstance(q, tuple) and len(q) > 0 and q[0] in ("pend", "pq"))
    for q in list(h.trans):
        h.trans[q] = [(e, d) for e, d in h.trans[q]
                      if not (timeout_branch(q) and h.obs.get(e) in off_after_timeout)
                      and not (q in ("amb_c5", "amb_n5") and h.obs.get(e) in off_after_5xx)]
    return h


def main():
    tool = [c for c in contracts.C if c["id"] not in STATEMENT_DEPENDENT]
    FE = ("freshness", "attribution", "duplicates")
    sens = []
    for c in tool:
        a = assumptions(c)
        row = {"id": c["id"], "assumed": a, "attribution_reason": ATTRIBUTION.get(c["id"]),
               "default": L.lint(c)["all"]}
        for f in FE:
            row[f] = L.lint(down(c, {f}))["all"]
        row["all_down"] = L.lint(down(c, set(FE)))["all"]
        row["reads_up"] = L.lint({**c, "read": "strong"})["all"] if "assumed" in c["basis"] else row["default"]
        sens.append(row)
    summ = {"tool_configurations": len(tool),
            "with_any_assumption": sum(any(r["assumed"].values()) for r in sens),
            "assumed_per_feature": {f: sum(r["assumed"][f] for r in sens) for f in FE},
            "non_diagnosable": {k: sum(not r[k] for r in sens) for k in ("default",) + FE + ("all_down", "reads_up")},
            "changed": {k: sum(r[k] != r["default"] for r in sens) for k in FE + ("all_down", "reads_up")},
            "changed_ids_all_down": [r["id"] for r in sens if r["all_down"] != r["default"]]}

    # 2. in-flight premise
    infl = []
    for c in contracts.C:
        g = L2.build2(c, "unbounded")
        present = sorted({lab for lab in g.obs.values() if lab in L.PROBES})
        in_prog = c["id"] in L2.CONCURRENT_409 and "retry_same_key" in present
        row = {"id": c["id"], "category": "statement_dependent" if c["id"] in STATEMENT_DEPENDENT else "tool",
               "pending_answers_differ": in_prog, "probes": present}
        if in_prog:
            subsets = {}
            for r in range(len(present) + 1):
                for keep in itertools.combinations(present, r):
                    res = evaluate(disable_labels(g, set(present) - set(keep)), L2.DROP2)
                    subsets["+".join(keep) or "(none)"] = res["DROP"]["diagnosable"]
            row["DROP_by_subset"] = subsets
            full = evaluate(g, L2.DROP2)["DROP"]["witness"]
            row["DROP_witness_all_probes"] = full
            pol = evaluate(restrict_policy(g, {"read", "status"}, {"retry_same_key"}), L2.DROP2)
            row["adaptive_retry_after_timeout"] = {k: {"diagnosable": v["diagnosable"], "k_obs": v["k_obs"],
                                                       "witness": v["witness"]}
                                                   for k, v in pol.items() if isinstance(v, dict)}
        row["DROP_unbounded"] = L2.lint2(c, "unbounded")[0]["DROP"]["diagnosable"]
        infl.append(row)

    # 3. worked example: github.run_workflow
    c = next(x for x in contracts.C if x["id"] == "github.run_workflow")
    g = L.build(c)
    res, keep = active_check(g, L.PROBES, evaluate=lambda h: evaluate(h, L.DROP))
    ex = {"id": c["id"], "features": {k: c[k] for k in ("remote", "retry", "read", "async_", "cached_5xx")},
          "evidence": c["assume"], "where": c["where"], "states": len(g.states()),
          "probes_present": sorted({lab for lab in g.obs.values() if lab in L.PROBES}), "probes_kept": keep,
          "verdict": {k: res[k]["diagnosable"] for k in ("HC", "DROP", "HN")},
          "witness": {k: res[k]["witness"] for k in ("HC", "DROP", "HN")}}
    fixes = []
    for r in (1, 2, 3):
        for S in itertools.combinations(L.FIXES, r):
            o = L.lint(L.apply_fixes(c, set(S)))
            if o["all"]:
                fixes.append({"fix": list(S), "result": o})
        if fixes:
            break
    ex["min_fixes"] = fixes
    ex["single_fixes"] = {f: L.lint(L.apply_fixes(c, {f})) for f in L.FIXES}
    out = {"summary": summ, "sensitivity": sens, "inflight_premise": infl, "example": ex}
    Path(sys.argv[1]).write_text(json.dumps(out, indent=1, default=str))
    print(json.dumps(summ, indent=1))
    print(json.dumps({r["id"]: [r.get("DROP_by_subset"), {k: (v["diagnosable"], v["k_obs"]) for k, v in
                                                          r["adaptive_retry_after_timeout"].items()}]
                      for r in infl if r["pending_answers_differ"]}, indent=1))
    print(json.dumps({k: v for k, v in ex.items() if k != "witness"}, indent=1, default=str))
    for k, w in ex["witness"].items():
        print(k, json.dumps(w))


if __name__ == "__main__":
    main()
