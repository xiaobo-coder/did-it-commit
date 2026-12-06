"""Revisions of the first coding (2026-12-05); see revise.py for the evidence. Imported by revise.py and
paper/numbers.py. apply(C) changes the contract rows in place."""
REVISED_READ = {"notion.post_page": ("strong", "source+doc+assumed",
                                     "no idempotency key; get-block-children of the parent page lists the new page "
                                     "as a child_page block with its title (query-data-source for a database "
                                     "parent); freshness not documented (assumed strong; re-verify)")}
STATEMENT_DEPENDENT = {"sqlite.write_query", "supabase.execute_sql"}

def apply(C):
    """In place: lint.py and lint2.py import the same list object."""
    for c in C:
        if c["id"] in REVISED_READ:
            c["read"], c["basis"], c["assume"] = REVISED_READ[c["id"]]
    return C

