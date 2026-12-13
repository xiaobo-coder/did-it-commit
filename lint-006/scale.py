"""Experiment C: runtime and verifier size of the frozen checker on growing synthetic contracts.
Families C1 (random sparse automata), C2 (in-flight bound T), C3 (delay d), C4 (probe count p); see DESIGN.md.
Usage: python3 -I lint-006/scale.py OUT.json"""
import json
import os
import platform
import random
import statistics as st
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for p in ("diag", "lint-001", "lint-002", "lint-003", "lint-004", "lint-005"):
    sys.path.insert(0, str(ROOT / p))
import contracts  # noqa: E402
import analyses as A4  # noqa: E402,F401  (lint-003 revisions)
from revisions5 import apply3  # noqa: E402

apply3(contracts.C)
import lint as L  # noqa: E402
import lint2 as L2  # noqa: E402
from checker import Automaton, active_check, check, with_delay  # noqa: E402
from run_feasibility import evaluate  # noqa: E402
from workflows import probe_read, request_core  # noqa: E402

REPS = 5
CAP_S = 60.0  # stop growing a family once one check takes longer than this


def timed(fn):
    ts, res = [], None
    for _ in range(REPS):
        t0 = time.perf_counter(); res = fn(); ts.append(time.perf_counter() - t0)
    return res, {"mean_s": st.mean(ts), "sd_s": st.stdev(ts), "runs": ts}


def rand_sparse(n, rng):
    g = Automaton(0)
    k = 0
    for q in range(n):
        dsts = [q + 1] if q + 1 < n else []
        while len(dsts) < 2:
            dsts.append(rng.randrange(n))
        for d in dsts:
            u = rng.random()
            if u < 0.05:
                g.add(q, f"e{k}", d, fault="F")
            elif u < 0.30:
                g.add(q, f"e{k}", d)
            else:
                g.add(q, f"e{k}", d, obs="abcd"[rng.randrange(4)])
            k += 1
    return g


def c1():
    rows, rng = [], random.Random(20261209)
    for n in (10, 20, 50, 100, 200, 500, 1000, 2000):
        for inst in range(5):
            g = rand_sparse(n, rng)
            res, t = timed(lambda: check(g, "F"))
            rows.append({"Q": len(g.states()), "instance": inst, "verifier_nodes": res["verifier_nodes"],
                         "bound_2Q2": 2 * len(g.states()) ** 2, "diagnosable": res["diagnosable"], **t})
            print("C1", n, inst, res["verifier_nodes"], round(t["mean_s"], 4), flush=True)
            if t["mean_s"] > CAP_S:
                return rows
    return rows


def lint_with(g, drops):
    return active_check(g, L.PROBES, evaluate=lambda h: evaluate(h, drops))


def c2():
    rows = []
    for cid in ("api.stripe_create_keyed", "github.create_issue"):
        c = next(x for x in contracts.C if x["id"] == cid)
        for T in (1, 2, 4, 8, 16, 32):
            L2.T_BOUND = T
            g = L2.build2(c, "bounded")
            drops = L.DROP | {"late_drop"} | {f"late_drop_{i}" for i in range(T + 1)}
            (res, keep), t = timed(lambda: lint_with(g, drops))
            vmax = max(check(g, k)["verifier_nodes"] for k in g.fault_classes())
            rows.append({"id": cid, "T": T, "Q": len(g.states()), "max_verifier_nodes": vmax,
                         "bound_2Q2": 2 * len(g.states()) ** 2, "all": res["all"],
                         "k_obs": {k: res[k]["k_obs"] for k in ("HC", "DROP") if k in res}, **t})
            print("C2", cid, T, len(g.states()), round(t["mean_s"], 4), flush=True)
    L2.T_BOUND = 2
    return rows


def c3():
    rows = []
    c = next(x for x in contracts.C if x["id"] == "github.create_issue")
    g0 = L.build(c)
    for mode in ("fifo", "reorder"):
        for d in range(6):
            g = with_delay(g0, d, mode)
            res, t = timed(lambda: evaluate(g, L.DROP))
            vmax = max(check(g, k)["verifier_nodes"] for k in g.fault_classes())
            rows.append({"mode": mode, "d": d, "Q": len(g.states()), "max_verifier_nodes": vmax,
                         "bound_2Q2": 2 * len(g.states()) ** 2, "all": res["all"],
                         "k_obs": {k: res[k]["k_obs"] for k in ("HC", "DROP")}, **t})
            print("C3", mode, d, len(g.states()), round(t["mean_s"], 4), flush=True)
            if t["mean_s"] > CAP_S:
                break
    return rows


def c4():
    rows = []
    for p in range(1, 11):
        g = Automaton("s0")
        cs, ns = request_core(g, "x", err5=True)
        names = {"read"} | {f"u{j}" for j in range(1, p)}
        for i, (a, b) in enumerate(zip(cs, ns)):
            probe_read(g, f"r{i}", a, b, name="read")
            for j in range(1, p):
                probe_read(g, f"u{j}_{i}", a, b, informative=False, name=f"u{j}")
        (res, keep), t = timed(lambda: active_check(g, names, evaluate=lambda h: evaluate(h, L.DROP)))
        rows.append({"p": p, "subsets": 2 ** p, "Q": len(g.states()), "all": res["all"], "kept": keep, **t})
        print("C4", p, len(g.states()), round(t["mean_s"], 4), flush=True)
    return rows


def main():
    meta = {"python": platform.python_version(), "machine": platform.machine(), "system": platform.system(),
            "cpu_count": os.cpu_count(), "repeats": REPS, "loadavg_before": os.getloadavg()}
    out = {"meta": meta}
    for name, fn in (("C2_inflight_T", c2), ("C3_delay_d", c3), ("C4_probes_p", c4), ("C1_random", c1)):
        out[name] = fn()
        out["meta"]["loadavg_after_" + name] = os.getloadavg()
        Path(sys.argv[1]).write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
