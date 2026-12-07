"""Unit tests: hand examples + randomized cross-check against a brute-force diagnoser."""
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from checker import (Automaton, active_check, check, check_all, greedy_sensors,  # noqa: E402
                     minimal_fixes, minimal_sensors, with_delay)


def brute_max_ambiguous(g, fclass, M, obs_only=False):
    """Largest m <= M such that some trace s f t (|t| = m, fault in s f) has a normal trace with
    the same projection; -1 if none; returns M if ambiguity persists to the horizon.
    |t| counts every event except uncounted (delivery) events; with obs_only=True it counts the observable
    events of t instead (the measure of k_obs)."""
    isf = lambda e: g.fault.get(e) == fclass

    def uo_closure(S):
        S, todo = set(S), list(S)
        while todo:
            q = todo.pop()
            for e, d in g.moves(q):
                if g.label(e) is None and not isf(e) and d not in S:
                    S.add(d); todo.append(d)
        return frozenset(S)

    def step(S, lab):
        return uo_closure({d for q in S for e, d in g.moves(q) if not isf(e) and g.label(e) == lab})

    best = -1
    # state: (q, normal-observer set, steps since fault or None)
    frontier = [(g.init, uo_closure({g.init}), None)]
    for _ in range(M + 60):
        nxt = set()
        for q, S, m in frontier:
            for e, d in g.moves(q):
                lab = g.label(e)
                S2 = S if lab is None else step(S, lab)
                if not S2:
                    continue  # projection left the normal language: disambiguated
                if m is None:
                    m2 = 0 if isf(e) else None
                else:
                    m2 = m + ((lab is not None) if obs_only else (0 if e in g.uncounted else 1))
                if m2 is not None:
                    best = max(best, min(m2, M))
                    if m2 >= M:
                        continue
                nxt.add((d, S2, m2))
        frontier = nxt
        if not frontier:
            break
    return best


def random_automaton(rng, n=5, labels=("a", "b"), p_uo=0.25, p_f=0.15):
    g = Automaton(0)
    for q in range(n):
        for j in range(rng.randint(0, 2)):
            d = rng.randrange(n)
            r = rng.random()
            if r < p_f:
                g.add(q, f"f{q}{j}", d, obs=None, fault="F")
            elif r < p_f + p_uo:
                g.add(q, f"u{q}{j}", d, obs=None)
            else:
                lab = rng.choice(labels)
                g.add(q, f"{lab}{q}{j}", d, obs=lab)
    return g


class HandExamples(unittest.TestCase):
    def test_diagnosable_after_one_step(self):
        g = Automaton(0)
        g.add(0, "f", 1, fault="F").add(0, "u", 2)
        g.add(1, "x", 3, obs="x").add(2, "y", 3, obs="y")
        r = check(g, "F")
        self.assertTrue(r["diagnosable"]); self.assertEqual(r["k"], 1); self.assertEqual(r["k_obs"], 1)

    def test_non_diagnosable_same_observation(self):
        g = Automaton(0)
        g.add(0, "f", 1, fault="F").add(0, "u", 2)
        g.add(1, "x", 3, obs="x").add(2, "x2", 3, obs="x")
        r = check(g, "F")
        self.assertFalse(r["diagnosable"])
        self.assertEqual(r["witness"]["shared_observation"][:1], ["x"])

    def test_ambiguous_deadlock_is_non_diagnosable(self):
        g = Automaton(0)
        g.add(0, "f", 1, fault="F").add(0, "u", 2)
        self.assertFalse(check(g, "F")["diagnosable"])

    def test_unobservable_cycle_after_fault(self):
        g = Automaton(0)
        g.add(0, "f", 1, fault="F").add(1, "u", 1).add(1, "x", 2, obs="x").add(0, "y", 2, obs="y")
        self.assertFalse(check(g, "F")["diagnosable"])

    def test_no_fault_reachable(self):
        g = Automaton(0); g.add(0, "a", 1, obs="a"); g.add(5, "f", 6, fault="F")
        r = check(g, "F"); self.assertTrue(r["diagnosable"]); self.assertEqual(r["k"], 0)

    def test_fifo_delay_keeps_order_reorder_breaks_it(self):
        # fault trace observes a then b; normal observes b then a
        g = Automaton(0)
        g.add(0, "f", 1, fault="F").add(1, "a1", 2, obs="a").add(2, "b1", 3, obs="b")
        g.add(0, "u", 4).add(4, "b2", 5, obs="b").add(5, "a2", 6, obs="a")
        self.assertTrue(check(g, "F")["diagnosable"])
        self.assertTrue(check(with_delay(g, 1, "fifo"), "F")["diagnosable"])
        self.assertTrue(check(with_delay(g, 2, "fifo"), "F")["diagnosable"])
        self.assertFalse(check(with_delay(g, 2, "reorder"), "F")["diagnosable"])

    def test_delay_increases_k(self):
        g = Automaton(0)
        g.add(0, "f", 1, fault="F").add(0, "u", 2)
        g.add(1, "x", 3, obs="x").add(2, "y", 3, obs="y")
        g.add(3, "z", 4, obs="z").add(4, "w", 5, obs="w")
        k0 = check(g, "F")["k"]; k2 = check(with_delay(g, 2, "fifo"), "F")["k"]
        self.assertGreater(k2, k0)

    def test_minimal_sensor(self):
        g = Automaton(0)
        g.add(0, "f", 1, fault="F").add(0, "u", 2)
        g.add(1, "c", 3).add(2, "n", 4)
        g.add(3, "x", 5, obs="x").add(4, "x2", 5, obs="x")
        r, sols = minimal_sensors(g, ["c", "n"])
        self.assertEqual(r, 1); self.assertIn({"c"}, sols); self.assertIn({"n"}, sols)
        self.assertEqual(len(greedy_sensors(g, ["c", "n"])), 1)

    def test_minimal_fixes(self):
        def build(F):
            g = Automaton(0)
            g.add(0, "f", 1, fault="F").add(0, "u", 2)
            if "probe" in F:
                g.add(1, "p1", 3, obs="p").add(3, "yes", 5, obs="yes")
                g.add(2, "p2", 4, obs="p").add(4, "no", 5, obs="no")
            return g
        r, sols = minimal_fixes(build, ["probe", "noop"])
        self.assertEqual(r, 1); self.assertEqual(sols[0][0], {"probe"})

    def test_multiple_fault_classes(self):
        g = Automaton(0)
        g.add(0, "f1", 1, fault="A").add(0, "f2", 2, fault="B").add(0, "u", 3)
        g.add(1, "x", 4, obs="x").add(2, "y", 4, obs="y").add(3, "y2", 4, obs="y")
        res = check_all(g)
        self.assertTrue(res["per_fault"]["A"]["diagnosable"])
        self.assertFalse(res["per_fault"]["B"]["diagnosable"])


class ActiveDiagnosis(unittest.TestCase):
    def test_uninformative_probe_must_be_disabled(self):
        g = Automaton(0)
        g.add(0, "f", 1, fault="F").add(0, "u", 2)
        for s, r in ((1, "yes"), (2, "no")):
            g.add(s, f"good{s}", (s, "g"), obs="good_probe").add((s, "g"), f"gr{s}", s, obs=r)
            g.add(s, f"bad{s}", (s, "b"), obs="bad_probe").add((s, "b"), f"br{s}", s, obs="value")
        self.assertFalse(check(g, "F")["diagnosable"])
        res, keep = active_check(g, {"good_probe", "bad_probe"})
        self.assertTrue(res["all"]); self.assertEqual(keep, ["good_probe"])


class RandomCrossCheck(unittest.TestCase):
    def test_against_brute_force(self):
        rng = random.Random(20261202)
        M, checked, nondiag = 14, 0, 0
        for _ in range(400):
            g = random_automaton(rng, n=rng.randint(3, 6))
            if "F" not in g.fault_classes():
                continue
            r = check(g, "F")
            b = brute_max_ambiguous(g, "F", M)
            checked += 1
            if r["diagnosable"]:
                self.assertLess(r["k"], M)
                self.assertEqual(r["k"], b + 1, msg=str(dict(g.trans)))
                self.assertEqual(r["k_obs"], brute_max_ambiguous(g, "F", M, obs_only=True) + 1, msg=str(dict(g.trans)))
            else:
                nondiag += 1
                self.assertEqual(b, M, msg=str(dict(g.trans)))
        self.assertGreater(checked, 100); self.assertGreater(nondiag, 10)

    def test_delay_against_brute_force(self):
        rng = random.Random(7)
        for _ in range(150):
            g = random_automaton(rng, n=rng.randint(3, 5))
            if "F" not in g.fault_classes():
                continue
            for mode in ("fifo", "reorder"):
                h = with_delay(g, 2, mode)
                r = check(h, "F"); b = brute_max_ambiguous(h, "F", 14)
                if r["diagnosable"]:
                    self.assertEqual(r["k"], b + 1)
                    self.assertEqual(r["k_obs"], brute_max_ambiguous(h, "F", 14, obs_only=True) + 1)
                else:
                    self.assertEqual(b, 14)


if __name__ == "__main__":
    unittest.main(verbosity=1)
