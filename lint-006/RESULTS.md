# lint-006 results (2026-12-09)

Design: `DESIGN.md` (sha256 2446cb89e208b5058c72165c557b5bf6990d9b47a9a1c5a0a5c2eb11a510dffd) and the
addendum `DESIGN-B2.md` (sha256 e4502a474898be0acc1e432d02fd3a0733236ba8bc72f28ace346e952a5505f5), both frozen
before the runs they cover. Code hashes per experiment: `FREEZE-SHA256SUMS-{A1,A2,A3,B,B2,C}`, written before each
full run. Frozen code (diag/checker.py, finalstate.py, workflows.py, run_feasibility.py, lint-001..005) was
imported only; no earlier result file was rewritten; the paper sources were not edited.
Host: /usr/bin/python3 3.9.6, arm64 macOS, 18 cores, shared with other jobs (load average 4.6-9 during the runs).
Containers: local images only (postgres:16, python:3.12-slim, redis:6.2-alpine), all with --network none, at most
two at a time, all removed (checked with docker ps -a / docker volume ls after each run). No downloads, no model
or API calls.

Deviations from the design (all reported, none changes a verdict):
- B: the random generator of xcheck.py was adjusted during a 300-instance smoke run before the freeze (every
  state reachable; the observable share varies per automaton), and I2's stop rule was changed from a depth
  bound to "a layer repeats" (exact, and faster). The frozen version is the one run.
- B2: the smoke run (300 instances) showed that the smallest probe-set witness had an unreachable fault in the
  smaller set (vacuously diagnosable); a second witness slot with the fault reachable was added before the
  freeze. Part (i) adds a post-hoc run with a second generator (more observable events, no deadlocks), because
  the pre-declared generator gives only 312 diagnosable instances with a reachable fault.
- A2: `list_directory` was listed as a probe in the design without a feature mapping. After the run it was
  scored with its own features (names only: a strong read iff the file was absent). Scored naively as the coded
  read (strong in every pre-state), it would mismatch in the "other content" pre-state; that is a mapping
  error, not a model error (list_directory cannot see content).
- A1: the reply-format reanalysis (`pg_fi/pg_fi_views.py`) is post hoc, prompted by the source trace (D).

## A. Fault injection on real implementations

Prediction for a cell: the frozen checker's verdict on HC and DROP under the static probe set {probe}, on
`lint-001/lint.py build()` with the listed features (`models6.py`). Observed: committed and not-committed
histories with the same first reply gave disjoint agent-visible answers in every trial. Every positive
prediction has k_obs = 3; in every separating cell the first probe answer after the reply separated the
histories, i.e. 3 agent-visible steps after the fault (reply, probe call, probe answer).

### A1. PostgreSQL 16.16 (supabase.execute_sql / sqlite.write_query statement readings)
`pg_fi/harness.py`, `pg_fi/pg_fi.sh`, `pg_fi/pg_fi_check.py`; output `results/pg-fi-006.jsonl`,
`results/pg-fi-check-006.json`. Two containers, --network none, Unix socket on a throwaway volume; a stdlib
proxy injected four histories: committed_lost (forward, discard reply, close: timeout), dropped (do not
forward: timeout), committed_err (forward, then a synthesized SQLSTATE 08006 error), failed_err (error without
forwarding). 400 injected calls (10 trials per history and cell), 0 injection failures (ground truth by row
version xmin, counter arithmetic or the applied-key table), 0 reply mismatches.

| Cell | Probe | Model features | Runs | Predicted | Observed |
|---|---|---|---|---|---|
| P1 INSERT, agent key | read by key | coded insert reading (retry none, read strong) | 40 | separates | separates |
| P1 | plain retry | retry echo (duplicate key 23505) | 40 | separates | separates |
| P2 INSERT ON CONFLICT DO NOTHING | read | read strong | 40 | separates | separates |
| P2 | retry | retry echo (INSERT 0 0 vs 0 1) | 40 | separates | separates |
| P3 upsert, absent | read / retry | retry silent, read strong | 40 | yes / no | yes / no |
| P3 upsert, other | read / retry | retry silent, read strong | 40 | yes / no | yes / no |
| P3 upsert, same | read / retry | pre-state downgrade (read unattr) | 40 | no / no | no / no |
| P4 increment, concurrent writer c in {0,1} | read | coded increment reading (read unattr) | 80 | no | no |
| P5 increment, one writer | read | read strong | 40 | separates | separates |
| P6 keyed increment, concurrent | read / retry | key_echo fix (retry echo, read unattr) | 80 | no / yes | no / yes |

14 of 14 scored cells agree. Witnesses realized: P4, committed with c = 0 and dropped with c = 1 both read 11
(from 10); P3-same, both histories read v; P3 retry, both reply INSERT 0 1. Not scored (retry none is not a
probe): the P4/P5 retry replies UPDATE 1 in both histories and increments again (duplicate effect).
Exploratory: the row version (xmin) changed on a committed same-value upsert; an agent with arbitrary SQL could
read it before and after the call, a probe outside the coded model (like the file modification time below).

Post-hoc reply-format view (`results/pg-fi-views-006.json`): with the affected-row count (what
sqlite.write_query returns, server.py:153-155), P1, P2 and P6 retries separate (echo); with result rows only
(what supabase.execute_sql returns, api-platform.ts:233), only P1 separates (an error vs []); P2 and P6 reply []
either way (silent) unless the statement adds RETURNING. So the retry feature of a SQL configuration depends on
the server's reply format as well as on the statement.

### A2. File system write (fs.write_file)
`fs_fi/harness.py` (reimplements writeFileContent: exclusive create, else O_RDWR|O_NOFOLLOW, ftruncate, write in
place; read in lib.ts:653-705 and pinned-directory.ts:325-350, not executed), one container, --network none,
tmpfs. 90 injected calls (10 trials x 3 pre-states x 3 histories), 0 injection failures.

| Pre-state | read_text_file | blind rewrite | list_directory (own features) | get_file_info (exploratory) |
|---|---|---|---|---|
| absent | pred yes / obs yes | pred no / obs no | pred yes / obs yes | obs yes |
| other content | pred yes / obs yes | pred no / obs no | pred no / obs no | obs yes |
| same content | pred no / obs no (downgrade) | pred no / obs no | pred no / obs no | obs yes |

9 of 9 scored cells agree. The blind rewrite always left the intended content. get_file_info's modification
time separated all three pre-states when read before the call (min gap 2.0 ms on tmpfs; the server returns a
JS Date, millisecond resolution, and separation held at ms resolution too). Killing the writer after the
truncation left an empty file in all 30 partial runs, an outcome outside the two-outcome template; the source
documents it (lib.ts:694-695).

### A3. Redis 6.2.24 queue (RPUSH, no key; LRANGE as the read)
`kv_fi/kv_fi.sh`, `kv_fi/kv_fi_check.py`; 80 runs. Presence of the message: separates iff the message was new
(pred = obs in 3 cells). Count change (needs a pre-read): separates without a concurrent writer, not with one
(pred = obs in 3 cells). 6 of 6 agree. The retry reply (new length) differed between histories without a
concurrent writer, but the retry appends a duplicate, so it is not a safe probe (retry none).

Total A: 29 of 29 scored cells agree; 0 mismatches; 570 injected calls (400 + 90 + 80), plus the 18 Redis SET
runs of lint-005.

## B. Independent cross-check of the verifier

`indep.py` (I1: observer product (q, f, B), cycle test + longest paths; I2: layered unfolding of D_l(n); own
G° completion, restriction and delay transform; nothing imported from checker.py), `xcheck.py`;
output `results/xcheck-006.json`.

- (i) 37 configurations (35 tool + 2 statement-dependent) x 22 variants = 814 variants (16 downgrade
  subsets incl. none; in-flight bounded T = 2 and unbounded; delay d in {1, 2} x {fifo, reorder}), 105 distinct
  automata: 4,948 (variant, static probe subset, class) comparisons of (diagnosable, k, k_obs): 0
  disagreements among checker, I1 and I2. Best-static-policy verdicts: 0 disagreements; 364 of 814 variants
  non-diagnosable. The checker's verdicts equal the published lint verdicts on all 111 (37 x 3 in-flight modes)
  comparisons. Reachable state counts of with_delay and the own transform: equal on all variants.
  Largest twin-plant verifier 9,423 nodes; largest observer product 1,625 nodes.
- (ii) 10,000 random automata (seed 20261209; 2-8 states): 10,000 agree. 3,134 diagnosable (2,819 of them
  with no reachable fault, k = 0; 315 with k >= 1, max k = 11, max k_obs = 5). 2,000 delayed: 2,000 agree (614
  diagnosable). Runtime 80 s.
- Sensitivity: in diag/test_indep.py a broken I1 without the idle completion disagrees with the checker
  (the comparison can detect errors).

Caveat: the random suite is dominated by non-diagnosable instances and by instances with an unreachable fault;
only 315 random instances test k >= 1 (plus the lint variants, where k_obs ranges up to 7 for in-flight DROP).

## B2. Random tests of the new statements (addendum DESIGN-B2.md)

`props.py`, output `results/props-006.json`. No counterexample to any statement.

- (i) prop:mono(a), refinement. Pre-declared generator: 312 diagnosable instances with a reachable fault, each
  refined two ways (split labels; split + reveal unobservable non-fault events): 624 refinements, 0
  violations (diagnosability kept, k' <= k), k decreased in 108, k_obs increased in 1 (reveal; allowed, (a) is
  for k), k_obs' > k' in 0. Post-hoc generator: 568 instances, 1,136 refinements, 0 violations, k decreased in
  160, k_obs increased in 1. Checker and I1 agree on every refined automaton.
- (ii) prop:mono(b), non-monotone probe sets. 10,779 random automata with a fault (probe labels p, q; 4
  subsets each): adding a probe breaks diagnosability in 1,169 (257 with the fault reachable in the smaller
  set), fixes it in 485; checker and I1 agree on all 43,116 checks. Smallest witness (any): 2 states, 2
  transitions, S = {} vs S' = {p}: 0 -p-> 1, 1 -F-> 1 (vacuous: no fault reachable without p). Smallest witness
  with the fault reachable in G|_S: 2 states, 4 transitions: 0 -b-> 1, 0 -q-> 0, 1 -F-> 0, 1 -q-> 1; S = {}:
  diagnosable, k = 1; S' = {q}: not diagnosable, witness faulty e0 e2 e1 (b F q) vs normal e0 e3 (b q), cycle q.
- (iii) prop:confirm. 10,000 random explicit-state games (finalstate.from_spec; up to 41 reachable beliefs;
  6,469 confirmable): rounds until stabilization <= N in all; max rounds 5; least round = depth-N minimax in
  all; verdict and n_calls equal to finalstate.confirmable in all.
- (iv) Delay state bound. 59,364 delayed automata (d in {1, 2, 3} x fifo/reorder x all or some labels):
  reachable states <= |Q| sum_{i<=d} |Delta|^i in all; max ratio 1.0 (bound attained); every observable event
  is counted or a delivery; with_delay and the own transform give equal state counts.

## C. Scalability

`scale.py`, `scale_tex.py`; output `results/scale-006.json`, `tex/tab-scale.tex`. 5 repeats per point,
mean ± SD; one core; load average 4.5-4.8 (1 min) during the run (the machine was shared with other jobs).

C1 random sparse automata (out-degree 2, 4 labels, 30% unobservable, 5% fault; 5 instances per size; time
SD over all 25 runs):

| |Q| | verifier nodes | nodes / 2|Q|^2 | time per check | us per node |
|---|---|---|---|---|
| 10 | 88 ± 44 | 0.44 | 0.3 ± 0.2 ms | 3.6 |
| 20 | 355 ± 110 | 0.44 | 1.7 ± 0.5 ms | 4.9 |
| 50 | 2,514 ± 447 | 0.50 | 10.4 ± 0.9 ms | 4.1 |
| 100 | 9,124 ± 2,357 | 0.46 | 31.5 ± 8.3 ms | 3.5 |
| 200 | 36,524 ± 2,684 | 0.46 | 135 ± 15 ms | 3.7 |
| 500 | 221,803 ± 25,049 | 0.44 | 1.22 ± 0.22 s | 5.5 |
| 1000 | 900,195 ± 85,151 | 0.45 | 5.28 ± 1.31 s | 5.9 |
| 2000 | 3,621,087 ± 120,994 | 0.45 | 23.7 ± 2.4 s | 6.5 |

The reachable verifier stays at about 45% of 2|Q|^2 for every size (the pairs are reachable because both copies
move on shared labels), so the bound is tight up to a constant; time is linear in the node count (3.5-6.5 us per
node; the rise at large sizes is likely memory, not measured).

C2 in-flight bound T in {1, 2, 4, 8, 16, 32} (full lint incl. probe search): api.stripe_create_keyed 30-123
states, largest verifier 86-520 nodes, 1.7 ± 0.1 ms to 7.2 ± 0.2 ms; github.create_issue 22-84 states,
0.8 ± 0.0 to 2.2 ± 0.0 ms. All diagnosable; HC k_obs = 3 throughout, DROP k_obs = 2T + 3 exactly (5, 7, 11, 19, 35,
67), i.e. the 2T extra visible steps of the in-flight proposition are attained.

C3 delay on github.create_issue (all labels delayed): FIFO d = 0..5: 18, 39, 57, 73, 89, 105 states, at most
10.8 ± 0.2 ms, k_obs 3 then 4. Reorder: 18, 39, 99, 207, 423, 855 states (largest verifier 7,757 nodes),
at most 148 ± 4 ms, k_obs = 3 + d for d >= 1 (within k + d). All diagnosable.

C4 probe count p = 1..10 (one informative read, p - 1 uninformative): 18-54 states; active_check time doubles
per probe, 0.52 ± 0.03 ms (p = 1) to 434 ± 16 ms (p = 10, 1,024 subsets); the optimum always keeps only the
informative read.

Interpretation: the twin-plant bound is not the bottleneck for contract-sized models; the probe-subset search
(2^p) and reorder delays (|Delta|^d) are, and both stay below a second for the parameters in the paper.

## D. Source traces

`results/traces-006.json` (read-only snapshots; no code executed). fs.write_file, memory.create_entities and
supabase.execute_sql: every coded feature has file:line evidence and matches the coding. New details found:
fs.write_file documents a partial-write outcome and exposes the modification time (get_file_info);
supabase.execute_sql returns rows only (so a RETURNING clause decides whether a retry echoes) and may gate
destructive statements behind a user confirmation (a definitive non-commit reply).

## Interpretation

The models predicted every injected observation we scored. This supports the templates for the reply-lost
failure mode, for three more configurations and their pre-state and attribution assumptions, but it is
limited: the injections are client- or proxy-side (lost reply, dropped request, synthesized error), not a
server crash during commit, partial replication or real network partitions; the file-system harness
reimplements the server's write path rather than running it; and the cells were designed by the same author as
the models. Two findings matter for the paper: (1) some implementations expose observations outside the coded
probe set (row version, file modification time) that can make a downgraded configuration diagnosable if the
agent reads them before the call, so the downgrades are conservative; (2) a configuration's retry feature can
depend on the reply format (affected-row count vs rows only), which the coding should record per server.
The cross-check found no disagreement between the checker and two procedures built on a different construction,
on all lint variants and 12,000 random automata, and the random tests found no counterexample to the new
propositions; this is evidence against implementation errors, not a proof.
