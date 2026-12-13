"""Independent decision procedures for diagnosability and the detection bounds k, k_obs (lint-006, experiment B).

Written from Definition 2 of the paper, without using diag/checker.py. Input is a plain transition list
    Plant(init, edges) with edges = [(src, dst, label_or_None, fault_class_or_None, counted, name)].
The completion G° (an unobservable, counted idle self-loop at every state without outgoing edges) is added here.

Both procedures use an observer product, not the twin plant: a node is (q, f, B) where q is the state of the
run being judged, f records whether it has taken an F event, and B is the set of states that F-free runs with the
same projection can be in (subset construction, closed under unobservable F-free moves). The run has an F-free
counterpart with the same projection iff B is non-empty.
  I1 (cycles): F is not diagnosable iff the region {f = 1, B != {}} has a cycle with a counted move; otherwise k,
     k_obs = 1 + the longest counted / observable path in the region from a node entered by an F move.
  I2 (layers): unfold D_l(n) directly: layer n holds the region nodes reachable with exactly n counted
     (observable) events after an F event; k = 1 + the last non-empty layer; if a layer repeats, every later
     layer is non-empty (a pumpable cycle), so F is not diagnosable.
"""
from collections import defaultdict

IDLE = ("<idle>",)


class Plant:
    def __init__(self, init, edges):
        self.init = init
        self.edges = list(edges)

    def completed(self):
        states = {self.init} | {e[0] for e in self.edges} | {e[1] for e in self.edges}
        out = defaultdict(list)
        for e in self.edges:
            out[e[0]].append(e)
        for q in states:
            if not out[q]:
                out[q].append((q, q, None, None, True, IDLE))
        return out

    def reachable(self):
        out = self.completed()
        seen, todo = {self.init}, [self.init]
        while todo:
            q = todo.pop()
            for e in out[q]:
                if e[1] not in seen:
                    seen.add(e[1]); todo.append(e[1])
        return seen


def from_automaton(g):
    """Export the model data of a checker Automaton (only its public fields) to a Plant."""
    edges = []
    for q, lst in g.trans.items():
        for ev, d in lst:
            edges.append((q, d, g.obs.get(ev), g.fault.get(ev), ev not in g.uncounted, ev))
    return Plant(g.init, edges)


def with_faults(p, fn):
    """Reassign fault classes: fn(name, old_class) -> new class or None."""
    return Plant(p.init, [(a, b, l, fn(n, f), c, n) for a, b, l, f, c, n in p.edges])


def restrict(p, off_labels):
    """Remove every edge whose observation label is in off_labels (the agent never issues those calls)."""
    return Plant(p.init, [e for e in p.edges if e[2] not in off_labels])


def delay(p, d, mode="fifo", delayed=None):
    """Bounded observation delay, written from the paper's text: delayed labels go to a buffer of at most d
    labels (a delayed event is blocked when the buffer is full); a delivery event, observable as 'dlv:' + label
    and not counted, empties one slot (the oldest for fifo, any for reorder). Other events are unchanged."""
    if d <= 0:
        return Plant(p.init, p.edges)
    out = defaultdict(list)
    for e in p.edges:
        out[e[0]].append(e)
    isdel = lambda lab: lab is not None and (delayed is None or lab in delayed)
    init = (p.init, ())
    edges, seen, todo = [], {init}, [init]
    while todo:
        s = todo.pop()
        q, buf = s
        nxt = []
        for a, b, lab, f, c, n in out[q]:
            if isdel(lab):
                if len(buf) < d:
                    nxt.append(((b, buf + (lab,)), None, f, c, ("plant", n)))
            else:
                nxt.append(((b, buf), lab, f, c, ("plant", n)))
        for i in (range(len(buf)) if mode == "reorder" else range(min(1, len(buf)))):
            nxt.append(((q, buf[:i] + buf[i + 1:]), "dlv:" + str(buf[i]), None, False, ("dlv", buf[i])))
        for t, lab, f, c, n in nxt:
            edges.append((s, t, lab, f, c, n))
            if t not in seen:
                seen.add(t); todo.append(t)
    return Plant(init, edges)


def _product(p, cls):
    out = p.completed()
    isf = lambda e: e[3] == cls

    def close(S):
        S, todo = set(S), list(S)
        while todo:
            q = todo.pop()
            for e in out[q]:
                if e[2] is None and not isf(e) and e[1] not in S:
                    S.add(e[1]); todo.append(e[1])
        return frozenset(S)

    obs_step = {}

    def step(B, lab):
        key = (B, lab)
        if key not in obs_step:
            obs_step[key] = close({e[1] for q in B for e in out[q] if not isf(e) and e[2] == lab})
        return obs_step[key]

    start = (p.init, False, close({p.init}))
    succ, todo, entries = {start: []}, [start], set()
    while todo:
        n = todo.pop()
        q, f, B = n
        lst = []
        for e in out[q]:
            if e[2] is None:
                m = (e[1], f or isf(e), B)
            else:
                m = (e[1], f, step(B, e[2]))
            lst.append((m, 1 if e[4] else 0, 0 if e[2] is None else 1))
            if isf(e):
                entries.add(m)
            if m not in succ:
                succ[m] = []; todo.append(m)
        succ[n] = lst
    return succ, entries


def _region(succ, entries):
    reg = {n for n in succ if n[1] and n[2]}
    return reg, {n for n in entries if n in reg}


def _scc(nodes, adj):
    """Kosaraju, iterative. Returns comp id per node and the components in topological order."""
    order, seen = [], set()
    for r in nodes:
        if r in seen:
            continue
        seen.add(r); stack = [(r, iter(adj[r]))]
        while stack:
            v, it = stack[-1]
            for w in it:
                if w not in seen:
                    seen.add(w); stack.append((w, iter(adj[w]))); break
            else:
                stack.pop(); order.append(v)
    radj = defaultdict(list)
    for v in nodes:
        for w in adj[v]:
            radj[w].append(v)
    comp, comps = {}, []
    for r in reversed(order):
        if r in comp:
            continue
        cid = len(comps); comps.append([]); stack = [r]; comp[r] = cid
        while stack:
            v = stack.pop(); comps[cid].append(v)
            for w in radj[v]:
                if w not in comp:
                    comp[w] = cid; stack.append(w)
    return comp, comps  # comps in topological order of the condensation


def decide_cycles(p, cls):
    """I1. Returns dict(diagnosable, k, k_obs, product_nodes, region_nodes)."""
    succ, entries = _product(p, cls)
    reg, ent = _region(succ, entries)
    info = {"product_nodes": len(succ), "region_nodes": len(reg)}
    if not ent:
        return {"diagnosable": True, "k": 0, "k_obs": 0, **info}
    adj = {n: [m for m, _, _ in succ[n] if m in reg] for n in reg}
    comp, comps = _scc(list(reg), adj)
    for n in reg:
        for m, wc, wo in succ[n]:
            if m in reg and comp[m] == comp[n] and wc:
                return {"diagnosable": False, "k": None, "k_obs": None, **info}
    obs_cycle = any(m in reg and comp[m] == comp[n] and wo for n in reg for m, _, wo in succ[n])
    bc, bo = {}, {}
    for cid in reversed(range(len(comps))):  # sinks first
        c = o = 0
        for n in comps[cid]:
            for m, wc, wo in succ[n]:
                if m in reg and comp[m] != cid:
                    c = max(c, wc + bc[comp[m]]); o = max(o, wo + bo[comp[m]])
        bc[cid], bo[cid] = c, o
    k = 1 + max(bc[comp[n]] for n in ent)
    ko = None if obs_cycle else 1 + max(bo[comp[n]] for n in ent)
    return {"diagnosable": True, "k": k, "k_obs": ko, **info}


def decide_layers(p, cls):
    """I2. Same output as decide_cycles, by unfolding D_l(n) layer by layer."""
    succ, entries = _product(p, cls)
    reg, ent = _region(succ, entries)
    info = {"product_nodes": len(succ), "region_nodes": len(reg)}
    if not ent:
        return {"diagnosable": True, "k": 0, "k_obs": 0, **info}

    def last_layer(w):  # w = 1 for counted, 2 for observable
        def zero_close(S):
            S, todo = set(S), list(S)
            while todo:
                n = todo.pop()
                for e in succ[n]:
                    if e[0] in reg and not e[w] and e[0] not in S:
                        S.add(e[0]); todo.append(e[0])
            return S
        # layer n+1 is a function of layer n, so the sequence of layers either reaches the empty set or repeats
        # a layer and stays non-empty forever (a pumpable cycle: not diagnosable)
        layer, n, seen = frozenset(zero_close(ent)), 0, set()
        while True:
            seen.add(layer)
            nxt = frozenset(zero_close({e[0] for v in layer for e in succ[v] if e[0] in reg and e[w]}))
            if not nxt:
                return n
            if nxt in seen:
                return None
            n += 1; layer = nxt
    lc = last_layer(1)
    if lc is None:
        return {"diagnosable": False, "k": None, "k_obs": None, **info}
    lo = last_layer(2)
    return {"diagnosable": True, "k": lc + 1, "k_obs": None if lo is None else lo + 1, **info}
