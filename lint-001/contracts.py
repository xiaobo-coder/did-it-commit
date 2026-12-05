"""Real tool contracts (2026-12-04), read-only from public sources; no third-party code was run.
Sources: read-only shallow clones of the repositories in SOURCES (URL, commit, license; not redistributed)
and public API docs (DOCS). One coder (the assistant); assumptions are stated per row; 'basis' says how each
behavior was established: 'source' (read in the server code or tool schema), 'doc' (vendor API docs, URL in
DOCS), 'assumed' (not documented; re-verify).

Contract fields (the agent-visible view, with only the tools the same server exposes):
  remote   : HTTP API behind the tool (adds the 5xx-after-commit branch); local servers can still lose the
             response (client timeout) but have no 5xx branch.
  retry    : 'none'   - re-issuing the call performs the effect again (no key, no duplicate check)
             'silent' - re-issuing is absorbed (overwrite, set, dedup key) and returns the same ok either way
             'echo'   - re-issuing is absorbed and the reply differs if the first call had committed
                        (replay flag, "already exists" / sha conflict / "skipped" notice)
  read     : 'strong' - a read tool on the same server shows the effect immediately and can identify it
                        without the lost response (by name, path, content or client reference)
             'lagged' - only an eventually consistent read exists (search index)
             'unattr' - a read exists but cannot attribute the effect to this call (shared counters,
                        runs triggered by others)
             'none'   - the server exposes no read for this effect
  async    : None, or the later-outcome contract: 'status' (a status read by reference reveals success or
             failure), 'status_needs_id' (status needs the id from the possibly lost response), 'none'
  cached_5xx: keyed retries replay a cached 5xx (so a retry cannot tell a committed 5xx from a failed one)
"""

SOURCES = {
    "mcp-ref": ("https://github.com/modelcontextprotocol/servers", "b502fd9fc711de7285977396db3b8a732d1c9f64",
                "MIT (transitioning; see LICENSE)"),
    "mcp-archived": ("https://github.com/modelcontextprotocol/servers-archived",
                     "9be4674d1ddf8c469e6461a27a337eeb65f76c2e", "MIT"),
    "github-mcp": ("https://github.com/github/github-mcp-server", "ded51aa89719d1b33ff6055516adc8d4ae5ab910", "MIT"),
    "resend-mcp": ("https://github.com/resend/mcp-send-email", "862dab75e5b7e0754e05e4800e51b55762bd0b70", "MIT"),
    "supabase-mcp": ("https://github.com/supabase-community/supabase-mcp", "6a35d3fb8f52df30c4a8b0eb7d254324dbd89485",
                     "Apache-2.0"),
    "cloudflare-mcp": ("https://github.com/cloudflare/mcp-server-cloudflare", "a21972e219289337731a066befb5c66886b9ce7b",
                       "Apache-2.0"),
    "notion-mcp": ("https://github.com/makenotion/notion-mcp-server", "cf16e5c20bfbfb98ecec1227f210ef0ae3abebe5", "MIT"),
    "twilio-mcp": ("https://github.com/twilio-labs/mcp", "64c0f059d3cdc8f0e6fd796a1f76d872f78a1c2c", "MIT"),
    "stripe-final": ("https://github.com/stripe/ai (branch ai-packages-final)", "a3196df9925589ec7dd96c90692d13ea1c453cae",
                     "MIT; tools are served remotely, schemas not in source"),
}
DOCS = {
    "stripe-idem": "https://docs.stripe.com/error-low-level (Idempotent-Replayed: true; cached 500 replay; read 2026-12-04)",
    "stripe-search": "https://docs.stripe.com/search (not for read-after-write; list APIs are; read 2026-12-04)",
    "resend-idem": "https://resend.com/docs/dashboard/emails/idempotency-keys (same response, no replay flag documented; 24 h)",
    "slack-reactions": "https://docs.slack.dev/reference/methods/reactions.add (already_reacted; read 2026-12-04)",
    "cf-kv": "https://developers.cloudflare.com/api/resources/kv/subresources/namespaces/methods/create/ (400 on "
             "duplicate title; read 2026-12-04)",
    "twilio-msg": "https://www.twilio.com/docs/messaging/api/message-resource (no idempotency key documented; status "
                  "enum includes queued/sent/delivered/failed/undelivered; read 2026-12-04)",
    "gitlab-mr": "https://docs.gitlab.com/api/merge_requests/ (Create MR section does not document duplicate-branch "
                 "behavior; read 2026-12-04, stays assumed)",
    "gh-dispatch": "https://docs.github.com/en/rest/actions/workflows#create-a-workflow-dispatch-event "
                   "(response includes workflow_run_id; read 2026-12-04)",
}

C = []


def add(cid, src, tool, effect, basis, assume, remote=True, retry="none", read="strong", async_=None,
        cached_5xx=False, where=""):
    C.append(dict(id=cid, source=src, tool=tool, effect=effect, basis=basis, assume=assume, remote=remote,
                  retry=retry, read=read, async_=async_, cached_5xx=cached_5xx, where=where))


# --- reference servers (local) ----------------------------------------------------------------------------
add("fs.write_file", "mcp-ref", "write_file", "create or overwrite a file", "source",
    "overwrite is idempotent; read_text_file reads the same filesystem", remote=False, retry="silent",
    where="src/filesystem/server.ts")
add("fs.edit_file", "mcp-ref", "edit_file", "replace text in a file", "source",
    "a repeated edit fails because oldText is no longer present (distinguishable)", remote=False, retry="echo",
    where="src/filesystem/server.ts")
add("fs.move_file", "mcp-ref", "move_file", "move/rename a file", "source",
    "a repeated move fails (source missing / destination exists); list_directory reads the result",
    remote=False, retry="echo", where="src/filesystem/server.ts")
add("git.commit", "mcp-ref", "git_commit", "record a commit", "source",
    "git_log shows the commit; a repeated commit with nothing staged fails", remote=False, retry="echo",
    where="src/git (README, server)")
add("git.create_branch", "mcp-ref", "git_create_branch", "create a branch", "source",
    "repeat fails with 'already exists'; git_branch lists branches", remote=False, retry="echo",
    where="src/git")
add("memory.create_entities", "mcp-ref", "create_entities", "add entities to a knowledge graph", "source",
    "existing names are skipped and reported in a notice (skippedEntitiesNotice); read_graph reads the graph",
    remote=False, retry="echo", where="src/memory/index.ts:163-174")
add("memory.add_observations", "mcp-ref", "add_observations", "append observations", "source",
    "duplicates are filtered (observations.includes), reply lists only added ones; open_nodes reads",
    remote=False, retry="echo", where="src/memory/index.ts:1250-1263")
add("redis.set", "mcp-archived", "set", "set a key", "source", "SET overwrites; get reads", remote=False,
    retry="silent", where="src/redis/src/index.ts")
add("sqlite.write_query", "mcp-archived", "write_query", "INSERT/UPDATE/DELETE", "source",
    "statement-dependent; modeled for an increment-style UPDATE with concurrent writers (read_query cannot "
    "attribute the change), the W4 pattern", remote=False, retry="none", read="unattr", where="src/sqlite")
# --- archived reference servers (remote APIs) ---------------------------------------------------------------
add("slack.post_message", "mcp-archived", "slack_post_message", "post a channel message", "source+assumed",
    "chat.postMessage has no client idempotency key (assumed; re-verify); slack_get_channel_history shows the "
    "message and it can be matched by text (unique-text assumption)", retry="none", read="strong",
    where="src/slack/index.ts:272")
add("slack.reply_to_thread", "mcp-archived", "slack_reply_to_thread", "post a thread reply", "source+assumed",
    "as post_message; slack_get_thread_replies reads the thread", retry="none", read="strong",
    where="src/slack/index.ts:289")
add("slack.add_reaction", "mcp-archived", "slack_add_reaction", "add an emoji reaction", "source+doc",
    "a repeated reactions.add returns already_reacted ('The specified item already has the user/reaction "
    "combination', DOCS slack-reactions, confirmed 2026-12-04); no reaction read tool",
    retry="echo", read="none", where="src/slack/index.ts:307")
add("gitlab.create_issue", "mcp-archived", "create_issue", "open an issue", "source",
    "the server exposes no issue read or list tool (tool list: create_branch, create_issue, create_merge_request, "
    "create_or_update_file, create_repository, fork_repository, get_file_contents, push_files, "
    "search_repositories); no idempotency key", retry="none", read="none", where="src/gitlab/index.ts")
add("gitlab.create_merge_request", "mcp-archived", "create_merge_request", "open a merge request", "source+assumed",
    "a second MR for the same source branch is rejected with 409 (assumed from API docs; re-verify); no MR read tool",
    retry="echo", read="none", where="src/gitlab/index.ts")
add("gitlab.push_files", "mcp-archived", "push_files", "commit files", "source",
    "get_file_contents reads the file at the branch head (content match)", retry="none", read="strong",
    where="src/gitlab/index.ts")
# --- GitHub MCP server -------------------------------------------------------------------------------------
add("github.create_issue", "github-mcp", "create_issue", "open an issue", "source",
    "no idempotency key (annotation idempotentHint false); list_issues reads issues and can match the title "
    "(unique-title assumption); search_issues is index-based", retry="none", read="strong",
    where="pkg/github/__toolsnaps__/create_issue.snap")
add("github.add_issue_comment", "github-mcp", "add_issue_comment", "comment on an issue", "source",
    "no key; issue_read get_comments lists comments (unique-body assumption)", retry="none", read="strong",
    where="pkg/github/__toolsnaps__/add_issue_comment.snap")
add("github.create_pull_request", "github-mcp", "create_pull_request", "open a PR", "source+doc",
    "a second PR for the same head/base is rejected (422 'A pull request already exists'); list_pull_requests reads",
    retry="echo", read="strong", where="pkg/github/__toolsnaps__/create_pull_request.snap")
add("github.create_or_update_file", "github-mcp", "create_or_update_file", "commit one file", "source",
    "update requires the blob sha, so a repeated update conflicts; get_file_contents reads", retry="echo",
    read="strong", where="pkg/github/__toolsnaps__/create_or_update_file.snap")
add("github.push_files", "github-mcp", "push_files", "commit several files", "source",
    "a repeat creates another commit; get_file_contents / list_commits read the branch", retry="none",
    read="strong", where="pkg/github/__toolsnaps__/push_files.snap")
add("github.create_branch", "github-mcp", "create_branch", "create a branch", "source+doc",
    "repeat fails with 'Reference already exists'; list_branches reads", retry="echo", read="strong",
    where="pkg/github/__toolsnaps__/create_branch.snap")
add("github.merge_pull_request", "github-mcp", "merge_pull_request", "merge a PR", "source+doc",
    "a repeated merge is rejected (already merged); pull_request_read shows merged state", retry="echo",
    read="strong", where="pkg/github/__toolsnaps__/merge_pull_request.snap")
add("github.create_repository", "github-mcp", "create_repository", "create a repository", "source+doc",
    "repeat fails with 'name already exists'", retry="echo", read="strong",
    where="pkg/github/__toolsnaps__/create_repository.snap")
add("github.run_workflow", "github-mcp", "actions_run_trigger(run_workflow)", "dispatch a workflow run",
    "source+doc", "the tool returns only 'Workflow run has been queued' and the status code; the REST response's "
    "workflow_run_id is discarded (actions.go:904-921, `_, resp, err =`). actions_list lists runs but cannot tell "
    "this run from runs others dispatched on the same ref. The run can fail later.", retry="none", read="unattr",
    async_="status_needs_id", where="pkg/github/actions.go:893-921")
# --- vendor servers ----------------------------------------------------------------------------------------
add("resend.send_email_key", "resend-mcp", "send-email (with idempotencyKey)", "send an email", "source+doc",
    "same key -> same response, no replay flag documented (24 h); delivery is asynchronous; get-email(id) shows "
    "the last event; list-emails shows To/Subject/Status", retry="silent", read="strong", async_="status",
    where="src/tools/emails.ts:154-160,753-756")
add("resend.send_email_nokey", "resend-mcp", "send-email (no key)", "send an email", "source",
    "idempotencyKey is optional; without it a retry sends again; list-emails lists sent emails with To, Subject "
    "and Status (last_event), so status is readable without the lost id", retry="none", read="strong",
    async_="status", where="src/tools/emails.ts:822")
add("supabase.apply_migration", "supabase-mcp", "apply_migration", "apply a schema migration", "source+assumed",
    "list_migrations reads applied migrations by name; repeat behavior assumed to re-run (no key)", retry="none",
    read="strong", where="packages/mcp-server-supabase/src/tools")
add("supabase.execute_sql", "supabase-mcp", "execute_sql", "run SQL (DML)", "source+assumed",
    "statement-dependent; modeled for an increment-style UPDATE with concurrent writers (W4 pattern)",
    retry="none", read="unattr", where="packages/mcp-server-supabase/src/tools")
add("supabase.create_branch", "supabase-mcp", "create_branch", "create a dev branch (async)", "source",
    "list_branches 'returns branch details including status which you can use to check when operations ... "
    "complete'; branch name identifies it", retry="none", read="strong", async_="status",
    where="packages/mcp-server-supabase/src/tools/branching-tools.ts:112-127")
add("supabase.deploy_edge_function", "supabase-mcp", "deploy_edge_function", "deploy a function", "source",
    "deploy by name is an upsert (new version); get_edge_function reads", retry="silent", read="strong",
    where="packages/mcp-server-supabase/src/tools/edge-function-tools.ts")
add("cloudflare.kv_namespace_create", "cloudflare-mcp", "kv_namespace_create", "create a KV namespace",
    "source+doc", "a repeat is rejected: 'Returns 400 if the account already owns a namespace with that title' "
    "(DOCS cf-kv, confirmed 2026-12-04); kv_namespaces_list reads", retry="echo", read="strong", where="apps/workers-bindings")
add("cloudflare.r2_bucket_create", "cloudflare-mcp", "r2_bucket_create", "create an R2 bucket", "source+assumed",
    "bucket names are unique, repeat rejected (assumed); r2_buckets_list reads", retry="echo", read="strong",
    where="apps/workers-bindings")
add("notion.post_page", "notion-mcp", "API-post-page", "create a page", "source+assumed",
    "no idempotency key in the API; the only id-free read is search, whose freshness is not documented "
    "(modeled as lagged; re-verify)", retry="none", read="lagged", where="scripts/notion-openapi.json")
add("notion.append_blocks", "notion-mcp", "API-patch-block-children", "append blocks to a page", "source+assumed",
    "no key; API-get-block-children reads the page's blocks (content match)", retry="none", read="strong",
    where="scripts/notion-openapi.json")
add("twilio.create_message", "twilio-mcp", "messages create (OpenAPI tool)", "send an SMS", "source+assumed",
    "no client idempotency key is documented for Messages (DOCS twilio-msg); list messages by To/date can match the "
    "body (assumed); "
    "delivery is asynchronous and the message status shows delivered/failed", retry="none", read="strong",
    async_="status", where="packages/mcp (OpenAPI-generated)")
# --- API-documented patterns (not a specific MCP tool) ---------------------------------------------------
add("api.stripe_create_keyed", "stripe-final", "POST create with Idempotency-Key (API v1)", "create a payment",
    "doc", "replays carry Idempotent-Replayed: true; a cached 500 is replayed to retries with the same key; list "
    "APIs are read-after-write consistent", retry="echo", read="strong", cached_5xx=True, where="DOCS stripe-idem")
add("api.stripe_create_search_only", "stripe-final", "POST create (no key), reconcile by search",
    "create a payment", "doc", "a bare create tool without a key whose only id-free lookup is metadata search "
    "(not read-after-write)", retry="none", read="lagged", where="DOCS stripe-search")
