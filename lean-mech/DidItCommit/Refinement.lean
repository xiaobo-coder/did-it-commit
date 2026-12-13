import DidItCommit.Defs

/-!
# Refinement of observations and simulation under a label map
(paper: Proposition 3.7(a) and Lemma 4.6)
-/

namespace DidItCommit

variable {Q E Λ Λ' : Type}

/-- The same automaton with another observation map. -/
def Automaton.relabel (A : Automaton Q E Λ) (obs' : E → Option Λ') : Automaton Q E Λ' :=
  ⟨A.step, A.init, obs', A.fault, A.counted⟩

/-- Extend `h : Λ' → Λ ∪ {ε}` to words, erasing `ε`. -/
def hword (h : Λ' → Option Λ) : List Λ' → List Λ
  | [] => []
  | a :: l => (h a).toList ++ hword h l

theorem hword_append (h : Λ' → Option Λ) (u v : List Λ') :
    hword h (u ++ v) = hword h u ++ hword h v := by
  induction u with
  | nil => rfl
  | cons a u ih => simp [hword, ih]

/-- `P = h ∘ P'` when `obs = h ∘ obs'`. -/
theorem proj_refine (obs : E → Option Λ) (obs' : E → Option Λ') (h : Λ' → Option Λ)
    (hobs : ∀ e, obs e = (obs' e).bind h) :
    ∀ w : List E, proj obs w = hword h (proj obs' w)
  | [] => rfl
  | e :: t => by
    have ih := proj_refine obs obs' h hobs t
    simp only [proj, hword_append, ih, hobs e]
    cases obs' e <;> simp [hword]

theorem Path.relabel {A : Automaton Q E Λ} {obs' : E → Option Λ'} {q q' : Q} {w : List E} :
    Path (A.relabel obs') q w q' ↔ Path A q w q' := by
  constructor
  · intro hp
    induction hp with
    | nil => exact Path.nil _
    | cons hs _ ih => exact Path.cons hs ih
  · intro hp
    induction hp with
    | nil => exact Path.nil _
    | cons hs _ ih => exact Path.cons hs ih

/-- **Proposition 3.7(a).** If `obs = h ∘ obs'` (with `h(ε) = ε`; the fault and
counted events are those of `A` under both labelings), then `D_{|·|}(n)` under
`obs` implies `D_{|·|}(n)` under `obs'`, for every `n`. -/
theorem D_refine (A : Automaton Q E Λ) (obs' : E → Option Λ') (h : Λ' → Option Λ)
    (hobs : ∀ e, A.obs e = (obs' e).bind h) (n : Nat)
    (hD : D A A.counted n) : D (A.relabel obs') (A.relabel obs').counted n := by
  intro s f t hf hL hlen w hw hp
  have hL' : Lang A (s ++ f :: t) := by
    obtain ⟨q, hq⟩ := hL; exact ⟨q, Path.relabel.mp hq⟩
  have hw' : Lang A w := by
    obtain ⟨q, hq⟩ := hw; exact ⟨q, Path.relabel.mp hq⟩
  have hp' : proj A.obs w = proj A.obs (s ++ f :: t) := by
    rw [proj_refine A.obs obs' h hobs, proj_refine A.obs obs' h hobs]
    exact congrArg (hword h) hp
  exact hD s f t hf hL' hlen w hw' hp'

/-- Proposition 3.7(a), diagnosability is preserved. -/
theorem diagnosable_refine (A : Automaton Q E Λ) (obs' : E → Option Λ') (h : Λ' → Option Λ)
    (hobs : ∀ e, A.obs e = (obs' e).bind h) (hd : Diagnosable A) :
    Diagnosable (A.relabel obs') :=
  let ⟨n, hn⟩ := hd
  ⟨n, D_refine A obs' h hobs n hn⟩

/-- Proposition 3.7(a), the bound does not increase: `k' ≤ k`. -/
theorem bound_refine (A : Automaton Q E Λ) (obs' : E → Option Λ') (h : Λ' → Option Λ)
    (hobs : ∀ e, A.obs e = (obs' e).bind h) {k k' : Nat}
    (hk : IsBound A A.counted k) (hk' : IsBound (A.relabel obs') (A.relabel obs').counted k') :
    k' ≤ k := by
  apply Classical.byContradiction
  intro hlt
  exact hk'.2 k (by omega) (D_refine A obs' h hobs k hk.1)

/-! ## Lemma 4.6: simulation under a label map -/

section Sim

variable {Q' E' : Type} (A : Automaton Q E Λ) (B : Automaton Q' E' Λ') (h : Λ → Λ')

/-- The two length measures of Definition 3.2. -/
inductive Measure | counted | obs

/-- The weight function of a measure on an automaton. -/
def Measure.wt {Q E Λ : Type} (A : Automaton Q E Λ) : Measure → E → Bool
  | .counted => A.counted
  | .obs => observable A.obs

/-- Event-by-event correspondence of two words: the image keeps the class and
the counted flag, and its label is `h` of the original label. -/
inductive Corr : List E → List E' → Prop
  | nil : Corr [] []
  | cons {e : E} {e' : E'} {u : List E} {u' : List E'} :
      B.obs e' = (A.obs e).map h → B.fault e' = A.fault e → B.counted e' = A.counted e →
      Corr u u' → Corr (e :: u) (e' :: u')

/-- The simulation hypothesis of Lemma 4.6 (on the completions). -/
def Simulates (R : Q → Q' → Prop) : Prop :=
  R A.init B.init ∧
  ∀ q q' e p, R q q' → A.step q e p →
    ∃ e' p', B.step q' e' p' ∧ R p p' ∧ B.obs e' = (A.obs e).map h ∧
      B.fault e' = A.fault e ∧ B.counted e' = A.counted e

variable {A B h}

theorem Corr.append {u v : List E} {u' v' : List E'} :
    Corr A B h u u' → Corr A B h v v' → Corr A B h (u ++ v) (u' ++ v') := by
  intro h1 h2
  induction h1 with
  | nil => exact h2
  | cons a b c _ ih => exact Corr.cons a b c ih

theorem Corr.proj {u : List E} {u' : List E'} (hc : Corr A B h u u') :
    proj B.obs u' = (proj A.obs u).map h := by
  induction hc with
  | nil => rfl
  | @cons e e' _ _ ho _ _ _ ih =>
    simp only [DidItCommit.proj, List.map_append, ih, ho]
    cases A.obs e <;> simp

theorem Corr.wlen {u : List E} {u' : List E'} (hc : Corr A B h u u') (m : Measure) :
    wlen (m.wt B) u' = wlen (m.wt A) u := by
  induction hc with
  | nil => rfl
  | @cons e e' _ _ ho _ hcnt _ ih =>
    cases m with
    | counted => simp only [DidItCommit.wlen, Measure.wt] at ih ⊢; rw [ih, hcnt]
    | obs =>
      simp only [DidItCommit.wlen, Measure.wt] at ih ⊢
      rw [ih]
      have : observable B.obs e' = observable A.obs e := by
        simp only [observable, ho]; cases A.obs e <;> rfl
      rw [this]

theorem Corr.hasF {u : List E} {u' : List E'} (hc : Corr A B h u u') :
    HasF B u' → HasF A u := by
  induction hc with
  | nil => rintro ⟨e, he, _⟩; simp at he
  | @cons e e' _ _ _ hf _ _ ih =>
    rintro ⟨x, hx, hxf⟩
    simp at hx
    rcases hx with rfl | hx
    · exact ⟨e, by simp, by rw [← hf]; exact hxf⟩
    · obtain ⟨y, hy, hyf⟩ := ih ⟨x, hx, hxf⟩
      exact ⟨y, by simp [hy], hyf⟩

theorem sim_path {R : Q → Q' → Prop} (hs : Simulates A B h R) {q p : Q} {u : List E}
    (hp : Path A q u p) : ∀ {q'}, R q q' → ∃ u' p', Path B q' u' p' ∧ R p p' ∧ Corr A B h u u' := by
  induction hp with
  | nil => intro q' hr; exact ⟨[], q', Path.nil _, hr, Corr.nil⟩
  | @cons q₀ q₁ _ e _ hst _ ih =>
    intro q' hr
    obtain ⟨e', p', hst', hr', ho, hf, hc⟩ := hs.2 q₀ q' e q₁ hr hst
    obtain ⟨u', p'', hp', hr'', hcorr⟩ := ih hr'
    exact ⟨e' :: u', p'', Path.cons hst' hp', hr'', Corr.cons ho hf hc hcorr⟩

/-- **Lemma 4.6 (Simulation under a label map).** If `G°` is simulated by `G'°`
through a relation that maps every event to one with label `h(obs e)`, the same
class and the same counted flag, then `D_ℓ(n)` in `G'` implies `D_ℓ(n)` in `G`,
for every `n` and both length measures. -/
theorem D_of_sim {R : Q → Q' → Prop} (hs : Simulates A B h R) (m : Measure) (n : Nat)
    (hD : D B (m.wt B) n) : D A (m.wt A) n := by
  intro s f t hf hL hlen w hw hp
  apply Classical.byContradiction
  intro hno
  obtain ⟨qe, hpath⟩ := hL
  obtain ⟨q₁, ps, pft⟩ := Path.split hpath
  cases pft with
  | @cons _ q₂ _ _ _ hst pt =>
    obtain ⟨s', p₁, ps', hr1, cs⟩ := sim_path hs ps hs.1
    obtain ⟨f', p₂, hst', hr2, ho, hff, hfc⟩ := hs.2 q₁ p₁ f q₂ hr1 hst
    obtain ⟨t', _, pt', _, ct⟩ := sim_path hs pt hr2
    obtain ⟨qw, hwp⟩ := hw
    obtain ⟨w', _, pw', _, cw⟩ := sim_path hs hwp hs.1
    have call : Corr A B h (s ++ f :: t) (s' ++ f' :: t') :=
      Corr.append cs (Corr.cons ho hff hfc ct)
    have hL' : Lang B (s' ++ f' :: t') := ⟨_, Path.append ps' (Path.cons hst' pt')⟩
    have hlen' : n ≤ wlen (m.wt B) t' := by rw [ct.wlen m]; exact hlen
    have hp' : proj B.obs w' = proj B.obs (s' ++ f' :: t') := by
      rw [cw.proj, call.proj, hp]
    exact hno (cw.hasF (hD s' f' t' (by rw [hff]; exact hf) hL' hlen' w' ⟨_, pw'⟩ hp'))

/-- Lemma 4.6, consequences: diagnosability transfers from `G'` to `G`, and
both bounds do not increase (`k ≤ k'`, `k_obs ≤ k'_obs`). -/
theorem diagnosable_of_sim {R : Q → Q' → Prop} (hs : Simulates A B h R)
    (hd : Diagnosable B) : Diagnosable A :=
  let ⟨n, hn⟩ := hd
  ⟨n, D_of_sim hs .counted n hn⟩

theorem bound_of_sim {R : Q → Q' → Prop} (hs : Simulates A B h R) (m : Measure) {k k' : Nat}
    (hk : IsBound A (m.wt A) k) (hk' : IsBound B (m.wt B) k') : k ≤ k' := by
  apply Classical.byContradiction
  intro hlt
  exact hk.2 k' (by omega) (D_of_sim hs m k' hk'.1)

end Sim

end DidItCommit
