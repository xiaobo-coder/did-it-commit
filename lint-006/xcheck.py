"""Experiment B: compare the frozen checker (diag/checker.py) with the independent procedures (lint-006/indep.py)
on (i) the 37 lint configurations and their variants and (ii) random automata. Frozen code is imported only.
Usage: python3 -I lint-006/xcheck.py OUT.json [N_RANDOM] [N_RANDOM_DELAY]"""
import itertools
import json
import random
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for p in ("diag", "lint-001", "lint-002", "lint-003", "lint-004", "lint-005"):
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

FE = ("freshness", "attribution", "duplicates", "prestate")


def down(c, feats):  # lint-005/run5.py rule (copied; run5 runs on import)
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


def ref_check(g, cls, drop):
    if cls == "DROP":
        h = g.copy(); h.fault = {e: "DROP" for e in g.obs if base(e) in drop}
        return check(h, "DROP")
    return check(g, cls)


def ind_plant(p, cls, drop):
    if cls == "DROP":
        return I.with_faults(p, lambda n, f: "DROP" if base(n) in drop else None)
    return p


def classes(g, drop):
    cl = sorted(set(g.fault.values()))
    if any(base(e) in drop for e in g.obs):
        cl.append("DROP")
    return cl


def compare(g, p, drop, probes):
    """Per static probe subset and class: (ref, I1, I2) triples of (diagnosable, k, k_obs)."""
    present = sorted({lab for lab in g.obs.values() if lab in probes})
    rows = []
    for r in range(len(present) + 1):
        for keep in itertools.combinations(present, r):
            off = set(present) - set(keep)
            h, q = disable_labels(g, off), I.restrict(p, off)
            for cls in classes(g, drop):
                a = ref_check(h, cls, drop)
                qq = ind_plant(q, cls, drop)
                b, c = I.decide_cycles(qq, cls), I.decide_layers(qq, cls)
                ra = (a["diagnosable"], a["k"], a["k_obs"])
                rb = (b["diagnosable"], b["k"], b["k_obs"])
                rc = (c["diagnosable"], c["k"], c["k_obs"])
                rows.append({"keep": list(keep), "cls": cls, "ref": ra, "I1": rb, "I2": rc,
                             "agree": ra == rb == rc, "verifier_nodes": a["verifier_nodes"],
                             "product_nodes": b["product_nodes"]})
    return rows


def verdict(rows, who):
    """Best static policy as in checker.active_check: some subset with every class diagnosable."""
    subsets = {}
    for r in rows:
        subsets.setdefault(tuple(r["keep"]), []).append(r[who][0])
    return any(all(v) for v in subsets.values())


def run_configs():
    out, cache = [], {}
    tool = [c for c in contracts.C]
    for c in tool:
        variants = []
        for r in range(len(FE) + 1):
            for S in itertools.combinations(FE, r):
                variants.append(("down:" + ("+".join(S) or "none"), down(c, set(S)), "none"))
        for mode in ("bounded", "unbounded"):
            variants.append(("inflight:" + mode, c, mode))
        for d, mode in itertools.product((1, 2), ("fifo", "reorder")):
            variants.append((f"delay:{d}:{mode}", c, ("delay", d, mode)))
        for name, cv, mode in variants:
            key = (json.dumps({k: cv[k] for k in ("remote", "retry", "read", "async_", "cached_5xx")}),
                   c["id"] in L2.CONCURRENT_409, str(mode))
            if key not in cache:
                if isinstance(mode, tuple):
                    g0 = L.build(cv)
                    g = with_delay(g0, mode[1], mode[2])
                    p = I.delay(I.from_automaton(g0), mode[1], mode[2])
                    drop = L.DROP
                elif mode == "none":
                    g, drop = L.build(cv), L.DROP
                    p = I.from_automaton(g)
                else:
                    g, drop = L2.build2(cv, mode), L2.DROP2
                    p = I.from_automaton(g)
                rows = compare(g, p, drop, L.PROBES)
                cache[key] = {"rows": rows, "states_ref": len(g.states()), "states_ind": len(p.reachable()),
                              "verdict_ref": verdict(rows, "ref"), "verdict_I1": verdict(rows, "I1"),
                              "verdict_I2": verdict(rows, "I2")}
            res = cache[key]
            lint_all = None
            if name == "down:none":
                lint_all = L.lint(cv)["all"]
            elif name.startswith("inflight"):
                lint_all = L2.lint2(cv, mode)[0]["all"]
            out.append({"id": c["id"], "category": "statement_dependent" if c["id"] in STATEMENT_DEPENDENT else "tool",
                        "variant": name, "checks": len(res["rows"]),
                        "check_disagreements": [r for r in res["rows"] if not r["agree"]],
                        "states_equal": res["states_ref"] == res["states_ind"],
                        "verdict_ref": res["verdict_ref"], "verdict_I1": res["verdict_I1"],
                        "verdict_I2": res["verdict_I2"], "lint_all": lint_all,
                        "max_verifier_nodes": max(r["verifier_nodes"] for r in res["rows"]),
                        "max_product_nodes": max(r["product_nodes"] for r in res["rows"])})
    return out, len(cache)


def random_automaton(rng):
    n = rng.randint(2, 8)
    labels = [chr(97 + i) for i in range(rng.randint(1, 4))]
    g = Automaton(0)
    g.trans.setdefault(0, [])
    k = 0
    p_obs = rng.uniform(0.4, 0.9)  # share of observable events varies per automaton

    def edge(q, d):
        nonlocal k
        u = rng.random()
        if u < p_obs:
            g.add(q, f"e{k}", d, obs=rng.choice(labels))
        elif u < p_obs + 0.6 * (1 - p_obs):
            g.add(q, f"e{k}", d)
        else:
            g.add(q, f"e{k}", d, fault="F")
        k += 1
    for q in range(1, n):  # every state reachable
        edge(rng.randrange(q), q)
    for q in range(n):
        for _ in range(rng.choice((0, 1, 1, 2, 2, 3))):
            edge(q, rng.randrange(n))
    return g


def run_random(n, n_delay, seed=20261209):
    rng = random.Random(seed)
    stats = {"n": 0, "agree": 0, "diagnosable": 0, "fault_reachable": 0, "disagreements": [],
             "max_k": 0, "max_k_obs": 0, "k_hist": {}}
    dstats = {"n": 0, "agree": 0, "diagnosable": 0, "disagreements": []}
    for i in range(n):
        g = random_automaton(rng)
        p = I.from_automaton(g)
        a = check(g, "F")
        b, c = I.decide_cycles(p, "F"), I.decide_layers(p, "F")
        ra, rb, rc = ((x["diagnosable"], x["k"], x["k_obs"]) for x in (a, b, c))
        stats["n"] += 1
        ok = ra == rb == rc
        stats["agree"] += ok
        stats["diagnosable"] += ra[0]
        stats["fault_reachable"] += ra[1] != 0
        if ra[0]:
            stats["max_k"] = max(stats["max_k"], ra[1]); stats["max_k_obs"] = max(stats["max_k_obs"], ra[2])
            stats["k_hist"][str(ra[1])] = stats["k_hist"].get(str(ra[1]), 0) + 1
        if not ok and len(stats["disagreements"]) < 50:
            stats["disagreements"].append({"i": i, "ref": ra, "I1": rb, "I2": rc,
                                           "trans": {str(q): [(str(e), str(d)) for e, d in v] for q, v in g.trans.items()},
                                           "obs": {str(e): l for e, l in g.obs.items()}, "fault": g.fault})
        if i < n_delay:
            d, mode = rng.choice((1, 2)), rng.choice(("fifo", "reorder"))
            gd = with_delay(g, d, mode)
            pd = I.delay(p, d, mode)
            a = check(gd, "F")
            b, c = I.decide_cycles(pd, "F"), I.decide_layers(pd, "F")
            ra, rb, rc = ((x["diagnosable"], x["k"], x["k_obs"]) for x in (a, b, c))
            dstats["n"] += 1
            ok = ra == rb == rc
            dstats["agree"] += ok
            dstats["diagnosable"] += ra[0]
            if not ok and len(dstats["disagreements"]) < 50:
                dstats["disagreements"].append({"i": i, "d": d, "mode": mode, "ref": ra, "I1": rb, "I2": rc,
                                                "states_ref": len(gd.states()), "states_ind": len(pd.reachable())})
    return stats, dstats


def main():
    outp = Path(sys.argv[1])
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 10000
    nd = int(sys.argv[3]) if len(sys.argv) > 3 else 2000
    t0 = time.perf_counter()
    cfg, distinct = run_configs()
    t1 = time.perf_counter()
    rnd, rdel = run_random(n, nd)
    t2 = time.perf_counter()
    summ = {"configurations": len({r["id"] for r in cfg}), "config_variants": len(cfg),
            "distinct_models": distinct, "checks": sum(r["checks"] for r in cfg),
            "check_disagreements": sum(len(r["check_disagreements"]) for r in cfg),
            "verdict_disagreements": sum(not (r["verdict_ref"] == r["verdict_I1"] == r["verdict_I2"]) for r in cfg),
            "lint_vs_ref_mismatch": sum(r["lint_all"] is not None and r["lint_all"] != r["verdict_ref"] for r in cfg),
            "lint_compared": sum(r["lint_all"] is not None for r in cfg),
            "states_unequal": sum(not r["states_equal"] for r in cfg),
            "non_diagnosable_variants": sum(not r["verdict_ref"] for r in cfg),
            "random": {k: v for k, v in rnd.items() if k != "disagreements"},
            "random_disagreements": len(rnd["disagreements"]),
            "random_delay": {k: v for k, v in rdel.items() if k != "disagreements"},
            "random_delay_disagreements": len(rdel["disagreements"]),
            "seconds": {"configs": round(t1 - t0, 2), "random": round(t2 - t1, 2)}}
    outp.write_text(json.dumps({"summary": summ, "configs": cfg, "random_disagreements": rnd["disagreements"],
                                "random_delay_disagreements": rdel["disagreements"]}, indent=1, default=str))
    print(json.dumps(summ, indent=1))


if __name__ == "__main__":
    main()
