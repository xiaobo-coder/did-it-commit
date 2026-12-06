"""Lint 003 (2026-12-05): the revised coding after the co-author review. lint-001/lint-002 (the first coding) and
the frozen checker are not modified; this script applies a documented list of revisions to the contract rows in
memory and reruns both lints on the revised rows.

Revisions (each with its evidence):
  1. notion.post_page: read lagged -> strong. The second coder found an id-free read that the first coding
     missed: GET /v1/blocks/{block_id}/children on the parent page (operation get-block-children in
     scripts/notion-openapi.json of the Notion MCP server) lists the new page as a child_page block with its
     title; a database parent is read by query-data-source (same file). Confirmed 2026-12-05 against the Notion
     API reference (developers.notion.com/reference/get-block-children and /reference/block: child_page has a
     title). The freshness of that read is not documented, so the row stays "assumed".
  2. sqlite.write_query and supabase.execute_sql: statement-dependent. These tools run arbitrary SQL, so the
     verdict depends on the statement, not the tool. They form a separate category and are not counted as
     non-diagnosable. Both readings are linted: an insert of an identifiable row (read strong, diagnosable)
     and an increment-style update under concurrent writers (read unattr, the first coding).

Usage: python3 -I lint-003/revise.py OUT_DEFAULT.json OUT_INFLIGHT.json"""
import contextlib
import io
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "diag")); sys.path.insert(0, str(HERE.parent / "lint-001"))
sys.path.insert(0, str(HERE.parent / "lint-002"))
import contracts  # noqa: E402

sys.path.insert(0, str(HERE))
from revisions import REVISED_READ, STATEMENT_DEPENDENT, apply  # noqa: E402

apply(contracts.C)
import lint  # noqa: E402
import lint2  # noqa: E402


def run(main, out):
    sys.argv = [sys.argv[0], out]
    with contextlib.redirect_stdout(io.StringIO()):
        main()
    return json.loads(Path(out).read_text())


out1, out2 = sys.argv[1], sys.argv[2]
d = run(lint.main, out1)
for r in d["rows"]:
    r["category"] = "statement_dependent" if r["id"] in STATEMENT_DEPENDENT else "tool"
    if r["id"] in STATEMENT_DEPENDENT:
        c = next(x for x in contracts.C if x["id"] == r["id"])
        r["statement_readings"] = {"insert_identifiable_row": lint.lint({**c, "read": "strong"}),
                                   "increment_concurrent_writers": lint.lint(c)}
d["revisions"] = {"read": {k: v[0] for k, v in REVISED_READ.items()}, "statement_dependent": sorted(STATEMENT_DEPENDENT)}
Path(out1).write_text(json.dumps(d, indent=1))
e = run(lint2.main, out2)
for r in e["rows"]:
    r["category"] = "statement_dependent" if r["id"] in STATEMENT_DEPENDENT else "tool"
Path(out2).write_text(json.dumps(e, indent=1))
tool = [r for r in d["rows"] if r["category"] == "tool"]
print(json.dumps({"rows": len(d["rows"]), "tool_rows": len(tool),
                  "non_diagnosable_tool_rows": [r["id"] for r in tool if not r["default"]["all"]],
                  "statement_dependent": {r["id"]: {k: v["all"] for k, v in r["statement_readings"].items()}
                                          for r in d["rows"] if r["category"] != "tool"}}, indent=1))
