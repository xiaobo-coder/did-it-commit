# lint-006 addendum B2 (pre-declared 2026-12-09, after DESIGN.md; frozen by sha256 before any run)

Request from the coordinator during B: test the new statements of the revised paper (read only) on random
automata with the independent implementation (lint-006/indep.py) and the frozen checker:
Proposition "Observations and probe sets" (prop:mono), Proposition "Confirmability as a game" (prop:confirm),
and the state bound after Definition "Delay transform" (def:delay). Code: lint-006/props.py. Output:
lint-006/results/props-006.json. Seed 20261209 (+ offsets per part). Any counterexample is reported with the
full instance.

(i) Refinement (prop:mono a). 10,000 random automata (generator of xcheck.py). For each, a refinement obs'
    with obs = h o obs': kind "split": every observable event gets the label (old label, random bit);
    kind "split+reveal": as split, and each unobservable non-fault event becomes observable with a fresh label
    (h maps it to epsilon) with probability 1/2. Fault events stay unobservable, counted events unchanged.
    Claim checked: if F is diagnosable under obs with bound k, then under obs' it is diagnosable and k' <= k.
    Reported (not part of the claim): how often k_obs' > k_obs, and whether k_obs' <= k' (immediate channel,
    Eq. bounds with d = 0). Both the checker and I1 are run; their agreement is reported too.
(ii) Non-monotonicity (prop:mono b). Random automata whose observable labels are split into probe labels
    {p, q} and other labels {a, b}; G|_S removes probe edges with labels outside S. Search all pairs S subset of
    S' over subsets of {p, q}. Report counts of both directions and the smallest witness of "diagnosable in
    G|_S, not in G|_S'" (fewest states, then fewest transitions; ties by search order), verified by I1 and
    the checker. 20,000 instances with 2..5 states.
(iii) Confirmability round bound (prop:confirm). 10,000 random explicit-state specs built with
    diag/finalstate.from_spec (1..6 hidden states, 1..3 calls, 1..3 outcomes per enabled call, replies from 3
    labels, random world set and random phi). An independent belief-game solver (own closure, post, enabled,
    goal-preserving test, attractor) computes: the reachable beliefs N, the rounds until the attractor
    stabilizes, the least round of the initial belief, and a depth-bounded minimax over histories (depth N).
    Claims checked: rounds <= N; least round == minimax worst-case calls; verdict and n_calls equal
    finalstate.confirmable's.
(iv) Delay state bound (def:delay). For the 10,000 automata of (i), d in {1, 2, 3}, fifo and reorder, Delta =
    all labels or a random non-empty subset: reachable states of G^d (checker.with_delay and indep.delay)
    <= |Q| * sum_{i=0..d} |Delta|^i with |Q| the reachable states of G; and every observable event of G^d is
    counted or a delivery.
