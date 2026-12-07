"""Adjudication and assumption records added after lint-003, used by lint-005/run5.py.

1. github.run_workflow: async "status_needs_id" -> "none". The first coding let the status lookup by run id be
   used after an ok reply. The wrapper discards the REST response body on success as well
   (pkg/github/actions.go lines 904 and 907, `_, resp, err =`; the ok reply at lines 920-928 carries no run id),
   so no run id ever reaches the agent and no status lookup by id is usable after any reply.
2. Pre-state. The read and retry templates assume that a commit changes the evidence they return.
   A pre-read can establish a differing old value. Even a known pre-state leaves a same-value write
   ambiguous when the read returns only the written value. The downgrades are read -> unattr and
   retry echo -> silent.
   Creates of a new, uniquely named object are not listed: if the name already existed, the call is rejected,
   and the task premise is that the name is new.
3. Revision 4 (2026-12-06, final check of revision 3): the attribution and pre-state marks are applied by one rule.
   Attribution (a) is marked when the call creates a new object (issue, comment, message, page, block, commit)
   that the read can find after a lost reply only by caller-supplied content that the server does not keep
   unique. Pre-state (p) is marked when the read shows the written content or value of a named target, so a
   commit is invisible if the target already held it. Both push_files rows create a commit and are read by
   content, so both get a and p. github.list_commits filters only by sha, author, path, since and until
   (pkg/github/repositories.go, ListCommits schema), not by message or an agent-chosen value, so a commit is
   matched by its message after a lost reply. supabase.deploy_edge_function: a redeploy creates a new version
   (tool description, edge-function-tools.ts:90; numeric version field, platform/types.ts:72), but a redeploy of
   unchanged files is visible only through the version number, which the agent can compare only if it read the
   version before the call; neither code nor documents settle this, so it is marked p.
4. Revision 5 (2026-12-07): the keyed payment's list lookup assumes that the listed object can be
   attributed to the original request after a lost reply. Include that assumption in the sensitivity analysis."""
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
    # revision 4
    "github.push_files": "get_file_contents is matched by content; if the branch already held that content, the "
                         "file read looks the same either way",
    "supabase.deploy_edge_function": "get_edge_function shows the files and a version number; a redeploy of "
                                     "unchanged files is visible only if the agent knows the version before the "
                                     "call (version increment assumed from the tool description, "
                                     "edge-function-tools.ts:90, and the version field, platform/types.ts:72)",
}
# These marks supplement the attribution record in lint-004/analyses.py.
ADDED_ATTRIBUTION = {
    "github.push_files": "list_commits filters only by sha, author, path, since and until, so after a lost reply "
                         "the commit is matched by its message (not kept unique); get_file_contents by content",
    "gitlab.push_files": "the only read, get_file_contents, matches the commit by file content (not kept unique); "
                         "no commit list",
    "api.stripe_create_keyed": "the list is read-after-write consistent; identifying this request's effect "
                               "after a lost reply assumes an attributable match, such as a unique client "
                               "reference (Stripe Search and Advanced Error Handling docs)",
}


def apply3(C):
    """In place, after lint-003's apply()."""
    for c in C:
        if c["id"] in REV3_ASYNC:
            c["async_"] = REV3_ASYNC[c["id"]][0]
            c["assume"] = c["assume"] + " [rev3: " + REV3_ASYNC[c["id"]][1] + "]"
    return C
