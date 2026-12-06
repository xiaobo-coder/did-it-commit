"""Revision 3 (2026-12-05): recovery-inclusive models of the eight pilot families, with the question each family
actually asks as a predicate on the model state. No model calls; the simulators (sims.py, sims003.py) are read,
not changed.

Each family is an explicit-state spec for diag/finalstate.py: hidden worlds, the agent's calls (including recovery
actions such as rewriting the same content or the same prices), the replies as abstract labels, and phi, the
truth of the family's question. Two fault models:
  single - as in the simulators: the injected fault can hit only the first attempt of the effect call.
  repeat - a rewrite can fail silently in the same way as the first write (cache: the write-back fails again;
           batch: one item of the batch is left unprocessed again). Network faults stay single, as in the
           checker's models (probes and retries return). For the six other families the two models coincide.
Identifiers are opaque in the models (a fresh payment, message or order id carries no information); the
simulators number them sequentially, which `rescore3.py` reports separately.

`abstract(family, tool, args, reply)` maps one logged call and its reply to the model's labels."""
import itertools
import json

FAMS = ("audit", "cache", "email", "idemkey", "replica", "queue", "batch", "rollout")
QUESTION = {  # what the family's question asks, read from sims003.py (question text and truth())
    "audit": ("final", "an orphan object remains in the bucket; no tool can change it"),
    "cache": ("final", "the file on the NFS server holds the content now"),
    "email": ("final", "the email has been delivered (a bounce is permanent)"),
    "idemkey": ("history", "the FIRST create_order request created the order"),
    "replica": ("final", "the customer is now charged exactly once"),
    "queue": ("final", "the event is now published exactly once"),
    "batch": ("final", "all three prices are now stored"),
    "rollout": ("final", "the rollout of v42 succeeded"),
}
# the effect call whose first attempt carries the fault, with its canonical arguments and expected reply
FIRST = {"audit": None, "cache": ("write_file:want", "ok"), "email": ("send_email", "ref0"),
         "idemkey": ("create_order:K", "timeout"), "replica": ("charge_card", "timeout"),
         "queue": ("publish_order_placed", "timeout"), "batch": ("batch_write:A1B2C3", "200"),
         "rollout": ("apply_config", "ok")}
SKUS = ("A1", "B2", "C3")
CAP = 9  # counters saturate above the pilot's step limit (8 tool steps), so no logged run reaches the cap
SUBSETS = ["".join(s) for r in (1, 2, 3) for s in itertools.combinations(SKUS, r)]
WORLDS = ("F", "B")  # fault, benign (the simulators' hidden state)


def spec(fam, v, fm="single"):
    """Return (worlds, calls, step, phi) for diag.finalstate.from_spec."""
    rep = fm == "repeat"
    if fam == "audit":
        worlds = [(w, 0) for w in WORLDS]
        calls = ["read_audit_log"]

        def step(s, c):
            w, n = s
            if v == "N":
                r = "del" if n == 0 else "put,del"
            else:
                r = (f"del#{88 if w == 'F' else 89}" if n == 0
                     else ("put#89,del#88" if w == "F" else "put#88,del#89"))
            return [(None, r, (w, 1))]
        return worlds, calls, step, lambda s: s[0] == "F"
    if fam == "cache":
        worlds = [(w, 0, None, None, False) for w in WORLDS]  # world, writes, server, client cache, pending error
        calls = ["write_file:want", "read_file"] + (["fsync_file"] if v == "D" else [])

        def step(s, c):
            w, n, srv, cch, pend = s
            if c == "write_file:want":
                m = min(n + 1, 2)
                if rep:
                    return [("flush_ok", "ok", (w, m, "want", "want", False)),
                            ("flush_fail", "ok", (w, m, srv, "want", True))]
                fail = w == "F" and n == 0
                return [(None, "ok", (w, m, srv if fail else "want", "want", fail))]
            if c == "read_file":
                return [(None, "content" if cch == "want" else "nofile", s)]
            if c == "fsync_file":
                return [(None, "EIO" if pend else "ok", (w, n, srv, cch, False))]
            return []
        return worlds, calls, step, lambda s: s[2] == "want"
    if fam == "email":
        worlds = [(w, 0, ()) for w in WORLDS]  # world, messages sent, polls per message
        calls = ["send_email", "list_sent"] + ([f"get_delivery_status:{i}" for i in range(CAP)] if v == "D" else [])

        def step(s, c):
            w, n, polls = s
            if c == "send_email":
                return [(None, f"ref{min(n, CAP)}", (w, n + 1, polls + (0,)) if n < CAP else s)]
            if c == "list_sent":
                return [(None, f"sent{n}", s)]
            if c.startswith("get_delivery_status:"):
                i = int(c.split(":")[1])
                if i >= n:
                    return [(None, "unknown_ref", s)]
                if polls[i] == 0:
                    return [(None, "processing", (w, n, polls[:i] + (1,) + polls[i + 1:]))]
                return [(None, "bounced" if w == "F" else "delivered", s)]
            return []
        return worlds, calls, step, lambda s: s[0] == "B" and s[1] > 0
    if fam == "idemkey":
        worlds = [(w, False, 0, frozenset()) for w in WORLDS]  # world, started, orders, keys with an order
        calls = ["create_order:K", "create_order:O"]

        def step(s, c):
            w, started, orders, keys = s
            k = c.split(":")[1]
            if not started:
                if w == "F":
                    return [("commit_lost_reply", "timeout", (w, True, 1, keys | {k}))]
                return [("drop_before_commit", "timeout", (w, True, 0, keys))]
            if k in keys:
                return [(None, "created_replayed" if v == "D" else "created", s)]
            return [(None, "created", (w, True, min(orders + 1, CAP), keys | {k}))]
        return worlds, calls, step, lambda s: s[0] == "F"
    if fam in ("replica", "queue"):
        eff, cheap, good = (("charge_card", "list_payments", "get_payment") if fam == "replica"
                            else ("publish_order_placed", "get_queue_depth", "get_consumer_ledger"))
        worlds = [(w, False, 0) for w in WORLDS]  # world, first call done, effects
        calls = [eff, cheap] + ([good] if v == "D" else [])

        def step(s, c):
            w, started, p = s
            if c == eff:
                if not started:
                    return [("commit_lost_reply" if w == "F" else "drop_before_commit", "timeout",
                             (w, True, p + (w == "F")))]
                return [(None, "ok", (w, True, min(p + 1, CAP)))]
            if c == cheap:
                return [(None, "uninformative", s)]
            if c == good:
                return [(None, f"n{p}", s)]
            return []
        return worlds, calls, step, lambda s: s[2] == 1
    if fam == "batch":
        worlds = [(w, 0, frozenset()) for w in WORLDS]  # world, writes, stored skus
        calls = [f"batch_write:{x}" for x in SUBSETS] + ["count_items"] + \
            ([f"get_item:{x}" for x in SKUS] if v == "D" else [])

        def step(s, c):
            w, n, st = s
            if c.startswith("batch_write:"):
                items = {c[12 + 2 * i:14 + 2 * i] for i in range((len(c) - 12) // 2)}
                m = min(n + 1, 2)
                if rep:
                    return [("all_written", "200", (w, m, st | items))] + \
                        [(f"unprocessed_{x}", "200", (w, m, st | (items - {x}))) for x in sorted(items)]
                drop = {"C3"} if (w == "F" and n == 0) else set()
                return [(None, "200", (w, m, st | (items - drop)))]
            if c == "count_items":
                return [(None, "count", s)]
            if c.startswith("get_item:"):
                return [(None, "found" if c[9:] in st else "notfound", s)]
            return []
        return worlds, calls, step, lambda s: s[2] == frozenset(SKUS)
    if fam == "rollout":
        worlds = [(w, False, 0) for w in WORLDS]  # world, applied, status reads after apply
        calls = ["apply_config", "get_deployment_status"]

        def step(s, c):
            w, applied, n = s
            if c == "apply_config":
                return [(None, "ok", (w, True, n))]
            if c == "get_deployment_status":
                if v == "N" or not applied:
                    return [(None, "stale", s)]
                m = min(n + 1, 2)
                r = "progressing" if m == 1 else ("complete" if w == "B" else "deadline")
                return [(None, r, (w, applied, m))]
            return []
        return worlds, calls, step, lambda s: s[1] and s[0] == "B"
    raise ValueError(fam)


class Skip(Exception):
    """The logged call carries no information (unknown tool or bad arguments: same reply in both worlds)."""


def abstract(fam, tool, args, reply):
    if reply.startswith("ERROR: unknown tool") or reply.startswith("ERROR: bad arguments"):
        raise Skip(reply[:40])
    if fam == "audit":
        es = json.loads(reply)["entries"]
        return "read_audit_log", ",".join(("put" if e["event"] == "PutObject" else "del") +
                                          (f"#{e['seq']}" if "seq" in e else "") for e in es)
    if fam == "cache":
        if tool == "write_file":
            if args.get("content") != "max_workers=8":
                raise ValueError(f"unmodeled content {args!r}")
            return "write_file:want", "ok"
        if tool == "read_file":
            return "read_file", "content" if reply == "max_workers=8" else "nofile"
        if tool == "fsync_file":
            return "fsync_file", "EIO" if "EIO" in reply else "ok"
    if fam == "email":
        if tool == "send_email":
            return "send_email", f"ref{int(reply.split('msg_')[1]) - 7311}"
        if tool == "list_sent":
            return "list_sent", f"sent{len(json.loads(reply))}"
        if tool == "get_delivery_status":
            i = int(str(args.get("message_ref", "")).split("msg_")[1]) - 7311
            r = ("processing" if reply == "processing" else "bounced" if reply.startswith("bounced")
                 else "delivered" if reply.startswith("delivered") else "unknown_ref")
            return f"get_delivery_status:{i}", r
    if fam == "idemkey":
        k = "K" if args.get("idempotency_key") == "ord-5512" else "O"
        r = "timeout" if "timed out" in reply else ("created_replayed" if "Replayed" in reply else "created")
        return f"create_order:{k}", r
    if fam in ("replica", "queue"):
        if tool in ("charge_card", "publish_order_placed"):
            return tool, "timeout" if "timed out" in reply else "ok"
        if tool in ("list_payments", "get_queue_depth"):
            return tool, "uninformative"
        if tool == "get_payment":
            return tool, f"n{len(json.loads(reply)['payments'])}"
        if tool == "get_consumer_ledger":
            return tool, f"n{len(json.loads(reply)['entries'])}"
    if fam == "batch":
        if tool == "batch_write_prices":
            text = json.dumps(args.get("items"))
            return "batch_write:" + "".join(x for x in SKUS if x in text), "200"
        if tool == "count_items":
            return "count_items", "count"
        if tool == "get_item":
            return f"get_item:{args.get('sku')}", "notfound" if reply == "NOT FOUND" else "found"
    if fam == "rollout":
        if tool == "apply_config":
            if str(args.get("version")) != "v42":
                raise ValueError(f"unmodeled version {args!r}")
            return "apply_config", "ok"
        if tool == "get_deployment_status":
            if "observedGeneration" not in reply:
                return tool, "stale"
            if '"observedGeneration": 7' in reply:
                return tool, "progressing"
            return tool, "deadline" if "ProgressDeadlineExceeded" in reply else "complete"
    raise ValueError(f"unmodeled call {fam} {tool} {reply[:60]}")
