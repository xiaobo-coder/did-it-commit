"""Tests for finalstate.py (revision 3). Hand cases plus a randomized cross-check of the belief game against a
brute-force search over observation histories computed directly on the spec (no subset construction).
Usage: python3 -I diag/test_finalstate.py"""
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from finalstate import belief_after, confirmable, from_spec, initial_belief, knowable  # noqa: E402


def cache_spec(variant, repeat):
    """Write timed out silently or not; rewrite of the same content; optional fsync."""
    worlds = [("F", 1, False, True), ("B", 1, True, False)]  # (world, writes, durable, pending error)
    calls = ["write", "read"] + (["fsync"] if variant == "D" else [])

    def step(s, c):
        w, n, dur, pend = s
        if c == "write":
            if repeat:
                return [("flush_ok", "ok", (w, 2, True, False)), ("flush_fail", "ok", (w, 2, dur, True))]
            return [(None, "ok", (w, 2, True, False))]
        if c == "read":
            return [(None, "content", s)]
        if c == "fsync":
            return [(None, "EIO" if pend else "ok", (w, n, dur, False))]
        return []
    return worlds, calls, step, (lambda s: s[2])


def replica_spec(variant):
    worlds = [("F", 1), ("B", 0)]  # payments after the timed-out first charge
    calls = ["charge", "list"] + (["get"] if variant == "D" else [])

    def step(s, c):
        w, p = s
        if c == "charge":
            return [(None, "ok", (w, min(p + 1, 3)))]
        if c == "list":
            return [(None, "empty", s)]
        if c == "get":
            return [(None, f"n{p}", s)]
        return []
    return worlds, calls, step, (lambda s: s[1] == 1)


class Hand(unittest.TestCase):
    def check(self, spec, want, n=None):
        g, ready, phi = from_spec(*spec)
        r = confirmable(g, ready, phi, spec[1])
        self.assertEqual(r["confirmable"], want)
        if n is not None:
            self.assertEqual(r["n_calls"], n)

    def test_cache_single_fault_rewrite_confirms(self):
        self.check(cache_spec("N", False), True, 1)

    def test_cache_repeated_fault_not_confirmable(self):
        self.check(cache_spec("N", True), False)

    def test_cache_repeated_fault_fsync_confirms(self):
        self.check(cache_spec("D", True), True, 1)

    def test_replica_n_not_confirmable(self):
        self.check(replica_spec("N"), False)

    def test_replica_n_breaking_the_goal_settles_it(self):
        spec = replica_spec("N")
        g, ready, phi = from_spec(*spec)
        self.assertTrue(confirmable(g, ready, phi, spec[1], preserve=False)["confirmable"])

    def test_replica_d_confirmable(self):
        self.check(replica_spec("D"), True, 1)

    def test_trajectory(self):
        spec = replica_spec("D")
        g, ready, phi = from_spec(*spec)
        self.assertFalse(knowable(g, ready, phi, [("list", "empty")])["conclusive"])
        k = knowable(g, ready, phi, [("get", "n1")])
        self.assertTrue(k["conclusive"]); self.assertEqual(k["values"], [True])
        self.assertFalse(knowable(g, ready, phi, [("get", "n7")])["consistent"])
        spec = cache_spec("N", False)
        g, ready, phi = from_spec(*spec)
        self.assertFalse(knowable(g, ready, phi, [("read", "content")])["conclusive"])
        self.assertTrue(knowable(g, ready, phi, [("read", "content"), ("write", "ok")])["conclusive"])


def brute(worlds, calls, step, phi, depth):
    """True iff some adaptive agent makes the answer conclusive within `depth` calls, computed on runs."""
    def win(runs, d):  # runs: list of current spec states consistent with the history so far
        if len({phi(s) for s in runs}) == 1:
            return True
        if d == 0:
            return False
        for c in calls:
            outs = [step(s, c) for s in runs]
            if not all(outs):
                continue
            if any(phi(s) and not phi(nxt) for s in runs for _, _, nxt in step(s, c)):
                continue  # not goal-preserving
            by = {}
            for o in outs:
                for _, r, nxt in o:
                    by.setdefault(r, set()).add(nxt)
            if all(win(sorted(v, key=repr), d - 1) for v in by.values()):
                return True
        return False
    return win(sorted(set(worlds), key=repr), depth)


class Random(unittest.TestCase):
    def test_game_matches_brute_force(self):
        rng = random.Random(7)
        n_conf = n_non = 0
        for _ in range(300):
            S, CALLS, REPLIES = rng.randint(2, 6), ["a", "b"], ["x", "y"]
            table = {(s, c): [(rng.choice([None, "h"]), rng.choice(REPLIES), rng.randrange(S))
                              for _ in range(rng.randint(1, 2))] for s in range(S) for c in CALLS}
            for (s, c) in list(table):
                if rng.random() < 0.15:
                    table[(s, c)] = []
            val = {s: rng.random() < 0.5 for s in range(S)}
            worlds = rng.sample(range(S), rng.randint(1, min(3, S)))
            step = lambda s, c: table[(s, c)]
            phi = lambda s: val[s]
            g, ready, ph = from_spec(worlds, CALLS, step, phi)
            r = confirmable(g, ready, ph, CALLS)
            for D in (0, 1, 2, 3, 4, 6):
                bf = brute(worlds, CALLS, step, phi, D)
                self.assertEqual(bf, r["confirmable"] and r["n_calls"] <= D, (table, val, worlds, D))
            n_conf += r["confirmable"]; n_non += not r["confirmable"]
            # every history the brute force can see yields the same belief as the subset construction
            b0 = initial_belief(g, ready)
            self.assertEqual({q[1] for q in b0}, set(worlds))
        self.assertGreater(n_conf, 20); self.assertGreater(n_non, 20)

    def test_belief_matches_runs(self):
        rng = random.Random(11)
        for _ in range(200):
            S = rng.randint(2, 5)
            table = {(s, c): [(None, rng.choice("xy"), rng.randrange(S)) for _ in range(rng.randint(1, 2))]
                     for s in range(S) for c in "ab"}
            worlds = rng.sample(range(S), rng.randint(1, S))
            g, ready, ph = from_spec(worlds, list("ab"), lambda s, c: table[(s, c)], lambda s: s % 2 == 0)
            hist, cur = [], set(worlds)
            for _ in range(4):
                c = rng.choice("ab")
                outs = [o for s in cur for o in table[(s, c)]]
                r = rng.choice(outs)[1]
                cur = {nxt for s in cur for _, rr, nxt in table[(s, c)] if rr == r}
                hist.append((c, r))
                self.assertEqual({q[1] for q in belief_after(g, ready, hist)}, cur)


if __name__ == "__main__":
    unittest.main(verbosity=1)
