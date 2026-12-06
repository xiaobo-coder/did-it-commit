"""Final-state confirmability and per-trajectory knowability (stdlib only; added in revision 3, 2026-12-05).

The twin-plant checker (checker.py) decides a property of the run: did a hidden fault event happen. Many agent
questions are instead about the state after recovery: "is the customer now charged exactly once?". After a
recovery action, such as an idempotent rewrite, the final state can be known even when the first attempt's outcome
cannot. This module decides that second question on the same automata.

Model. An Automaton (checker.py) whose observable labels are the agent's calls and the replies it sees; hidden
server events are unobservable. `ready` is the set of states in which the agent may issue its next call. From a
ready state, a call label leads, through unobservable events, to a reply label and then to the next ready state.
`phi(q)` gives the truth value of the question in state q (True, False, or None if undefined).

Belief. After an observed history (c1, r1), ..., (cn, rn), the belief is the set of ready states consistent with
it (subset construction, unobservable moves closed). The history is *conclusive* if phi takes one defined value on
the whole belief: no execution consistent with the observations has the opposite answer. This is a per-trajectory
check, not a worst-case one.

Confirmability. From a belief B the agent wins if B is conclusive, or if some call c is enabled and every
reply r that c can produce leads to a winning belief. This is a reachability game on the belief graph (the agent
chooses calls, the server chooses hidden events and replies; no fairness). The least fixpoint gives the winning
beliefs and, for each, the worst-case number of calls `n_calls` an optimal agent needs. It is the active,
predicate-based counterpart of detectability of discrete-event systems. By default the agent may only use calls
that keep every state that satisfies the question satisfying (goal-preserving calls), so that it cannot settle
the question by breaking the goal.
"""
from __future__ import annotations

from collections import deque


def eps_closure(g, states):
    seen, todo = set(states), list(states)
    while todo:
        q = todo.pop()
        for e, d in g.trans.get(q, []):
            if g.obs.get(e) is None and d not in seen:
                seen.add(d); todo.append(d)
    return seen


def _step(g, states, label):
    return {d for q in states for e, d in g.trans.get(q, []) if g.obs.get(e) == label}


def post(g, belief, call, reply, ready):
    """Ready states reachable from `belief` by the call, hidden events, the reply and hidden events."""
    x = eps_closure(g, _step(g, belief, call))
    y = eps_closure(g, _step(g, x, reply))
    return frozenset(q for q in y if q in ready)


def replies(g, belief, call, ready):
    x = eps_closure(g, _step(g, belief, call))
    return sorted({g.obs[e] for q in x if q not in ready for e, _ in g.trans.get(q, []) if g.obs.get(e) is not None})


def enabled(g, belief, call):
    return bool(belief) and all(_step(g, {q}, call) for q in belief)


def initial_belief(g, ready):
    return frozenset(q for q in eps_closure(g, {g.init}) if q in ready)


def conclusive(belief, phi):
    vals = {phi(q) for q in belief}
    return len(vals) == 1 and None not in vals


def belief_after(g, ready, history, start=None):
    """Belief after a history of (call, reply) label pairs; empty if the history is impossible in the model."""
    b = start if start is not None else initial_belief(g, ready)
    for c, r in history:
        b = post(g, b, c, r, ready)
        if not b:
            break
    return b


def knowable(g, ready, phi, history, start=None):
    """Per-trajectory check: (consistent, conclusive, values). conclusive iff no execution consistent with the
    observed history gives the opposite answer."""
    b = belief_after(g, ready, history, start)
    vals = sorted({phi(q) for q in b}, key=str)
    return {"consistent": bool(b), "conclusive": bool(b) and conclusive(b, phi), "values": vals,
            "belief_size": len(b)}


def preserving(g, belief, call, ready, phi):
    """The call never turns a state of the belief that satisfies the question into one that does not."""
    for q in belief:
        if phi(q) is True:
            for r in replies(g, {q}, call, ready):
                if any(phi(q2) is not True for q2 in post(g, {q}, call, r, ready)):
                    return False
    return True


def confirmable(g, ready, phi, calls, start=None, preserve=True):
    """Reachability game on the belief graph. With preserve=True (default) the agent may only use calls that keep
    every satisfying state satisfying (`preserving`), so it cannot settle the question by breaking the goal, for
    example by charging a card twice more. Returns dict(confirmable, n_calls, beliefs, witness) where n_calls is
    the worst-case number of calls of an optimal agent (0 if already conclusive) and witness, for a negative
    verdict, is a non-winning belief reachable under every strategy's first move (two states with opposite
    answers)."""
    b0 = start if start is not None else initial_belief(g, ready)
    succ, seen, todo = {}, {b0}, deque([b0])
    while todo:
        b = todo.popleft()
        out = {}
        for c in calls:
            if not enabled(g, b, c) or (preserve and not preserving(g, b, c, ready, phi)):
                continue
            nxt = [post(g, b, c, r, ready) for r in replies(g, b, c, ready)]
            nxt = [x for x in nxt if x]
            if nxt:
                out[c] = nxt
                for x in nxt:
                    if x not in seen:
                        seen.add(x); todo.append(x)
        succ[b] = out
    # attractor layers: layer n holds the beliefs from which an optimal agent needs exactly n calls (worst case)
    rank = {b: 0 for b in seen if conclusive(b, phi)}
    n = 0
    while True:
        n += 1
        new = [b for b in seen if b not in rank
               and any(all(x in rank for x in nxt) for nxt in succ[b].values())]
        if not new:
            break
        for b in new:
            rank[b] = n
    ok = b0 in rank
    wit = None
    if not ok:
        vals = {}
        for q in b0:
            vals.setdefault(phi(q), q)
        wit = {"opposite_states": [repr(v) for v in vals.values()][:2], "answers": sorted(vals, key=str)}
    return {"confirmable": ok, "n_calls": rank.get(b0), "beliefs": len(seen), "witness": wit}


def from_spec(worlds, calls, step, phi, max_states=20000):
    """Build an Automaton from an explicit-state spec.
    worlds: initial ready states (the hidden choice among them is an unobservable event from a root).
    step(state, call) -> list of (hidden_event_or_None, reply_label, next_state); an empty list means that the
    call is not enabled. Returns (g, ready, phi_on_g)."""
    from checker import Automaton
    g = Automaton(("root",))
    ready, n = set(), [0]
    def R(s):
        return ("R", s)
    todo, seen = [], set()
    for w in worlds:
        n[0] += 1
        g.add(("root",), f"world#{n[0]}", R(w))
        if w not in seen:
            seen.add(w); todo.append(w)
    while todo:
        s = todo.pop()
        ready.add(R(s))
        if len(seen) > max_states:
            raise RuntimeError("state space too large")
        for c in calls:
            outs = step(s, c)
            if not outs:
                continue
            mid = ("C", s, c)
            n[0] += 1
            g.add(R(s), f"call:{c}#{n[0]}", mid, obs=c)
            for i, (hidden, reply, nxt) in enumerate(outs):
                n[0] += 1
                h = ("H", s, c, i)
                g.add(mid, f"{hidden or 'server'}#{n[0]}", h)
                n[0] += 1
                g.add(h, f"reply:{reply}#{n[0]}", R(nxt), obs=reply)
                if nxt not in seen:
                    seen.add(nxt); todo.append(nxt)
    return g, ready, (lambda q: phi(q[1]) if q[0] == "R" else None)
