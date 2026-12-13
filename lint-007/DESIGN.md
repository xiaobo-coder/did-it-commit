# lint-007 design (pre-declared 2026-12-09, frozen by sha256 before any run)

Purpose: validate two formal additions to the revised paper on DidItCommit: (A) the correctness of the contract-template
compiler with respect to an operational semantics of one tool call, and the monotonicity of the downgrade operation;
(B) the minimality of the implemented fix search and the two reductions used in the complexity results.
Frozen code (diag/checker.py, diag/finalstate.py, diag/workflows.py, diag/run_feasibility.py, lint-001 ... lint-006)
is imported, never modified; no earlier result file is rewritten. New code: lint-007/ (and new tests in diag/).
Outputs: lint-007/results/. No downloads, no model or API calls, no network, no containers.
Python on the host: /usr/bin/python3 -I (3.9.6).

## Objects

Compiler under test, C(c): lint-001/lint.py `build(c)` (resolved requests) and lint-002/lint2.py `build2(c, mode)`
(bounded, unbounded), with the checker's `with_delay` for delayed channels. The DROP class is the set of events whose
base name is in lint.DROP / lint2.DROP2 (as run_feasibility.evaluate assigns it).

Operational semantics, O(c): lint-007/opsem.py, written from the formal definition below and from the paper's text,
WITHOUT importing lint-001/lint.py, lint-002/lint2.py, diag/workflows.py or diag/checker.py. A state is a record
(phase, branch, committed, visible, outcome, pending-count, asked-probe); transitions are guarded rules
(call; server resolution; reply; probe ask; probe answer; hidden server steps: replica catch-up, later outcome,
late commit/drop, commit on keyed retry). Its own delay operator (buffer of at most d labels, FIFO/reorder,
deliveries observable as "dlv:"+label and not counted) implements Definition 3 of the paper independently.

Labels compared: lambda(e) = (observation label or None, hidden-outcome class among HC/DROP/HN or None, counted flag).
Event names are not compared.

Strict and liberal readings. The strict O(c) states every restriction of the templates as an explicit rule
(which probes are offered in which states). The liberal O(c) drops the restrictions that the paper's text does not
state; it is used only to measure whether those restrictions change verdicts. Each restriction gets a flag:
  Q1 after the replica caught up (lagged read), the keyed retry, the later outcome and the status lookup stay offered
  Q2 after a later outcome with the read-after-write fix, the coded read (lagged/unattr) stays offered
  Q3 after a later outcome, the keyed retry stays offered
  Q4 after an ok reply, the reads and the keyed retry are offered
(The code is read for these before the run; any further difference found by the comparison is reported, not patched
into the strict semantics silently: the strict semantics may be corrected only to state a rule of the code, and every
such correction is listed in RESULTS.md.)

## A1. Compiler correctness (exact)

Configuration language: remote {0,1} x retry {none, silent, echo} x read {strong, lagged, unattr, none} x
async {None, status, status_needs_id, "none"} x cached_5xx {0,1} x read-after-write fix {0,1} = 384 feature tuples;
in-flight modes resolved, bounded (T in {1, 2, 3}), unbounded; for pending modes the in-progress answer flag {0,1}.
For each, check that C(c) and strict O(c) are strongly bisimilar on lambda (partition refinement on the disjoint union
of the reachable parts; initial states in one block). Pass criterion: all bisimilar. Additionally, for the 37 lint
configurations and their 22 variants each as in lint-006 (16 downgrade subsets, two in-flight modes, four delayed
channels d in {1,2} x {fifo, reorder}, all labels delayed): bisimulation of C(c) (with checker.with_delay) and O(c)
(with the opsem delay), and for every static probe subset S, bisimulation of the restrictions to S.

## A2. Bounded trace equivalence

Independently of A1's bisimulation code: for each pair in A1, the sets of lambda-sequences of length <= N of the
completed systems (idle self-loop, unobservable and counted, at every dead end, after restriction to S) are equal.
N = 10 for undelayed models, N = 8 for delayed ones (reduced to 6 if one model takes more than 60 s; reported).

## A3. Verdict transfer

For every A1 pair and probe subset S, the verdict, k and k_obs of each class computed on O(c) by the independent
procedure of lint-006/indep.py (decide_cycles) equal those computed by the checker on C(c). (Follows from A1; a check
of the corollary.)

## A4. Downgrade monotonicity

Elementary downgrades (those the paper's sensitivity analysis applies): read strong->lagged (freshness),
read strong->unattr (attribution, pre-state), retry echo->none (duplicates), retry echo->silent (pre-state),
async status->status_needs_id (attribution with status found through a list). Claim to test: for every
configuration c and elementary downgrade c' of c, in every in-flight mode (resolved, bounded T=2, unbounded,
in-progress flag 0/1) and channel (immediate; d in {1,2} x fifo/reorder for resolved): if a class is diagnosable for
some static probe set of C(c'), it is diagnosable for some static probe set of C(c); if all classes are diagnosable
for one probe set of C(c'), the same holds for C(c); and the best bound (minimum over all-diagnosable probe sets of
the maximum k_obs) does not increase from c' to c. Run on the 384-tuple language and on the 37 configurations with
their 16 downgrade subsets (all pairs S subset S'). The same check on the liberal semantics (Q1-Q4 relaxed).
Any violation is reported with the smallest witness; a violated claim is not stated as a theorem.

## B1. Fix search minimality

(i) Stored results: for each of the 37 rows, compare the minimum-cardinality fix sets in
lint-005 results (lint-results-005.json: default; lint-results-005-inflight.json: bounded and unbounded) with a brute
force over all subsets of the candidate templates (key_echo, read_after_write, status_endpoint; plus inflight_bound
in pending modes), evaluated with the frozen lint/lint2 verdicts. No-op subsets (status_endpoint on a synchronous
row; inflight_bound in the resolved mode) are excluded as in the implemented search. Pass: same minimum size and the
same family of minimum sets; also report rows where no subset of any size works.
(ii) The same comparison for every downgrade variant (16 per row, resolved mode) using a re-implementation of the
search loop that follows lint.main, against brute force.
(iii) Random instances: 2,000 random automata (2-8 states) with 2-6 random named fixes (each makes 1-2 hidden events
observable or adds a probe gadget); checker.minimal_fixes (max_size = number of fixes) and checker.minimal_sensors
against brute force over all subsets. Pass: same minimum size and the same family of minimum sets.

## B2. Reductions (sanity checks of the constructions, not proofs)

(i) SET COVER -> fix search: 500 random set-cover instances (universe 1-6, 1-6 sets); the constructed automaton with
one sensor fix per set; minimum fix size from checker.minimal_sensors equals the brute-force minimum cover size
(None if no cover).
(ii) Imperfect-information reachability -> confirmability: 500 random games (2-6 states, 1-3 actions, 1-3
observations, target set); winner by an independent solver (fixpoint on sets of (state, visited) pairs) equals
finalstate.confirmable on the constructed instance.

## Outputs

results/a-equiv.json, results/a-mono.json, results/b-fixes.json, results/b-reductions.json, RESULTS.md (written
after the runs; all numbers come from the JSON files).
