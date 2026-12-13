"""Compare the PostgreSQL fault injection (results/pg-fi-006.jsonl) with the model predictions (models6.py).
Usage: python3 -I lint-006/pg_fi/pg_fi_check.py lint-006/results/pg-fi-006.jsonl OUT.json"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from models6 import predict  # noqa: E402

rows = [json.loads(l) for l in open(sys.argv[1])]
server = next(r["server"] for r in rows if "server" in r)
rows = [r for r in rows if "cell" in r]
R = True  # supabase.execute_sql is remote (error branch)
MODELS = {  # (cell, pre) -> {probe: (model name, features)}
    ("P1_insert_key", "absent"): {"read": ("coded insert_identifiable_row", {"remote": R, "retry": "none", "read": "strong"}),
                                  "retry": ("insert, primary key (retry echo)", {"remote": R, "retry": "echo", "read": "strong"})},
    ("P2_insert_nothing", "absent"): {"read": ("insert on conflict do nothing", {"remote": R, "retry": "echo", "read": "strong"}),
                                      "retry": ("insert on conflict do nothing", {"remote": R, "retry": "echo", "read": "strong"})},
    ("P4_increment", "absent"): {"read": ("coded increment_concurrent_writers", {"remote": R, "retry": "none", "read": "unattr"}),
                                 "retry": ("coded increment_concurrent_writers", {"remote": R, "retry": "none", "read": "unattr"})},
    ("P5_increment_solo", "absent"): {"read": ("increment, single writer", {"remote": R, "retry": "none", "read": "strong"}),
                                      "retry": ("increment, single writer", {"remote": R, "retry": "none", "read": "strong"})},
    ("P6_increment_keyed", "absent"): {"read": ("increment + key_echo fix", {"remote": R, "retry": "echo", "read": "unattr"}),
                                       "retry": ("increment + key_echo fix", {"remote": R, "retry": "echo", "read": "unattr"})},
}
for pre in ("absent", "other"):
    MODELS[("P3_upsert", pre)] = {p: ("upsert, pre-state differs (coded)", {"remote": R, "retry": "silent", "read": "strong"})
                                  for p in ("read", "retry")}
MODELS[("P3_upsert", "same")] = {p: ("upsert, pre-state downgrade", {"remote": R, "retry": "silent", "read": "unattr"})
                                 for p in ("read", "retry")}
EXPECT_REPLY = {"committed_lost": "timeout", "dropped": "timeout", "committed_err": "error", "failed_err": "error"}


def ans(r, probe):
    return json.dumps([r["read_before"], r[probe]], sort_keys=True)


out = {"server": server, "trials_per_history": max(r["trial"] for r in rows), "runs": len(rows),
       "injection_failures": sum(not r["injection_ok"] for r in rows),
       "reply_mismatch": sum(EXPECT_REPLY[r["history"]] != r["reply"] for r in rows), "cells": []}
for (cell, pre), probes in MODELS.items():
    rs = [r for r in rows if r["cell"] == cell and r["pre"] == pre and r["injection_ok"]]
    for probe, (mname, feat) in probes.items():
        pr = predict(feat, probe)
        row = {"cell": cell, "pre": pre, "probe": probe, "model": mname, "features": feat, "runs": len(rs)}
        per_reply, witness = {}, None
        for rep in ("timeout", "error"):
            c = {ans(r, probe) for r in rs if r["reply"] == rep and r["ground_truth_committed"]}
            n = {ans(r, probe) for r in rs if r["reply"] == rep and not r["ground_truth_committed"]}
            per_reply[rep] = {"committed_answers": sorted(c), "not_committed_answers": sorted(n), "disjoint": not (c & n)}
            if c & n and witness is None:
                witness = {"reply": rep, "shared_answer": sorted(c & n)[0]}
        sep = all(v["disjoint"] for v in per_reply.values())
        row.update({"observed_separates": sep, "observed": per_reply, "observed_witness": witness,
                    "observed_steps_after_fault": 3 if sep else None})
        if pr["available"]:
            row.update({"predicted_separates": pr["separates"], "k_obs": pr["HC"]["k_obs"],
                        "model_witness": pr["HC"]["shared_observation"], "agree": sep == pr["separates"]})
        else:
            row.update({"predicted_separates": None, "note": "not a probe in the model (retry none: re-issuing "
                        "repeats the effect)", "agree": None,
                        "duplicate_effect": sorted({json.dumps(r["read_after_retry"]) for r in rs
                                                    if r["ground_truth_committed"]})})
        out["cells"].append(row)
scored = [c for c in out["cells"] if c["agree"] is not None]
out["scored_cells"] = len(scored)
out["agree"] = sum(c["agree"] for c in scored)
Path(sys.argv[2]).write_text(json.dumps(out, indent=1))
print(json.dumps({k: v for k, v in out.items() if k != "cells"}, indent=1))
for c in out["cells"]:
    print(f"{c['cell']:20s} {c['pre']:7s} {c['probe']:6s} pred={c['predicted_separates']} obs={c['observed_separates']} "
          f"agree={c['agree']} k_obs={c.get('k_obs')} wit={c['observed_witness']}")
