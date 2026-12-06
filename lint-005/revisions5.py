"""Revision 3 of the coding (2026-12-05, external review 3). Applied on top of lint-003/revisions.py; imported by
lint-005/run5.py and paper/numbers.py. The frozen files (diag/checker.py, lint-001, lint-002, lint-003, lint-004)
are not modified.

1. github.run_workflow: async "status_needs_id" -> "none". The first coding let the status lookup by run id be
   used after an ok reply. The wrapper discards the REST response body on success as well
   (pkg/github/actions.go lines 904 and 907, `_, resp, err =`; the ok reply at lines 920-928 carries no run id),
   so no run id ever reaches the agent and no status lookup by id is usable after any reply.
2. Pre-state (new assumption feature). The read and retry templates assume that the call's effect changes what
   the read or the retry shows: the pre-state differs from the post-state, or the agent knows the pre-state (for
   example from a read before the call, with no concurrent writer). For the rows below the operation can commit
   without any visible change when the target already holds the written value or entity, so the coded verdict
   is conditional on that assumption. Downgrade (pre-state unknown): read -> unattr, retry echo -> silent.
   Creates of a new, uniquely named object are not listed: if the name already existed, the call is rejected,
   and the task premise is that the name is new."""
REV3_ASYNC = {"github.run_workflow": ("none", "the wrapper discards the REST response body on success too "
                                      "(actions.go:904,907 `_, resp, err =`); no run id reaches the agent, so "
                                      "no status lookup by id is usable after an ok reply either")}
PRESTATE = {
    "redis.set": "SET overwrites; get returns only the value (src/redis/src/index.ts:148-185); if the key already "
                 "holds the value, a committed and a dropped SET read the same",
    "fs.write_file": "write_file overwrites; read_text_file returns the same content if the file already held it",
    "memory.create_entities": "an entity that already exists is skipped (src/memory/index.ts:163-178); if it "
                              "existed before the call, read_graph and a retry's skip notice look the same "
                              "whether or not the call committed",
    "memory.add_observations": "duplicate observations are filtered (src/memory/index.ts:1263); if the "
                               "observation existed before the call, open_nodes and a retry's reply look the "
                               "same either way",
    "gitlab.push_files": "get_file_contents is matched by content; if the branch already held that content, the "
                         "read looks the same either way",
}


def apply3(C):
    """In place, after lint-003's apply()."""
    for c in C:
        if c["id"] in REV3_ASYNC:
            c["async_"] = REV3_ASYNC[c["id"]][0]
            c["assume"] = c["assume"] + " [rev3: " + REV3_ASYNC[c["id"]][1] + "]"
    return C
