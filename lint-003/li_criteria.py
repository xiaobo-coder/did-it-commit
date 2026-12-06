"""Li's retry-transparency criteria (arXiv:2611.23307v1, Sections 2.3 and 3.5) applied by hand to the 37 rows.
Li's prototype and replication package are private (paper, Section 9), so nothing was run; this script encodes
the published admission rule and the per-row inputs, and compares the outcome with DidItCommit's verdicts.

Admission rule for one missing reply (Li, Section 3.5):
  1. retry-prefix stability: isolated idempotence A;A = A and ordered absorption A;B;A = A;B for a later
     operation B. If both hold -> ADMIT (a retry is safe).
  2. otherwise, if strong observable completion evidence exists -> AWAIT (wait for the old call, coalesce).
  3. otherwise -> UNKNOWN (ambiguity is reported).
Per-row inputs:
  isolated idempotence : the row's retry feature is "absorbed" or "echo" (same feature as our templates).
  ordered absorption   : fails only for last-writer-wins rows, where a delayed old attempt overwrites a later
                         update of the same object by the same server's tools (OVERWRITE below). Deletes are not
                         considered as successors.
  completion evidence  : strict reading (primary): "A timeout, cancellation request or failed connection is not
                         promoted to strong completion" (Li, Section 2.3), so after a timeout no row has it.
                         Lenient reading (sensitivity): a strong read or a status lookup by reference counts.
Li's checker has no class for a later failure of an accepted effect (our HN), so the comparison is per row.
Usage: python3 -I lint-003/li_criteria.py LINT003.json LINT003_INFLIGHT.json OUT.json"""
import json
import sys
from pathlib import Path

OVERWRITE = {"fs.write_file": "a later write_file to the same path",
             "redis.set": "a later set of the same key",
             "supabase.deploy_edge_function": "a later deploy of the same function name"}


def li(r, reading):
    iso = r["retry"] in ("echo", "silent")
    ordered = iso and r["id"] not in OVERWRITE
    if iso and ordered:
        return "admit"
    evidence = reading == "lenient" and (r["read"] == "strong" or r["async_"] == "status")
    return "await" if evidence else "unknown"


d = json.load(open(sys.argv[1])); e = {r["id"]: r for r in json.load(open(sys.argv[2]))["rows"]}
rows = []
for r in d["rows"]:
    ours = {"none": r["default"]["all"], "bounded": e[r["id"]]["bounded"]["all"],
            "unbounded": e[r["id"]]["unbounded"]["all"]}
    rows.append({"id": r["id"], "category": r["category"], "retry": r["retry"], "read": r["read"],
                 "async_": r["async_"], "li_strict": li(r, "strict"), "li_lenient": li(r, "lenient"),
                 "overwrite_successor": OVERWRITE.get(r["id"]), "ours": ours})
summ = {}
for reading in ("strict", "lenient"):
    for m in ("none", "bounded", "unbounded"):
        # a row differs when exactly one side flags it: Li UNKNOWN versus DidItCommit not diagnosable
        diff = [x["id"] for x in rows if (x[f"li_{reading}"] == "unknown") != (not x["ours"][m])]
        summ[f"{reading}_{m}"] = {"differ": len(diff), "rows": diff,
                                  "li_flag_ours_diag": [i for i in diff if next(x for x in rows if x["id"] == i)["ours"][m]],
                                  "ours_flag_li_admit": [i for i in diff if next(x for x in rows if x["id"] == i)[f"li_{reading}"] == "admit"]}
    summ[f"{reading}_counts"] = {v: sum(x[f"li_{reading}"] == v for x in rows) for v in ("admit", "await", "unknown")}
Path(sys.argv[3]).write_text(json.dumps({"summary": summ, "rows": rows}, indent=1))
print(json.dumps(summ, indent=1))
