"""Post-hoc reanalysis (after the source trace in experiment D): the agent-visible reply of a SQL tool depends on
the server. sqlite.write_query returns the affected-row count ([{"affected_rows": n}], server.py:153-155);
supabase.execute_sql returns only the result rows (response.data of POST /v1/projects/{ref}/database/query,
api-platform.ts:209-233), so an INSERT or UPDATE without RETURNING returns [] whatever it did. This script
recomputes the retry-probe separation of results/pg-fi-006.jsonl under both views and the model feature each
view implies (echo if the reply can differ, silent otherwise).
Usage: python3 -I lint-006/pg_fi/pg_fi_views.py lint-006/results/pg-fi-006.jsonl OUT.json"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from models6 import predict  # noqa: E402

rows = [json.loads(l) for l in open(sys.argv[1]) if '"cell"' in l]


def affected(v):  # sqlite-like: affected-row count or the error
    if "error" in v:
        return {"error": v["error"]}
    t = v["tags"][-1].split()
    return {"affected_rows": int(t[-1])}


def rows_only(v):  # supabase-like: result rows or the error
    return {"error": v["error"]} if "error" in v else {"rows": v["rows"]}


VIEWS = {"affected_rows (sqlite.write_query)": affected, "rows_only (supabase.execute_sql)": rows_only}
out = []
for cell in sorted({r["cell"] for r in rows}):
    for pre in sorted({r["pre"] for r in rows if r["cell"] == cell}):
        rs = [r for r in rows if r["cell"] == cell and r["pre"] == pre]
        for vname, f in VIEWS.items():
            sep = True
            for rep in ("timeout", "error"):
                c = {json.dumps([r["read_before"], f(r["retry"])]) for r in rs if r["reply"] == rep and r["ground_truth_committed"]}
                n = {json.dumps([r["read_before"], f(r["retry"])]) for r in rs if r["reply"] == rep and not r["ground_truth_committed"]}
                sep = sep and not (c & n)
            feature = "echo" if sep else "silent"
            if cell.startswith(("P4", "P5")):
                feature = "none (repeats the effect)"
            row = {"cell": cell, "pre": pre, "view": vname, "retry_reply_separates": sep, "implied_retry_feature": feature,
                   "retry_replies": sorted({json.dumps(f(r["retry"])) for r in rs})}
            if feature in ("echo", "silent"):
                pr = predict({"remote": True, "retry": feature, "read": "none"}, "retry")
                row["model_with_implied_feature_separates"] = pr["separates"]
                row["agree"] = pr["separates"] == sep
            out.append(row)
Path(sys.argv[2]).write_text(json.dumps(out, indent=1))
for r in out:
    print(f"{r['cell']:20s} {r['pre']:7s} {r['view'][:14]:14s} sep={r['retry_reply_separates']} feat={r['implied_retry_feature']} "
          f"agree={r.get('agree')} {r['retry_replies'][:3]}")
