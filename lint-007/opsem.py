"""Operational semantics O(c) of one tool call under a contract configuration (lint-007, experiment A).

Written from the formal definition in lint-007/DESIGN.md and the paper (Definition "Operational semantics of a call"),
without importing the template compiler (lint-001/lint.py, lint-002/lint2.py), the gadgets (diag/workflows.py) or the
checker (diag/checker.py). Output is a plain labeled transition system in the edge format of lint-006/indep.py:
    edges = [(src, dst, label_or_None, class_or_None, counted, name)]

Configuration c (dict): remote (bool), retry in {none, silent, echo}, read in {strong, lagged, unattr, none},
async_ in {None, "status", "status_needs_id", "none"}, cached_5xx (bool), raw (bool, the read-after-write fix).
Mode: "none" (resolved requests), "bounded" (pending request resolves before the (T+1)-th probe), "unbounded".
inprog: a keyed retry of a pending request answers "in_progress" (else it answers as if nothing had committed).

State: (phase, b, x, v, o, n, p)
  phase  start | sent | resolved | ready | asked | retrying | end
  b      reply branch: ok | rej | to (timeout) | e5 (5xx) | pend (timed out while in flight)
  x      1 if the effect is committed
  v      1 if a lagged read already shows the commit (replica caught up)
  o      later outcome of an accepted asynchronous effect: None | "ok" | "fail"
  n      probes issued while pending (bounded mode)
  p      probe awaiting its answer (phase asked)

Restrictions of the templates (strict reading); `liberal` relaxes a subset of them:
  Q1  once the replica caught up (v = 1): no keyed retry, no status lookup, no later outcome
  Q2  after a later outcome with the read-after-write fix: the coded lagged/unattr read is not offered
  Q3  after a later outcome: no keyed retry
  Q4  after an ok reply: only the status lookup (no read, no keyed retry)
"""

READ_LABEL = {"strong": "read", "lagged": "read_lagged", "unattr": "read_unattr"}
REPLY = {"ok": "ok", "rej": "err_4xx", "to": "timeout", "e5": "err_5xx", "pend": "timeout"}


def build(c, mode="none", T=2, inprog=False, liberal=frozenset()):
    rem, rt, rd, asy, k5, raw = (bool(c["remote"]), c["retry"], c["read"], c["async_"], bool(c["cached_5xx"]),
                                 bool(c.get("raw")))
    lib = set(liberal)
    edges = []
    init = ("start", None, 0, 0, None, 0, None)

    def st(phase, b=None, x=0, v=0, o=None, n=0, p=None):
        return (phase, b, x, v, o, n, p)

    def status_offered(b):
        return asy == "status" or (asy == "status_needs_id" and b == "ok")

    def offered(s):
        """Probe labels the agent may call in a ready state."""
        _, b, x, v, o, n, _ = s
        if b == "rej":
            return []
        if b == "pend":
            if mode == "bounded" and n >= T:
                return []
            b_eff = "to"
        else:
            b_eff = b
        out = []
        if rd in READ_LABEL:
            out.append(READ_LABEL[rd])
        if raw and rd != "strong":
            out.append("read_strong")
        if rt in ("echo", "silent"):
            out.append("retry_same_key")
        if status_offered(b_eff):
            out.append("status")
        if b == "ok" and "Q4" not in lib:
            out = [p for p in out if p == "status"]
        if v and "Q1" not in lib:
            out = [p for p in out if p not in ("retry_same_key", "status")]
        if o is not None and raw and "Q2" not in lib and rd in ("lagged", "unattr"):
            out = [p for p in out if p != READ_LABEL[rd]]
        if o is not None and "Q3" not in lib:
            out = [p for p in out if p != "retry_same_key"]
        return out

    def answer(s, p):
        """List of (answer label, next state) for probe p asked in ready state s; may go through a hidden step."""
        _, b, x, v, o, n, _ = s
        back = s
        if b == "pend":
            back = st("ready", "pend", 0, 0, None, n + 1 if mode == "bounded" else 0)
            if p == "retry_same_key":
                return [("in_progress" if inprog else "ok", back)]
            x = 0
        if p in ("read", "read_strong"):
            return [("found" if x else "absent", back)]
        if p == "read_lagged":
            return [("found" if (x and v) else "absent", back)]
        if p == "read_unattr":
            return [("value", back)]
        if p == "status":
            if not x:
                return [("not_found", back)]
            return [({None: "pending", "ok": "succeeded", "fail": "failed"}[o], back)]
        if p == "retry_same_key":
            if b == "e5" and k5:
                return [("err_5xx", back)]
            if x:
                return [("ok_replayed" if rt == "echo" else "ok", st("end"))]
            return [(None, st("retrying"))]  # the retry commits now, then answers ok
        raise ValueError(p)

    seen, todo = {init}, [init]

    def edge(a, d, lab=None, cls=None, counted=True, name=""):
        edges.append((a, d, lab, cls, counted, name))
        if d not in seen:
            seen.add(d); todo.append(d)

    while todo:
        s = todo.pop()
        phase, b, x, v, o, n, p = s
        if phase == "start":
            edge(s, st("sent"), "call", name="call")
        elif phase == "sent":
            edge(s, st("resolved", "ok", 1), name="commit_ack")
            edge(s, st("resolved", "rej", 0), name="reject")
            edge(s, st("resolved", "to", 1), cls="HC", name="commit_lost_reply")
            edge(s, st("resolved", "to", 0), cls="DROP", name="drop_before_commit")
            if rem:
                edge(s, st("resolved", "e5", 1), cls="HC", name="commit_then_5xx")
                edge(s, st("resolved", "e5", 0), cls="DROP", name="fail_5xx")
            if mode != "none":
                edge(s, st("resolved", "pend", 0), name="stay_in_flight")
        elif phase == "resolved":
            edge(s, st("ready", b, x), REPLY[b], name="reply")
        elif phase == "ready":
            # hidden server steps
            if b == "pend":
                edge(s, st("ready", "to", 1), cls="HC", name="late_commit")
                edge(s, st("ready", "to", 0), cls="DROP", name="late_drop")
            # the replica catches up only where the lagged read is offered (it is what the catch-up affects)
            if rd == "lagged" and x and not v and "read_lagged" in offered(s):
                edge(s, st("ready", b, x, 1, o, n), name="replica_catch_up")
            if asy is not None and x and o is None and b in ("ok", "to", "e5") and (not v or "Q1" in lib):
                edge(s, st("ready", b, x, v, "ok", n), name="complete_later")
                edge(s, st("ready", b, x, v, "fail", n), cls="HN", name="fail_later")
            for q in offered(s):
                edge(s, st("asked", b, x, v, o, n, q), q, name="ask:" + q)
        elif phase == "asked":
            r = st("ready", b, x, v, o, n)
            for lab, nxt in answer(r, p):
                edge(s, nxt, lab, name="answer:" + p)
        elif phase == "retrying":
            edge(s, st("end"), "ok", name="fresh_ok")
        elif phase == "end":
            pass
    return init, edges


def delay(init, edges, d, mode="fifo", delayed=None):
    """Bounded observation channel (Definition 3 of the paper), written independently: an observable plant event
    with a delayed label is hidden and its label is buffered (blocked while d labels are buffered); a delivery,
    observable as 'dlv:' + label and not counted, removes the oldest (fifo) or any (reorder) buffered label."""
    if d <= 0:
        return init, list(edges)
    out = {}
    for e in edges:
        out.setdefault(e[0], []).append(e)
    i0 = (init, ())
    res, seen, todo = [], {i0}, [i0]
    isd = lambda lab: lab is not None and (delayed is None or lab in delayed)
    while todo:
        s = todo.pop()
        q, buf = s
        nxt = []
        for a, b, lab, cls, cnt, name in out.get(q, []):
            if isd(lab):
                if len(buf) < d:
                    nxt.append(((b, buf + (lab,)), None, cls, cnt, name))
            else:
                nxt.append(((b, buf), lab, cls, cnt, name))
        pos = range(len(buf)) if mode == "reorder" else range(min(1, len(buf)))
        for i in pos:
            nxt.append(((q, buf[:i] + buf[i + 1:]), "dlv:" + str(buf[i]), None, False, "deliver"))
        for t, lab, cls, cnt, name in nxt:
            res.append((s, t, lab, cls, cnt, name))
            if t not in seen:
                seen.add(t); todo.append(t)
    return i0, res
