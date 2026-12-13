"""Tests added in lint-007 (2026-12-09): the contract-template compiler is bisimilar to the operational semantics
(lint-007/opsem.py), the comparison detects differences, and the two reductions of the complexity results behave
as stated. Usage: python3 -I diag/test_opsem.py"""
import itertools
import random
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lint-007"))
import run7a as R  # noqa: E402  (imports the frozen templates and the checker; runs nothing on import)
import run7b as B  # noqa: E402
import equiv as E  # noqa: E402
import opsem as O  # noqa: E402
from checker import minimal_sensors  # noqa: E402

RICH = {"remote": True, "retry": "echo", "read": "lagged", "async_": "status", "cached_5xx": True, "raw": True}


class TestCompilerSemantics(unittest.TestCase):
    def test_sample_of_language_bisimilar(self):
        rng = random.Random(7)
        confs = list(R.language())
        for c in rng.sample(confs, 40) + [RICH]:
            for mode, T, inprog in (("none", 0, False), ("bounded", 2, True), ("bounded", 3, False),
                                    ("unbounded", 0, False)):
                g, Cc = R.compiled(c, mode, T, inprog)
                Oc = R.operational(c, mode, T, inprog)
                self.assertTrue(E.bisimilar(Cc, Oc)[0], (c, mode, T))
                self.assertTrue(E.traces_equal(Cc, Oc, None)[0], (c, mode, T))

    def test_delay_bisimilar(self):
        c = {"remote": True, "retry": "none", "read": "strong", "async_": None, "cached_5xx": False, "raw": False}
        for chan in ((1, "fifo"), (2, "reorder")):
            g, Cc = R.compiled(c, "none", 0, False, chan)
            Oc = R.operational(c, "none", 0, False, chan)
            self.assertTrue(E.bisimilar(Cc, Oc)[0])

    def test_comparison_detects_differences(self):
        g, Cc = R.compiled(RICH, "bounded", 2, True)
        for q in ("Q1", "Q2", "Q3", "Q4"):
            Ol = R.operational(RICH, "bounded", 2, True, liberal={q})
            self.assertFalse(E.bisimilar(Cc, Ol)[0], q)
            self.assertFalse(E.traces_equal(Cc, Ol, None)[0], q)
        self.assertFalse(E.bisimilar(Cc, R.operational({**RICH, "retry": "silent"}, "bounded", 2, True))[0])

    def test_bounded_traces_short_horizon(self):
        # the two systems differ only after the reply: equal up to length 2, different at the full horizon
        g, Cc = R.compiled(RICH, "none", 0, False)
        Ol = R.operational(RICH, "none", 0, False, liberal={"Q4"})
        self.assertTrue(E.traces_equal(Cc, Ol, 2)[0])
        self.assertFalse(E.traces_equal(Cc, Ol, None)[0])

    def test_label_merge_downgrade_monotone(self):
        # echo -> silent merges ok_replayed into ok: diagnosability can only be lost
        base = {"remote": True, "retry": "echo", "read": "none", "async_": None, "cached_5xx": False, "raw": False}
        cache = {}
        p = R.profile(base, "none", 0, False, None, None, cache)
        q = R.profile({**base, "retry": "silent"}, "none", 0, False, None, None, cache)
        self.assertTrue(p["all"])
        self.assertFalse(q["all"])
        self.assertEqual(R.violates(p, q), [])


class TestReductions(unittest.TestCase):
    def test_setcover(self):
        sets = [frozenset({0, 1}), frozenset({1, 2}), frozenset({2})]
        g = B.setcover_automaton(3, sets)
        k, sols = minimal_sensors(g, ["s0", "s1", "s2"], ["F"], max_size=3)
        self.assertEqual(k, 2)
        self.assertIn({"s0", "s1"}, sols)
        self.assertEqual(B.min_cover(3, sets), 2)
        g = B.setcover_automaton(3, [frozenset({0}), frozenset({1})])  # element 2 uncovered
        self.assertEqual(minimal_sensors(g, ["s0", "s1"], ["F"], max_size=2)[0], None)

    def test_game_reduction(self):
        from finalstate import confirmable, from_spec
        locs, acts = [0, 1, 2], ["a", "b"]
        obs = {0: 0, 1: 0, 2: 1}
        # from 0: a may go to 1 or 2; b goes to 2 (the target); the player wins with b
        delta = {(0, "a"): [1, 2], (0, "b"): [2], (1, "a"): [1], (1, "b"): [1], (2, "a"): [2], (2, "b"): [2]}
        for target, want in (({2}, True), ({1}, False)):
            self.assertEqual(B.solve_game(locs, 0, acts, delta, obs, target), want)
            spec = B.game_to_confirm(locs, 0, acts, delta, obs, target)
            g, ready, phi = from_spec(*spec)
            self.assertEqual(confirmable(g, ready, phi, spec[1])["confirmable"], want)


if __name__ == "__main__":
    unittest.main()
