"""Lint real tool contracts with the frozen checker (diag/checker.py; gadgets from diag/workflows.py; neither
modified). For each contract: build the agent-visible automaton, decide HC (committed despite an error or
timeout), DROP (can the agent certify nothing committed?) and, for asynchronous effects, HN (ok, but failed later),
under the best static choice of probe tools; then search the smallest set of named fixes that makes every class
diagnosable. Also reports retry absorption (a separate property). Usage: python -I lint.py OUT.json"""
import itertools
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "diag"))
sys.path.insert(0, str(HERE))
from checker import Automaton, active_check  # noqa: E402
from run_feasibility import evaluate  # noqa: E402
from workflows import probe_keyed_retry, probe_read, request_core  # noqa: E402
from contracts import C, DOCS, SOURCES  # noqa: E402

PROBES = {"read", "read_lagged", "read_unattr", "read_strong", "retry_same_key", "status"}
DROP = {"drop_before_commit", "fail_5xx"}
FIXES = ("key_echo", "read_after_write", "status_endpoint")


def apply_fixes(c, fx):
    c = dict(c)
    if "key_echo" in fx:
        c["retry"] = "echo"
    if "read_after_write" in fx:
        c["raw"] = True
    if "status_endpoint" in fx and c["async_"]:
        c["async_"] = "status"
    return c


def build(c):
    g = Automaton("s0")
    cs, ns = request_core(g, "x", err5=c["remote"])
    for i, (a, b) in enumerate(zip(cs, ns)):
        if c["read"] == "strong":
            probe_read(g, f"r{i}", a, b, name="read")
        elif c["read"] == "lagged":
            probe_read(g, f"r{i}", a, b, lag="inf", name="read_lagged")
            if c.get("raw"):  # the visible state must stay readable by the added strong read
                probe_read(g, f"rv{i}", (f"r{i}", "read_lagged", "visible"), b, name="read_strong")
        elif c["read"] == "unattr":
            probe_read(g, f"r{i}", a, b, informative=False, name="read_unattr")
        if c.get("raw") and c["read"] != "strong":
            probe_read(g, f"w{i}", a, b, name="read_strong")
        five = c["remote"] and i == 1
        if c["retry"] in ("echo", "silent"):
            if five and c["cached_5xx"]:
                # a cached 5xx is replayed to keyed retries whether or not the effect committed
                for s, t in ((a, "c"), (b, "n")):
                    g.add(s, f"retry5_{t}", ("k5", t), obs="retry_same_key")
                    g.add(("k5", t), f"replay500_{t}", s, obs="err_5xx")
            else:
                probe_keyed_retry(g, f"k{i}", a, b, echo=c["retry"] == "echo")
    if c["async_"]:
        ok_side = ["done_ok"]
        com_side = [a for a in cs]  # committed but the reply was lost / 5xx
        for s in ok_side + com_side:
            g.add(s, f"complete_{s}", ("fin", s, "ok"))
            g.add(s, f"fail_later_{s}", ("fin", s, "fail"), fault="HN")
            if s in com_side:  # the commit stays readable after the later outcome (same read as at s)
                j = cs.index(s)
                for t in ("ok", "fail"):
                    q = ("fin", s, t)
                    if c["read"] == "strong" or c.get("raw"):
                        probe_read(g, f"rf{j}{t}", q, ns[j], name="read" if c["read"] == "strong" else "read_strong")
                    elif c["read"] == "unattr":
                        probe_read(g, f"rf{j}{t}", q, ns[j], informative=False, name="read_unattr")
                    elif c["read"] == "lagged":
                        probe_read(g, f"rf{j}{t}", q, ns[j], lag="inf", name="read_lagged")
            if c["async_"] == "status" or (c["async_"] == "status_needs_id" and s in ok_side):
                # status by reference: pending before the outcome, then succeeded / failed
                for q, ans in ((s, "pending"), (("fin", s, "ok"), "succeeded"), (("fin", s, "fail"), "failed")):
                    g.add(q, f"status_q_{q}", ("stq", q), obs="status")
                    g.add(("stq", q), f"status_r_{q}", q, obs=ans)
        if c["async_"] == "status":  # a status lookup by reference also answers "not found" if nothing committed
            for q in ns:
                g.add(q, f"status_q_{q}", ("stq", q), obs="status")
                g.add(("stq", q), f"status_r_{q}", q, obs="not_found")
    return g


def lint(c):
    g = build(c)
    res, keep = active_check(g, PROBES, evaluate=lambda h: evaluate(h, DROP))
    classes = [k for k in ("HC", "DROP", "HN") if k in res]
    return {k: {"diagnosable": res[k]["diagnosable"], "k_obs": res[k]["k_obs"]} for k in classes} | \
        {"all": res["all"], "probes": keep}


def main():
    rows = []
    for c in C:
        base = lint(c)
        fixes = []
        if not base["all"]:
            for r in (1, 2, 3):
                for S in itertools.combinations(FIXES, r):
                    if "status_endpoint" in S and not c["async_"]:
                        continue
                    o = lint(apply_fixes(c, set(S)))
                    if o["all"]:
                        fixes.append({"fix": list(S), "result": o})
                if fixes:
                    break
        singles = {f: lint(apply_fixes(c, {f}))["all"] for f in FIXES if f != "status_endpoint" or c["async_"]}
        rows.append({**{k: c[k] for k in ("id", "source", "tool", "effect", "basis", "assume", "remote", "retry",
                                          "read", "async_", "cached_5xx", "where")},
                     "retry_absorbed": c["retry"] in ("echo", "silent"), "default": base,
                     "min_fix_size": len(fixes[0]["fix"]) if fixes else 0,
                     "min_fixes": [f["fix"] for f in fixes], "single_fix_ok": singles})
    out = {"sources": SOURCES, "docs": DOCS, "rows": rows}
    n = len(rows)
    mcp = [r for r in rows if not r["id"].startswith("api.")]
    bad = [r for r in rows if not r["default"]["all"]]
    summ = {"contracts": n, "mcp_tools": len(mcp), "servers": len({r["source"] for r in mcp}),
            "non_diagnosable_default": len(bad), "non_diagnosable_mcp": sum(not r["default"]["all"] for r in mcp),
            "by_class": {k: sum(1 for r in rows if k in r["default"] and not r["default"][k]["diagnosable"])
                         for k in ("HC", "DROP", "HN")},
            "retry_absorbed": sum(r["retry_absorbed"] for r in rows),
            "absorbed_but_not_diagnosable": sum(r["retry_absorbed"] and not r["default"]["all"] for r in rows),
            "fix_counts": {}}
    for r in bad:
        for f in r["min_fixes"]:
            key = "+".join(f)
            summ["fix_counts"][key] = summ["fix_counts"].get(key, 0) + 1
    sens = []
    for c in C:
        if "assumed" not in c["basis"]:
            continue
        d = lint(c)["all"]
        opt = lint({**c, "read": "strong"})["all"]
        pes = lint({**c, "retry": "none" if c["retry"] == "echo" else c["retry"],
                    "read": "lagged" if c["read"] == "strong" else c["read"]})["all"]
        sens.append({"id": c["id"], "default": d, "optimistic_read": opt, "pessimistic": pes})
    summ["assumed_rows"] = len(sens)
    summ["assumed_flip_optimistic"] = sum(x["default"] != x["optimistic_read"] for x in sens)
    summ["assumed_flip_pessimistic"] = sum(x["default"] != x["pessimistic"] for x in sens)
    out["sensitivity"] = sens
    summ["min_fix_size_hist"] = {s: sum(r["min_fix_size"] == s for r in bad) for s in (1, 2, 3)}
    out["summary"] = summ
    Path(sys.argv[1]).write_text(json.dumps(out, indent=1))
    print(json.dumps(summ, indent=1))
    for r in rows:
        d = r["default"]
        cls = " ".join(f"{k}:{'ok' if d[k]['diagnosable'] else 'NO'}" for k in ("HC", "DROP", "HN") if k in d)
        print(f"{r['id']:34s} retry={r['retry']:6s} read={r['read']:6s} async={str(r['async_']):15s} {cls:22s} "
              f"fix={r['min_fixes']}")


if __name__ == "__main__":
    main()
