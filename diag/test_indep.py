"""Tests added in lint-006 (2026-12-09): the independent observer-product procedures (lint-006/indep.py) agree with
the frozen twin-plant checker, and the comparison is sensitive (a deliberately broken variant disagrees)."""
import random
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "lint-006"))
from checker import Automaton, check, with_delay  # noqa: E402
import indep as I  # noqa: E402


def rand_g(rng):
    n = rng.randint(2, 6)
    g = Automaton(0); g.trans.setdefault(0, [])
    k = 0
    for q in range(n):
        for _ in range(rng.choice((0, 1, 2, 2, 3))):
            u = rng.random(); d = rng.randrange(n)
            if u < 0.6:
                g.add(q, f"e{k}", d, obs=rng.choice("ab"))
            elif u < 0.8:
                g.add(q, f"e{k}", d)
            else:
                g.add(q, f"e{k}", d, fault="F")
            k += 1
    return g


def triple(r):
    return r["diagnosable"], r["k"], r["k_obs"]


class TestIndependent(unittest.TestCase):
    def test_hand_examples(self):
        # fault then an observable that only the faulty branch emits: diagnosable, k = 1 (the observable event)
        g = Automaton("s").add("s", "f", "a", fault="F").add("a", "x", "b", obs="x").add("s", "n", "c")
        p = I.from_automaton(g)
        for fn in (I.decide_cycles, I.decide_layers):
            self.assertEqual(triple(fn(p, "F")), triple(check(g, "F")))
        self.assertEqual(triple(check(g, "F")), (True, 1, 1))
        # fault and normal branches look the same forever: not diagnosable
        h = Automaton("s").add("s", "f", "a", fault="F").add("a", "x", "a", obs="x").add("s", "n", "c")
        h.add("c", "y", "c", obs="x")
        for fn in (I.decide_cycles, I.decide_layers):
            self.assertFalse(fn(I.from_automaton(h), "F")["diagnosable"])
        # no fault reachable: k = k_obs = 0
        z = Automaton("s").add("s", "x", "t", obs="x")
        z.add("u", "f", "t", fault="F")
        self.assertEqual(triple(I.decide_cycles(I.from_automaton(z), "F")), (True, 0, 0))

    def test_random_agreement(self):
        rng = random.Random(7)
        for _ in range(500):
            g = rand_g(rng)
            p = I.from_automaton(g)
            ref = triple(check(g, "F"))
            self.assertEqual(triple(I.decide_cycles(p, "F")), ref)
            self.assertEqual(triple(I.decide_layers(p, "F")), ref)

    def test_random_delay_agreement(self):
        rng = random.Random(8)
        for i in range(200):
            g = rand_g(rng)
            d, mode = 1 + i % 2, ("fifo", "reorder")[(i // 2) % 2]
            ref = triple(check(with_delay(g, d, mode), "F"))
            self.assertEqual(triple(I.decide_cycles(I.delay(I.from_automaton(g), d, mode), "F")), ref)

    def test_comparison_is_sensitive(self):
        """Dropping the idle completion (deadlocked runs cannot be extended) must change some verdicts."""
        rng = random.Random(9)
        orig = I.Plant.completed

        def no_idle(self):
            from collections import defaultdict
            out = defaultdict(list)
            for e in self.edges:
                out[e[0]].append(e)
            return out
        diffs = 0
        try:
            I.Plant.completed = no_idle
            for _ in range(300):
                g = rand_g(rng)
                diffs += triple(I.decide_cycles(I.from_automaton(g), "F")) != triple(check(g, "F"))
        finally:
            I.Plant.completed = orig
        self.assertGreater(diffs, 0)


if __name__ == "__main__":
    unittest.main()
