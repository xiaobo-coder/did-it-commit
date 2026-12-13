import DidItCommit.Verifier

/-!
# Non-monotonicity in the probe set (paper: Proposition 3.7(b))

Two concrete instances, both in the completion of a static restriction
`(G|_S)°`, with every event counted (immediate channel).

* `TwoState`: the paper's two-state witness. Adding the probe `q`
  (`∅ ⊂ {q}`) breaks diagnosability: with `S = ∅`, `F` is diagnosable with
  `k = 1`; with `S = {q}`, it is not.
* `FourState`: a small instance of the second claim of 3.7(b) (a probe set
  that is needed): with `S = {r}`, `F` is diagnosable with `k = 1`; with
  `S = ∅`, it is not. (The paper uses the running example for this claim;
  this four-state automaton is a smaller instance of the same claim.)

Finite facts about single transitions are discharged by `rfl`/`decide`/`simp`
on the concrete transition table (kernel-checked; no `native_decide`).
-/

namespace DidItCommit

/-! ## The two-state witness -/

namespace TwoState

inductive St | s0 | s1
  deriving DecidableEq, Repr

inductive Ev | b | f | q
  deriving DecidableEq, Repr

inductive Lab | lb | lq
  deriving DecidableEq, Repr

open St Ev Lab

/-- From state 0, `b` leads to state 1 and the probe `q` loops; from state 1,
the fault `f` returns to state 0 and `q` loops. -/
def tbl : St → Ev → St → Bool
  | s0, b, s1 => true
  | s0, q, s0 => true
  | s1, f, s0 => true
  | s1, q, s1 => true
  | _, _, _ => false

def G : Automaton St Ev Lab where
  step x e y := tbl x e y = true
  init := s0
  obs e := match e with | b => some lb | q => some lq | f => none
  fault e := match e with | f => true | _ => false
  counted _ := true

/-- `G|_S` for `S = ∅` (drop the probe `q`) and `S = {q}`. -/
def keepEmpty : Ev → Bool := fun e => match e with | q => false | _ => true
def keepQ : Ev → Bool := fun _ => true

abbrev GE := completion (restrict G keepEmpty)
abbrev GQ := completion (restrict G keepQ)

theorem hF_E : FaultsUnobs GE := by
  intro e he; cases e with
  | none => cases he
  | some e => cases e <;> first | rfl | cases he

theorem hF_Q : FaultsUnobs GQ := by
  intro e he; cases e with
  | none => cases he
  | some e => cases e <;> first | rfl | cases he

/-- In `(G|_∅)°` the only moves are `s0 -b-> s1` and `s1 -f-> s0`; no idle. -/
theorem stepE {x : St} {e : Option Ev} {y : St} (h : GE.step x e y) :
    (x = s0 ∧ e = some b ∧ y = s1) ∨ (x = s1 ∧ e = some f ∧ y = s0) := by
  cases e with
  | none =>
    obtain ⟨_, hidle⟩ := h
    cases x
    · exact absurd ⟨rfl, rfl⟩ (hidle b s1)
    · exact absurd ⟨rfl, rfl⟩ (hidle f s0)
  | some e =>
    obtain ⟨h1, h2⟩ := h
    cases x <;> cases e <;> cases y <;> simp_all [G, tbl, keepEmpty]

theorem free_len {x y : St} {w : List (Option Ev)} (hx : x = s0) (hw : Path GE x w y)
    (hfree : ¬ HasF GE w) : w.length ≤ 1 := by
  cases hw with
  | nil => simp
  | @cons _ z _ e w' hs hp =>
    rcases stepE hs with ⟨_, rfl, rfl⟩ | ⟨h, _, _⟩
    · cases hp with
      | nil => simp
      | @cons _ _ _ e' _ hs' _ =>
        rcases stepE hs' with ⟨h, _, _⟩ | ⟨_, rfl, _⟩
        · cases h
        · exact absurd ⟨some f, by simp, rfl⟩ hfree
    · subst hx; cases h

theorem proj_len_le (obs : Option Ev → Option Lab) (w : List (Option Ev)) :
    (proj obs w).length ≤ w.length := by
  rw [← wlen_observable]; exact wlen_le_length _ w

/-- **Proposition 3.7(b), witness part 1.** With `S = ∅`, `F` is diagnosable with
`k = 1`. -/
theorem diag_empty : IsBound GE GE.counted 1 := by
  refine ⟨?_, ?_⟩
  · intro s fe t hf hL hlen w hw hp
    apply Classical.byContradiction
    intro hfree
    obtain ⟨qe, hpath⟩ := hL
    obtain ⟨q₁, ps, pft⟩ := Path.split hpath
    cases pft with
    | @cons _ q₂ _ _ _ hst pt =>
      rcases stepE hst with ⟨_, rfl, _⟩ | ⟨rfl, rfl, rfl⟩
      · cases hf
      · -- `s` reaches `s1`, so its projection is nonempty.
        have hs1 : 1 ≤ (proj GE.obs s).length := by
          cases ps with
          | @cons _ z _ e _ hs _ =>
            rcases stepE hs with ⟨_, rfl, _⟩ | ⟨h, _, _⟩
            · simp [proj, GE, completion, restrict, G]
            · cases h
        -- `t` starts in `s0` and is nonempty, so it starts with `b`.
        have ht1 : 1 ≤ (proj GE.obs t).length := by
          cases pt with
          | nil => simp [wlen] at hlen
          | @cons _ z _ e _ hs _ =>
            rcases stepE hs with ⟨_, rfl, _⟩ | ⟨h, _, _⟩
            · simp [proj, GE, completion, restrict, G]
            · cases h
        obtain ⟨qw, hwp⟩ := hw
        have h1 := free_len rfl hwp hfree
        have h2 := proj_len_le GE.obs w
        have h3 := congrArg List.length hp
        simp only [proj_append, List.length_append] at h3
        have h4 : proj GE.obs (some f :: t) = proj GE.obs t := rfl
        rw [h4] at h3
        omega
  · intro m hm hD
    have hm0 : m = 0 := by omega
    subst hm0
    have hL : Lang GE ([some b] ++ some f :: []) :=
      ⟨s0, Path.cons (q' := s1) ⟨rfl, rfl⟩ (Path.cons (q' := s0) ⟨rfl, rfl⟩ (Path.nil s0))⟩
    obtain ⟨e, he, hfe⟩ :=
      hD [some b] (some f) [] rfl hL (Nat.le_refl _) [some b]
        ⟨s1, Path.cons (q' := s1) ⟨rfl, rfl⟩ (Path.nil s1)⟩ rfl
    simp at he; subst he; cases hfe

/-- **Proposition 3.7(b), witness part 2.** With `S' = {q}`, `F` is not
diagnosable: the faulty run `b f q^ω` and the fault-free run `b q^ω` have the
same projection. Proved through the verifier (Proposition 3.6(a), ⇐): the node
`(s0, 1, s1)` is reachable and carries the counted self-loop `(q, q)`. -/
theorem not_diag_q : ¬ Diagnosable GQ := by
  have hr : Reach GQ (vinit GQ) (s0, true, s1) :=
    ⟨_, _, VPath.cons (VStep.v3 (a := lb) (e₁ := some b) (e₂ := some b) (q₁' := s1) (q₂' := s1)
              ⟨rfl, rfl⟩ ⟨rfl, rfl⟩ rfl rfl rfl)
            (VPath.cons (VStep.v1 (e := some f) (q₁' := s0) ⟨rfl, rfl⟩ rfl) (VPath.nil _))⟩
  have hc : CMove GQ GQ.counted (s0, true, s1) (s0, true, s1) :=
    ⟨_, _, VPath.single (VStep.v3 (a := lq) (e₁ := some q) (e₂ := some q)
              ⟨rfl, rfl⟩ ⟨rfl, rfl⟩ rfl rfl rfl), by decide⟩
  exact not_diag_of_cycle hF_Q hr rfl hc

/-- **Proposition 3.7(b), first claim.** Probe sets `∅ ⊂ {q}` with `F`
diagnosable in `G|_∅` but not in `G|_{q}`. -/
theorem nonmono_add_probe : Diagnosable GE ∧ ¬ Diagnosable GQ :=
  ⟨⟨1, diag_empty.1⟩, not_diag_q⟩

end TwoState

/-! ## A four-state instance of the second claim -/

namespace FourState

inductive St | r0 | r1 | r2 | r3
  deriving DecidableEq, Repr

inductive Ev | b | f | u | ry | rn
  deriving DecidableEq, Repr

inductive Lab | lb | lyes | lno
  deriving DecidableEq, Repr

open St Ev Lab

/-- After `b`, either the fault `f` (to `r2`) or a fault-free hidden event `u`
(to `r3`). The probe `r` answers `yes` in `r2` (event `ry`) and `no` in `r3`
(event `rn`). -/
def tbl : St → Ev → St → Bool
  | r0, b, r1 => true
  | r1, f, r2 => true
  | r1, u, r3 => true
  | r2, ry, r2 => true
  | r3, rn, r3 => true
  | _, _, _ => false

def G : Automaton St Ev Lab where
  step x e y := tbl x e y = true
  init := r0
  obs e := match e with | b => some lb | ry => some lyes | rn => some lno | _ => none
  fault e := match e with | f => true | _ => false
  counted _ := true

def keepEmpty : Ev → Bool := fun e => match e with | ry => false | rn => false | _ => true
def keepR : Ev → Bool := fun _ => true

abbrev GE := completion (restrict G keepEmpty)
abbrev GR := completion (restrict G keepR)

theorem hF_E : FaultsUnobs GE := by
  intro e he; cases e with
  | none => cases he
  | some e => cases e <;> first | rfl | cases he

theorem hF_R : FaultsUnobs GR := by
  intro e he; cases e with
  | none => cases he
  | some e => cases e <;> first | rfl | cases he

/-- Moves of `(G|_{r})°`; no idle, since every state has a move. -/
theorem stepR {x : St} {e : Option Ev} {y : St} (h : GR.step x e y) :
    (x = r0 ∧ e = some b ∧ y = r1) ∨ (x = r1 ∧ e = some f ∧ y = r2) ∨
    (x = r1 ∧ e = some u ∧ y = r3) ∨ (x = r2 ∧ e = some ry ∧ y = r2) ∨
    (x = r3 ∧ e = some rn ∧ y = r3) := by
  cases e with
  | none =>
    obtain ⟨_, hidle⟩ := h
    cases x
    · exact absurd ⟨rfl, rfl⟩ (hidle b r1)
    · exact absurd ⟨rfl, rfl⟩ (hidle f r2)
    · exact absurd ⟨rfl, rfl⟩ (hidle ry r2)
    · exact absurd ⟨rfl, rfl⟩ (hidle rn r3)
  | some e =>
    obtain ⟨h1, h2⟩ := h
    cases x <;> cases e <;> cases y <;> simp_all [G, tbl, keepR]

/-- An `F`-free run of `(G|_{r})°` from a state other than `r2` never shows `yes`. -/
theorem free_no_yes {x y : St} {w : List (Option Ev)} (hw : Path GR x w y) (hx : x ≠ r2)
    (hfree : ∀ e, e ∈ w → GR.fault e = false) : lyes ∉ proj GR.obs w := by
  induction hw with
  | nil => simp [proj]
  | @cons x z _ e w' hs _ ih =>
    have hfe := hfree e (by simp)
    have ih' := fun hz => ih hz (fun e' he' => hfree e' (by simp [he']))
    rcases stepR hs with ⟨_, rfl, rfl⟩ | ⟨_, rfl, _⟩ | ⟨_, rfl, rfl⟩ | ⟨rfl, _, _⟩ | ⟨_, rfl, rfl⟩
    · simpa [proj, GR, completion, restrict, G] using ih' (by decide)
    · cases hfe
    · simpa [proj, GR, completion, restrict, G] using ih' (by decide)
    · exact absurd rfl hx
    · simpa [proj, GR, completion, restrict, G] using ih' (by decide)

/-- With `S = {r}`, `F` is diagnosable with `k = 1`. -/
theorem diag_r : IsBound GR GR.counted 1 := by
  refine ⟨?_, ?_⟩
  · intro s fe t hf hL hlen w hw hp
    apply Classical.byContradiction
    intro hno
    have hfree : ∀ e, e ∈ w → GR.fault e = false := by
      intro e he; cases h : GR.fault e
      · rfl
      · exact absurd ⟨e, he, h⟩ hno
    obtain ⟨qe, hpath⟩ := hL
    obtain ⟨q₁, ps, pft⟩ := Path.split hpath
    cases pft with
    | @cons _ q₂ _ _ _ hst pt =>
      rcases stepR hst with ⟨_, rfl, _⟩ | ⟨rfl, rfl, rfl⟩ | ⟨_, rfl, _⟩ | ⟨_, rfl, _⟩ | ⟨_, rfl, _⟩
      · cases hf
      · have hyes : lyes ∈ proj GR.obs t := by
          cases pt with
          | nil => simp [wlen] at hlen
          | @cons _ z _ e _ hs _ =>
            rcases stepR hs with ⟨h, _, _⟩ | ⟨h, _, _⟩ | ⟨h, _, _⟩ | ⟨_, rfl, _⟩ | ⟨h, _, _⟩
            all_goals first | cases h | simp [proj, GR, completion, restrict, G]
        obtain ⟨qw, hwp⟩ := hw
        apply free_no_yes hwp (by decide) hfree
        rw [hp, proj_append]
        exact List.mem_append_right _ hyes
      all_goals cases hf
  · intro m hm hD
    have hm0 : m = 0 := by omega
    subst hm0
    have hL : Lang GR ([some b] ++ some f :: []) :=
      ⟨r2, Path.cons (q' := r1) ⟨rfl, rfl⟩ (Path.cons (q' := r2) ⟨rfl, rfl⟩ (Path.nil r2))⟩
    obtain ⟨e, he, hfe⟩ :=
      hD [some b] (some f) [] rfl hL (Nat.le_refl _) [some b]
        ⟨r1, Path.cons (q' := r1) ⟨rfl, rfl⟩ (Path.nil r1)⟩ rfl
    simp at he; subst he; cases hfe

/-- With `S = ∅`, `F` is not diagnosable: after `b f` and after `b u` the agent
sees nothing more, and both runs idle forever. Verifier node `(r2, 1, r3)` is
reachable and carries the counted idle self-loop of copy 1. -/
theorem not_diag_empty : ¬ Diagnosable GE := by
  have idle2 : GE.step r2 none r2 := by
    refine ⟨rfl, ?_⟩
    intro e z ⟨h1, h2⟩
    cases e <;> cases z <;> simp_all [G, tbl, keepEmpty]
  have hr : Reach GE (vinit GE) (r2, true, r3) :=
    ⟨_, _, VPath.cons (VStep.v3 (a := lb) (e₁ := some b) (e₂ := some b) (q₁' := r1) (q₂' := r1)
              ⟨rfl, rfl⟩ ⟨rfl, rfl⟩ rfl rfl rfl)
            (VPath.cons (VStep.v1 (e := some f) (q₁' := r2) ⟨rfl, rfl⟩ rfl)
            (VPath.cons (VStep.v2 (e := some u) (q₂' := r3) ⟨rfl, rfl⟩ rfl rfl) (VPath.nil _)))⟩
  have hc : CMove GE GE.counted (r2, true, r3) (r2, true, r3) :=
    ⟨_, _, VPath.single (VStep.v1 (e := none) idle2 rfl), by decide⟩
  exact not_diag_of_cycle hF_E hr rfl hc

/-- **Proposition 3.7(b), second claim.** Probe sets `∅ ⊂ {r}` with `F`
diagnosable in `G|_{r}` but not in `G|_∅`. -/
theorem nonmono_remove_probe : Diagnosable GR ∧ ¬ Diagnosable GE :=
  ⟨⟨1, diag_r.1⟩, not_diag_empty⟩

end FourState

end DidItCommit
