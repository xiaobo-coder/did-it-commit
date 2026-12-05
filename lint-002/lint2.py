"""Lint 002 (2026-12-04): lint-001 rerun with (a) in-flight requests and late commits, (b) an adaptive-agent
soundness check for "not diagnosable" verdicts, (c) trivial baseline flags, (d) the retry-absorbing x diagnosable
table. Reuses lint-001/lint.py (contract templates) and the frozen checker; neither is modified.

In-flight modes (timeout branch only; a 5xx reply means the server finished):
  none      - lint-001: a timed-out request has already committed or been dropped (no late commit)
  bounded   - the request may still be in flight; it commits late or is dropped within T = 2 agent probes
              (an in-flight bound, as in LIMBO's theorem)
  unbounded - it may stay in flight for any number of probes, then commit late or be dropped
While in flight, every probe answers as in the not-committed state, except a keyed retry on the two contracts
whose docs say a concurrent request with the same key gets a 409 (CONCURRENT_409), which answers "in_progress".
A retry of any other tool while the first request is in flight answers as if nothing had committed.
Late drop counts as DROP; late commit counts as HC.
Usage: python -I lint2.py OUT.json"""
import itertools
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
L1 = HERE.parent / "lint-001"
sys.path.insert(0, str(HERE.parent / "diag"))
sys.path.insert(0, str(L1))
import lint as L  # noqa: E402
from checker import _verifier, active_check, check_all, disable_labels  # noqa: E402
from run_feasibility import evaluate  # noqa: E402
from contracts import C  # noqa: E402

T_BOUND = 2
# documented: a keyed retry while the first request is still executing returns 409 (concurrent request)
CONCURRENT_409 = {"resend.send_email_key", "api.stripe_create_keyed"}
DROP2 = L.DROP | {"late_drop"} | {f"late_drop_{i}" for i in range(T_BOUND + 1)}


def first_replies(g, d):
    """Observation labels the agent sees first after a probe call that leads to state d (through unobservable moves)."""
    seen, todo, out = {d}, [d], set()
    while todo:
        q = todo.pop()
        for e, nxt in g.trans.get(q, []):
            if g.obs.get(e):
                out.add(g.obs[e])
            elif nxt not in seen:
                seen.add(nxt); todo.append(nxt)
    return sorted(out)


def build2(c, mode):
    g = L.build(c)
    if mode == "none":
        return g
    amb_n = "amb_n"
    probes = [(e, d) for e, d in g.trans["amb_n"] if g.obs.get(e) in L.PROBES]
    g.add("s1", "inflight", "s_pend")
    n_states = 1 if mode == "unbounded" else T_BOUND + 1
    pend = [("pend", i) for i in range(n_states)]
    g.add("s_pend", "resp_pend", pend[0], obs="timeout")
    for i, p in enumerate(pend):
        g.add(p, f"late_commit_{i}", "amb_c", fault="HC")
        g.add(p, f"late_drop_{i}", amb_n)
        if mode == "bounded" and i == n_states - 1:
            continue  # the bound: no more probes before the request resolves
        nxt = p if mode == "unbounded" else pend[i + 1]
        for j, (e, d) in enumerate(probes):
            lab = g.obs[e]
            replies = first_replies(g, d)
            if lab == "retry_same_key" and c["id"] in CONCURRENT_409:
                replies = ["in_progress"]
            for r in sorted(set(replies)):
                q = ("pq", i, j, r)
                g.add(p, f"pend_probe_{i}_{j}_{r}", q, obs=lab)
                g.add(q, f"pend_reply_{i}_{j}_{r}", nxt, obs=r)
    return g


def lint2(c, mode):
    g = build2(c, mode)
    res, keep = active_check(g, L.PROBES, evaluate=lambda h: evaluate(h, DROP2))
    out = {k: {"diagnosable": res[k]["diagnosable"], "k_obs": res[k]["k_obs"]} for k in ("HC", "DROP", "HN") if k in res}
    out["all"] = res["all"]
    out["probes"] = keep
    return out, g


def answers(g, q, p):
    """Replies an agent can see after issuing probe label p in state q (frozenset), or None if not enabled."""
    outs = [d for e, d in g.moves(q) if g.label(e) == p]
    if not outs:
        return None
    return frozenset(g.label(e2) for d in outs for e2, _ in g.moves(d) if g.label(e2))


def adaptive_sound(g, cls):
    """Sufficient condition that no adaptive probe policy separates the twin runs: in every reachable verifier
    node of the faulty region (all probes enabled), every probe answers the same in both components."""
    _, adj = _verifier(g, cls)
    for (q1, f1, q2) in adj:
        if not f1:
            continue
        for p in L.PROBES:
            if answers(g, q1, p) != answers(g, q2, p):
                return False
    return True


def main():
    rows, modes = [], ("none", "bounded", "unbounded")
    for c in C:
        r = {"id": c["id"], "retry": c["retry"], "read": c["read"], "async_": c["async_"],
             "absorbing": c["retry"] in ("echo", "silent")}
        for m in modes:
            o, g = lint2(c, m)
            r[m] = o
            bad = [k for k in ("HC", "DROP", "HN") if k in o and not o[k]["diagnosable"]]
            sound = {}
            for k in bad:
                h = g
                if k == "DROP":
                    h = g.copy(); h.fault = {e: "DROP" for e in g.obs if L.base_name(e) in DROP2} if hasattr(L, "base_name") \
                        else {e: "DROP" for e in g.obs if e in DROP2}
                sound[k] = adaptive_sound(h, k)
            r[m + "_adaptive_sound"] = sound
            if not o["all"]:
                fixes = []
                for size in (1, 2, 3):
                    for S in itertools.combinations(L.FIXES + ("inflight_bound",), size):
                        if "status_endpoint" in S and not c["async_"]:
                            continue
                        if "inflight_bound" in S and m == "none":
                            continue
                        mm = "bounded" if "inflight_bound" in S else m
                        o2, _ = lint2(L.apply_fixes(c, set(S) - {"inflight_bound"}), mm)
                        if o2["all"]:
                            fixes.append(list(S))
                    if fixes:
                        break
                r[m + "_fixes"] = fixes
        # baseline flag B1: the server exposes no read tool for the effect
        r["baseline_no_read"] = c["read"] == "none"
        rows.append(r)
    summ = {}
    for m in modes:
        nd = [r for r in rows if not r[m]["all"]]
        summ[m] = {"non_diagnosable": len(nd),
                   "by_class": {k: sum(1 for r in rows if k in r[m] and not r[m][k]["diagnosable"]) for k in ("HC", "DROP", "HN")},
                   "absorbing_diag": sum(r["absorbing"] and r[m]["all"] for r in rows),
                   "absorbing_nondiag": sum(r["absorbing"] and not r[m]["all"] for r in rows),
                   "nonabsorbing_diag": sum(not r["absorbing"] and r[m]["all"] for r in rows),
                   "nonabsorbing_nondiag": sum(not r["absorbing"] and not r[m]["all"] for r in rows),
                   "fix_counts": {}}
        for r in nd:
            for f in r.get(m + "_fixes", []):
                k = "+".join(f); summ[m]["fix_counts"][k] = summ[m]["fix_counts"].get(k, 0) + 1
        summ[m]["no_fix_found"] = sum(1 for r in nd if not r.get(m + "_fixes"))
    # adaptive soundness for HC / HN verdicts in the default mode
    ad = [v for r in rows for k, v in r["none_adaptive_sound"].items()]
    summ["none_adaptive_checked"] = len(ad); summ["none_adaptive_sound"] = sum(ad)
    b = [r for r in rows if r["baseline_no_read"]]
    summ["baseline_no_read_flags"] = len(b)
    summ["baseline_no_read_and_checker"] = sum(not r["none"]["all"] for r in b)
    summ["checker_flags_missed_by_baseline"] = sum(1 for r in rows if not r["none"]["all"] and not r["baseline_no_read"])
    Path(sys.argv[1]).write_text(json.dumps({"summary": summ, "rows": rows}, indent=1))
    print(json.dumps(summ, indent=1))
    for r in rows:
        cells = []
        for m in modes:
            bad = ",".join(k for k in ("HC", "DROP", "HN") if k in r[m] and not r[m][k]["diagnosable"])
            cells.append(f"{m}:{bad or 'ok'}")
        print(f"{r['id']:34s} " + " ".join(cells), r["none_adaptive_sound"])


if __name__ == "__main__":
    main()
