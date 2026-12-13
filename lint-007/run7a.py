"""Experiment A of lint-007 (see DESIGN.md): compiler correctness against the operational semantics, bounded trace
equivalence, verdict transfer, and downgrade monotonicity. Frozen code is imported only.
Usage: python3 -I lint-007/run7a.py OUTDIR [quick]"""
import itertools
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for p in ("diag", "lint-001", "lint-002", "lint-003", "lint-004", "lint-005", "lint-006"):
    sys.path.insert(0, str(ROOT / p))
sys.path.insert(0, str(HERE))
import contracts  # noqa: E402
import analyses as A4  # noqa: E402  (applies the lint-003 revisions on import)
from revisions import STATEMENT_DEPENDENT  # noqa: E402
from revisions5 import ADDED_ATTRIBUTION, PRESTATE, apply3  # noqa: E402

apply3(contracts.C)
import lint as L  # noqa: E402
import lint2 as L2  # noqa: E402
from checker import Automaton, check, disable_labels, with_delay  # noqa: E402
import indep as I  # noqa: E402
import opsem as O  # noqa: E402
import equiv as E  # noqa: E402

FE = ("freshness", "attribution", "duplicates", "prestate")
FEAT = ("remote", "retry", "read", "async_", "cached_5xx", "raw")
QUICK = len(sys.argv) > 2 and sys.argv[2] == "quick"


def down(c, feats):  # lint-005/run5.py rule (as in lint-006/xcheck.py)
    c = A4.down(c, set(feats) - {"prestate"})
    if "attribution" in feats and c["id"] in ADDED_ATTRIBUTION and c["read"] == "strong":
        c["read"] = "unattr"
    if "prestate" in feats and c["id"] in PRESTATE:
        if c["read"] == "strong":
            c["read"] = "unattr"
        if c["retry"] == "echo":
            c["retry"] = "silent"
    return c


def base(e):
    return e[1] if isinstance(e, tuple) and e and e[0] == "plant" else e


def compiled(c, mode, T, inprog, chan=None):
    """C(c) as edges, with the DROP class assigned as run_feasibility.evaluate does."""
    cc = dict(c)
    cc["id"] = "api.stripe_create_keyed" if inprog else "synthetic"
    if mode == "none":
        g, drop = L.build(cc), L.DROP
    else:
        old = L2.T_BOUND
        L2.T_BOUND = T
        try:
            g = L2.build2(cc, mode)
        finally:
            L2.T_BOUND = old
        # lint2.DROP2 is computed at import for T_BOUND = 2; for other T the late-drop names are listed here
        # (as lint-006/scale.py does)
        drop = L.DROP | {"late_drop"} | {f"late_drop_{i}" for i in range(max(T, 1) + 1)}
    if chan:
        g = with_delay(g, chan[0], chan[1])
    return g, E.from_automaton(g, drop, base)


def operational(c, mode, T, inprog, chan=None, liberal=frozenset()):
    A = O.build(c, mode, T, inprog, liberal)
    if chan:
        A = O.delay(A[0], A[1], chan[0], chan[1])
    return A


def probe_labels(A):
    return sorted({e[2] for e in A[1] if e[2] in L.PROBES})


def to_automaton(A):
    """Checker Automaton from an LTS (unique event names per edge), for verdicts on the liberal semantics."""
    init, edges = A
    g = Automaton(init)
    for i, (a, b, lab, cls, cnt, _) in enumerate(edges):
        ev = ("ev", i)
        g.add(a, ev, b, obs=lab, fault=cls)
        if not cnt:
            g.uncounted.add(ev)
    return g


def verdicts_lts(A):
    """Per static probe subset: {cls: (diagnosable, k, k_obs)} by the independent procedure (lint-006 I1)."""
    init, edges = A
    present = probe_labels(A)
    classes = sorted({e[3] for e in edges if e[3]})
    out = {}
    for r in range(len(present) + 1):
        for keep in itertools.combinations(present, r):
            off = set(present) - set(keep)
            p = I.Plant(init, [e for e in edges if e[2] not in off])
            res = {}
            for cls in classes:
                q = I.with_faults(p, lambda n, f, cls=cls: f if f == cls else None)
                d = I.decide_cycles(q, cls)
                res[cls] = (d["diagnosable"], d["k"], d["k_obs"])
            out[keep] = res
    return out


def verdicts_checker(g, A):
    """Same table by the frozen checker on the compiled automaton (DROP as in evaluate)."""
    init, edges = A
    present = probe_labels(A)
    classes = sorted({e[3] for e in edges if e[3]})
    dropev = {e[5] for e in edges if e[3] == "DROP"}  # the DROP events assigned in compiled()
    out = {}
    for r in range(len(present) + 1):
        for keep in itertools.combinations(present, r):
            off = set(present) - set(keep)
            h = disable_labels(g, off)
            res = {}
            for cls in classes:
                if cls == "DROP":
                    hh = h.copy(); hh.fault = {e: "DROP" for e in dropev}
                    d = check(hh, "DROP")
                else:
                    d = check(h, cls)
                res[cls] = (d["diagnosable"], d["k"], d["k_obs"])
            out[keep] = res
    return out


def summary(table):
    """Verdict profile over static probe sets: per class 'exists S'; 'exists one S for all'; best max k_obs."""
    classes = sorted({c for r in table.values() for c in r})
    per = {c: any(r[c][0] for r in table.values() if c in r) for c in classes}
    alls = [max([r[c][2] or 0 for c in r] or [0]) for r in table.values() if all(v[0] for v in r.values())]
    return {"per_class": per, "all": bool(alls), "best_kobs": min(alls) if alls else None}


def language():
    for rem, rt, rd, asy, k5, raw in itertools.product((False, True), ("none", "silent", "echo"),
                                                       ("strong", "lagged", "unattr", "none"),
                                                       (None, "status", "status_needs_id", "none"),
                                                       (False, True), (False, True)):
        yield {"remote": rem, "retry": rt, "read": rd, "async_": asy, "cached_5xx": k5, "raw": raw}


MODES = [("none", 0, False), ("bounded", 1, False), ("bounded", 2, False), ("bounded", 2, True), ("bounded", 3, False),
         ("unbounded", 0, False), ("unbounded", 0, True)]
if QUICK:
    MODES = [("none", 0, False), ("bounded", 2, True), ("unbounded", 0, True)]


def pair_check(c, mode, T, inprog, chan=None, per_subset=True, N=10, verdict=True):
    g, Cc = compiled(c, mode, T, inprog, chan)
    Oc = operational(c, mode, T, inprog, chan)
    bis, info = E.bisimilar(Cc, Oc)
    row = {"bisimilar": bis, **info}
    t0 = time.perf_counter()
    tr, tinfo = E.traces_equal(Cc, Oc, N)
    row["traces_N"] = N; row["traces_equal_N"] = tr
    if not tr:
        row["trace_diff"] = tinfo
    full, finfo = E.traces_equal(Cc, Oc, None)
    row["traces_equal_full"] = full
    if not full:
        row["trace_diff_full"] = finfo
    row["probes_C"] = probe_labels(Cc); row["probes_O"] = probe_labels(Oc)
    if per_subset:
        present = probe_labels(Cc)
        bad = []
        for r in range(len(present) + 1):
            for keep in itertools.combinations(present, r):
                off = set(present) - set(keep)
                b2, _ = E.bisimilar(E.restrict(*Cc, off), E.restrict(*Oc, off))
                t2, _ = E.traces_equal(E.restrict(*Cc, off), E.restrict(*Oc, off), N)
                if not (b2 and t2):
                    bad.append({"keep": keep, "bisimilar": b2, "traces": t2})
        row["subsets"] = 2 ** len(present); row["subset_failures"] = bad
    if verdict:
        vc, vo = verdicts_checker(g, Cc), verdicts_lts(Oc)
        row["verdict_checks"] = sum(len(v) for v in vc.values())
        row["verdict_mismatch"] = [str(k) for k in vc if vc[k] != vo.get(k)]
    row["seconds"] = round(time.perf_counter() - t0, 3)
    return row


def ok(row):
    return row["bisimilar"] and row["traces_equal_N"] and row["traces_equal_full"] and not row.get("subset_failures") \
        and not row.get("verdict_mismatch")


def a1_language():
    rows = []
    for c in language():
        for mode, T, inprog in MODES:
            r = pair_check(c, mode, T, inprog, per_subset=not QUICK, verdict=not QUICK)
            rows.append({"config": c, "mode": mode, "T": T, "inprog": inprog, **r, "ok": ok(r)})
    return rows


def lint_variants():
    for c in contracts.C:
        for r in range(len(FE) + 1):
            for S in itertools.combinations(FE, r):
                yield c["id"], "down:" + ("+".join(S) or "none"), down(c, set(S)), ("none", 0, False), None
        for mode in ("bounded", "unbounded"):
            yield c["id"], "inflight:" + mode, c, (mode, L2.T_BOUND, c["id"] in L2.CONCURRENT_409), None
        for d, m in itertools.product((1, 2), ("fifo", "reorder")):
            yield c["id"], f"delay:{d}:{m}", c, ("none", 0, False), (d, m)


def a1_lint():
    rows, cache = [], {}
    for cid, name, cv, (mode, T, inprog), chan in lint_variants():
        feats = {k: cv.get(k) for k in FEAT}
        key = json.dumps([feats, mode, T, inprog, chan], default=str)
        if key not in cache:
            N = 8 if chan else 10
            r = pair_check(feats, mode, T, inprog, chan, per_subset=True, N=N)
            if r["seconds"] > 60 and chan:
                r["note"] = "slow"
            cache[key] = r
        r = cache[key]
        rows.append({"id": cid, "variant": name, "ok": ok(r), **{k: r[k] for k in r if k not in ("subset_failures",)},
                     "subset_failures": r.get("subset_failures")})
    return rows, len(cache)


# ---------------------------------------------------------------- A4 monotonicity
ELEM = [("read", "strong", "lagged", "freshness"), ("read", "strong", "unattr", "attribution/prestate"),
        ("retry", "echo", "none", "duplicates"), ("retry", "echo", "silent", "prestate"),
        ("async_", "status", "status_needs_id", "attribution(status via list)")]
CHANNELS = [None, (1, "fifo"), (1, "reorder"), (2, "fifo"), (2, "reorder")]


def table_delayed(c, mode, T, inprog, chan, liberal):
    """Static probe sets with a delayed channel: restrict the plant to S, then apply the channel (G|_S, then G^d).
    After the channel, probe calls are hidden emissions, so restricting by label afterwards would be vacuous."""
    if liberal is None:
        g0, A0 = compiled(c, mode, T, inprog)
    else:
        A0 = operational(c, mode, T, inprog, None, liberal)
    present = probe_labels(A0)
    out = {}
    for r in range(len(present) + 1):
        for keep in itertools.combinations(present, r):
            off = set(present) - set(keep)
            if liberal is None:
                h = with_delay(disable_labels(g0, off), chan[0], chan[1])
                drops = {e[5] for e in A0[1] if e[3] == "DROP"}
                Ah = E.from_automaton(h, drops, base)
                out[keep] = verdicts_checker(h, Ah)[()]
            else:
                Ah = O.delay(A0[0], [e for e in A0[1] if e[2] not in off], chan[0], chan[1])
                out[keep] = verdicts_lts(Ah)[()]
    return out


def profile(c, mode, T, inprog, chan, liberal, cache):
    key = json.dumps([{k: c.get(k) for k in FEAT}, mode, T, inprog, chan, None if liberal is None else sorted(liberal)], default=str)
    if key not in cache and chan:
        cache[key] = summary(table_delayed(c, mode, T, inprog, chan, liberal))
    if key not in cache:
        if liberal is None:
            g, Cc = compiled(c, mode, T, inprog, chan)
            cache[key] = summary(verdicts_checker(g, Cc))
        else:
            A = operational(c, mode, T, inprog, chan, liberal)
            cache[key] = summary(verdicts_lts(A))
    return cache[key]


def violates(p, q):
    """p: profile of c (stronger), q: of the downgrade c'. Monotone: q diag => p diag, and best k_obs not larger."""
    v = []
    for cls, val in q["per_class"].items():
        if val and not p["per_class"].get(cls, True):
            v.append("class:" + cls)
    if q["all"] and not p["all"]:
        v.append("all")
    if q["all"] and p["all"] and p["best_kobs"] > q["best_kobs"]:
        v.append("best_kobs")
    return v


def a4(liberal, cache):
    out = {"pairs": 0, "violations": []}
    modes = [("none", 0, False, ch) for ch in CHANNELS] + [("bounded", 2, False, None), ("bounded", 2, True, None),
                                                           ("unbounded", 0, False, None), ("unbounded", 0, True, None)]
    if QUICK:
        modes = modes[:1] + modes[-1:]
    for c in language():
        for feat, frm, to, why in ELEM:
            if c[feat] != frm:
                continue
            c2 = {**c, feat: to}
            for mode, T, inprog, ch in modes:
                p = profile(c, mode, T, inprog, ch, liberal, cache)
                q = profile(c2, mode, T, inprog, ch, liberal, cache)
                out["pairs"] += 1
                v = violates(p, q)
                if v:
                    out["violations"].append({"config": c, "downgrade": [feat, frm, to, why], "mode": mode,
                                              "T": T, "inprog": inprog, "channel": ch, "what": v,
                                              "profile_c": p, "profile_down": q})
    return out


def a4_lint(cache):
    out = {"pairs": 0, "violations": []}
    for c in contracts.C:
        prof = {}
        for r in range(len(FE) + 1):
            for S in itertools.combinations(FE, r):
                cv = down(c, set(S))
                prof[S] = profile(cv, "none", 0, False, None, None, cache)
        for S in prof:
            for S2 in prof:
                if set(S) < set(S2):
                    out["pairs"] += 1
                    v = violates(prof[S], prof[S2])
                    if v:
                        out["violations"].append({"id": c["id"], "S": S, "S2": S2, "what": v})
    return out


def main():
    outd = Path(sys.argv[1]); outd.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    lang = a1_language()
    t1 = time.perf_counter()
    lrows, distinct = a1_lint()
    t2 = time.perf_counter()
    eq = {"language": {"pairs": len(lang), "ok": sum(r["ok"] for r in lang),
                       "failures": [r for r in lang if not r["ok"]][:40],
                       "n_failures": sum(not r["ok"] for r in lang),
                       "max_states": max(r["states_A"] for r in lang),
                       "verdict_checks": sum(r.get("verdict_checks", 0) for r in lang),
                       "subset_pairs": sum(r.get("subsets", 0) for r in lang),
                       "seconds": round(t1 - t0, 1)},
          "lint": {"variants": len(lrows), "distinct_models": distinct, "ok": sum(r["ok"] for r in lrows),
                   "failures": [r for r in lrows if not r["ok"]][:40], "n_failures": sum(not r["ok"] for r in lrows),
                   "max_states": max(r["states_A"] for r in lrows),
                   "verdict_checks_distinct": None, "seconds": round(t2 - t1, 1)}}
    (outd / "a-equiv.json").write_text(json.dumps({"summary": eq, "language_rows": lang, "lint_rows": lrows},
                                                  indent=1, default=str))
    print(json.dumps({k: {kk: vv for kk, vv in v.items() if kk != "failures"} for k, v in eq.items()}, indent=1))
    cache = {}
    t3 = time.perf_counter()
    mono = {"strict": a4(None, cache), "strict_lint": a4_lint(cache)}
    t4 = time.perf_counter()
    lib_sets = {"Q1-Q4": frozenset({"Q1", "Q2", "Q3", "Q4"})}
    if not QUICK:
        lib_sets.update({q: frozenset({q}) for q in ("Q1", "Q2", "Q3", "Q4")})
    mono["liberal"] = {name: a4(s, cache) for name, s in lib_sets.items()}
    # verdict impact of the restrictions on the 37 configurations and their lint variants (resolved, in-flight)
    impact = []
    for cid, name, cv, (mode, T, inprog), chan in lint_variants():
        if chan:
            continue
        p = profile(cv, mode, T, inprog, None, None, cache)
        row = {"id": cid, "variant": name, "strict": p}
        for lname, s in lib_sets.items():
            row[lname] = profile(cv, mode, T, inprog, None, s, cache)
        impact.append(row)
    mono["impact"] = {name: {"variants": len(impact),
                             "all_changed": [(r["id"], r["variant"], r["strict"]["all"], r[name]["all"]) for r in impact
                                             if r[name]["all"] != r["strict"]["all"]],
                             "class_changed": [(r["id"], r["variant"], r["strict"]["per_class"], r[name]["per_class"])
                                               for r in impact if r[name]["per_class"] != r["strict"]["per_class"]],
                             "kobs_changed": sum(r[name]["best_kobs"] != r["strict"]["best_kobs"] for r in impact)}
                      for name in lib_sets}
    t5 = time.perf_counter()
    mono["seconds"] = {"strict": round(t4 - t3, 1), "liberal_and_impact": round(t5 - t4, 1)}
    (outd / "a-mono.json").write_text(json.dumps(mono, indent=1, default=str))
    print(json.dumps({"strict_pairs": mono["strict"]["pairs"], "strict_violations": len(mono["strict"]["violations"]),
                      "strict_lint_pairs": mono["strict_lint"]["pairs"],
                      "strict_lint_violations": len(mono["strict_lint"]["violations"]),
                      "liberal": {k: (v["pairs"], len(v["violations"])) for k, v in mono["liberal"].items()},
                      "impact": {k: (len(v["all_changed"]), len(v["class_changed"]), v["kobs_changed"])
                                 for k, v in mono["impact"].items()},
                      "seconds": mono["seconds"]}, indent=1, default=str))


if __name__ == "__main__":
    main()
