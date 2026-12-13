/-!
# Definitions (paper: Definitions 3.1 and 3.2, completion paragraph, probe restriction)

A contract automaton with unobservable fault events and an observation map.
Runs are finite event words. The paper takes runs in the completion `G°`
(idle self-loops at dead ends); `completion` below builds it, and every
general theorem is stated for an arbitrary automaton, so it applies to `G°`
(and to `(G|_S)°`) directly.

Core Lean 4 only; no Mathlib.
-/

namespace DidItCommit

/-- A contract automaton `G = (Q, Σ, δ, q₀, obs, cls)` for one fault class `F`
(Definition 3.1). `obs e = none` is the empty label `ε`. `fault e = true` iff
`e ∈ F`. `counted e` marks counted events (all events except the deliveries of
the delay transform). -/
structure Automaton (Q E Λ : Type) where
  step    : Q → E → Q → Prop
  init    : Q
  obs     : E → Option Λ
  fault   : E → Bool
  counted : E → Bool

variable {Q E Λ : Type}

/-- Projection `P` (Eq. 1): erase unobservable events. -/
def proj (obs : E → Option Λ) : List E → List Λ
  | [] => []
  | e :: t => (obs e).toList ++ proj obs t

/-- Weighted length: `|t|` with `wt = counted`, `|t|_obs` with `wt = observable`. -/
def wlen (wt : E → Bool) : List E → Nat
  | [] => 0
  | e :: t => (wt e).toNat + wlen wt t

/-- The observable-event indicator, so that `wlen (observable obs) t = |P(t)|`. -/
def observable (obs : E → Option Λ) (e : E) : Bool := (obs e).isSome

/-- A run of the automaton from `q` to `q'` labelled by the word `w`
(a statement about a run fixes one state path that the word labels). -/
inductive Path (A : Automaton Q E Λ) : Q → List E → Q → Prop
  | nil (q : Q) : Path A q [] q
  | cons {q q' q'' : Q} {e : E} {w : List E} :
      A.step q e q' → Path A q' w q'' → Path A q (e :: w) q''

/-- `L`: the finite runs from the initial state (prefix-closed). -/
def Lang (A : Automaton Q E Λ) (w : List E) : Prop := ∃ q, Path A A.init w q

/-- `w` contains an `F` event. -/
def HasF (A : Automaton Q E Λ) (w : List E) : Prop := ∃ e, e ∈ w ∧ A.fault e = true

/-- Condition `D_ℓ(n)` of Eq. (2), with the length measure `ℓ = wlen wt`.
A run in `Ψ_F` is written `s ++ [f]` with `f ∈ F`; its continuation is `t`. -/
def D (A : Automaton Q E Λ) (wt : E → Bool) (n : Nat) : Prop :=
  ∀ (s : List E) (f : E) (t : List E),
    A.fault f = true → Lang A (s ++ f :: t) → n ≤ wlen wt t →
    ∀ w, Lang A w → proj A.obs w = proj A.obs (s ++ f :: t) → HasF A w

/-- `F` is diagnosable: `D_{|·|}(n)` for some `n` (Definition 3.2). -/
def Diagnosable (A : Automaton Q E Λ) : Prop := ∃ n, D A A.counted n

/-- `k` is the least `n` with `D_ℓ(n)`: the detection bound for measure `wt`.
`IsBound A A.counted k` is the paper's `k`;
`IsBound A (observable A.obs) k` is the paper's `k_obs`. -/
def IsBound (A : Automaton Q E Λ) (wt : E → Bool) (k : Nat) : Prop :=
  D A wt k ∧ ∀ m, m < k → ¬ D A wt m

/-- Fault events are unobservable (assumption of Definition 3.1). -/
def FaultsUnobs (A : Automaton Q E Λ) : Prop :=
  ∀ e, A.fault e = true → A.obs e = none

/-- Completion `G°`: add an unobservable, counted, fault-free `idle` self-loop
(`none`) at every state without outgoing transitions. -/
def completion (A : Automaton Q E Λ) : Automaton Q (Option E) Λ where
  step q e q' :=
    match e with
    | none => q' = q ∧ ∀ e₀ q₀, ¬ A.step q e₀ q₀
    | some e₀ => A.step q e₀ q'
  init := A.init
  obs e := match e with | none => none | some e₀ => A.obs e₀
  fault e := match e with | none => false | some e₀ => A.fault e₀
  counted e := match e with | none => true | some e₀ => A.counted e₀

/-- Static probe policy `G|_S`: keep only the transitions whose event passes
`keep` (non-probe events, and probes in `S`). Runs are then taken in
`completion (restrict G keep)`, i.e. `(G|_S)°`. -/
def restrict (A : Automaton Q E Λ) (keep : E → Bool) : Automaton Q E Λ :=
  { A with step := fun q e q' => A.step q e q' ∧ keep e = true }

/-! ## Basic list lemmas -/

theorem proj_append (obs : E → Option Λ) (u v : List E) :
    proj obs (u ++ v) = proj obs u ++ proj obs v := by
  induction u with
  | nil => rfl
  | cons e u ih =>
    simp [proj, ih]

theorem proj_cons_unobs (obs : E → Option Λ) {e : E} (h : obs e = none) (t : List E) :
    proj obs (e :: t) = proj obs t := by
  simp [proj, h]

theorem wlen_append (wt : E → Bool) (u v : List E) :
    wlen wt (u ++ v) = wlen wt u + wlen wt v := by
  induction u with
  | nil => simp [wlen]
  | cons e u ih => simp only [List.cons_append, wlen, ih]; omega

theorem wlen_mono {wt₁ wt₂ : E → Bool} (h : ∀ e, wt₁ e = true → wt₂ e = true) :
    ∀ t : List E, wlen wt₁ t ≤ wlen wt₂ t
  | [] => Nat.le_refl _
  | e :: t => by
    have ih := wlen_mono h t
    simp only [wlen]
    cases h1 : wt₁ e
    · cases wt₂ e <;> simp <;> omega
    · simp [h e h1]; omega

theorem wlen_le_length (wt : E → Bool) : ∀ t : List E, wlen wt t ≤ t.length
  | [] => Nat.le_refl _
  | e :: t => by
    have := wlen_le_length wt t
    simp only [wlen, List.length_cons]
    cases wt e <;> simp <;> omega

/-- `|P(t)| = wlen (observable obs) t`. -/
theorem wlen_observable (obs : E → Option Λ) :
    ∀ t : List E, wlen (observable obs) t = (proj obs t).length
  | [] => rfl
  | e :: t => by
    have ih := wlen_observable obs t
    have ho : (observable obs e).toNat = (obs e).toList.length := by
      cases h : obs e <;> simp [observable, h]
    simp only [wlen, proj, List.length_append, ih]
    rw [ho]

theorem proj_split (obs : E → Option Λ) :
    ∀ (w : List E) (a b : List Λ), proj obs w = a ++ b →
      ∃ w₁ w₂, w = w₁ ++ w₂ ∧ proj obs w₁ = a ∧ proj obs w₂ = b
  | w, [], b, h => ⟨[], w, rfl, rfl, by simpa using h⟩
  | [], x :: a, b, h => by simp [proj] at h
  | e :: w, x :: a, b, h => by
    cases he : obs e with
    | none =>
      rw [proj_cons_unobs obs he] at h
      obtain ⟨w₁, w₂, h1, h2, h3⟩ := proj_split obs w (x :: a) b h
      exact ⟨e :: w₁, w₂, by simp [h1], by rw [proj_cons_unobs obs he]; exact h2, h3⟩
    | some y =>
      simp [proj, he] at h
      obtain ⟨hxy, h⟩ := h
      obtain ⟨w₁, w₂, h1, h2, h3⟩ := proj_split obs w a b h
      exact ⟨e :: w₁, w₂, by simp [h1], by simp [proj, he, h2, hxy], h3⟩

/-! ## Path lemmas -/

variable {A : Automaton Q E Λ}

theorem Path.append {q q' q'' : Q} {u v : List E} :
    Path A q u q' → Path A q' v q'' → Path A q (u ++ v) q'' := by
  intro h1 h2
  induction h1 with
  | nil => exact h2
  | cons hs _ ih => exact Path.cons hs (ih h2)

theorem Path.split {q q'' : Q} {u v : List E} :
    Path A q (u ++ v) q'' → ∃ q', Path A q u q' ∧ Path A q' v q'' := by
  induction u generalizing q with
  | nil => intro h; exact ⟨q, Path.nil q, h⟩
  | cons e u ih =>
    intro h
    cases h with
    | cons hs hp =>
      obtain ⟨q', h1, h2⟩ := ih hp
      exact ⟨q', Path.cons hs h1, h2⟩

theorem Path.single {q q' : Q} {e : E} (h : A.step q e q') : Path A q [e] q' :=
  Path.cons h (Path.nil q')

/-- Prefix closure of `L`. -/
theorem Lang.prefix {u v : List E} (h : Lang A (u ++ v)) : Lang A u := by
  obtain ⟨q, hq⟩ := h
  obtain ⟨q', h1, _⟩ := Path.split hq
  exact ⟨q', h1⟩

/-! ## Monotonicity of `D` -/

theorem D_mono_n {wt : E → Bool} {n m : Nat} (hnm : n ≤ m) (h : D A wt n) : D A wt m :=
  fun s f t hf hL hlen w hw hp => h s f t hf hL (Nat.le_trans hnm hlen) w hw hp

theorem D_mono_wt {wt₁ wt₂ : E → Bool} (hw : ∀ e, wt₂ e = true → wt₁ e = true) {n : Nat}
    (h : D A wt₁ n) : D A wt₂ n :=
  fun s f t hf hL hlen w hwL hp =>
    h s f t hf hL (Nat.le_trans hlen (wlen_mono hw t)) w hwL hp

/-- A diagnosable class has a (least) detection bound. -/
theorem exists_bound {wt : E → Bool} (h : ∃ n, D A wt n) : ∃ k, IsBound A wt k := by
  obtain ⟨n, hn⟩ := h
  induction n with
  | zero => exact ⟨0, hn, fun m hm => absurd hm (Nat.not_lt_zero m)⟩
  | succ n ih =>
    by_cases hD : D A wt n
    · exact ih hD
    · refine ⟨n + 1, hn, fun m hm hDm => hD (D_mono_n (by omega) hDm)⟩

/-- Bounds are unique. -/
theorem IsBound.unique {wt : E → Bool} {k k' : Nat} (h : IsBound A wt k)
    (h' : IsBound A wt k') : k = k' := by
  rcases Nat.lt_trichotomy k k' with hlt | heq | hgt
  · exact absurd h.1 (h'.2 k hlt)
  · exact heq
  · exact absurd h'.1 (h.2 k' hgt)

/-- Eq. (3) with `d = 0` (immediate channel): if every observable event is
counted, then `D_{|·|}(n) ⇒ D_{|·|_obs}(n)` and `k_obs ≤ k`. -/
theorem D_counted_imp_obs (himm : ∀ e, observable A.obs e = true → A.counted e = true)
    {n : Nat} (h : D A A.counted n) : D A (observable A.obs) n := by
  refine fun s f t hf hL hlen w hw hp => h s f t hf hL ?_ w hw hp
  exact Nat.le_trans hlen (wlen_mono himm t)

theorem kobs_le_k (himm : ∀ e, observable A.obs e = true → A.counted e = true)
    {k kobs : Nat} (hk : IsBound A A.counted k) (hkobs : IsBound A (observable A.obs) kobs) :
    kobs ≤ k := by
  apply Classical.byContradiction
  intro hlt
  exact hkobs.2 k (by omega) (D_counted_imp_obs himm hk.1)

end DidItCommit
