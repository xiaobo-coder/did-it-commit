"""Experiment B of lint-007 (see DESIGN.md): minimality of the implemented fix search, and sanity checks of the two
reductions used in the complexity results. Frozen code is imported only.
Usage: python3 -I lint-007/run7b.py OUTDIR"""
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
from checker import Automaton, check_all, minimal_fixes, minimal_sensors, greedy_sensors  # noqa: E402
from finalstate import confirmable, from_spec  # noqa: E402

FE = ("freshness", "attribution", "duplicates", "prestate")


def down(c, feats):  # lint-005/run5.py rule
    c = A4.down(c, set(feats) - {"prestate"})
    if "attribution" in feats and c["id"] in ADDED_ATTRIBUTION and c["read"] == "strong":
        c["read"] = "unattr"
    if "prestate" in feats and c["id"] in PRESTATE:
        if c["read"] == "strong":
            c["read"] = "unattr"
        if c["retry"] == "echo":
            c["retry"] = "silent"
    return c


def effective(c, S, mode):
    """Exclude no-op candidate sets, as the implemented search does."""
    return not (("status_endpoint" in S and not c["async_"]) or ("inflight_bound" in S and mode == "none"))


def verdict(c, S, mode):
    if mode == "none":
        return L.lint(L.apply_fixes(c, set(S)))["all"]
    mm = "bounded" if "inflight_bound" in S else mode
    return L2.lint2(L.apply_fixes(c, set(S) - {"inflight_bound"}), mm)[0]["all"]


def brute(c, mode):
    fixes = L.FIXES + (("inflight_bound",) if mode != "none" else ())
    ok = [S for r in range(len(fixes) + 1) for S in itertools.combinations(fixes, r)
          if effective(c, S, mode) and verdict(c, S, mode)]
    if not ok:
        return None, []
    m = min(len(S) for S in ok)
    return m, sorted(sorted(S) for S in ok if len(S) == m)


def implemented_loop(c, mode):
    """The loop of lint-001/lint.py main() (mode none) and lint-002/lint2.py main() (pending modes), re-run."""
    if verdict(c, (), mode):
        return 0, []
    fixes = L.FIXES + (("inflight_bound",) if mode != "none" else ())
    for size in (1, 2, 3):
        found = [sorted(S) for S in itertools.combinations(fixes, size) if effective(c, S, mode) and verdict(c, S, mode)]
        if found:
            return size, sorted(found)
    return None, []


def b1_stored():
    d = json.loads((ROOT / "lint-005" / "lint-results-005.json").read_text())
    e = {r["id"]: r for r in json.loads((ROOT / "lint-005" / "lint-results-005-inflight.json").read_text())["rows"]}
    rows = []
    for r in d["rows"]:
        c = next(x for x in contracts.C if x["id"] == r["id"])
        for mode in ("none", "bounded", "unbounded"):
            if mode == "none":
                base_all = r["default"]["all"]
                stored = (0, []) if base_all else ((len(r["min_fixes"][0]), sorted(sorted(f) for f in r["min_fixes"]))
                                                   if r["min_fixes"] else (None, []))
            else:
                base_all = e[r["id"]][mode]["all"]
                fx = e[r["id"]].get(mode + "_fixes", [])
                stored = (0, []) if base_all else ((len(fx[0]), sorted(sorted(f) for f in fx)) if fx else (None, []))
            bf = brute(c, mode)
            bf = (0, []) if bf[0] == 0 else bf
            rows.append({"id": r["id"], "mode": mode, "stored": stored, "brute": bf, "agree": tuple(stored) == tuple(bf)})
    return rows


def b1_variants():
    rows = []
    for c in contracts.C:
        for r in range(len(FE) + 1):
            for S in itertools.combinations(FE, r):
                cv = down(c, set(S))
                a, b = implemented_loop(cv, "none"), brute(cv, "none")
                b = (0, []) if b[0] == 0 else b
                rows.append({"id": c["id"], "down": "+".join(S) or "none", "loop": a, "brute": b,
                             "agree": tuple(a) == tuple(b)})
    return rows


def rand_g(rng):
    n = rng.randint(2, 8)
    g = Automaton(0); g.trans.setdefault(0, [])
    k = 0
    hidden = []

    def edge(q, d):
        nonlocal k
        u = rng.random()
        if u < 0.45:
            g.add(q, f"e{k}", d, obs=rng.choice("ab"))
        elif u < 0.85:
            g.add(q, f"e{k}", d); hidden.append(f"e{k}")
        else:
            g.add(q, f"e{k}", d, fault="F")
        k += 1
    for q in range(1, n):
        edge(rng.randrange(q), q)
    for q in range(n):
        for _ in range(rng.choice((0, 1, 1, 2))):
            edge(q, rng.randrange(n))
    return g, hidden


def b1_random(n=2000, seed=20261209):
    rng = random.Random(seed)
    stats = {"n": 0, "fix_agree": 0, "sensor_agree": 0, "greedy_ge_min": 0, "greedy_found": 0, "with_fault": 0,
             "min_size_hist": {}, "disagreements": []}
    for i in range(n):
        g, hidden = rand_g(rng)
        if "F" not in g.fault.values():
            continue
        stats["with_fault"] += 1
        nf = rng.randint(2, 6)
        fixes = []
        states = sorted(g.states(), key=str)
        for j in range(nf):
            if hidden and rng.random() < 0.6:
                fixes.append(("obs", tuple(rng.sample(hidden, min(len(hidden), rng.randint(1, 2))))))
            else:  # a probe gadget at a random state: answer depends on whether the state is in a random set
                q = rng.choice(states)
                yes = frozenset(x for x in states if rng.random() < 0.5)
                fixes.append(("probe", q, yes, j))
        names = [f"x{j}" for j in range(nf)]

        def build(S, g=g, fixes=fixes, names=names):
            h = g.copy()
            for nm in S:
                f = fixes[names.index(nm)]
                if f[0] == "obs":
                    for e in f[1]:
                        h.obs[e] = "o_" + e
                else:
                    _, q, yes, j = f
                    for x in sorted(h.states(), key=str):
                        if x == q or x in yes:
                            h.add(x, f"p{j}_{x}", ("pq", j, x), obs=f"p{j}")
                            h.add(("pq", j, x), f"a{j}_{x}", x, obs=f"y{j}" if x in yes else f"n{j}")
            return h
        r_impl, sols = minimal_fixes(build, names, ["F"], max_size=nf)
        ok = [set(S) for r in range(nf + 1) for S in itertools.combinations(names, r)
              if check_all(build(set(S)), ["F"])["diagnosable"]]
        m = min((len(S) for S in ok), default=None)
        bsols = sorted(sorted(S) for S in ok if len(S) == m) if m is not None else []
        isols = sorted(sorted(S) for S, _ in sols)
        a = (r_impl, isols) == (m, bsols)
        stats["n"] += 1; stats["fix_agree"] += a
        stats["min_size_hist"][str(m)] = stats["min_size_hist"].get(str(m), 0) + 1
        # sensor selection over the hidden events
        cand = hidden[:6]
        ks, ssols = minimal_sensors(g, cand, ["F"], max_size=len(cand))
        okS = [set(S) for r in range(len(cand) + 1) for S in itertools.combinations(cand, r)
               if check_all(g.with_observable(S), ["F"])["diagnosable"]]
        mS = min((len(S) for S in okS), default=None)
        b = (ks, sorted(sorted(S) for S in ssols)) == (mS, sorted(sorted(S) for S in okS if len(S) == mS) if mS is not None else [])
        stats["sensor_agree"] += b
        gr = greedy_sensors(g, cand, ["F"])
        if gr is not None:
            stats["greedy_found"] += 1
            stats["greedy_ge_min"] += mS is not None and len(gr) >= mS
        if not (a and b) and len(stats["disagreements"]) < 20:
            stats["disagreements"].append({"i": i, "impl": [r_impl, isols], "brute": [m, bsols],
                                           "sensors": [ks, mS]})
    return stats


# ---------------------------------------------------------------- B2 reductions
def setcover_automaton(n, sets):
    """Theorem (fix search) construction: one fault class F; element i has a faulty branch u_i f_i followed by the
    events s_j of the sets containing i; one fault-free branch idles. Candidate fix j makes s_j observable."""
    g = Automaton("q0")
    g.add("q0", "n", "z0")
    for i in range(n):
        g.add("q0", f"u{i}", ("a", i))
        prev = ("b", i)
        g.add(("a", i), f"f{i}", prev, fault="F")
        for j, S in enumerate(sets):
            if i in S:
                nxt = ("c", i, j)
                g.add(prev, f"s{j}", nxt)
                prev = nxt
    return g


def min_cover(n, sets):
    for r in range(len(sets) + 1):
        for T in itertools.combinations(range(len(sets)), r):
            if set().union(*[sets[j] for j in T]) >= set(range(n)):
                return r
    return None


def b2_setcover(n_inst=500, seed=20261210):
    rng = random.Random(seed)
    st = {"n": 0, "agree": 0, "no_cover": 0, "size_hist": {}, "disagreements": []}
    for _ in range(n_inst):
        n, m = rng.randint(1, 6), rng.randint(1, 6)
        sets = [frozenset(i for i in range(n) if rng.random() < 0.4) for _ in range(m)]
        g = setcover_automaton(n, sets)
        k, _ = minimal_sensors(g, [f"s{j}" for j in range(m)], ["F"], max_size=m)
        want = min_cover(n, sets)
        st["n"] += 1; st["agree"] += k == want; st["no_cover"] += want is None
        st["size_hist"][str(want)] = st["size_hist"].get(str(want), 0) + 1
        if k != want and len(st["disagreements"]) < 20:
            st["disagreements"].append({"n": n, "sets": [sorted(s) for s in sets], "fix": k, "cover": want})
    return st


def solve_game(locs, l0, acts, delta, obs, target):
    """Independent solver: sure winning with observation-based strategies for reachability, on knowledge sets of
    (location, visited) pairs (least fixpoint over the reachable knowledge sets)."""
    k0 = frozenset([(l0, l0 in target)])
    def post(K, a, o):
        return frozenset((l2, f or l2 in target) for l, f in K for l2 in delta[(l, a)] if obs[l2] == o)
    seen, todo, succ = {k0}, [k0], {}
    while todo:
        K = todo.pop()
        succ[K] = {}
        for a in acts:
            nx = [post(K, a, o) for o in sorted(set(obs.values()))]
            nx = [x for x in nx if x]
            succ[K][a] = nx
            for x in nx:
                if x not in seen:
                    seen.add(x); todo.append(x)
    win = {K for K in seen if all(f for _, f in K)}
    changed = True
    while changed:
        changed = False
        for K in seen:
            if K not in win and any(all(x in win for x in nx) for nx in succ[K].values()):
                win.add(K); changed = True
    return k0 in win


def game_to_confirm(locs, l0, acts, delta, obs, target):
    """Theorem (confirmability) construction: copy A carries the visited flag (phi = flag), copy B mirrors A with
    phi = 1; a call is an action, the hidden server event picks the successor, the reply is its observation."""
    worlds = [("A", l0, l0 in target), ("B", l0, True)]

    def step(s, a):
        cp, l, f = s
        return [(None, "o" + str(obs[l2]), (cp, l2, (f or l2 in target) if cp == "A" else True))
                for l2 in delta[(l, a)]]
    return worlds, list(acts), step, (lambda s: s[2])


def b2_games(n_inst=500, seed=20261211):
    rng = random.Random(seed)
    st = {"n": 0, "agree": 0, "wins": 0, "disagreements": [], "max_beliefs": 0}
    for _ in range(n_inst):
        nl = rng.randint(2, 6)
        locs = list(range(nl))
        acts = [f"a{i}" for i in range(rng.randint(1, 3))]
        no = rng.randint(1, 3)
        obs = {l: rng.randrange(no) for l in locs}
        delta = {(l, a): sorted(set(rng.sample(locs, rng.randint(1, min(2, nl))))) for l in locs for a in acts}
        target = {l for l in locs if rng.random() < 0.3}
        w = solve_game(locs, 0, acts, delta, obs, target)
        worlds, calls, step, phi = game_to_confirm(locs, 0, acts, delta, obs, target)
        g, ready, phig = from_spec(worlds, calls, step, phi)
        r = confirmable(g, ready, phig, calls)
        st["n"] += 1; st["agree"] += r["confirmable"] == w; st["wins"] += w
        st["max_beliefs"] = max(st["max_beliefs"], r["beliefs"])
        if r["confirmable"] != w and len(st["disagreements"]) < 20:
            st["disagreements"].append({"delta": {str(k): v for k, v in delta.items()}, "obs": obs,
                                        "target": sorted(target), "solver": w, "confirmable": r["confirmable"]})
    return st


def main():
    outd = Path(sys.argv[1]); outd.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    s = b1_stored()
    v = b1_variants()
    t1 = time.perf_counter()
    rnd = b1_random()
    t2 = time.perf_counter()
    sc = b2_setcover()
    gm = b2_games()
    t3 = time.perf_counter()
    summ = {"stored": {"rows": len(s), "agree": sum(r["agree"] for r in s),
                       "no_fix_any_size": [(r["id"], r["mode"]) for r in s if r["brute"][0] is None],
                       "size_hist": {m: {str(k): sum(1 for r in s if r["mode"] == m and r["brute"][0] == k)
                                         for k in (0, 1, 2, 3, 4, None)} for m in ("none", "bounded", "unbounded")}},
            "variants": {"rows": len(v), "agree": sum(r["agree"] for r in v),
                         "no_fix_any_size": sum(r["brute"][0] is None for r in v)},
            "random": {k: val for k, val in rnd.items() if k != "disagreements"},
            "setcover": {k: val for k, val in sc.items() if k != "disagreements"},
            "games": {k: val for k, val in gm.items() if k != "disagreements"},
            "seconds": {"fixes": round(t1 - t0, 1), "random": round(t2 - t1, 1), "reductions": round(t3 - t2, 1)}}
    (outd / "b-fixes.json").write_text(json.dumps({"summary": summ, "stored": s, "variants": v,
                                                   "random_disagreements": rnd["disagreements"]}, indent=1, default=str))
    (outd / "b-reductions.json").write_text(json.dumps({"setcover": sc, "games": gm}, indent=1, default=str))
    print(json.dumps(summ, indent=1, default=str))


if __name__ == "__main__":
    main()
