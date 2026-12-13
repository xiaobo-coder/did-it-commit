"""Compare the queue fault injection with the models. Two agent-visible readings of LRANGE: presence of m
(a match-by-content read, as for posted messages) and the count of m (needs the read before the call).
Usage: python3 -I lint-006/kv_fi/kv_fi_check.py lint-006/results/kv-fi-006.jsonl OUT.json"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from models6 import predict  # noqa: E402

rows = [json.loads(l) for l in open(sys.argv[1])]
server = next(r["server"] for r in rows if "server" in r)
rows = [r for r in rows if "trial" in r]
cnt = lambda s: s.split().count("m")
VIEW = {"presence": lambda r: cnt(r["read"]) > 0, "count_delta": lambda r: cnt(r["read"]) - cnt(r["before"]),
        "retry_reply": lambda r: (r["before"], r["retry_reply"])}
# model features per (cell, reading); retry is 'none' (RPUSH has no key), so only reads are probes
FEAT = {("unique", "presence"): "strong", ("queued", "presence"): "unattr", ("concurrent", "presence"): "unattr",
        ("unique", "count_delta"): "strong", ("queued", "count_delta"): "strong", ("concurrent", "count_delta"): "unattr"}
out = {"server": server, "runs": len(rows), "cells": []}
for cell in ("unique", "queued", "concurrent"):
    rs = [r for r in rows if r["cell"] == cell]
    for v, f in VIEW.items():
        c = {json.dumps(f(r)) for r in rs if r["history"] == "committed_lost"}
        n = {json.dumps(f(r)) for r in rs if r["history"] == "dropped"}
        row = {"cell": cell, "reading": v, "observed_separates": not (c & n), "committed": sorted(c), "dropped": sorted(n)}
        if (cell, v) in FEAT:
            pr = predict({"remote": False, "retry": "none", "read": FEAT[(cell, v)]}, "read")
            row.update({"read_feature": FEAT[(cell, v)], "predicted_separates": pr["separates"],
                        "agree": pr["separates"] == row["observed_separates"]})
        else:
            row.update({"note": "retry none: re-issuing repeats the effect; the reply (new length) is not a probe "
                                "in the model", "agree": None})
        out["cells"].append(row)
sc = [c for c in out["cells"] if c["agree"] is not None]
out["scored"], out["agree"] = len(sc), sum(c["agree"] for c in sc)
Path(sys.argv[2]).write_text(json.dumps(out, indent=1))
for c in out["cells"]:
    print(c["cell"], c["reading"], c.get("predicted_separates"), c["observed_separates"], c["agree"])
print(server, out["scored"], out["agree"])
