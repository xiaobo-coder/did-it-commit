"""Compare the filesystem write fault injection (results/fs-fi-006.jsonl) with the model predictions.
Usage: python3 -I lint-006/fs_fi/fs_fi_check.py lint-006/results/fs-fi-006.jsonl OUT.json"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from models6 import predict  # noqa: E402

rows = [json.loads(l) for l in open(sys.argv[1])]
meta = rows[0]
rows = [r for r in rows if "trial" in r]
CUT = {"committed_lost": "after_write", "dropped": "before_open", "partial": "after_truncate"}
inj_fail = sum(r["cut_at"] != CUT[r["history"]] for r in rows)
CODED = ("coded (pre-state differs)", {"remote": False, "retry": "silent", "read": "strong"})
DOWN = ("pre-state downgrade", {"remote": False, "retry": "silent", "read": "unattr"})


def ms(i):
    return {"size": i["size"], "modified_ms": i["modified_ns"] // 10**6} if "size" in i else i


KEYS = {"read": lambda r: [r["read_before"], r["read"]],
        "list": lambda r: r["list"],
        "retry": lambda r: [r["read_before"], r["retry"]],
        "file_info_ms": lambda r: [ms(r["info_before"]), ms(r["info"])],
        "file_info_ns": lambda r: [r["info_before"], r["info"]]}
out = {"meta": meta, "runs": len(rows), "trials": max(r["trial"] for r in rows), "injection_failures": inj_fail,
       "cells": [], "partial": {}}
for pre in ("absent", "other", "same"):
    rs = [r for r in rows if r["pre"] == pre]
    mname, feat = CODED if pre != "same" else DOWN
    for probe, key in KEYS.items():
        c = {json.dumps(key(r), sort_keys=True) for r in rs if r["history"] == "committed_lost"}
        if probe.startswith("file_info"):  # modified time differs per trial; compare whether it changed
            chg = lambda r: [r["info_before"] != r["info"]] if probe == "file_info_ns" else \
                [ms(r["info_before"]) != ms(r["info"])]
            c = {json.dumps(chg(r)) for r in rs if r["history"] == "committed_lost"}
            n = {json.dumps(chg(r)) for r in rs if r["history"] == "dropped"}
        else:
            n = {json.dumps(key(r), sort_keys=True) for r in rs if r["history"] == "dropped"}
        sep = not (c & n)
        row = {"pre": pre, "probe": probe, "observed_separates": sep, "committed": sorted(c), "dropped": sorted(n)}
        if probe in ("read", "retry", "list"):
            pr = predict(feat, "read" if probe in ("read", "list") else "retry")
            row.update({"model": mname, "predicted_separates": pr["separates"], "k_obs": pr["HC"]["k_obs"],
                        "model_witness": pr["HC"]["shared_observation"]})
            row["agree"] = sep == pr["separates"]
            if probe == "list":
                # list_directory shows names only: it is a strong read only if the file was absent before the call
                lf = {**feat, "read": "strong" if pre == "absent" else "unattr"}
                pl = predict(lf, "read")
                row.update({"model": "list_directory as the read (names only: strong iff the file was absent)",
                            "naive_coded_prediction": pr["separates"], "naive_agree": sep == pr["separates"],
                            "predicted_separates": pl["separates"], "k_obs": pl["HC"]["k_obs"],
                            "model_witness": pl["HC"]["shared_observation"]})
                row["agree"] = sep == pl["separates"]
        else:
            row.update({"model": "exploratory (outside the coded probe set; needs a get_file_info before the call)",
                        "agree": None})
        out["cells"].append(row)
    p = [r for r in rs if r["history"] == "partial"]
    out["partial"][pre] = {"read": sorted({json.dumps(r["read"]) for r in p}),
                           "distinct_from_committed_and_dropped": all(r["read"] != {"content": "v\n"} and
                                                                       r["read"] != r["read_before"] for r in p),
                           "after_retry": sorted({json.dumps(r["read_after_retry"]) for r in p})}
out["retry_final_content"] = sorted({json.dumps(r["read_after_retry"]) for r in rows})
min_gap = min((r["info"]["modified_ns"] - r["info_before"]["modified_ns"]) for r in rows
              if r["history"] == "committed_lost" and r["pre"] == "same")
out["same_prestate_min_mtime_gap_ms"] = min_gap / 1e6
scored = [c for c in out["cells"] if c["agree"] is not None]
out["scored"], out["agree"] = len(scored), sum(c["agree"] for c in scored)
out["naive_list_mismatches"] = [c["pre"] for c in out["cells"] if c["probe"] == "list" and not c["naive_agree"]]
Path(sys.argv[2]).write_text(json.dumps(out, indent=1))
for c in out["cells"]:
    print(f"{c['pre']:7s} {c['probe']:13s} pred={c.get('predicted_separates')} obs={c['observed_separates']} agree={c['agree']}")
print(json.dumps({k: v for k, v in out.items() if k != "cells"}, indent=1))
