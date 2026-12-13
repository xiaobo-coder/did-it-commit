"""Equivalence checks between labeled transition systems (lint-007). Stdlib only; no checker code.

An LTS is (init, edges) with edges (src, dst, label, cls, counted, name). The compared label of an edge is
lam = (label, cls, counted); names are ignored.
  bisimilar(A, B)        strong bisimilarity on lam (partition refinement on the disjoint union)
  traces_equal(A, B, N)  equality of the lam-languages of the completed systems (idle self-loop, unobservable and
                         counted, at every dead end) up to length N (N = None: to the fixpoint, i.e. full equality);
                         by a joint subset construction, a different algorithm from bisimilar
"""
from collections import defaultdict

IDLE_LAM = (None, None, True)


def lam(e):
    return (e[2], e[3], bool(e[4]))


def reach(init, edges):
    out = defaultdict(list)
    for e in edges:
        out[e[0]].append(e)
    seen, todo = {init}, [init]
    while todo:
        q = todo.pop()
        for e in out[q]:
            if e[1] not in seen:
                seen.add(e[1]); todo.append(e[1])
    return seen, out


def restrict(init, edges, off):
    return init, [e for e in edges if e[2] not in off]


def from_automaton(g, drop=frozenset(), base=lambda e: e):
    """Edges of a checker Automaton, read from its public fields; DROP class for events whose base name is in drop."""
    edges = []
    for q, lst in g.trans.items():
        for ev, d in lst:
            cls = g.fault.get(ev)
            if cls is None and base(ev) in drop:
                cls = "DROP"
            edges.append((q, d, g.obs.get(ev), cls, ev not in g.uncounted, ev))
    return g.init, edges


def bisimilar(A, B):
    (ia, ea), (ib, eb) = A, B
    sa, oa = reach(ia, ea)
    sb, ob = reach(ib, eb)
    nodes = [("A", q) for q in sa] + [("B", q) for q in sb]
    succ = {}
    for q in sa:
        succ[("A", q)] = [(lam(e), ("A", e[1])) for e in oa[q]]
    for q in sb:
        succ[("B", q)] = [(lam(e), ("B", e[1])) for e in ob[q]]
    block = {n: 0 for n in nodes}
    nblocks = 1
    while True:
        sig = {n: (block[n], frozenset((l, block[m]) for l, m in succ[n])) for n in nodes}
        ids = {}
        new = {n: ids.setdefault(sig[n], len(ids)) for n in nodes}
        if len(ids) == nblocks:
            block = new
            break
        block, nblocks = new, len(ids)
    return block[("A", ia)] == block[("B", ib)], {"states_A": len(sa), "states_B": len(sb), "blocks": nblocks}


def _completed_out(init, edges):
    seen, out = reach(init, edges)
    comp = {}
    for q in seen:
        comp[q] = [(lam(e), e[1]) for e in out[q]] or [(IDLE_LAM, q)]
    return comp


def traces_equal(A, B, N=None):
    """Joint subset construction over lam-sequences of the completed systems. Two prefix-closed languages agree up
    to length N iff after every common prefix of length < N the sets of enabled labels agree."""
    ca, cb = _completed_out(*A), _completed_out(*B)
    start = (frozenset([A[0]]), frozenset([B[0]]))
    frontier, seen, depth, pairs = [start], {start}, 0, 1
    while frontier and (N is None or depth < N):
        nxt = []
        for X, Y in frontier:
            la = defaultdict(set)
            for q in X:
                for l, d in ca[q]:
                    la[l].add(d)
            lb = defaultdict(set)
            for q in Y:
                for l, d in cb[q]:
                    lb[l].add(d)
            if set(la) != set(lb):
                return False, {"depth": depth, "only_A": sorted(map(str, set(la) - set(lb))),
                               "only_B": sorted(map(str, set(lb) - set(la))), "pairs": pairs}
            for l in la:
                p = (frozenset(la[l]), frozenset(lb[l]))
                if N is None:
                    if p not in seen:
                        seen.add(p); nxt.append(p); pairs += 1
                else:
                    nxt.append(p)
        if N is not None:  # bounded mode: merge equal pairs per level (sets of sequences are what matter)
            nxt = list(dict.fromkeys(nxt))
            pairs += len(nxt)
        frontier = nxt
        depth += 1
    return True, {"depth": depth, "pairs": pairs}


def count_sequences(A, N):
    """Number of distinct lam-sequences of length exactly 0..N of the completed system (determinized count)."""
    ca = _completed_out(*A)
    level = {frozenset([A[0]]): 1}
    total = 1
    for _ in range(N):
        nl = defaultdict(int)
        for X, cnt in level.items():
            by = defaultdict(set)
            for q in X:
                for l, d in ca[q]:
                    by[l].add(d)
            for l, D in by.items():
                nl[frozenset(D)] += cnt
        level = nl
        total += sum(level.values())
    return total
