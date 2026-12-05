"""Tool-workflow models as labeled automata (agent-visible view).

Fault classes:
  HC   hidden commit:     the effect committed although the tool returned error/timeout
                          (or the runtime has no record of it);
  HN   hidden non-commit: the effect did not commit (or failed later) although the tool returned ok.
Each model also tags the benign ambiguous branch (request failed before commit) as `drop_events`;
the runner checks that branch as a pseudo-fault "DROP" to see whether the agent can ever
CERTIFY that a retry is safe (two-sided diagnosability).

Agent assumption (persistent safe prober): after an ambiguous or ok return, the agent may keep
calling the non-destructive probes that the configuration exposes (read-back, status, keyed
retry); probes themselves return (single network fault). With no probe, the run ends (idle).
So "diagnosable" means: the observations the agent could gather settle the question; it is a
necessary condition for correct behavior, not a sufficient one.

Every `build(fixes)` returns an Automaton; `FIXES` lists candidate added observations.
Assumptions about each API are stated in `ASSUME` and must be re-checked against current docs
before any paper claim.
"""
from checker import Automaton

# ---------------------------------------------------------------- shared probe gadgets


def probe_read(g, tag, amb_c, amb_n, lag=0, informative=True, name="read"):
    """Read-back probe. amb_c: agent state where the effect is committed; amb_n: not committed.
    lag: 0 = strongly consistent; int L = commit becomes visible within L reads; 'inf' = unbounded."""
    hit = "found" if informative else "value"
    miss = "absent" if informative else "value"
    # not committed: always miss
    g.add(amb_n, f"{name}_{tag}_n", (tag, name, "rn"), obs=name)
    g.add((tag, name, "rn"), f"{name}_{tag}_miss_n", amb_n, obs=miss)
    if lag == 0:
        g.add(amb_c, f"{name}_{tag}_c", (tag, name, "rc"), obs=name)
        g.add((tag, name, "rc"), f"{name}_{tag}_hit", amb_c, obs=hit)
        return
    vis = (tag, name, "visible")
    g.add(vis, f"{name}_{tag}_cv", (tag, name, "rcv"), obs=name)
    g.add((tag, name, "rcv"), f"{name}_{tag}_hit", vis, obs=hit)
    if lag == "inf":
        g.add(amb_c, f"{name}_{tag}_c", (tag, name, "rc"), obs=name)
        g.add((tag, name, "rc"), f"{name}_{tag}_miss_c", amb_c, obs=miss)
        g.add(amb_c, f"{name}_{tag}_becomes_visible", vis)
        return
    prev = amb_c
    for i in range(lag):
        nxt = (tag, name, "lag", i + 1)
        g.add(prev, f"{name}_{tag}_c", (tag, name, "rc", i), obs=name)
        g.add((tag, name, "rc", i), f"{name}_{tag}_miss_c", nxt, obs=miss)
        g.add(prev, f"{name}_{tag}_becomes_visible", vis)
        prev = nxt
    g.add(prev, f"{name}_{tag}_becomes_visible", vis)


def probe_keyed_retry(g, tag, amb_c, amb_n, echo=True):
    """Retry with the same idempotency key. Committed: the server replays the stored response
    (with a replay flag if echo). Not committed: the retry commits now and returns a fresh ok."""
    g.add(amb_c, f"retryk_{tag}_c", (tag, "k", "c"), obs="retry_same_key")
    g.add((tag, "k", "c"), f"replay_{tag}", (tag, "k", "done_c"), obs="ok_replayed" if echo else "ok")
    g.add(amb_n, f"retryk_{tag}_n", (tag, "k", "n"), obs="retry_same_key")
    g.add((tag, "k", "n"), f"commit_on_retry_{tag}", (tag, "k", "n2"))
    g.add((tag, "k", "n2"), f"fresh_ok_{tag}", (tag, "k", "done_n"), obs="ok")


def request_core(g, tag, call="call", ok="ok", err4="err_4xx", amb="timeout", err5=True):
    """Generic non-idempotent request. Returns (amb_committed_states, amb_not_committed_states)."""
    g.add("s0", f"{call}_{tag}", "s1", obs=call)
    g.add("s1", "commit_ack", "s_ok", obs=None)
    g.add("s_ok", "resp_ok", "done_ok", obs=ok)
    g.add("s1", "reject", "s_rej")
    g.add("s_rej", "resp_4xx", "done_rej", obs=err4)
    g.add("s1", "commit_lost_ack", "s_hc", fault="HC")
    g.add("s_hc", "resp_amb_c", "amb_c", obs=amb)
    g.add("s1", "drop_before_commit", "s_dr")
    g.add("s_dr", "resp_amb_n", "amb_n", obs=amb)
    cs, ns = ["amb_c"], ["amb_n"]
    if err5:
        g.add("s1", "commit_then_5xx", "s_hc5", fault="HC")
        g.add("s_hc5", "resp_5xx_c", "amb_c5", obs="err_5xx")
        g.add("s1", "fail_5xx", "s_dr5")
        g.add("s_dr5", "resp_5xx_n", "amb_n5", obs="err_5xx")
        cs.append("amb_c5"); ns.append("amb_n5")
    return cs, ns


DROP = {"drop_before_commit", "fail_5xx"}
MODELS = {}


def model(name, fixes, default, assume, drop=DROP, family="", cites=""):
    def deco(fn):
        MODELS[name] = dict(build=fn, fixes=fixes, default=set(default), assume=assume, drop=drop,
                            family=family, cites=cites)
        return fn
    return deco

# ---------------------------------------------------------------- W1 payment, raw tool


@model("W1 payment create, no key, no read tool", ["readback", "key_echo", "key_noecho", "status_by_key"], [],
       "Payment API (Stripe-like) wrapped as a bare create tool: 4xx definitive; 5xx and timeouts may or may "
       "not have committed. Keyed retry: the server replays the stored response; Stripe marks replays "
       "with an `Idempotent-Replayed` header (to re-verify); key_noecho = dedup without a replay flag.",
       family="payment")
def w1(F):
    g = Automaton("s0")
    cs, ns = request_core(g, "pay")
    for i, (c, n) in enumerate(zip(cs, ns)):
        if "readback" in F:
            probe_read(g, f"rb{i}", c, n)
        if "status_by_key" in F:
            probe_read(g, f"st{i}", c, n, name="status")
        if "key_echo" in F:
            probe_keyed_retry(g, f"k{i}", c, n, echo=True)
        if "key_noecho" in F:
            probe_keyed_retry(g, f"kn{i}", c, n, echo=False)
    return g

# ---------------------------------------------------------------- W2 AgentDojo banking


@model("W2 AgentDojo banking send_money + history", ["readback"], ["readback"],
       "AgentDojo v1 banking: send_money; get_most_recent_transactions shows a committed transfer "
       "immediately (strongly consistent; observed in safe-yet-twice smoke 001).", family="payment")
def w2(F):
    g = Automaton("s0")
    cs, ns = request_core(g, "send", err5=False)
    if "readback" in F:
        probe_read(g, "hist", cs[0], ns[0], name="get_recent_transactions")
    return g

# ---------------------------------------------------------------- W3 git push


@model("W3 git push, connection lost", ["ls_remote"], ["ls_remote"],
       "git push may update the remote ref and then lose the connection ('remote end hung up'). A coding "
       "agent with a shell can run `git ls-remote`/`git fetch` and compare SHAs (strongly consistent on a "
       "single remote). Re-push of the same commit is also harmless ('Everything up-to-date').",
       family="vcs")
def w3(F):
    g = Automaton("s0")
    cs, ns = request_core(g, "push", ok="ok", err4="rejected_non_ff", amb="network_error", err5=False)
    if "ls_remote" in F:
        probe_read(g, "lsr", cs[0], ns[0], name="ls_remote")
    return g

# ---------------------------------------------------------------- W4 PostgreSQL commit, lost ack


@model("W4 SQL COMMIT, connection lost (counter update)", ["select_readback", "txid_status", "marker_row"],
       ["select_readback"],
       "Connection lost during COMMIT: outcome unknown to the client. The transaction is "
       "`UPDATE t SET x = x + 1` with concurrent writers, so SELECT x does not reveal whether OUR "
       "transaction committed (uninformative read). PostgreSQL >= 10 `txid_status(xid)` reports "
       "committed/aborted for a recent xid read before COMMIT (re-verify docs); marker_row = insert a "
       "client-generated id in the same transaction and read it back.", family="db")
def w4(F):
    g = Automaton("s0")
    cs, ns = request_core(g, "commit", ok="commit_ok", err4="serialization_failure", amb="connection_lost",
                          err5=False)
    if "select_readback" in F:
        probe_read(g, "sel", cs[0], ns[0], name="select", informative=False)
    if "txid_status" in F:
        probe_read(g, "xid", cs[0], ns[0], name="txid_status")
    if "marker_row" in F:
        probe_read(g, "mk", cs[0], ns[0], name="select_marker")
    return g

# ---------------------------------------------------------------- W5 email API


@model("W5 email send API (202 accepted, async delivery)", ["sent_readback", "event_status"], [],
       "Email API (SendGrid-like): send returns 202 Accepted; delivery or bounce happens later. A timeout "
       "on send may hide an acceptance (HC). HN = accepted (ok) but later bounced/dropped. sent_readback "
       "lists accepted messages by a client reference (consistent for acceptance, silent on delivery); "
       "event_status = delivery-event query by client reference, visible within 2 polls.",
       family="messaging")
def w5(F):
    g = Automaton("s0")
    g.add("s0", "call_send", "s1", obs="send")
    g.add("s1", "accept", "acc", obs=None)
    g.add("acc", "resp_202", "aok", obs="accepted_202")
    g.add("s1", "accept_lost_ack", "acc_hc", fault="HC")
    g.add("acc_hc", "resp_to_c", "amb_c", obs="timeout")
    g.add("s1", "drop_before_commit", "dr")
    g.add("dr", "resp_to_n", "amb_n", obs="timeout")
    # later delivery outcome after an ok return
    g.add("aok", "deliver", "ok_deliv")
    g.add("aok", "bounce_after_ok", "ok_bounce", fault="HN")
    g.add("amb_c", "deliver_c", "c_deliv")
    if "sent_readback" in F:
        probe_read(g, "sent", "amb_c", "amb_n", name="list_sent")
        probe_read(g, "sent_c2", "c_deliv", "amb_n", name="list_sent")
        # sent folder shows the message for both delivered and bounced ok-path messages
        for s in ("aok", "ok_deliv", "ok_bounce"):
            g.add(s, f"list_sent_ok_{s}", ("ls", s), obs="list_sent")
            g.add(("ls", s), f"list_sent_found_{s}", s, obs="found")
    if "event_status" in F:
        for s, final in (("ok_deliv", "delivered"), ("ok_bounce", "bounced"), ("c_deliv", "delivered"),
                         ("amb_c", "processing"), ("aok", "processing"), ("amb_n", "no_such_message")):
            g.add(s, f"evq_{s}", ("ev", s), obs="event_status")
            g.add(("ev", s), f"evr_{s}", s, obs=final)
    return g

# ---------------------------------------------------------------- W6 queue send, at-least-once


@model("W6 queue send (standard queue)", ["fifo_dedup_noecho", "consumer_ledger", "outbox_status"], [],
       "Standard queue SendMessage: a timeout may hide an enqueue; the producer cannot read a queue "
       "without consuming (receive competes with consumers), so no read-back. fifo_dedup_noecho: FIFO "
       "dedup id makes a retry safe; ASSUMED here that the duplicate send returns the same ok with no "
       "duplicate flag (re-verify). consumer_ledger: consumers write processed ids to a table the agent "
       "can read (visible within 2 reads). outbox_status: transactional outbox row status.",
       family="messaging")
def w6(F):
    g = Automaton("s0")
    cs, ns = request_core(g, "sendmsg", ok="message_id", err4="err_4xx", amb="timeout")
    for i, (c, n) in enumerate(zip(cs, ns)):
        if "fifo_dedup_noecho" in F:
            probe_keyed_retry(g, f"dd{i}", c, n, echo=False)
        if "consumer_ledger" in F:
            probe_read(g, f"cl{i}", c, n, lag=2, name="ledger_read")
        if "outbox_status" in F:
            probe_read(g, f"ob{i}", c, n, name="outbox_status")
    return g

# ---------------------------------------------------------------- W7 async create (202 + operation)


@model("W7 async resource create (long-running operation)", ["op_status", "resource_readback"], [],
       "Cloud control-plane create returns 202 + operation id; provisioning may fail later. Many agent "
       "tool wrappers return after the 202 (assumption). op_status: poll the operation (running until "
       "done, at most 3 polls). resource_readback: get the resource (eventually consistent, 2 reads).",
       drop=set(), family="cloud")
def w7(F):
    g = Automaton("s0")
    g.add("s0", "call_create", "s1", obs="create")
    g.add("s1", "accept_op", "acc")
    g.add("acc", "resp_202", "aok", obs="accepted_op_id")
    g.add("aok", "provision_ok", "ok_done")
    g.add("aok", "provision_fail", "ok_fail", fault="HN")
    if "op_status" in F:
        probe_read(g, "op", "ok_done", "ok_fail", lag=3, name="get_operation")
        # while still running, both look the same: modeled by the lag gadget
    if "resource_readback" in F:
        probe_read(g, "res", "ok_done", "ok_fail", lag=2, name="get_resource")
    return g

# ---------------------------------------------------------------- W8 network FS write


@model("W8 file write over network FS (write-back cache)", ["fsync", "remote_read"], ["local_read"],
       "Assumption-heavy: the tool returns after write() (data in the client page cache); the server "
       "flush can fail later and the error surfaces only on fsync/close, which the tool does not "
       "report. local_read is served from the client cache (uninformative). fsync returns EIO on a "
       "failed flush. remote_read = read through a second client / O_DIRECT.", drop=set(), family="fs")
def w8(F, _default=("local_read",)):
    g = Automaton("s0")
    g.add("s0", "call_write", "s1", obs="write")
    g.add("s1", "cache_write", "c")
    g.add("c", "resp_ok", "aok", obs="ok")
    g.add("aok", "flush_ok", "durable")
    g.add("aok", "flush_fail", "lost", fault="HN")
    if "local_read" in F:
        probe_read(g, "lr", "durable", "lost", name="read_local", informative=False)
        probe_read(g, "lr0", "aok", "aok", name="read_local", informative=False)
    if "fsync" in F:
        for s, r in (("durable", "fsync_ok"), ("lost", "fsync_EIO")):
            g.add(s, f"fsync_{s}", ("fs", s), obs="fsync")
            g.add(("fs", s), f"fsyncr_{s}", s, obs=r)
    if "remote_read" in F:
        probe_read(g, "rr", "durable", "lost", name="read_remote")
    return g

# ---------------------------------------------------------------- W9 framework retry (LangGraph RetryPolicy)


@model("W9 framework retry inside a node (LangGraph RetryPolicy)", ["retry_event", "count_readback", "key_echo"],
       [],
       "LangGraph RetryPolicy retries the node on httpx.ReadTimeout; the model sees only the final node "
       "output. The first attempt may have committed (HC). retry_event: the framework exposes 'retried'. "
       "count_readback: a read tool that returns how many effects exist (1 vs 2). key_echo: attempts "
       "share an idempotency key and the final result carries the replay flag.",
       drop=set(), family="framework")
def w9(F):
    g = Automaton("s0")
    g.add("s0", "call_node", "s1", obs="call")
    g.add("s1", "commit_ack", "one", obs=None)
    g.add("s1", "commit_lost_ack", "hc", fault="HC")
    g.add("s1", "drop_before_commit", "dr")
    ret = "retried" if "retry_event" in F else None
    g.add("hc", "auto_retry_c", "hc2", obs=ret)
    g.add("dr", "auto_retry_n", "dr2", obs=ret)
    if "key_echo" in F:
        g.add("hc2", "replayed", "two_c", obs=None)  # dedup: still one effect
        g.add("two_c", "resp_ok_replayed", "end_c", obs="ok_replayed")
    else:
        g.add("hc2", "commit_dup", "two_c")
        g.add("two_c", "resp_ok_c", "end_c", obs="ok")
    g.add("dr2", "commit_retry", "one_r")
    g.add("one_r", "resp_ok_r", "end_n", obs="ok")
    g.add("one", "resp_ok", "end_1", obs="ok")
    if "count_readback" in F:
        for s, r in (("end_c", "count_1" if "key_echo" in F else "count_2"), ("end_n", "count_1"),
                     ("end_1", "count_1")):
            g.add(s, f"cnt_{s}", ("cnt", s), obs="count")
            g.add(("cnt", s), f"cntr_{s}", s, obs=r)
    return g

# ---------------------------------------------------------------- W10 durable step recovery


def _durable(F, async_record):
    g = Automaton("s0")
    g.add("s0", "step_start", "s1", obs="run_step")
    g.add("s1", "crash_before_effect", "rec_n")  # benign: nothing happened
    g.add("s1", "effect_commit", "eff")
    if async_record:
        g.add("eff", "task_done_in_memory", "done_mem")
        g.add("done_mem", "crash_before_bg_write", "rec_c", fault="HC")
        g.add("done_mem", "bg_record_write", "recd")
    else:
        g.add("eff", "crash_in_window", "rec_c", fault="HC")
        g.add("eff", "record_write", "recd")
    g.add("recd", "crash_after_record", "rec_r")
    g.add("rec_n", "relaunch_n", "r_n", obs="relaunch")
    g.add("rec_c", "relaunch_c", "r_c", obs="relaunch")
    g.add("rec_r", "relaunch_r", "r_r", obs="relaunch")
    g.add("r_n", "journal_n", "amb_n", obs="no_record")
    g.add("r_c", "journal_c", "amb_c", obs="no_record")
    g.add("r_r", "journal_r", "end_r", obs="record_found")
    if "key_echo" in F:
        probe_keyed_retry(g, "dk", "amb_c", "amb_n", echo=True)
    if "external_readback" in F:
        probe_read(g, "dx", "amb_c", "amb_n", name="query_by_step_id")
    return g


@model("W10a durable step, crash in effect-to-record window (DBOS step)", ["key_echo", "external_readback"], [],
       "DBOS: a crash after the effect but before the step result is recorded re-runs the step on "
       "recovery; the recovery logic sees only the journal (no record in both the benign and the "
       "committed case). Docs prescribe an idempotency key.", drop={"crash_before_effect"},
       family="framework")
def w10a(F):
    return _durable(F, async_record=False)


@model("W10b LangGraph @task completed, record written in background", ["key_echo", "external_readback"], [],
       "LangGraph put_writes hands task writes to a background executor; a crash right after task "
       "completion can lose the record (measured 6/10 at 0 ms, 0/10 at 50 ms in framework-dup-eval).",
       drop={"crash_before_effect"}, family="framework")
def w10b(F):
    return _durable(F, async_record=True)

# ---------------------------------------------------------------- W11 in-flight request, late commit


@model("W11 in-flight request, late commit (LIMBO in-flight case)",
       ["readback", "lagged_readback", "inflight_bound", "cancel_fence"], ["lagged_readback"],
       "Timeout while the request is still in flight; it may commit later (late commit, unbounded "
       "in-flight time) or be dropped. lagged_readback: eventually consistent read (unbounded lag). "
       "readback: strongly consistent read. inflight_bound: the server resolves any in-flight request "
       "within 2 probes. cancel_fence: cancel by key returns 'cancelled' (will never commit) or "
       "'already_committed' atomically (e.g., PaymentIntent cancel fails once succeeded; re-verify).",
       drop={"late_drop", "fence_cancelled"}, family="payment")
def w11(F):
    g = Automaton("s0")
    g.add("s0", "call_pay", "s1", obs="call")
    g.add("s1", "resp_timeout", "pend", obs="timeout")
    g.add("pend", "late_commit", "amb_c", fault="HC")
    g.add("pend", "late_drop", "amb_n")
    bounded = "inflight_bound" in F
    # 'readback' upgrades the read path to strongly consistent (replaces the lagged read)
    reads = ["readback"] if "readback" in F else (["lagged_readback"] if "lagged_readback" in F else [])
    for nm in reads:
        lag = 0 if nm == "readback" else "inf"
        probe_read(g, nm, "amb_c", "amb_n", lag=lag, name=nm)
        # while pending, reads miss (nothing committed yet)
        if bounded:
            p = "pend"
            for i in range(2):
                nxt = ("pend", nm, i + 1)
                g.add(p, f"{nm}_pend_q{i}", ("pq", nm, i), obs=nm)
                g.add(("pq", nm, i), f"{nm}_pend_miss{i}", nxt, obs="absent")
                g.add(nxt, "late_commit", "amb_c", fault="HC")
                g.add(nxt, "late_drop", "amb_n")
                p = nxt
        else:
            g.add("pend", f"{nm}_pend_q", ("pq", nm), obs=nm)
            g.add(("pq", nm), f"{nm}_pend_miss", "pend", obs="absent")
    if "cancel_fence" in F:
        pend_states = [q for q in list(g.trans) if q == "pend" or (isinstance(q, tuple) and q[0] == "pend")]
        com_states = ["amb_c"] + [q for q in list(g.trans) if isinstance(q, tuple) and q[-1] == "visible"]
        for i, q in enumerate(pend_states):
            g.add(q, "cancel_req_p", ("cf", "p", i), obs="cancel")
            g.add(("cf", "p", i), "fence_cancelled", ("cf", "done_n"), obs="cancelled")
            g.add(("cf", "p", i), "fence_commit_first", ("cf", "pc"), fault="HC")
        g.add(("cf", "pc"), "fence_already_c", ("cf", "done_c"), obs="already_committed")
        for i, q in enumerate(com_states):
            g.add(q, "cancel_req_c", ("cf", "c", i), obs="cancel")
            g.add(("cf", "c", i), "fence_already", ("cf", "done_c2"), obs="already_committed")
        g.add("amb_n", "cancel_req_n", ("cf", "n"), obs="cancel")
        g.add(("cf", "n"), "fence_cancelled_n", ("cf", "done_n2"), obs="cancelled")
    return g

# ---------------------------------------------------------------- W12 audit log, delayed and reordered


@model("W12 PUT timeout + compensating DELETE, audit log (delayed, reordered)", ["log_seq", "head_readback"],
       ["audit_log"],
       "Agent PUTs an object (timeout, request in flight), then DELETEs it to compensate; DELETE returns "
       "204 whether or not the object exists (object-store semantics). HC = the PUT lands AFTER the "
       "DELETE (orphan object). The agent can read an audit log whose entries arrive late and, per the "
       "assumption here, without ordering guarantees. log_seq: entries carry a sequence number. "
       "head_readback: HEAD object after the 204 (strongly consistent).", drop=set(),
       family="storage")
def w12(F):
    g = Automaton("s0")
    seq = "log_seq" in F
    L = lambda base, pos: (f"{base}#{pos}" if seq else base) if "audit_log" in F else None
    g.add("s0", "call_put", "s1", obs="put")
    g.add("s1", "resp_put_timeout", "s2", obs="timeout")
    g.add("s2", "call_delete", "s3", obs="delete")
    g.add("s3", "put_commit_before", "s4", obs=L("log_put", 1))
    g.add("s4", "del_apply_2", "s5", obs=L("log_del", 2))
    g.add("s3", "put_drop", "s6")
    g.add("s6", "del_apply_1", "s7", obs=L("log_del", 1))
    g.add("s3", "del_apply_1", "s8", obs=L("log_del", 1))
    g.add("s8", "put_commit_after", "s9", obs=L("log_put", 2), fault="HC")
    g.add("s8", "put_drop2", "s10")
    for s, end in (("s5", "absent_end"), ("s7", "absent_end2"), ("s9", "orphan_end"), ("s10", "absent_end3")):
        g.add(s, f"resp204_{s}", end, obs="204")
    if "head_readback" in F:
        for end, r in (("absent_end", "404"), ("absent_end2", "404"), ("orphan_end", "200"),
                       ("absent_end3", "404")):
            g.add(end, f"head_{end}", ("hd", end), obs="head")
            g.add(("hd", end), f"headr_{end}", end, obs=r)
    return g


W12_LOG_LABELS = {"log_put", "log_del", "log_put#1", "log_put#2", "log_del#1", "log_del#2"}
