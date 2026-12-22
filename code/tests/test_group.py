"""按窗回放的分流约束、配对比较与归因。"""
import unittest

import numpy as np

from observations import data
from models import group


class GroupChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tables = data.load_field90()[:2]

    def test_split_and_idle_slots(self):
        q = np.array([[0, 1, 2, 1], [1, 0, 2, 3], [1, 1, 0, 2]])
        n = np.array([4, 3, 1])
        marks = np.zeros_like(q)
        marks[0, 2] = 1
        for split in ("equal", "queue"):
            a = group.allocate(n, q, marks, split)
            np.testing.assert_array_equal(n, a.sum(axis=1))
            self.assertTrue(np.all(a >= marks))
            self.assertTrue(np.all(a[:-1] >= np.diff(q, axis=0)))
        with self.assertRaises(ValueError):
            group.allocate(n - 1, q, marks, "equal")
        opp = group.opportunities(np.array([1, 0, 2]), 1, 5, .5)
        self.assertFalse(np.any((opp >= 300) & (opp < 600)))

    def test_cap_bounds_and_equal_cohort(self):
        slots = np.repeat(np.arange(4, 9), 8)
        limits = np.zeros(18, int)
        limits[9:12] = [2, 1, 0]
        u, v = np.random.default_rng(1).random((2, len(slots)))
        for mode in ("concentrated", "spread", "capped"):
            policy = group.Policy(mode, 35, 1)
            n, ids, dest = group.shift(policy, group.prepare(policy, "W1", slots), u, v, limits)
            self.assertEqual(n, len(slots))
            self.assertTrue(np.all((dest > slots[ids]) & (dest <= slots[ids] + 7)))
            if mode == "capped":
                np.testing.assert_array_equal(np.bincount(dest, minlength=18), limits)
            else:
                np.testing.assert_array_equal(ids, np.arange(n))

    def test_demand_accounting_and_gains(self):
        policies = [*group.POLICIES, group.Policy(p=0)]
        output, slots, check = group.evaluate(*self.tables, policies, reps=6)
        self.assertEqual(sum(r["tracked"] for r in check), 18)
        self.assertEqual(output[6]["moved"], output[7]["moved"])
        self.assertTrue(0 < output[8]["moved"] < output[8]["willing"])
        for key in ("risk_pct", "wait_s", "backlog_day", "moved"):
            self.assertEqual(output[0][key], output[-1][key])
        for r in output:
            subset = [v for v in slots if r["policy"] == v["policy"]]
            self.assertAlmostEqual(sum(v["adjusted"] for v in subset), 1118)
            for key in ("received", "removed"):
                self.assertAlmostEqual(sum(v[key] for v in subset), r["moved"])
            gain = (r["group_saving_s"] or 0)*r["moved"]
            loss = sum((s["delta_s"] or 0)*s["stay_n"] for s in subset)
            self.assertAlmostEqual(gain - loss, (output[0]["wait_s"] - r["wait_s"])*1118)

    def test_beta_and_external_forecast(self):
        counts, tracks = self.tables
        train = data.DAYS[:2]
        changed = [dict(r, q_W1=99) if r["day"] not in train else r for r in counts]
        np.testing.assert_array_equal(group.limits(counts, tracks, "W1", train, 1),
                                      group.limits(changed, tracks, "W1", train, 1))
        params = dict(days=data.DAYS[2:], train_days=train, reps=8, split="queue")
        policy = group.Policy("fixed", 5, 1, (6,), "W1")
        x, y = [group.evaluate(counts, tracks, [policy], beta=b, **params)[0][0] for b in (0, 1)]
        self.assertEqual(x["moved"], y["moved"])
        self.assertAlmostEqual(x["private_net_s"] - y["private_net_s"], 300)
        self.assertGreater(x["positive_pct"], y["positive_pct"])
