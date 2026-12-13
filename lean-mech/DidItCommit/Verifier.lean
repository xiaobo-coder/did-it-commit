import DidItCommit.Defs

/-!
# Twin-plant verifier (paper: Definition 3.4, Lemma 3.5, Proposition 3.6)

`VStep` is the move relation of Eq. (4a)-(4c); `VPath` records, for a path,
the copy-1 events and the copy-2 events in order. The theorems are stated for
an arbitrary automaton, so they apply to the completion `G°` and to every
restriction `(G|_S)°`, and for an arbitrary length measure `wt`, which covers
both counting conventions (`wt = counted` for `k`, `wt = observable obs` for
`k_obs`).
-/

namespace DidItCommit

variable {Q E Λ : Type} {A : Automaton Q E Λ}

/-- Verifier moves, Eq. (4a)-(4c). Nodes are `(q₁, f, q₂)`.
The first `Option E` is the copy-1 event, the second the copy-2 event. -/
inductive VStep (A : Automaton Q E Λ) : Q × Bool × Q → Option E → Option E → Q × Bool × Q → Prop
  /-- (4a) copy 1 alone takes an unobservable event and records `F`. -/
  | v1 {q₁ q₁' q₂ : Q} {f : Bool} {e : E} :
      A.step q₁ e q₁' → A.obs e = none →
      VStep A (q₁, f, q₂) (some e) none (q₁', f || A.fault e, q₂)
  /-- (4b) copy 2 alone takes an unobservable non-fault event. -/
  | v2 {q₁ q₂ q₂' : Q} {f : Bool} {e : E} :
      A.step q₂ e q₂' → A.obs e = none → A.fault e = false →
      VStep A (q₁, f, q₂) none (some e) (q₁, f, q₂')
  /-- (4c) both copies move on the same observable label. -/
  | v3 {q₁ q₁' q₂ q₂' : Q} {f : Bool} {e₁ e₂ : E} {a : Λ} :
      A.step q₁ e₁ q₁' → A.step q₂ e₂ q₂' → A.obs e₁ = some a → A.obs e₂ = some a →
      A.fault e₂ = false →
      VStep A (q₁, f, q₂) (some e₁) (some e₂) (q₁', f, q₂')

/-- Verifier paths with their copy-1 and copy-2 event words. -/
inductive VPath (A : Automaton Q E Λ) : Q × Bool × Q → List E → List E → Q × Bool × Q → Prop
  | nil (n : Q × Bool × Q) : VPath A n [] [] n
  | cons {n n' n'' : Q × Bool × Q} {o₁ o₂ : Option E} {u w : List E} :
      VStep A n o₁ o₂ n' → VPath A n' u w n'' →
      VPath A n (o₁.toList ++ u) (o₂.toList ++ w) n''

/-- Initial node `(q₀, 0, q₀)`. -/
def vinit (A : Automaton Q E Λ) : Q × Bool × Q := (A.init, false, A.init)

/-- Reachability in the verifier. -/
def Reach (A : Automaton Q E Λ) (n n' : Q × Bool × Q) : Prop := ∃ u w, VPath A n u w n'

/-- `x` is connected to `y` by a verifier path with at least one move of weight 1
(for `wt = counted`: a counted move). `CMove A wt x x` is a cycle through `x`
that contains such a move. -/
def CMove (A : Automaton Q E Λ) (wt : E → Bool) (x y : Q × Bool × Q) : Prop :=
  ∃ c₁ c₂, VPath A x c₁ c₂ y ∧ 1 ≤ wlen wt c₁

/-- Bounded ambiguity `Amb(n)`: a path from the initial node to a node entered by
an `F` move (type 4a with `e ∈ F`), followed by a path, necessarily in the faulty
region, whose copy-1 events have weight at least `n`. -/
def Amb (A : Automaton Q E Λ) (wt : E → Bool) (n : Nat) : Prop :=
  ∃ (n₁ n₂ n₃ : Q × Bool × Q) (s : List E) (f : E) (t w₁ w₂ : List E),
    VPath A (vinit A) s w₁ n₁ ∧ VStep A n₁ (some f) none n₂ ∧ A.fault f = true ∧
    VPath A n₂ t w₂ n₃ ∧ n ≤ wlen wt t

/-! ## Elementary path facts -/

theorem VPath.append {n n' n'' : Q × Bool × Q} {u w u' w' : List E} :
    VPath A n u w n' → VPath A n' u' w' n'' → VPath A n (u ++ u') (w ++ w') n'' := by
  intro h1 h2
  induction h1 with
  | nil => exact h2
  | cons hs _ ih =>
    rw [List.append_assoc, List.append_assoc]
    exact VPath.cons hs (ih h2)

theorem VPath.single {n n' : Q × Bool × Q} {o₁ o₂ : Option E} (h : VStep A n o₁ o₂ n') :
    VPath A n o₁.toList o₂.toList n' := by
  have := VPath.cons h (VPath.nil n')
  simpa using this

/-- Soundness of verifier paths: they pair a run of copy 1 with an `F`-free run of
copy 2 with the same projection, and the flag records whether copy 1 took `F`. -/
theorem VPath.sound (hF : FaultsUnobs A) {n n' : Q × Bool × Q} {u w : List E}
    (h : VPath A n u w n') :
    Path A n.1 u n'.1 ∧ Path A n.2.2 w n'.2.2 ∧ proj A.obs u = proj A.obs w ∧
      (∀ e, e ∈ w → A.fault e = false) ∧ n'.2.1 = (n.2.1 || u.any A.fault) := by
  induction h with
  | nil n => exact ⟨Path.nil _, Path.nil _, rfl, fun e he => by simp at he, by simp⟩
  | cons hs _ ih =>
    obtain ⟨ih1, ih2, ih3, ih4, ih5⟩ := ih
    cases hs with
    | v1 hst hobs =>
      refine ⟨Path.cons hst ih1, ih2, ?_, ih4, ?_⟩
      · simp [proj, hobs, ih3]
      · simp [ih5, Bool.or_assoc]
    | v2 hst hobs hnf =>
      refine ⟨ih1, Path.cons hst ih2, ?_, ?_, ?_⟩
      · simp [proj, hobs, ih3]
      · intro e he
        simp at he
        rcases he with rfl | he
        · exact hnf
        · exact ih4 e he
      · simpa using ih5
    | @v3 _ _ _ _ _ e₁ e₂ _ hst1 hst2 hobs1 hobs2 hnf =>
      have hnf1 : A.fault e₁ = false := by
        cases hf1 : A.fault e₁
        · rfl
        · have := hF _ hf1; rw [this] at hobs1; cases hobs1
      refine ⟨Path.cons hst1 ih1, Path.cons hst2 ih2, ?_, ?_, ?_⟩
      · simp [proj, hobs1, hobs2, ih3]
      · intro e he
        simp at he
        rcases he with rfl | he
        · exact hnf
        · exact ih4 e he
      · simp [ih5, hnf1]

/-- Copy 2 alone follows an unobservable `F`-free run. -/
theorem VPath.copy2 {q₁ : Q} {f : Bool} {q₂ q₂' : Q} {w : List E}
    (hw : Path A q₂ w q₂') (hp : proj A.obs w = []) (hfree : ∀ e, e ∈ w → A.fault e = false) :
    VPath A (q₁, f, q₂) [] w (q₁, f, q₂') := by
  induction hw with
  | nil => exact VPath.nil _
  | @cons _ _ _ e w' hs _ ih =>
    have hp' := hp
    simp only [proj] at hp'
    have hobs : A.obs e = none := by
      cases h : A.obs e
      · rfl
      · rw [h] at hp'; simp at hp'
    rw [proj_cons_unobs _ hobs] at hp
    have := VPath.cons (VStep.v2 (q₁ := q₁) (f := f) hs hobs (hfree e (by simp)))
      (ih hp (fun e' he' => hfree e' (by simp [he'])))
    simpa using this

/-- **Lemma 3.5 (Pairing).** Two runs with equal projections, the second
`F`-free, are the copy-1 and copy-2 words of a verifier path. Stated from an
arbitrary node, which the bounded characterization needs. -/
theorem pairing {q₁ q₁' : Q} {u : List E} (hu : Path A q₁ u q₁') :
    ∀ {q₂ q₂' : Q} {w : List E} (f : Bool), Path A q₂ w q₂' →
      proj A.obs u = proj A.obs w → (∀ e, e ∈ w → A.fault e = false) →
      ∃ f', VPath A (q₁, f, q₂) u w (q₁', f', q₂') := by
  induction hu with
  | nil q =>
    intro q₂ q₂' w f hw hp hfree
    exact ⟨f, VPath.copy2 hw (by simpa [proj] using hp.symm) hfree⟩
  | @cons q₁ qa q₁' e u' hs hp ih =>
    intro q₂ q₂' w f hw hproj hfree
    cases he : A.obs e with
    | none =>
      rw [proj_cons_unobs _ he] at hproj
      obtain ⟨f', hv⟩ := ih (f || A.fault e) hw hproj hfree
      have := VPath.cons (VStep.v1 (q₂ := q₂) (f := f) hs he) hv
      exact ⟨f', by simpa using this⟩
    | some a =>
      revert hproj hfree
      induction hw generalizing f with
      | nil => intro hproj _; simp [proj, he] at hproj
      | @cons q₂ qb q₂'' e₂ w' hs2 hp2 ih2 =>
        intro hproj hfree
        have hfree' : ∀ x, x ∈ w' → A.fault x = false := fun x hx => hfree x (by simp [hx])
        cases he2 : A.obs e₂ with
        | none =>
          rw [proj_cons_unobs _ he2] at hproj
          obtain ⟨f', hv⟩ := ih2 f hproj hfree'
          have := VPath.cons (VStep.v2 (q₁ := q₁) (f := f) hs2 he2 (hfree e₂ (by simp))) hv
          exact ⟨f', by simpa using this⟩
        | some b =>
          simp [proj, he, he2] at hproj
          obtain ⟨hab, hproj⟩ := hproj
          subst hab
          obtain ⟨f', hv⟩ := ih f hp2 hproj hfree'
          have := VPath.cons (VStep.v3 (f := f) hs hs2 he he2 (hfree e₂ (by simp))) hv
          exact ⟨f', by simpa using this⟩

/-! ## Bounded (finite-horizon) characterization -/

/-- **Proposition 3.6, bounded form.** For every length measure and every `n`,
`D_ℓ(n)` holds iff the verifier has no path that enters the faulty region by an
`F` move and then takes at least `n` moves of weight 1. -/
theorem D_iff_not_Amb (hF : FaultsUnobs A) (wt : E → Bool) (n : Nat) :
    D A wt n ↔ ¬ Amb A wt n := by
  constructor
  · intro hD hAmb
    obtain ⟨n₁, n₂, n₃, s, f, t, w₁, w₂, h1, h2, hf, h3, hlen⟩ := hAmb
    cases h2 with
    | v1 hst hobs =>
      obtain ⟨p1, p2, pr1, fr1, _⟩ := VPath.sound hF h1
      obtain ⟨p3, p4, pr3, fr3, _⟩ := VPath.sound hF h3
      have hL : Lang A (s ++ f :: t) := ⟨_, Path.append p1 (Path.cons hst p3)⟩
      have hW : Lang A (w₁ ++ w₂) := ⟨_, Path.append p2 p4⟩
      have hpr : proj A.obs (w₁ ++ w₂) = proj A.obs (s ++ f :: t) := by
        rw [proj_append, proj_append, proj_cons_unobs _ hobs, pr1, pr3]
      obtain ⟨e, he, hfe⟩ := hD s f t hf hL hlen (w₁ ++ w₂) hW hpr
      rcases List.mem_append.mp he with he | he
      · rw [fr1 e he] at hfe; cases hfe
      · rw [fr3 e he] at hfe; cases hfe
  · intro hnot s f t hf hL hlen w hw hp
    apply Classical.byContradiction
    intro hnoF
    have hfree : ∀ e, e ∈ w → A.fault e = false := by
      intro e he
      cases h : A.fault e
      · rfl
      · exact absurd ⟨e, he, h⟩ hnoF
    obtain ⟨qe, hpath⟩ := hL
    obtain ⟨q₁, ps, pft⟩ := Path.split hpath
    cases pft with
    | cons hst pt =>
      rename_i q₁'
      have hobs := hF f hf
      rw [proj_append, proj_cons_unobs _ hobs] at hp
      obtain ⟨w₁, w₂, rfl, hp1, hp2⟩ := proj_split _ w _ _ hp
      obtain ⟨qw, hwp⟩ := hw
      obtain ⟨q₂, pw1, pw2⟩ := Path.split hwp
      have fr1 : ∀ e, e ∈ w₁ → A.fault e = false := fun e he => hfree e (by simp [he])
      have fr2 : ∀ e, e ∈ w₂ → A.fault e = false := fun e he => hfree e (by simp [he])
      obtain ⟨b₁, v1⟩ := pairing ps (f := false) pw1 hp1.symm fr1
      obtain ⟨b₂, v2⟩ := pairing pt (f := b₁ || A.fault f) pw2 hp2.symm fr2
      exact hnot ⟨_, _, _, s, f, t, w₁, w₂, v1, VStep.v1 hst hobs, hf, v2, hlen⟩

/-- `Amb` is antitone in `n`. -/
theorem Amb.mono {wt : E → Bool} {m n : Nat} (hmn : m ≤ n) (h : Amb A wt n) : Amb A wt m := by
  obtain ⟨n₁, n₂, n₃, s, f, t, w₁, w₂, h1, h2, hf, h3, hlen⟩ := h
  exact ⟨n₁, n₂, n₃, s, f, t, w₁, w₂, h1, h2, hf, h3, Nat.le_trans hmn hlen⟩

/-- **Proposition 3.6(b), exact bounds.** For each measure, `k` is the detection
bound iff either `k = 0` and no `F` move is reachable in the verifier, or
`k = M + 1` where `M` is the largest weight of a path in the faulty region
after an `F` move (`Amb M` and not `Amb (M+1)`). With `wt = counted` this is
`k = M + 1`; with `wt = observable obs` it is `k_obs = M_obs + 1`. -/
theorem bound_iff (hF : FaultsUnobs A) (wt : E → Bool) (k : Nat) :
    IsBound A wt k ↔
      (k = 0 ∧ ¬ Amb A wt 0) ∨ (∃ M, k = M + 1 ∧ Amb A wt M ∧ ¬ Amb A wt (M + 1)) := by
  simp only [IsBound, D_iff_not_Amb hF]
  constructor
  · rintro ⟨hk, hlt⟩
    cases k with
    | zero => exact Or.inl ⟨rfl, hk⟩
    | succ M =>
      refine Or.inr ⟨M, rfl, ?_, hk⟩
      exact Classical.byContradiction (hlt M (Nat.lt_succ_self M))
  · rintro (⟨rfl, h0⟩ | ⟨M, rfl, hM, hM1⟩)
    · exact ⟨h0, fun m hm => absurd hm (Nat.not_lt_zero m)⟩
    · exact ⟨hM1, fun m hm hn => hn (Amb.mono (Nat.le_of_lt_succ hm) hM)⟩

/-! ## Cycle characterization (Proposition 3.6(a)) -/

/-- Iterating a verifier cycle. -/
def rep (u : List E) : Nat → List E
  | 0 => []
  | m + 1 => u ++ rep u m

theorem VPath.rep {x : Q × Bool × Q} {c₁ c₂ : List E} (h : VPath A x c₁ c₂ x) :
    ∀ m, VPath A x (DidItCommit.rep c₁ m) (DidItCommit.rep c₂ m) x
  | 0 => VPath.nil x
  | m + 1 => VPath.append h (VPath.rep h m)

theorem wlen_rep {wt : E → Bool} {c : List E} (hc : 1 ≤ wlen wt c) :
    ∀ m, m ≤ wlen wt (DidItCommit.rep c m)
  | 0 => Nat.zero_le _
  | m + 1 => by
    have := wlen_rep hc m
    simp only [DidItCommit.rep, wlen_append]
    omega

/-- A path from the initial node into the faulty region, followed by any
verifier path, refutes `D_ℓ` at the weight of the continuation. -/
theorem notD_of_faulty (hF : FaultsUnobs A) {wt : E → Bool} {x y : Q × Bool × Q}
    {u w c₁ c₂ : List E} (h : VPath A (vinit A) u w x) (hx : x.2.1 = true)
    (hc : VPath A x c₁ c₂ y) : ¬ D A wt (wlen wt c₁) := by
  intro hD
  have hall := VPath.append h hc
  obtain ⟨p1, p2, pr, fr, _⟩ := VPath.sound hF hall
  obtain ⟨_, _, _, _, hflag⟩ := VPath.sound hF h
  rw [hx] at hflag
  simp [vinit] at hflag
  obtain ⟨f, hfu, hff⟩ := hflag
  obtain ⟨s, t, rfl⟩ := List.append_of_mem hfu
  have hL : Lang A (s ++ f :: (t ++ c₁)) := ⟨_, by simpa [vinit] using p1⟩
  have hlen : wlen wt c₁ ≤ wlen wt (t ++ c₁) := by rw [wlen_append]; omega
  obtain ⟨e, he, hfe⟩ :=
    hD s f (t ++ c₁) hff hL hlen (w ++ c₂) ⟨_, p2⟩ (by simpa using pr.symm)
  rw [fr e he] at hfe; cases hfe

/-- The faulty region is reachable iff `Amb(0)`, i.e. iff `k ≠ 0`. -/
theorem Amb_zero_iff (hF : FaultsUnobs A) (wt : E → Bool) :
    Amb A wt 0 ↔ ∃ x, Reach A (vinit A) x ∧ x.2.1 = true := by
  constructor
  · rintro ⟨n₁, n₂, n₃, s, f, t, w₁, w₂, h1, h2, hf, h3, _⟩
    refine ⟨n₂, ⟨_, _, VPath.append h1 (VPath.single h2)⟩, ?_⟩
    cases h2 with
    | v1 _ _ => simp [hf]
  · rintro ⟨x, ⟨u, w, h⟩, hx⟩
    have := notD_of_faulty hF (wt := wt) h hx (VPath.nil x)
    rw [D_iff_not_Amb hF] at this
    simpa [wlen] using this

/-- **Proposition 3.6(a), direction (⇐).** A reachable cycle in the faulty region
with a move of weight 1 (a counted move) refutes `D_ℓ(n)` for every `n`.
No finiteness, liveness or cycle assumption is used. -/
theorem not_diag_of_cycle (hF : FaultsUnobs A) {wt : E → Bool} {x : Q × Bool × Q}
    (hr : Reach A (vinit A) x) (hx : x.2.1 = true) (hc : CMove A wt x x) :
    ¬ ∃ n, D A wt n := by
  rintro ⟨n, hn⟩
  obtain ⟨u, w, h⟩ := hr
  obtain ⟨c₁, c₂, hcyc, hw⟩ := hc
  exact notD_of_faulty hF h hx (VPath.rep hcyc n) (D_mono_n (wlen_rep hw n) hn)

/-! ### Pigeonhole without Mathlib -/

theorem pigeonhole {α : Type} [DecidableEq α] {R : α → α → Prop} :
    ∀ (l univ : List α), l.Pairwise R → (∀ x, x ∈ l → x ∈ univ) →
      univ.length < l.length → ∃ x, x ∈ l ∧ R x x
  | [], _, _, _, hlt => absurd hlt (Nat.not_lt_zero _)
  | a :: l, univ, hp, hsub, hlt => by
    rw [List.pairwise_cons] at hp
    by_cases ha : a ∈ l
    · exact ⟨a, by simp, hp.1 a ha⟩
    · have hau : a ∈ univ := hsub a (by simp)
      have hsub' : ∀ x, x ∈ l → x ∈ univ.erase a := by
        intro x hx
        have hne : x ≠ a := fun h => ha (h ▸ hx)
        exact (List.mem_erase_of_ne hne).mpr (hsub x (by simp [hx]))
      have hlen : (univ.erase a).length < l.length := by
        have h1 : 0 < univ.length := List.length_pos_of_mem hau
        have h2 : univ.length < l.length + 1 := by simpa using hlt
        rw [List.length_erase_of_mem hau]
        omega
      obtain ⟨x, hx, hxx⟩ := pigeonhole l (univ.erase a) hp.2 hsub' hlen
      exact ⟨x, by simp [hx], hxx⟩

/-- Along a path, the nodes after each weight-1 move form a list of length
`wlen wt t` in which every later node is reached from every earlier one by a
path containing a weight-1 move. -/
theorem VPath.nodes {wt : E → Bool} {a b : Q × Bool × Q} {t w : List E}
    (h : VPath A a t w b) :
    ∃ ns : List (Q × Bool × Q), ns.length = wlen wt t ∧ ns.Pairwise (CMove A wt) ∧
      ∀ x, x ∈ ns → CMove A wt a x := by
  induction h with
  | nil n => exact ⟨[], rfl, List.Pairwise.nil, fun x hx => by simp at hx⟩
  | @cons n n' n'' o₁ o₂ u w hs hp ih =>
    obtain ⟨ns, hlen, hpw, hreach⟩ := ih
    have hpre : ∀ x, CMove A wt n' x → CMove A wt n x := by
      rintro x ⟨c₁, c₂, hv, hw⟩
      refine ⟨o₁.toList ++ c₁, o₂.toList ++ c₂, VPath.cons hs hv, ?_⟩
      rw [wlen_append]; omega
    cases o₁ with
    | none =>
      exact ⟨ns, by simpa [wlen] using hlen, hpw, fun x hx => hpre x (hreach x hx)⟩
    | some e =>
      cases hwe : wt e with
      | false =>
        refine ⟨ns, ?_, hpw, fun x hx => hpre x (hreach x hx)⟩
        simp [wlen, hwe, hlen]
      | true =>
        refine ⟨n' :: ns, ?_, ?_, ?_⟩
        · simp [wlen, hwe, hlen]; omega
        · exact List.pairwise_cons.mpr ⟨hreach, hpw⟩
        · intro x hx
          simp at hx
          rcases hx with rfl | hx
          · exact ⟨[e], o₂.toList, VPath.single hs, by simp [wlen, hwe]⟩
          · exact hpre x (hreach x hx)

/-- The flag never resets. -/
theorem VPath.flag (hF : FaultsUnobs A) {a b : Q × Bool × Q} {u w : List E}
    (h : VPath A a u w b) (ha : a.2.1 = true) : b.2.1 = true := by
  obtain ⟨_, _, _, _, hf⟩ := VPath.sound hF h
  rw [hf, ha]; rfl

/-- **Proposition 3.6(a), direction (⇒), for a finite state set.** If `D_ℓ(n)`
fails for every `n`, the verifier has a reachable node in the faulty region
lying on a cycle with a move of weight 1. Finiteness is a list `univ`
containing every state. -/
theorem cycle_of_not_diag [DecidableEq Q] (hF : FaultsUnobs A) (univ : List Q)
    (huniv : ∀ q, q ∈ univ) {wt : E → Bool} (h : ¬ ∃ n, D A wt n) :
    ∃ x, Reach A (vinit A) x ∧ x.2.1 = true ∧ CMove A wt x x := by
  let nodes : List (Q × Bool × Q) :=
    univ.flatMap (fun a => [false, true].flatMap (fun b => univ.map (fun c => (a, b, c))))
  have hnodes : ∀ x, x ∈ nodes := by
    intro ⟨a, b, c⟩
    simp only [nodes, List.mem_flatMap, List.mem_map]
    exact ⟨a, huniv a, b, by cases b <;> simp, c, huniv c, rfl⟩
  have hnD : ¬ D A wt (nodes.length + 1) := fun hD => h ⟨_, hD⟩
  rw [D_iff_not_Amb hF] at hnD
  have hAmb := Classical.byContradiction hnD
  obtain ⟨n₁, n₂, n₃, s, f, t, w₁, w₂, h1, h2, hf, h3, hlen⟩ := hAmb
  have hn2 : n₂.2.1 = true := by cases h2 with | v1 _ _ => simp [hf]
  obtain ⟨ns, hnslen, hpw, hreach⟩ := VPath.nodes (wt := wt) h3
  obtain ⟨x, hx, hxx⟩ :=
    pigeonhole ns nodes hpw (fun x _ => hnodes x) (by omega)
  obtain ⟨c₁, c₂, hv, _⟩ := hreach x hx
  refine ⟨x, ⟨_, _, VPath.append (VPath.append h1 (VPath.single h2)) hv⟩, ?_, hxx⟩
  exact VPath.flag hF hv hn2

/-- **Proposition 3.6(a).** For a finite state set, `F` is not diagnosable iff
the verifier has a reachable cycle in the faulty region that contains a counted
move. -/
theorem not_diagnosable_iff_cycle [DecidableEq Q] (hF : FaultsUnobs A) (univ : List Q)
    (huniv : ∀ q, q ∈ univ) :
    ¬ Diagnosable A ↔
      ∃ x, Reach A (vinit A) x ∧ x.2.1 = true ∧ CMove A A.counted x x :=
  ⟨cycle_of_not_diag hF univ huniv, fun ⟨_, hr, hx, hc⟩ => not_diag_of_cycle hF hr hx hc⟩

/-- **Proposition 3.6(b), existence of `M`.** For a finite state set, a
diagnosable class has `k = 0` with the faulty region unreachable, or `k = M+1`
for the largest counted weight `M` of a faulty-region path after an `F` move. -/
theorem diagnosable_bound [DecidableEq Q] (hF : FaultsUnobs A) (hd : Diagnosable A) :
    ∃ k, IsBound A A.counted k ∧
      ((k = 0 ∧ ¬ ∃ x, Reach A (vinit A) x ∧ x.2.1 = true) ∨
       (∃ M, k = M + 1 ∧ Amb A A.counted M ∧ ¬ Amb A A.counted (M + 1))) := by
  obtain ⟨k, hk⟩ := exists_bound hd
  refine ⟨k, hk, ?_⟩
  rcases (bound_iff hF _ k).mp hk with ⟨h0, h⟩ | h
  · exact Or.inl ⟨h0, by rwa [← Amb_zero_iff hF A.counted]⟩
  · exact Or.inr h

end DidItCommit

namespace DidItCommit

variable {Q E Λ : Type} {A : Automaton Q E Λ}

/-- **Proposition 3.6(b) for `k_obs`, immediate channel.** If every observable
event is counted (`d = 0`), a diagnosable class also has a least `k_obs`; it is
`0` with no reachable `F` move or `M_obs + 1` for the largest observable weight
`M_obs` of a faulty-region path after an `F` move, and `k_obs ≤ k` (Eq. (3)). -/
theorem diagnosable_kobs (hF : FaultsUnobs A)
    (himm : ∀ e, observable A.obs e = true → A.counted e = true) (hd : Diagnosable A) :
    ∃ k kobs, IsBound A A.counted k ∧ IsBound A (observable A.obs) kobs ∧ kobs ≤ k ∧
      ((kobs = 0 ∧ ¬ Amb A (observable A.obs) 0) ∨
       (∃ M, kobs = M + 1 ∧ Amb A (observable A.obs) M ∧ ¬ Amb A (observable A.obs) (M + 1))) := by
  obtain ⟨k, hk⟩ := exists_bound hd
  obtain ⟨kobs, hkobs⟩ := exists_bound (wt := observable A.obs) ⟨k, D_counted_imp_obs himm hk.1⟩
  exact ⟨k, kobs, hk, hkobs, kobs_le_k himm hk hkobs, (bound_iff hF _ kobs).mp hkobs⟩

end DidItCommit
