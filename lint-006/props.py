"""Addendum B2: random tests of prop:mono (a, b), prop:confirm and the delay state bound (DESIGN-B2.md).
Usage: python3 -I lint-006/props.py OUT.json [N]   (N automata for parts i and iv; default 10000)"""
import itertools
import json
import random
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "diag"))
sys.path.insert(0, str(HERE))
from checker import Automaton, check, disable_labels, with_delay  # noqa: E402
import finalstate as FS  # noqa: E402
import indep as I  # noqa: E402
from xcheck import random_automaton  # noqa: E402

SEED = 20261209


def tri(r):
    return (r["diagnosable"], r["k"], r["k_obs"])


def describe(g):
    return {"init": str(g.init), "edges": [(str(q), str(e), str(d), g.obs.get(e), g.fault.get(e))
                                           for q, v in g.trans.items() for e, d in v]}


# ---------------------------------------------------------------- (i) refinement
def refine(g, rng, reveal):
    h = g.copy()
    for e, lab in list(g.obs.items()):
        if lab is not None:
            h.obs[e] = f"{lab}.{rng.randrange(2)}"
        elif reveal and e not in g.fault and rng.random() < 0.5:
            h.obs[e] = f"new.{e}"
    return h


def part_i(n, gen_seed, bias=False):
    rng, rr = random.Random(gen_seed), random.Random(gen_seed + 1)
    st = {k: {"base_diagnosable_with_fault": 0, "claim_violations": [], "k_decreased": 0,
              "kobs_increased": 0, "kobs_gt_k": 0, "indep_disagreements": 0} for k in ("split", "split+reveal")}
    for _ in range(n):
        g = random_biased(rng) if bias else random_automaton(rng)
        a = tri(check(g, "F"))
        if not a[0] or a[1] == 0:
            continue
        for kind in st:
            h = refine(g, rr, kind != "split")
            b = tri(check(h, "F"))
            b2 = tri(I.decide_cycles(I.from_automaton(h), "F"))
            s = st[kind]
            s["base_diagnosable_with_fault"] += 1
            s["indep_disagreements"] += b != b2
            if not b[0] or b[1] > a[1]:
                s["claim_violations"].append({"g": describe(g), "refined": describe(h), "before": a, "after": b})
            else:
                s["k_decreased"] += b[1] < a[1]
                s["kobs_increased"] += b[2] > a[2]
                s["kobs_gt_k"] += b[2] > b[1]
    return st


def random_biased(rng):
    """Post-hoc generator: more observable events and no deadlocks, to obtain more diagnosable instances."""
    n = rng.randint(2, 8)
    labels = [chr(97 + i) for i in range(rng.randint(2, 4))]
    g = Automaton(0); g.trans.setdefault(0, [])
    k = 0
    for q in range(n):
        dsts = ([q + 1] if q + 1 < n else []) + [rng.randrange(n) for _ in range(rng.randint(1, 2))]
        for d in dsts:
            u = rng.random()
            if u < 0.75:
                g.add(q, f"e{k}", d, obs=rng.choice(labels))
            elif u < 0.88:
                g.add(q, f"e{k}", d)
            else:
                g.add(q, f"e{k}", d, fault="F")
            k += 1
    return g


# ---------------------------------------------------------------- (ii) non-monotonicity in the probe set
def random_probe_automaton(rng):
    n = rng.randint(2, 5)
    g = Automaton(0); g.trans.setdefault(0, [])
    k = 0
    for q in range(n):
        for _ in range(rng.choice((0, 1, 1, 2, 2, 3))):
            d, u = rng.randrange(n), rng.random()
            if u < 0.3:
                g.add(q, f"e{k}", d, obs=rng.choice("ab"))
            elif u < 0.65:
                g.add(q, f"e{k}", d, obs=rng.choice("pq"))
            elif u < 0.85:
                g.add(q, f"e{k}", d)
            else:
                g.add(q, f"e{k}", d, fault="F")
            k += 1
    return g


def part_ii(n):
    rng = random.Random(SEED + 2)
    subsets = [frozenset(s) for r in range(3) for s in itertools.combinations("pq", r)]
    counts = {"breaks_when_added": 0, "fixes_when_added": 0, "instances": 0, "indep_disagreements": 0}
    best = {"any": None, "fault_reachable": None}
    for i in range(n):
        g = random_probe_automaton(rng)
        if "F" not in g.fault.values():
            continue
        counts["instances"] += 1
        res, kk = {}, {}
        for S in subsets:
            h = disable_labels(g, set("pq") - S)
            cr = check(h, "F")
            res[S], kk[S] = cr["diagnosable"], cr["k"]
            counts["indep_disagreements"] += res[S] != I.decide_cycles(I.restrict(I.from_automaton(g),
                                                                                   set("pq") - S), "F")["diagnosable"]
        brk = [(S, T) for S in subsets for T in subsets if S < T and res[S] and not res[T]]
        fix = [(S, T) for S in subsets for T in subsets if S < T and not res[S] and res[T]]
        counts["breaks_when_added"] += bool(brk); counts["fixes_when_added"] += bool(fix)
        nontriv = [(S, T) for S, T in brk if kk[S] >= 1]  # F reachable in G|_S (not vacuously diagnosable)
        counts["breaks_when_added_fault_reachable"] = counts.get("breaks_when_added_fault_reachable", 0) + bool(nontriv)
        for lst, slot in ((brk, "any"), (nontriv, "fault_reachable")):
            if not lst:
                continue
            size = (len(g.states()), sum(len(v) for v in g.trans.values()))
            if best[slot] is None or size < best[slot][0]:
                S, T = lst[0]
                hT = disable_labels(g, set("pq") - T)
                best[slot] = (size, {"i": i, "states": size[0], "transitions": size[1], "S": sorted(S), "S_prime": sorted(T),
                               "automaton": describe(g), "witness_in_S_prime": check(hT, "F")["witness"],
                               "k_in_S": check(disable_labels(g, set("pq") - S), "F")["k"]})
    for slot in best:
        counts["smallest_break_witness_" + slot] = best[slot][1] if best[slot] else None
    return counts


# ---------------------------------------------------------------- (iii) confirmability game
def eps(g, S):
    S, todo = set(S), list(S)
    while todo:
        q = todo.pop()
        for e, d in g.trans.get(q, []):
            if g.obs.get(e) is None and d not in S:
                S.add(d); todo.append(d)
    return S


def lab_step(g, S, lab):
    return {d for q in S for e, d in g.trans.get(q, []) if g.obs.get(e) == lab}


def game(g, ready, phi, calls):
    """Independent solver. Returns dict(N, rounds, least, minimax, confirmable)."""
    def after_call(B, c):
        X = eps(g, lab_step(g, B, c))
        reps = sorted({g.obs[e] for q in X for e, _ in g.trans.get(q, []) if g.obs.get(e) is not None})
        return {r: frozenset(q for q in eps(g, lab_step(g, X, r)) if q in ready) for r in reps}

    def allowed(B, c):
        if not B or not all(lab_step(g, {q}, c) for q in B):
            return False
        for q in B:
            if phi(q) is True:
                for r, B2 in after_call(frozenset([q]), c).items():
                    if any(phi(x) is not True for x in B2):
                        return False
        return True

    concl = lambda B: bool(B) and len({phi(q) for q in B}) == 1 and None not in {phi(q) for q in B}
    b0 = frozenset(q for q in eps(g, {g.init}) if q in ready)
    succ, seen, todo = {}, {b0}, [b0]
    while todo:
        B = todo.pop()
        succ[B] = {}
        for c in calls:
            if allowed(B, c):
                nx = [x for x in after_call(B, c).values() if x]
                if nx:
                    succ[B][c] = nx
                    for x in nx:
                        if x not in seen:
                            seen.add(x); todo.append(x)
    N = len(seen)
    C = {B: 0 for B in seen if concl(B)}
    rounds = 0
    while True:
        new = [B for B in seen if B not in C and any(all(x in C for x in nx) for nx in succ[B].values())]
        if not new:
            break
        rounds += 1
        for B in new:
            C[B] = rounds
    memo = {}

    def mm(B, depth):  # worst-case calls of an optimal agent within depth, inf if not forced
        if concl(B):
            return 0
        if depth == 0:
            return float("inf")
        key = (B, depth)
        if key not in memo:
            best = float("inf")
            for nx in succ[B].values():
                best = min(best, 1 + max(mm(x, depth - 1) for x in nx))
            memo[key] = best
        return memo[key]
    m = mm(b0, N)
    return {"N": N, "rounds": rounds, "least": C.get(b0), "minimax": None if m == float("inf") else m,
            "confirmable": b0 in C}


def random_spec(rng):
    m = rng.randint(1, 6)
    calls = [f"c{i}" for i in range(rng.randint(1, 3))]
    table = {}
    for s in range(m):
        for c in calls:
            if rng.random() < 0.15:
                table[(s, c)] = []
            else:
                table[(s, c)] = [(rng.choice((None, "h")), rng.choice(("r0", "r1", "r2")), rng.randrange(m))
                                 for _ in range(rng.randint(1, 3))]
    worlds = sorted(rng.sample(range(m), rng.randint(1, m)))
    val = {s: rng.random() < 0.5 for s in range(m)}
    return worlds, calls, table, val


def part_iii(n):
    rng = random.Random(SEED + 3)
    st = {"instances": 0, "rounds_gt_N": [], "least_ne_minimax": [], "verdict_ne_finalstate": [],
          "ncalls_ne_finalstate": [], "confirmable": 0, "max_N": 0, "max_rounds": 0, "max_ncalls": 0}
    for i in range(n):
        worlds, calls, table, val = random_spec(rng)
        g, ready, phi = FS.from_spec(worlds, calls, lambda s, c: table[(s, c)], lambda s: val[s])
        r = game(g, ready, phi, calls)
        f = FS.confirmable(g, ready, phi, calls)
        st["instances"] += 1
        st["confirmable"] += r["confirmable"]
        st["max_N"] = max(st["max_N"], r["N"]); st["max_rounds"] = max(st["max_rounds"], r["rounds"])
        if r["least"] is not None:
            st["max_ncalls"] = max(st["max_ncalls"], r["least"])
        inst = {"i": i, "worlds": worlds, "calls": calls, "table": {f"{k[0]},{k[1]}": v for k, v in table.items()},
                "phi": val, **r, "finalstate": {"confirmable": f["confirmable"], "n_calls": f["n_calls"],
                                                "beliefs": f["beliefs"]}}
        if r["rounds"] > r["N"]:
            st["rounds_gt_N"].append(inst)
        if r["least"] != r["minimax"]:
            st["least_ne_minimax"].append(inst)
        if r["confirmable"] != f["confirmable"]:
            st["verdict_ne_finalstate"].append(inst)
        elif r["least"] != f["n_calls"]:
            st["ncalls_ne_finalstate"].append(inst)
    for k in ("rounds_gt_N", "least_ne_minimax", "verdict_ne_finalstate", "ncalls_ne_finalstate"):
        st[k + "_count"] = len(st[k]); st[k] = st[k][:20]
    return st


# ---------------------------------------------------------------- (iv) delay state bound
def part_iv(n):
    rng, rr = random.Random(SEED), random.Random(SEED + 4)
    st = {"cases": 0, "bound_violations": [], "max_ratio": 0.0, "obs_not_counted_nor_delivery": 0,
          "indep_state_count_differs": 0}
    for _ in range(n):
        g = random_automaton(rng)
        labs = sorted({l for l in g.obs.values() if l is not None})
        if not labs:
            continue
        Q = len(g.states())
        for d in (1, 2, 3):
            for mode in ("fifo", "reorder"):
                delta = labs if rr.random() < 0.5 else sorted(rr.sample(labs, rr.randint(1, len(labs))))
                gd = with_delay(g, d, mode, delayed_labels=set(delta))
                pd = I.delay(I.from_automaton(g), d, mode, delayed=set(delta))
                nd = len(gd.states()); bound = Q * sum(len(delta) ** i for i in range(d + 1))
                st["cases"] += 1
                st["indep_state_count_differs"] += nd != len(pd.reachable())
                st["max_ratio"] = max(st["max_ratio"], nd / bound)
                if nd > bound:
                    st["bound_violations"].append({"g": describe(g), "d": d, "mode": mode, "delta": delta,
                                                   "states": nd, "bound": bound})
                for e, lab in gd.obs.items():
                    if lab is not None and e in gd.uncounted and not str(lab).startswith("dlv:"):
                        st["obs_not_counted_nor_delivery"] += 1
    st["bound_violations_count"] = len(st["bound_violations"]); st["bound_violations"] = st["bound_violations"][:20]
    return st


def main():
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 10000
    t0 = time.perf_counter()
    out = {"i_refinement": part_i(n, SEED), "ii_probe_monotonicity": part_ii(2 * n),
           "iii_confirmability": part_iii(n), "iv_delay_bound": part_iv(n),
           "posthoc_i_refinement_biased_generator": part_i(n, SEED + 10, bias=True)}
    out["seconds"] = round(time.perf_counter() - t0, 1)
    Path(sys.argv[1]).write_text(json.dumps(out, indent=1, default=str))
    brief = json.loads(json.dumps(out, default=str))
    for k in ("split", "split+reveal"):
        for part in ("i_refinement", "posthoc_i_refinement_biased_generator"):
            brief[part][k]["claim_violations"] = len(brief[part][k]["claim_violations"])
    for slot in ("any", "fault_reachable"):
        key = "smallest_break_witness_" + slot
        brief["ii_probe_monotonicity"][key] = {k: v for k, v in (out["ii_probe_monotonicity"][key] or {}).items()
                                               if k not in ("witness_in_S_prime",)}
    for k in ("rounds_gt_N", "least_ne_minimax", "verdict_ne_finalstate", "ncalls_ne_finalstate"):
        brief["iii_confirmability"][k] = len(out["iii_confirmability"][k])
    brief["iv_delay_bound"]["bound_violations"] = out["iv_delay_bound"]["bound_violations_count"]
    print(json.dumps(brief, indent=1, default=str))


if __name__ == "__main__":
    main()
