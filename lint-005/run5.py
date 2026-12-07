"""Rerun the contract analyses with the coding in lint-003 and lint-005/revisions5.py.
Frozen code (diag/checker.py, lint-001/lint.py, lint-002/lint2.py,
lint-003/li_criteria.py, lint-004/analyses.py) is imported, not modified; no earlier result file is rewritten.

Outputs (one directory, given as the argument):
  lint-results-005.json           default (resolved-request) lint, same schema as lint-003/lint-results-003.json
  lint-results-005-inflight.json  three in-flight modes, same schema as lint-003/lint-results-003-inflight.json
  li-compare-005.json             simplified admission-rule comparison under two completion-evidence assumptions
  analyses-005.json               per-feature sensitivity with four features (freshness, attribution, duplicate
                                  handling, pre-state), the in-flight premise check, the worked example
                                  github.run_workflow (with the "return the run id" variant) and the redis.set
                                  model under a known and an unknown pre-state
Usage: python3 -I lint-005/run5.py OUTDIR"""
import contextlib
import io
import itertools
import json
import runpy
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for p in ("diag", "lint-001", "lint-002", "lint-003", "lint-004"):
    sys.path.insert(0, str(ROOT / p))
sys.path.insert(0, str(HERE))
import contracts  # noqa: E402
import analyses as A4  # noqa: E402  (applies the lint-003 revisions to contracts.C on import)
from revisions import STATEMENT_DEPENDENT  # noqa: E402
from revisions5 import ADDED_ATTRIBUTION, PRESTATE, REV3_ASYNC, apply3  # noqa: E402

apply3(contracts.C)
import lint as L  # noqa: E402
import lint2 as L2  # noqa: E402
from checker import active_check, disable_labels  # noqa: E402
from run_feasibility import evaluate  # noqa: E402

OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
FE = ("freshness", "attribution", "duplicates", "prestate")


def run(main, out):
    sys.argv = [sys.argv[0], str(out)]
    with contextlib.redirect_stdout(io.StringIO()):
        main()
    return json.loads(Path(out).read_text())


# 1. default and in-flight lints
d = run(L.main, OUT / "lint-results-005.json")
for r in d["rows"]:
    r["category"] = "statement_dependent" if r["id"] in STATEMENT_DEPENDENT else "tool"
    if r["id"] in ADDED_ATTRIBUTION:
        r["attribution_assumption"] = ADDED_ATTRIBUTION[r["id"]]
    if r["id"] in STATEMENT_DEPENDENT:
        c = next(x for x in contracts.C if x["id"] == r["id"])
        r["statement_readings"] = {"insert_identifiable_row": L.lint({**c, "read": "strong"}),
                                   "increment_concurrent_writers": L.lint(c)}
d["revisions"] = {"rev3_async": {k: v[0] for k, v in REV3_ASYNC.items()}, "prestate": sorted(PRESTATE)}
(OUT / "lint-results-005.json").write_text(json.dumps(d, indent=1))
e = run(L2.main, OUT / "lint-results-005-inflight.json")
for r in e["rows"]:
    r["category"] = "statement_dependent" if r["id"] in STATEMENT_DEPENDENT else "tool"
(OUT / "lint-results-005-inflight.json").write_text(json.dumps(e, indent=1))
argv = sys.argv
sys.argv = ["li_criteria.py", str(OUT / "lint-results-005.json"), str(OUT / "lint-results-005-inflight.json"),
            str(OUT / "li-compare-005.json")]
with contextlib.redirect_stdout(io.StringIO()):
    runpy.run_path(str(ROOT / "lint-003" / "li_criteria.py"), run_name="__main__")
sys.argv = argv


# 2. per-feature sensitivity, four features
def assumptions(c):
    a = A4.assumptions(c)
    a["attribution"] = a["attribution"] or c["id"] in ADDED_ATTRIBUTION
    a["prestate"] = c["id"] in PRESTATE
    return a


def down(c, feats):
    c = A4.down(c, set(feats) - {"prestate"})
    if "attribution" in feats and c["id"] in ADDED_ATTRIBUTION and c["read"] == "strong":
        c["read"] = "unattr"
    if "prestate" in feats and c["id"] in PRESTATE:
        if c["read"] == "strong":
            c["read"] = "unattr"
        if c["retry"] == "echo":
            c["retry"] = "silent"
    return c


tool = [c for c in contracts.C if c["id"] not in STATEMENT_DEPENDENT]
sens = []
for c in tool:
    a = assumptions(c)
    row = {"id": c["id"], "assumed": a, "attribution_reason": A4.ATTRIBUTION.get(c["id"]) or ADDED_ATTRIBUTION.get(c["id"]),
           "prestate_reason": PRESTATE.get(c["id"]), "default": L.lint(c)["all"]}
    for f in FE:
        row[f] = L.lint(down(c, {f}))["all"]
    row["all_down"] = L.lint(down(c, set(FE)))["all"]
    row["three_down"] = L.lint(down(c, {"freshness", "attribution", "duplicates"}))["all"]
    row["reads_up"] = L.lint({**c, "read": "strong"})["all"] if "assumed" in c["basis"] else row["default"]
    row["classes_down"] = [k for k, v in L.lint(down(c, set(FE))).items()
                           if isinstance(v, dict) and not v["diagnosable"]]
    sens.append(row)
summ = {"tool_configurations": len(tool),
        "with_any_assumption": sum(any(r["assumed"].values()) for r in sens),
        "assumed_per_feature": {f: sum(r["assumed"][f] for r in sens) for f in FE},
        "non_diagnosable": {k: sum(not r[k] for r in sens)
                            for k in ("default",) + FE + ("three_down", "all_down", "reads_up")},
        "changed": {k: sum(r[k] != r["default"] for r in sens) for k in FE + ("three_down", "all_down", "reads_up")},
        "changed_ids_all_down": [r["id"] for r in sens if r["all_down"] != r["default"]],
        "tiers": {"diagnosable_no_assumption": sum(r["default"] and not any(r["assumed"].values()) for r in sens),
                  "diagnosable_conditional": sum(r["default"] and any(r["assumed"].values()) for r in sens),
                  "non_diagnosable": sum(not r["default"] for r in sens)}}

# 3. in-flight premise of Proposition 3 (as lint-004, on the revision-3 coding)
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
        pol = evaluate(A4.restrict_policy(g, {"read", "status"}, {"retry_same_key"}), L2.DROP2)
        row["adaptive_retry_after_timeout"] = {k: {"diagnosable": v["diagnosable"], "k_obs": v["k_obs"]}
                                               for k, v in pol.items() if isinstance(v, dict)}
    row["DROP_unbounded"] = L2.lint2(c, "unbounded")[0]["DROP"]["diagnosable"]
    infl.append(row)


# 4. worked example github.run_workflow on the revision-3 coding, and the "return the run id" variant
def example(c):
    g = L.build(c)
    res, keep = active_check(g, L.PROBES, evaluate=lambda h: evaluate(h, L.DROP))
    ex = {"id": c["id"], "features": {k: c[k] for k in ("remote", "retry", "read", "async_", "cached_5xx")},
          "states": len(g.states()), "probes_present": sorted({lab for lab in g.obs.values() if lab in L.PROBES}),
          "probes_kept": keep, "verdict": {k: res[k]["diagnosable"] for k in ("HC", "DROP", "HN")},
          "witness": {k: res[k]["witness"] for k in ("HC", "DROP", "HN")},
          "status_after_ok_enabled": any(str(e).startswith("status_q_('done_ok'") or str(e) == "status_q_done_ok"
                                         for e in g.obs)}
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
    return ex


wf = next(x for x in contracts.C if x["id"] == "github.run_workflow")
ex = example(wf)
ex["return_run_id"] = L.lint({**wf, "async_": "status_needs_id"})  # the wrapper returns the run id on success
ex["return_run_id_states"] = len(L.build({**wf, "async_": "status_needs_id"}).states())


def hn_after_ok(c):
    """HN restricted to the ok branch: the run was accepted with an ok reply and failed later."""
    h = L.build(c)
    h.fault = {e: "HNok" for e in h.fault if e == "fail_later_done_ok"}
    res, keep = active_check(h, L.PROBES, classes=["HNok"])
    return {"diagnosable": res["all"], "k_obs": res["per_fault"]["HNok"]["k_obs"], "probes": keep}


ex["hn_after_ok"] = {"coded": hn_after_ok(wf), "return_run_id": hn_after_ok({**wf, "async_": "status_needs_id"})}

# 5. redis.set under a known and an unknown pre-state (for the fault injection in lint-005/redis-fi)
rs = next(x for x in contracts.C if x["id"] == "redis.set")
redis = {"coded": {"features": {k: rs[k] for k in ("remote", "retry", "read", "async_")}, "verdict": L.lint(rs)},
         "prestate_unknown": {"features": {k: v for k, v in down(rs, {"prestate"}).items()
                                           if k in ("remote", "retry", "read", "async_")},
                              "verdict": L.lint(down(rs, {"prestate"}))}}

out = {"summary": summ, "sensitivity": sens, "inflight_premise": infl, "example": ex, "redis_model": redis}
(OUT / "analyses-005.json").write_text(json.dumps(out, indent=1, default=str))
tool_rows = [r for r in d["rows"] if r["category"] == "tool"]
print(json.dumps({"non_diagnosable": [r["id"] for r in tool_rows if not r["default"]["all"]], **summ}, indent=1))
print(json.dumps({k: v for k, v in ex.items() if k not in ("witness",)}, indent=1, default=str)[:3000])
print(json.dumps(redis, indent=1))
