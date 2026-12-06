"""Compare the redis SET fault injection (lint-005/redis-fi-005.jsonl) with the redis.set models in
lint-005/analyses-005.json. For each pre-state: does the MCP read (get, list) separate the committed history from
the dropped one, as the model under that pre-state predicts? Usage:
python3 -I lint-005/redis_fi_check.py lint-005/redis-fi-005.jsonl lint-005/analyses-005.json OUT.json"""
import json
import sys
from pathlib import Path

rows = [json.loads(l) for l in open(sys.argv[1])]
server = next(r["server"] for r in rows if "server" in r)
rows = [r for r in rows if "pre" in r]
model = json.load(open(sys.argv[2]))["redis_model"]
out = {"server": server.split(" sha=")[0], "trials": len({r["trial"] for r in rows}), "per_prestate": {}}
for pre in ("absent", "other", "same"):
    rs = [r for r in rows if r["pre"] == pre]
    view = {(r["trial"], r["history"]): (r["get"], r["list"]) for r in rs}  # what get and list show
    seps = {view[(t, "committed")] != view[(t, "dropped")] for t in {r["trial"] for r in rs}}
    assert len(seps) == 1, "trials disagree"
    sep = seps.pop()
    obs = {h: sorted({r["get"] for r in rs if r["history"] == h}) for h in ("committed", "dropped")}
    pred = model["coded"] if pre != "same" else model["prestate_unknown"]
    out["per_prestate"][pre] = {"read_separates": sep, "get": obs,
                                "model": "coded (pre-state known to differ)" if pre != "same"
                                else "pre-state downgraded",
                                "model_HC_diagnosable": pred["verdict"]["HC"]["diagnosable"],
                                "agree": sep == pred["verdict"]["HC"]["diagnosable"],
                                "retry_final_get": sorted({r["get_after_retry"] for r in rs}),
                                "server_counter_separates": len({r["set_counter_present"] for r in rs}) > 1}
out["all_agree"] = all(v["agree"] for v in out["per_prestate"].values())
Path(sys.argv[3]).write_text(json.dumps(out, indent=1))
print(json.dumps(out, indent=1))
