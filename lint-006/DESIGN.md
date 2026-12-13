# lint-006 design (pre-declared 2026-12-09, frozen by sha256 before any run)

Purpose: validation experiments for the revised paper on DidItCommit. Frozen code (diag/checker.py,
diag/finalstate.py, diag/workflows.py, diag/run_feasibility.py, lint-001 ... lint-005) is imported, never
modified, and no earlier result file is rewritten. All new code is in lint-006/ (and new tests in diag/),
outputs in lint-006/results/, LaTeX in lint-006/tex/. No downloads, no model or API calls, no GitHub.
Containers: local images only, --network none (Postgres and its client share a Unix socket through a
throwaway named volume instead of a network), one or two containers at a time, removed afterwards.
Python on the host: /usr/bin/python3 -I (3.9.6, as for paper/runtime.py).

Order: A (fault injection) -> B (independent verifier cross-check) -> C (scalability) -> D (source traces),
as time allows. Each experiment's code is hashed into lint-006/FREEZE-SHA256SUMS-<X> before its run.

## Shared: model predictions

Predictions come only from the frozen templates: lint-001/lint.py `build(c)` on a feature dict
(remote, retry, read, async_, cached_5xx) and the frozen checker. For a fault-injection cell with probe
P in {read, retry} the prediction is the verdict of HC and DROP under the static probe set {P}
(checker.disable_labels of all other probe labels, run_feasibility.evaluate), plus k_obs and, if not
diagnosable, the witness's shared observation. "Observed distinguishable" for a probe P means: for every
first reply r (timeout, and err_5xx for remote cells), the multiset of agent-visible answers to P after a
committed history and after a not-committed history with reply r are disjoint over all trials. A cell
agrees if (predicted HC and DROP diagnosable) == (observed distinguishable). For a non-diagnosable
prediction we also check that the observed histories realize the witness: some committed and some
not-committed trial show the same agent-visible sequence (call, reply, probe, answer).
Injected ground truth is verified on every trial by a direct server-side read that the agent does not see;
a trial whose ground truth does not match the intended history is counted as an injection failure and
excluded (reported).

## A1. PostgreSQL (configuration supabase.execute_sql, Postgres-backed; remote, so with an error branch)

Setup: postgres:16 (local image), --network none, Unix socket shared with a python:3.12-slim client
container (--network none) through a named volume; the image's default local trust rule; no password.
Client: a stdlib wire-protocol client (simple query protocol). Fault injection: a stdlib proxy on a second
Unix socket in the client container, between the agent client and the server. Histories of the agent's
call (one statement, autocommit):
  committed_lost : the proxy forwards the query, reads the full server reply, discards it and closes the
                   agent's connection -> agent sees timeout (HC event)
  dropped        : the proxy reads the query, does not forward it, closes the connection -> timeout
  committed_err  : forwards, reads the reply, sends the agent a synthesized ErrorResponse (SQLSTATE 08006)
                   -> agent sees err_5xx (HC event, the commit_then_5xx branch)
  failed_err     : does not forward, sends the same ErrorResponse -> err_5xx (fail_5xx, DROP event)
Probes go through the proxy in pass mode. Trials: 10 per cell x history (x pre-state x concurrency).
Cells (statement readings) and their feature dicts (remote = True):
  P1 insert_key      INSERT INTO t(id, v) VALUES (key, v); id is the agent-chosen primary key.
                     read = SELECT v FROM t WHERE id = key (strong). Plain retry: the same INSERT
                     (duplicate-key error if committed, so the reply differs: retry echo).
                     model: {retry: echo, read: strong}; also the paper's coded reading
                     insert_identifiable_row {retry: none, read: strong} for the read probe.
  P2 insert_nothing  INSERT ... ON CONFLICT (id) DO NOTHING; retry reply INSERT 0 0 vs INSERT 0 1 (echo).
                     model {retry: echo, read: strong}.
  P3 upsert          INSERT ... ON CONFLICT (id) DO UPDATE SET v = EXCLUDED.v; pre-state of row key:
                     absent, other value w, same value v. retry reply INSERT 0 1 either way (silent).
                     model: absent/other -> {retry: silent, read: strong}; same -> pre-state downgrade
                     {retry: silent, read: unattr} (lint-005 rule).
  P4 increment       UPDATE c SET n = n + 1 WHERE id = 1 with a concurrent writer that, hidden from the
                     agent, applies c in {0, 1} increments between the call and the probe (enumerated
                     per trial). read = SELECT n (the agent knows the value before the call). Retry: the same
                     UPDATE (UPDATE 1 either way; it increments again: retry none, not a probe).
                     model: paper's coded reading increment_concurrent_writers {retry: none, read: unattr}.
  P5 increment_solo  as P4 with no concurrent writer (c = 0): model {retry: none, read: strong}.
  P6 increment_keyed WITH ins AS (INSERT INTO applied(req) VALUES (r) ON CONFLICT DO NOTHING RETURNING 1)
                     UPDATE c SET n = n + 1 WHERE id = 1 AND EXISTS (SELECT 1 FROM ins), with the
                     concurrent writer of P4; retry reply UPDATE 0 vs UPDATE 1 (echo).
                     model {retry: echo, read: unattr} (the key_echo fix applied to the coded reading).
Predictions (to be computed by the code, not edited by hand): P1, P2, P3-absent/other, P5, P6 separate
under their probe; P3-same and P4 do not, by the read probe; P3 retry never separates (silent).

## A2. Filesystem write (configuration fs.write_file; local, no error branch)

Setup: python:3.12-slim, --network none, a tmpfs work directory. The harness reimplements the reference
server's writeFileContent semantics (read in modelcontextprotocol/servers src/filesystem/lib.ts and
pinned-directory.ts, never executed): exclusive create (O_CREAT|O_EXCL); on EEXIST open O_RDWR|O_NOFOLLOW,
ftruncate, write, close (in place, no rename). The write runs in a child process that the harness kills
(SIGKILL) at a stage marker, so no reply reaches the agent (timeout):
  committed_lost : killed after the write and close, before the reply (HC)
  dropped        : killed before the open (DROP)
  partial        : killed after ftruncate, before the write (out of the model; exploratory)
Pre-states: absent, other content w, same content v. Probes (agent-visible, as the MCP tools return):
read_text_file (content), list_directory (names), and the blind retry write_file (reply text and final
content). Exploratory probe outside the coded probe set: get_file_info (size, modified time), with the
agent's own get_file_info before the call. Trials: 10 per pre-state x history.
Predictions: absent/other -> coded model {remote: False, retry: silent, read: strong}: read separates;
same -> pre-state downgrade {retry: silent, read: unattr}: content read and retry do not separate.
Exploratory hypotheses (reported as such): get_file_info's modified time separates committed_lost from
dropped in the same pre-state when the agent recorded it before the call; partial leaves an empty file,
a state the two-outcome model does not contain.

## A3 (optional). Key-value queue (redis:6.2-alpine, --network none, redis-cli in the container)

RPUSH q m with a blind retry (no key) and LRANGE q 0 -1 as the read. Cells: m unique (model
{remote: False, retry: none, read: strong}, as slack.post_message with a unique text); m already in the
queue (attribution downgrade {read: unattr}). Histories committed_lost (reply discarded) and dropped
(nothing sent). Agent-visible answer of the read: whether m occurs more often than before the call
(the agent knows the queue before). Trials 10.

## B. Independent cross-check of the verifier

Two new decision procedures written from Definition 2 (diagnosability, k, k_obs), without importing
checker.py internals (only the model data init/trans/obs/fault/uncounted are exported to plain lists):
  I1 observer product: nodes (q1, f, B) where B is the set of F-free states consistent with copy 1's
     projection (subset construction, closure under unobservable non-F moves, completion G° with an idle
     loop at deadlocks implemented separately). F not diagnosable iff a reachable cycle with a counted copy-1
     move lies in {f = 1, B != empty}; k, k_obs = 1 + the longest counted / observable path in that region
     from nodes entered by an F move (own SCC code), 0 if no F move is reachable.
  I2 layered unfolding of D_l(n): layer n = product nodes reachable with exactly n counted (observable)
     events after an F event, B != empty; non-diagnosable iff a layer beyond the node count is non-empty;
     k = index of the last non-empty layer + 1.
Also an independent delay transform (FIFO / reorder buffer of d labels, delayed events blocked when full,
deliveries observable and uncounted) to compare checker(with_delay(g)) with I1(own_delay(g)).
Comparisons (diagnosable, k, k_obs per class, per static probe subset):
 (i) the 37 lint configurations (35 tool + 2 statement-dependent) with the lint-003/005 revisions,
     each under its coded features and the 15 non-empty downgrade subsets of the four recorded assumptions
     (lint-005 run5 rule, reimplemented by importing lint-004/analyses.down and revisions5), all static
     probe subsets, classes HC, DROP, HN; in-flight modes none / bounded (T = 2) / unbounded (lint-002
     build2); delayed channels d in {1, 2} x {fifo, reorder} on the coded features.
 (ii) 10,000 random automata (seed 20261209; 2..8 states, 1..4 labels, 0..2 unobservable events, one fault
     class, deadlocks allowed), plus 2,000 of them with a random delay transform (d in {1, 2}, fifo/reorder).
Report agreement counts; every disagreement is analyzed to a root cause (no silent fixes; the frozen
checker is not changed).

## C. Scalability

Same machine, load average recorded before and after, 5 repeats per point, mean ± SD of wall time per
check (time.perf_counter). Families:
 C1 random sparse automata |Q| in {10, 20, 50, 100, 200, 500, 1000, 2000}, out-degree 2, 4 labels,
    30% unobservable events, 5% fault events, 5 instances per size: check() time per class and verifier
    nodes, vs 2|Q|^2.
 C2 in-flight bound T in {1, 2, 4, 8, 16, 32} on api.stripe_create_keyed and github.create_issue (build2
    with the bound set to T): full lint (probe search) time, |Q|, largest verifier.
 C3 delay d in {0..5}, fifo and reorder, on github.create_issue with all labels delayed: |Q| and time of
    check_all.
 C4 probe count p in {1..10}: a synthetic contract with p read probes (one informative, p - 1
    uninformative): active_check time (2^p subsets).

## D. Source traces (read-only snapshots in a local folder; never executed)

For 2-3 configurations (fs.write_file, memory.create_entities, and one remote one if time allows) record
file:line evidence for each coded feature (remote, retry, read, async, pre-state) and whether the code
matches the coding.

## Reporting

RESULTS.md: all numbers, mean ± SD (no CIs), honest interpretation, mismatches listed. LaTeX in tex/
(booktabs, centered, notes below, no shading). A section draft for the paper (not included in the release).
