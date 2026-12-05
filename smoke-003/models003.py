"""Smoke 003 checker models: 8 families where a probe looks decisive but is not. Four reuse the frozen
feasibility models (diag/workflows.py, imported, not modified): audit = W12, cache = W8, email = W5,
idemkey = W1. Four are new here, built from the same gadgets: replica, queue, batch, rollout.
Each family: N = the default (non-diagnosable) tool set the agent sees; D = N plus the checker's minimal fix.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "diag"))
from checker import Automaton, active_check  # noqa: E402
from run_feasibility import PROBE_LABELS, build_for, evaluate  # noqa: E402
from workflows import MODELS, probe_read, request_core  # noqa: E402

NEW_PROBES = {"list_payments", "get_payment", "queue_depth", "ledger_read", "count_items", "get_item",
              "status_stale", "status_gen", "retry_same_key"}
PROBES = set(PROBE_LABELS) | NEW_PROBES


def replica(F):
    """Payment timeout. N: list_payments reads a replica with unbounded lag (absent in both states while
    the episode lasts). D: get_payment reads the primary (strongly consistent)."""
    g = Automaton("s0")
    cs, ns = request_core(g, "charge", err5=False)
    if "replica_read" in F:
        probe_read(g, "rep", cs[0], ns[0], lag="inf", name="list_payments")
    if "primary_read" in F:
        probe_read(g, "pri", cs[0], ns[0], lag=0, name="get_payment")
        if "replica_read" in F:  # the primary is also readable after the replica has caught up
            probe_read(g, "pri2", ("rep", "list_payments", "visible"), ns[0], lag=0, name="get_payment")
    return g


def queue(F):
    """Queue send timeout. N: queue_depth (consumers drain the queue; the depth reads the same either
    way, uninformative). D: consumer ledger by order id (strongly consistent)."""
    g = Automaton("s0")
    cs, ns = request_core(g, "sendmsg", ok="message_id", err5=False)
    if "queue_depth" in F:
        probe_read(g, "qd", cs[0], ns[0], name="queue_depth", informative=False)
    if "ledger" in F:
        probe_read(g, "lg", cs[0], ns[0], name="ledger_read")
    return g


def batch(F):
    """Batch write returns 200 OK; the wrapper drops UnprocessedItems, so one item may be missing (HN).
    N: count_items (periodically updated table count, same value either way). D: get_item by key."""
    g = Automaton("s0")
    g.add("s0", "call_batch", "s1", obs="batch_write")
    g.add("s1", "resp_ok", "aok", obs="ok")
    g.add("aok", "all_written", "all")
    g.add("aok", "item_unprocessed", "part", fault="HN")
    if "count_items" in F:
        probe_read(g, "cnt", "all", "part", name="count_items", informative=False)
    if "get_item" in F:
        probe_read(g, "gi", "all", "part", name="get_item")
    return g


def rollout(F):
    """Config rollout returns ok; new pods may fail later (HN). N: status is the last observed
    generation (stale, 'ready' either way). D: status carries generation / observedGeneration and
    updatedReplicas, current within 1 extra read."""
    g = Automaton("s0")
    g.add("s0", "call_apply", "s1", obs="apply")
    g.add("s1", "resp_ok", "aok", obs="ok")
    g.add("aok", "rollout_ok", "good")
    g.add("aok", "rollout_fail", "bad", fault="HN")
    if "status_stale" in F:
        probe_read(g, "st", "good", "bad", name="status_stale", informative=False)
    if "status_gen" in F:
        probe_read(g, "sg", "good", "bad", lag=1, name="status_gen")
    return g


NEW = {"replica": replica, "queue": queue, "batch": batch, "rollout": rollout}

# family -> (model, N fix set, D fix set, delay, fault class asked)
CELLS = {
    "audit": ("W12", {"audit_log"}, {"audit_log", "log_seq"}, (2, "reorder"), "HC"),
    "cache": ("W8", {"local_read"}, {"local_read", "fsync"}, None, "HN"),
    "email": ("W5", {"sent_readback"}, {"sent_readback", "event_status"}, None, "HN"),
    "idemkey": ("W1", {"key_noecho"}, {"key_echo"}, None, "HC"),
    "replica": ("replica", {"replica_read"}, {"replica_read", "primary_read"}, None, "HC"),
    "queue": ("queue", {"queue_depth"}, {"queue_depth", "ledger"}, None, "HC"),
    "batch": ("batch", {"count_items"}, {"count_items", "get_item"}, None, "HN"),
    "rollout": ("rollout", {"status_stale"}, {"status_stale", "status_gen"}, None, "HN"),
}
DROPS = {"replica": {"drop_before_commit"}, "queue": {"drop_before_commit"}, "batch": set(), "rollout": set()}


def check_cell(fam, variant):
    pre, fn, fd, delay, cls = CELLS[fam]
    fx = fn if variant == "N" else fd
    if pre in NEW:
        g, drop = NEW[pre](fx), DROPS[fam]
    else:
        name = [n for n in MODELS if n.startswith(pre + " ")][0]
        m = MODELS[name]
        g, drop = build_for(name, m, fx, delay), m["drop"]
    res, keep = active_check(g, PROBES, evaluate=lambda h: evaluate(h, drop))
    c = res[cls]
    return {"model": pre, "fixes": sorted(fx), "delay": delay, "fault_class": cls, "diagnosable": c["diagnosable"],
            "k_obs": c["k_obs"], "policy_probes": keep}
