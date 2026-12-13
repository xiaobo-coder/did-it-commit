# lean-mech: Lean 4 mechanization of the diagnosability results

This folder machine-checks the core diagnosability results of the paper
"DidItCommit: Diagnosability Checking for Agent Tool Contracts" in Lean 4.
It uses core Lean 4 only (no Mathlib, no other dependency), contains no
`sorry`, and uses no `native_decide`.

## Build

Requirements: Lean 4.36.0 (`lean-toolchain` pins `leanprover/lean4:v4.36.0`)
and Lake, for example installed through `elan`. No network access is needed.

    lake build                      # builds the library DidItCommit
    lake env lean AxiomsCheck.lean  # prints the axioms of every main theorem

A clean build (`rm -rf .lake/build; lake build`) took 5.3 s wall time on an
arm64 laptop (Lean 4.36.0). `axioms-output.txt` holds the output of
`AxiomsCheck.lean`.

## Files

| File | Content |
|---|---|
| `DidItCommit/Defs.lean` | Automata, runs, projection, both length measures, condition `D_ℓ(n)`, diagnosability, bounds `k`/`k_obs`, completion `G°`, restriction `G|_S`; Eq. (3) for `d = 0` |
| `DidItCommit/Verifier.lean` | Twin-plant verifier, Lemma 3.5, Proposition 3.6 (bounded form, exact bounds, cycle form) |
| `DidItCommit/Refinement.lean` | Proposition 3.7(a), Lemma 4.6 |
| `DidItCommit/Witness.lean` | Proposition 3.7(b): the paper's two-state witness and a four-state instance of the second claim |
| `AxiomsCheck.lean` | `#print axioms` for each main theorem (not part of the library) |

## Correspondence to the paper

Numbers refer to the paper's numbering (Definition 3.1 contract automaton,
Definition 3.2 diagnosability and detection bounds, Eq. (3) bound relation,
Definition 3.4 twin-plant verifier, Lemma 3.5 pairing, Proposition 3.6 verifier
test, Proposition 3.7 observations and probe sets, Lemma 4.6 simulation under a
label map).

### Definitions

| Paper | Lean |
|---|---|
| Def. 3.1, automaton `G = (Q, Σ, δ, q₀, obs, cls)` for one class `F` | `Automaton` (`step`, `init`, `obs : E → Option Λ`, `fault : E → Bool`, `counted : E → Bool`) |
| Fault events unobservable | `FaultsUnobs` (a hypothesis where needed) |
| Completion `G°` (counted, unobservable idle loops at dead ends) | `completion` |
| Static policy `G|_S`; runs in `(G|_S)°` | `restrict`, then `completion` |
| Runs as finite words; `L` | `Path`, `Lang` |
| Projection `P`, Eq. (1) | `proj` |
| `|t|` and `|t|_obs` | `wlen A.counted t` and `wlen (observable A.obs) t` (`wlen_observable`: equals `|P(t)|`) |
| `D_ℓ(n)`, Eq. (2) | `D A wt n` (a run of `Ψ_F` is `s ++ [f]` with `f ∈ F`) |
| Diagnosable; `k`; `k_obs` | `Diagnosable`; `IsBound A A.counted k`; `IsBound A (observable A.obs) k` |
| Def. 3.4, verifier moves (4a)-(4c) | `VStep.v1`, `VStep.v2`, `VStep.v3`; paths `VPath`; initial node `vinit` |
| Faulty region; cycle with a counted move | nodes `x` with `x.2.1 = true`; `CMove A A.counted x x` |

All general theorems are stated for an arbitrary automaton `A`. Applied to
`completion G` or `completion (restrict G keep)` they are the paper's
statements about `G°` and `(G|_S)°`. The length measure is a parameter `wt`,
so one proof covers both counting conventions.

### Theorems

| Paper statement | Lean theorem | Coverage |
|---|---|---|
| Lemma 3.5 (Pairing) | `pairing` | Full; stated from any verifier node |
| Verifier paths are sound (text after Def. 3.4) | `VPath.sound` | Full |
| Prop. 3.6, finite-horizon form: `D_ℓ(n)` iff no verifier path enters the faulty region by an `F` move and then takes at least `n` counted (observable) moves | `D_iff_not_Amb` | Full, both measures, any automaton (no finiteness needed) |
| Prop. 3.6(b): `k = M + 1`, `k_obs = M_obs + 1`, or `0` if the faulty region is unreachable | `bound_iff`, `Amb_zero_iff` | Full characterization for both measures, given that the bound exists |
| Prop. 3.6(a), (⇐): a reachable faulty-region cycle with a counted move refutes diagnosability | `not_diag_of_cycle` | Full; no finiteness, liveness or cycle assumption |
| Prop. 3.6(a), (⇒) and the iff, for finite `Q` | `cycle_of_not_diag`, `not_diagnosable_iff_cycle` | Full; finiteness given as a list containing every state; pigeonhole proved in core Lean |
| Prop. 3.6(b), existence of `M` for a diagnosable class | `diagnosable_bound` | Full for `k` |
| Prop. 3.6(b) for `k_obs`; Eq. (3) with `d = 0` (`k_obs ≤ k`) | `diagnosable_kobs`, `kobs_le_k`, `D_counted_imp_obs` | Immediate channel (every observable event counted) |
| Prop. 3.7(a): refinement `obs = h ∘ obs'` preserves `D_{|·|}(n)` for every `n`; bound does not increase | `D_refine`, `diagnosable_refine`, `bound_refine` | Full |
| Prop. 3.7(b), first claim: the two-state witness, `S = ∅` diagnosable with `k = 1`, `S' = {q}` not diagnosable | `TwoState.diag_empty`, `TwoState.not_diag_q`, `TwoState.nonmono_add_probe` | Full, on the concrete automaton |
| Prop. 3.7(b), second claim: a probe set that is needed | `FourState.diag_r`, `FourState.not_diag_empty`, `FourState.nonmono_remove_probe` | On a four-state instance, not on the paper's running example |
| Lemma 4.6 (Simulation under a label map), both measures; `k ≤ k'`, `k_obs ≤ k'_obs` | `D_of_sim`, `diagnosable_of_sim`, `bound_of_sim` | Full |

The two concrete instances are proved by case analysis on the transition
table; single-transition facts close by `rfl`, `decide` and `simp`, all
checked by the kernel. `not_diag_q` and `not_diag_empty` go through the
verifier: they exhibit the reachable faulty-region node and its counted
self-loop and apply `not_diag_of_cycle`.

## What is not mechanized

* The delay transform (Definition 3.3) and the bound `k_obs ≤ k + d` of
  Eq. (3) for `d ≥ 1`. The general theorems apply to any automaton with a
  `counted` flag, so they hold for the transformed automaton `G^d`, but the
  transform is not constructed, and the finiteness of `M_obs` under a delayed
  channel (the delivery argument in the proof of Prop. 3.6) is not checked.
* Corollary 3.8, Proposition 3.9 (in-flight requests), Proposition 3.10
  (cost), the confirmability results (Definition 3.11, Proposition 3.12,
  Theorem 3.13), and the fix-search complexity (Theorem 4.8).
* The template semantics (Definitions 4.1-4.3), compiler correctness
  (Lemma 4.4, Corollary 4.5) and downgrade monotonicity (Theorem 4.7). Cases
  (i) and (iii) of Theorem 4.7 reduce on paper to Lemma 4.6 with a label map,
  which is mechanized; the reduction itself needs the semantics `O(c)`.
* The checker code (`diag/checker.py`) is not verified; the mechanization
  checks the mathematics it implements.
* The second claim of Prop. 3.7(b) is checked on a four-state automaton, not
  on the running example.

## Axioms

`#print axioms` (output in `axioms-output.txt`) reports only Lean's standard
axioms: `propext` for all theorems, and `Classical.choice` and `Quot.sound`
where a proof argues by contradiction or uses `simp` lemmas that depend on
them. No theorem depends on `sorryAx` or on `Lean.ofReduceBool`
(`native_decide`). `pairing`, `D_refine` and `diagnosable_refine` use
`propext` only; `not_diag_of_cycle` and the two non-diagnosability witnesses
use `propext` and `Quot.sound`.

## Checks

    grep -rn -E 'sorry|admit|native_decide' DidItCommit DidItCommit.lean

finds no occurrence in a proof (one comment in `Witness.lean` mentions
`native_decide` to say it is not used).
