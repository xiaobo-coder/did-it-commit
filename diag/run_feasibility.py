"""Run the checker over all workflow models; write ../results-001.json and print a summary.

For each model: default configuration -> per-fault diagnosability (HC, HN) and the two-sided check
(DROP: can the agent certify that nothing committed, so a retry is safe?), under the best static
probe policy (active diagnosis over which probe tools the agent uses). Then the exact minimum set
of added observations (named fixes) that makes every class diagnosable, and the minimum set of
hidden internal events that would have to be echoed (generic sensor selection).
"""
import itertools
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from checker import active_check, check_all, minimal_sensors, with_delay  # noqa: E402
from workflows import MODELS, W12_LOG_LABELS  # noqa: E402

PROBE_LABELS = {"read", "status", "retry_same_key", "get_recent_transactions", "ls_remote", "select",
                "txid_status", "select_marker", "list_sent", "event_status", "ledger_read", "outbox_status",
                "get_operation", "get_resource", "read_local", "fsync", "read_remote", "count", "readback",
                "lagged_readback", "cancel", "head", "query_by_step_id", "list_sent", "get_recent_transactions"}


def base_name(e):
    return e[1] if isinstance(e, tuple) and e and e[0] == "plant" else e


def evaluate(g, drop):
    res = check_all(g)
    out = {c: {k: v[k] for k in ("diagnosable", "k", "k_obs", "witness")} for c, v in res["per_fault"].items()}
    drops = {e for e in g.obs if base_name(e) in drop}
    if drops:
        h = g.copy(); h.fault = {e: "DROP" for e in drops}
        r = check_all(h, ["DROP"])["per_fault"]["DROP"]
        out["DROP"] = {k: r[k] for k in ("diagnosable", "k", "k_obs", "witness")}
    out["all"] = all(v["diagnosable"] for k, v in out.items() if k != "all")
    out["n_bad"] = sum(1 for k, v in out.items() if isinstance(v, dict) and not v["diagnosable"])
    out["max_k"] = max([v["k"] or 0 for k, v in out.items() if isinstance(v, dict)] or [0])
    return out


def best(g, drop):
    res, keep = active_check(g, PROBE_LABELS, evaluate=lambda h: evaluate(h, drop))
    res["policy_probes"] = keep
    return res


def fmt(o):
    cells = []
    for c in ("HC", "HN", "DROP"):
        if c in o:
            v = o[c]
            cells.append(f"{c}:" + (f"yes(k={v['k']},k_obs={v['k_obs']})" if v["diagnosable"] else "NO"))
    return " ".join(cells) + f" policy={o.get('policy_probes')}"


def build_for(name, m, fixset, delay=None):
    g = m["build"](fixset)
    if delay:
        d, mode = delay
        g = with_delay(g, d, mode, delayed_labels=W12_LOG_LABELS)
    return g


DEFAULT_DELAY = {"W12": (2, "reorder")}  # stated assumption: audit-log entries delayed, unordered


def main():
    rows = []
    for name, m in MODELS.items():
        tag = name.split()[0]
        delay = DEFAULT_DELAY.get(tag)
        D = m["default"]
        base = best(build_for(name, m, D, delay), m["drop"])
        cands = [f for f in m["fixes"] if f not in D]
        fixes = []
        for r in range(0, len(cands) + 1):
            sols = []
            for S in itertools.combinations(cands, r):
                o = best(build_for(name, m, D | set(S), delay), m["drop"])
                if o["all"]:
                    sols.append({"fix": sorted(S), "result": o})
            if sols:
                fixes = sols; break
        singles = {f: best(build_for(name, m, D | {f}, delay), m["drop"]) for f in cands}
        g = build_for(name, m, D, None)
        hidden = sorted(e for e, lab in g.obs.items() if lab is None and e not in g.fault)
        ksz, sens = minimal_sensors(g, hidden, max_size=2)
        rows.append({"model": name, "family": m["family"], "default": sorted(D), "delay": delay,
                     "assume": m["assume"], "default_result": base,
                     "min_fix_size": len(fixes[0]["fix"]) if fixes else None, "min_fixes": fixes,
                     "single_fixes": singles, "min_sensor_size_no_policy": ksz,
                     "min_sensors_no_policy": [sorted(s) for s in sens][:6]})
        print(f"{name}  delay={delay}\n  default {sorted(D)}: {fmt(base)}")
        print("  min fix:", [(f['fix'], fmt(f['result'])) for f in fixes] if fixes else "none")
        print("  singles:", {f: fmt(o) for f, o in singles.items()})
        if not base["all"] and base.get("HC") and not base["HC"]["diagnosable"]:
            print("  HC witness obs:", base["HC"]["witness"]["shared_observation"])
    w12 = [n for n in MODELS if n.startswith("W12")][0]
    m = MODELS[w12]
    sweep = []
    for fixset in (set(), {"log_seq"}, {"head_readback"}):
        for d, mode in ((0, "fifo"), (1, "fifo"), (2, "fifo"), (2, "reorder"), (3, "reorder")):
            o = best(build_for(w12, m, m["default"] | fixset, (d, mode) if d else None), m["drop"])
            sweep.append({"fixes": sorted(fixset), "d": d, "mode": mode if d else "none", "result": o})
            print(f"  W12 sweep fixes={sorted(fixset)} d={d} {mode if d else 'none'}: {fmt(o)}")
    out = Path(__file__).resolve().parent.parent / "results-001.json"
    out.write_text(json.dumps({"rows": rows, "w12_delay_sweep": sweep}, indent=1, default=str))
    print("wrote", out)


if __name__ == "__main__":
    main()
