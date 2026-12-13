# lint-007 results (2026-12-09)

Design: DESIGN.md (sha256 in DESIGN.md.sha256, frozen before the first run). Code as run: FREEZE-SHA256SUMS-A-B
(hashed after the final run; see "Deviations"). Commands:
`/usr/bin/python3 -I lint-007/run7a.py lint-007/results` (6 min) and
`/usr/bin/python3 -I lint-007/run7b.py lint-007/results` (41 s); logs in results/run7a.log, results/run7b.log.
All numbers below come from results/a-equiv.json, a-mono.json, b-fixes.json and b-reductions.json.

## A1-A3. Compiler correctness

* Whole template language: 384 feature tuples x 7 in-flight settings (resolved; bounded T = 1, 2, 3; T = 2 with the
  in-progress answer; unbounded with and without it) = 2,688 pairs. C(c) and the strict O(c) are strongly bisimilar
  on (label, class, counted) in all 2,688; their completed languages are equal up to length 10 and in full (joint
  subset construction); the restrictions to all 15,960 static probe subsets are bisimilar and trace equal; the
  45,220 verdict/k/k_obs values (checker on C(c), lint-006 procedure I1 on O(c)) are identical. Largest models:
  91 compiled states, 72 operational states.
* The 37 lint configurations with their 22 variants (814 variants, 105 distinct models, up to 712 compiled states
  with delayed channels): all bisimilar and trace equal (N = 10; N = 8 for delayed channels; no model needed the
  fallback N = 6); 2,266 probe-subset restrictions bisimilar; 4,948 verdict values identical.
* Sensitivity of the comparison: each liberal reading (Q1, Q2, Q3, Q4 alone) and a changed retry feature are
  detected as non-bisimilar and non-trace-equal (diag/test_opsem.py).

## A4. Downgrade monotonicity

* 4,896 (configuration, elementary downgrade, mode/channel) pairs over the language (five elementary downgrades;
  resolved with immediate, d in {1,2} x fifo/reorder channels; bounded T = 2 with/without in-progress; unbounded
  with/without): 0 violations for the per-class "some static probe set" verdict, the joint verdict and the best
  bound. 2,405 subset pairs of the 16-element downgrade lattice of the 37 configurations: 0 violations.
* Liberal readings (all four relaxed, and each alone): 0 violations on the same 4,896 pairs.

## Code/semantics differences found (restrictions of the templates not stated in the paper)

The compiler implements a semantics with four restrictions (rules of O(c), flags Q1-Q4 in opsem.py):
  Q1 after a lagged read's replica catches up, no keyed retry, no status lookup and no later outcome;
  Q2 after a later outcome with the read-after-write fix, only the strong read (the coded lagged/unattr read is gone);
  Q3 after a later outcome, no keyed retry;
  Q4 after an ok reply, only the status lookup.
Verdict impact on the 666 undelayed lint variants (16 downgrade subsets, two pending modes, 37 rows): Q2, Q3, Q4
change no verdict, class verdict or bound. Q1 changes 8 variants, all with the freshness downgrade, of two rows:
cloudflare.r2_bucket_create (down: f, f+a, f+p, f+a+p; HC not diagnosable -> diagnosable) and
twilio.create_message (down: f, f+d, f+p, f+d+p; HC and HN not diagnosable -> diagnosable). In the paper's
sensitivity table, the row "freshness downgraded (f)" (SensChgFresh = 7, SensNDFresh = 10) would read 5 and 8
without Q1; the rows "f, a and d" and "all four" are unaffected (attribution or duplicates already remove the
read or the retry in these rows). No other reported number depends on Q1-Q4. The twilio freshness variants are
also the 4 downgrade variants for which no subset of candidate fixes works (B1 ii), again because of Q1.

Other findings (no reported number affected):
* lint-002/lint2.py computes DROP2 at import for T_BOUND = 2; with another T_BOUND, late drops late_drop_i for
  i > 2 are not DROP events. The study uses T = 2, and lint-006/scale.py lists the names for its T itself.
* With a delayed channel, probe calls become unobservable emissions, so restricting by probe label after the
  transform is vacuous: lint-006/xcheck.py compared the 148 delayed variants for the full probe set only
  (316 of the 4,948 checks). The proper order is G|_S, then G^d (used here in A4).
* lint.main stores min_fix_size = 0 both for "already diagnosable" and for "no fix of size <= 3"; in the 37 rows
  the second case does not occur.

## B1. Fix search

* Stored results (37 rows x resolved, bounded, unbounded = 111): the minimum size and the family of minimum sets
  equal a brute force over all effective subsets in all 111. Minimum sizes: resolved 0 (32 rows), 1 (5);
  bounded 0 (30), 1 (7); unbounded 1 (30), 2 (7). No row needs size 3 or 4.
* 592 downgrade variants: the re-run search loop equals the brute force in all 592; 4 variants
  (twilio.create_message with the freshness downgrade) have no working subset of any size.
* Random instances: of 2,000 generated automata, 1,419 had a fault event (the others were skipped); with 2-6
  random named fixes, checker.minimal_fixes and checker.minimal_sensors equal the brute force in all 1,419.
  Minimum sizes: 0 (68), 1 (246), 2 (81), 3 (6), none (1,018). The greedy heuristic found a sensor set in 567
  cases, never smaller than the minimum.

## B2. Reductions (sanity checks of the constructions)

* SET COVER -> fix search: 500 random instances; minimal_sensors on the constructed automaton equals the
  brute-force minimum cover size in all 500 (236 without a cover).
* Imperfect-information reachability -> confirmability: 500 random games; the independent solver and
  finalstate.confirmable on the constructed instance agree in all 500 (266 won); up to 118 beliefs.

## Deviations from the design

1. The first full run used lint2.DROP2 for every T; for T = 3 the late drop late_drop_3 was not a DROP event, and
   372 of the 384 T = 3 pairs failed. The harness now lists the late-drop names for the T in use (as scale.py
   does); this is a harness fix, and it exposed the DROP2 hazard above.
2. The first A4 run restricted delayed automata by probe label after the channel (vacuous, see above) and found
   73 violations, all with delayed channels; A4 now restricts before the channel, as G|_S is defined.
3. Code hashes were recorded after the final run, not before the first (the design froze DESIGN.md only).
4. B1 (iii): 581 of the 2,000 random automata had no fault event and were skipped (1,419 compared).
