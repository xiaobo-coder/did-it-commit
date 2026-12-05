"""Twin-plant k-diagnosability checker for finite labeled automata (stdlib only).

Model: G = (Q, E, delta, q0). Each event e has an observation label obs(e) (None = unobservable)
and an optional fault class fault(e). Deadlock states get an implicit unobservable `_idle`
self-loop, so "the run ends while still ambiguous" counts as non-diagnosable (the observer
never learns more).

Diagnosability (Sampath et al., IEEE TAC 1995): fault class F is diagnosable iff there is k such
that for every trace s ending in an F event and every continuation t with |t| >= k, every trace w
with P(w) = P(st) contains an F event.

Test (twin-plant verifier, Jiang et al. IEEE TAC 2001; Yoo & Lafortune 2002): pair a copy of G
that may take any event (component 1, tracking whether it has done F) with a copy restricted to
non-F events (component 2). Observable events synchronize on labels; unobservable events
interleave. F is NOT diagnosable iff the verifier has a reachable cycle inside the region
"component 1 faulty" that contains at least one move of component 1 (so the faulty trace grows
without bound while a normal trace keeps the same projection).

k: if diagnosable, k = 1 + the largest number of component-1 counted moves after the fault move
on a verifier path that stays in the faulty region (0 if the region is unreachable). `k_obs` is
the same bound counted in observable events only (agent-visible steps).
"""
from __future__ import annotations

import itertools
from collections import defaultdict, deque
from dataclasses import dataclass, field

IDLE = "_idle"


@dataclass
class Automaton:
    init: object
    trans: dict = field(default_factory=lambda: defaultdict(list))  # state -> [(event, dst)]
    obs: dict = field(default_factory=dict)  # event -> label or None
    fault: dict = field(default_factory=dict)  # event -> fault class
    uncounted: set = field(default_factory=set)  # events that do not count toward k

    def add(self, src, event, dst, obs=None, fault=None):
        if event in self.obs and self.obs[event] != obs:
            raise ValueError(f"event {event!r} has two labels")
        if event in self.fault and self.fault[event] != fault:
            raise ValueError(f"event {event!r} has two fault classes")
        self.obs[event] = obs
        if fault is not None:
            self.fault[event] = fault
        self.trans[src].append((event, dst))
        self.trans.setdefault(dst, [])
        return self

    def states(self):
        seen, todo = {self.init}, [self.init]
        while todo:
            q = todo.pop()
            for _, d in self.trans.get(q, []):
                if d not in seen:
                    seen.add(d)
                    todo.append(d)
        return seen

    def moves(self, q):
        m = self.trans.get(q, [])
        return m if m else [(IDLE, q)]

    def label(self, e):
        return None if e == IDLE else self.obs.get(e)

    def fault_classes(self):
        return sorted(set(self.fault.values()))

    def copy(self):
        a = Automaton(self.init)
        a.trans = defaultdict(list, {q: list(v) for q, v in self.trans.items()})
        a.obs, a.fault, a.uncounted = dict(self.obs), dict(self.fault), set(self.uncounted)
        return a

    def with_observable(self, events, labels=None):
        """Return a copy where `events` become observable (label = event name unless given)."""
        a = self.copy()
        for e in events:
            a.obs[e] = (labels or {}).get(e, e)
        return a


def _verifier(g: Automaton, fclass):
    """Build the reachable verifier. Node = (q1, f1, q2). Edge = (dst, w_count, w_obs, e1, e2)."""
    isf = lambda e: g.fault.get(e) == fclass
    start = (g.init, False, g.init)
    adj, seen, todo = {}, {start}, deque([start])
    while todo:
        n = todo.popleft()
        q1, f1, q2 = n
        out = []
        m1, m2 = g.moves(q1), [(e, d) for e, d in g.moves(q2) if not isf(e)]
        for e1, d1 in m1:
            l1 = g.label(e1)
            cnt = 0 if e1 in g.uncounted else 1
            if l1 is None:
                out.append(((d1, f1 or isf(e1), q2), cnt, 0, e1, None))
            else:
                for e2, d2 in m2:
                    if g.label(e2) == l1:
                        out.append(((d1, f1 or isf(e1), d2), cnt, 1, e1, e2))
        for e2, d2 in m2:
            if g.label(e2) is None:
                out.append(((q1, f1, d2), 0, 0, None, e2))
        adj[n] = out
        for d, *_ in out:
            if d not in seen:
                seen.add(d)
                todo.append(d)
    return start, adj


def _sccs(nodes, succ):
    """Iterative Tarjan. Returns list of SCCs (lists) in reverse topological order."""
    index, low, onst, st, res, counter = {}, {}, set(), [], [], [0]
    for root in nodes:
        if root in index:
            continue
        work = [(root, iter(succ(root)))]
        index[root] = low[root] = counter[0]; counter[0] += 1
        st.append(root); onst.add(root)
        while work:
            v, it = work[-1]
            advanced = False
            for w in it:
                if w not in index:
                    index[w] = low[w] = counter[0]; counter[0] += 1
                    st.append(w); onst.add(w)
                    work.append((w, iter(succ(w))))
                    advanced = True
                    break
                elif w in onst:
                    low[v] = min(low[v], index[w])
            if advanced:
                continue
            work.pop()
            if work:
                low[work[-1][0]] = min(low[work[-1][0]], low[v])
            if low[v] == index[v]:
                comp = []
                while True:
                    w = st.pop(); onst.discard(w); comp.append(w)
                    if w == v:
                        break
                res.append(comp)
    return res


def _path(start, adj, goal_set):
    prev, todo = {start: None}, deque([start])
    while todo:
        n = todo.popleft()
        if n in goal_set:
            path = []
            while prev[n] is not None:
                p, edge = prev[n]
                path.append(edge); n = p
            return list(reversed(path))
        for edge in adj[n]:
            d = edge[0]
            if d not in prev:
                prev[d] = (n, edge); todo.append(d)
    return None


def _witness(g, edges):
    t1 = [e[3] for e in edges if e[3] is not None]
    t2 = [e[4] for e in edges if e[4] is not None]
    ob = [g.label(e) for e in t1 if g.label(e) is not None]
    return {"faulty_trace": t1, "normal_trace": t2, "shared_observation": ob}


def check(g: Automaton, fclass):
    """Return dict(diagnosable, k, k_obs, witness) for one fault class."""
    start, adj = _verifier(g, fclass)
    fnodes = [n for n in adj if n[1]]
    fset = set(fnodes)
    succ = lambda n: [e[0] for e in adj[n] if e[0] in fset]
    comps = _sccs(fnodes, succ)
    comp_of = {n: i for i, c in enumerate(comps) for n in c}
    for i, c in enumerate(comps):
        for n in c:
            for edge in adj[n]:
                if comp_of.get(edge[0]) == i and edge[1] > 0:
                    pre = _path(start, adj, {n}) or []
                    loop = [edge]
                    # close the cycle inside the SCC for the witness
                    sub = {m: [x for x in adj[m] if comp_of.get(x[0]) == i] for m in c}
                    back = _path(edge[0], sub, {n}) if edge[0] != n else []
                    w = _witness(g, pre + loop + (back or []))
                    w["cycle"] = _witness(g, loop + (back or []))
                    return {"fault": fclass, "diagnosable": False, "k": None, "k_obs": None,
                            "witness": w, "verifier_nodes": len(adj)}
    if not fnodes:
        return {"fault": fclass, "diagnosable": True, "k": 0, "k_obs": 0, "witness": None,
                "verifier_nodes": len(adj)}
    # longest weighted paths in the faulty region (a DAG of SCCs; internal edges have weight 0)
    best_c, best_o = {}, {}
    for i, c in enumerate(comps):  # reverse topological: successors first
        bc = bo = 0
        for n in c:
            for edge in adj[n]:
                j = comp_of.get(edge[0])
                if j is not None and j != i:
                    bc = max(bc, edge[1] + best_c[j]); bo = max(bo, edge[2] + best_o[j])
        best_c[i], best_o[i] = bc, bo
    entries_c, entries_o, wit = -1, -1, None
    for n in adj:
        if n[1]:
            continue
        for edge in adj[n]:
            if edge[0] in fset:
                j = comp_of[edge[0]]
                if best_c[j] > entries_c:
                    entries_c = best_c[j]
                    wit = (n, edge)
                entries_o = max(entries_o, best_o[j])
    return {"fault": fclass, "diagnosable": True, "k": 1 + entries_c, "k_obs": 1 + entries_o,
            "witness": None, "verifier_nodes": len(adj)}


def check_all(g: Automaton, classes=None):
    classes = classes or g.fault_classes()
    res = {c: check(g, c) for c in classes}
    return {"diagnosable": all(r["diagnosable"] for r in res.values()), "per_fault": res}


def with_delay(g: Automaton, d: int, mode: str = "fifo", delayed_labels=None):
    """Observation channel with bounded delay: up to `d` undelivered observations.

    Plant events become unobservable (fault classes kept, still counted toward k); each buffered
    label is later delivered by an observable `_dlv:<label>` event (not counted). mode='fifo' keeps
    order (delay only); mode='reorder' delivers any buffered label (bounded reordering, cf. delay
    diagnosability with disordered observations, Hu, Duan, Liu & Li, IEEE TAC 2026). Only labels
    in `delayed_labels` (default: all) go through the channel; others are seen immediately.
    """
    if d <= 0:
        return g.copy()
    a = Automaton((g.init, ()))
    delayed = lambda lab: lab is not None and (delayed_labels is None or lab in delayed_labels)
    todo, seen = [a.init], {a.init}

    def push(src, ev, dst, obs, fault, counted):
        a.add(src, ev, dst, obs=obs, fault=fault)
        if not counted:
            a.uncounted.add(ev)
        if dst not in seen:
            seen.add(dst); todo.append(dst)

    while todo:
        q, buf = s = todo.pop()
        for e, dst in g.trans.get(q, []):
            lab = g.obs.get(e)
            if delayed(lab):
                if len(buf) < d:
                    push(s, ("plant", e), (dst, buf + (lab,)), None, g.fault.get(e), True)
            else:
                push(s, ("plant", e), (dst, buf), lab, g.fault.get(e), True)
        idxs = range(len(buf)) if mode == "reorder" else range(min(1, len(buf)))
        for i in idxs:
            lab = buf[i]
            push(s, ("dlv", lab), (q, buf[:i] + buf[i + 1:]), "dlv:" + str(lab), None, False)
    return a


def minimal_sensors(g: Automaton, candidates, classes=None, max_size=4):
    """Exact search for minimum-cardinality sets of candidate events to make observable."""
    candidates = list(candidates)
    for r in range(0, min(max_size, len(candidates)) + 1):
        sols = [set(S) for S in itertools.combinations(candidates, r)
                if check_all(g.with_observable(S), classes)["diagnosable"]]
        if sols:
            return r, sols
    return None, []


def greedy_sensors(g: Automaton, candidates, classes=None):
    """Greedy: add the sensor that most reduces the number of non-diagnosable classes, then
    prune redundant sensors. Upper bound for models too large for exact search."""
    classes = classes or g.fault_classes()
    chosen, cand = [], list(candidates)
    bad = lambda S: sum(not r["diagnosable"] for r in check_all(g.with_observable(S), classes)["per_fault"].values())
    while bad(chosen) and cand:
        best = min(cand, key=lambda e: (bad(chosen + [e]), str(e)))
        chosen.append(best); cand.remove(best)
    if bad(chosen):
        return None
    for e in list(chosen):
        trial = [x for x in chosen if x != e]
        if not bad(trial):
            chosen = trial
    return set(chosen)


def minimal_fixes(build, fixes, classes=None, max_size=3):
    """Exact search over named model-level fixes. `build(set_of_fix_names)` -> Automaton."""
    for r in range(0, min(max_size, len(fixes)) + 1):
        sols = []
        for S in itertools.combinations(fixes, r):
            res = check_all(build(set(S)), classes)
            if res["diagnosable"]:
                ks = {c: (v["k"], v["k_obs"]) for c, v in res["per_fault"].items()}
                sols.append((set(S), ks))
        if sols:
            return r, sols
    return None, []


def disable_labels(g: Automaton, labels):
    """Copy of g without transitions whose event carries an observation label in `labels`
    (the agent never issues those calls)."""
    a = g.copy()
    for q in list(a.trans):
        a.trans[q] = [(e, d) for e, d in a.trans[q] if a.obs.get(e) not in labels]
    return a


def active_check(g: Automaton, probe_labels, classes=None, evaluate=None):
    """Active diagnosis over a simple supervisor class: the agent statically chooses which probe
    tools (observable call labels) it uses. An uninformative probe used persistently can hide the
    answer forever, so diagnosability is not monotone in the probe set; we search all subsets
    (exponential in the number of probe tools; <= 5 in our models).
    Returns (best_result, enabled_probe_labels). `evaluate(g)` -> dict with key 'all'."""
    evaluate = evaluate or (lambda h: {"all": check_all(h, classes)["diagnosable"],
                                       "per_fault": check_all(h, classes)["per_fault"]})
    present = sorted({lab for lab in g.obs.values() if lab in probe_labels})
    best = None
    for r in range(len(present), -1, -1):
        for keep in itertools.combinations(present, r):
            off = set(present) - set(keep)
            res = evaluate(disable_labels(g, off))
            key = (res.get("n_bad", int(not res["all"])), res.get("max_k", 0), -len(keep))
            if best is None or key < best[0]:
                best = (key, res, sorted(keep))
    return best[1], best[2]
