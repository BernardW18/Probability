"""按窗回放的分流约束、配对比较与归因。"""
import unittest
from unittest.mock import patch

import numpy as np

from observations import data
from models import group, screen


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

    def test_first_day_w1_fifo_conflict(self):
        counts, tracks = self.tables
        rows = [r for r in counts if r["day"] == data.DAYS[0]]
        q = np.array([[r["q_" + w] for w in group.WINDOWS] for r in rows])
        marks = np.zeros_like(q)
        for t in tracks:
            if t["day"] == data.DAYS[0]:
                j = (t["joined_s"] - data.START) // data.STEP
                marks[j, group.WINDOWS.index(t["window"])] += 1
        n = group.allocate(np.array([r["joins"] for r in rows]), q, marks, "equal")
        j = next(i for i, r in enumerate(rows) if r["start"] == "12:05")
        np.testing.assert_array_equal(n[j], [8, 9, 9, 9])
        waiting = sum(t["day"] == data.DAYS[0] and t["window"] == "W1"
                      and t["joined_s"] < rows[j]["start_s"] < rows[j+1]["start_s"] < t["ordered_s"]
                      for t in tracks)
        self.assertEqual((n[j, 0] + waiting, q[j+1, 0]), (9, 8))

    def test_fifo_checks_exclude_ties_and_incomplete_slots(self):
        counts, tracks = self.tables
        daily = counts[:4]
        t = dict(tracks[0], joined_s=daily[0]["start_s"], ordered_s=daily[3]["start_s"])
        for offset in (0, 1):
            person = dict(t, joined_s=t["joined_s"] + offset)
            checks = list(group.fifo_checks(daily, [person], [15, 2, 20, 11], "equal"))
            self.assertEqual([(r["clock"], r["minimum"], r["conflict"]) for r in checks],
                             [("11:35", 1, 0), ("11:40", 3, 1)])

    def test_track_replay_same_people_and_fifo(self):
        _, tracks = self.tables
        for split, late, mae, noon_mae, minima in (
                ("equal", 948, 176.98, 253.17, [9, 11, 5, 5]),
                ("queue", 807, 186.49, 269.45, [11, 10, 4, 4])):
            people, checks = [], []
            _, _, diag = group.evaluate(*self.tables, [group.BASE], split=split, reps=100,
                                        track_rows=people, fifo_rows=checks)
            self.assertCountEqual([(r["track_row"], r["observed_s"]) for r in people],
                                  [(r["source_row"], r["W"]) for r in tracks])
            self.assertEqual(len(checks), 14)
            self.assertEqual([(r["track_row"], r["minimum"]) for r in checks if r["conflict"]],
                             list(zip([4, 10, 12, 18], minima)))
            overall = group.track_scores(people)
            self.assertAlmostEqual(overall["mae_s"], sum(r["abs_error_sum_s"] for r in diag) / 18)
            self.assertAlmostEqual(overall["mae_s"], mae, places=2)
            self.assertAlmostEqual(overall["observed_s"], 5995/18)
            self.assertAlmostEqual(overall["observed_pct"], 1000/18)
            self.assertAlmostEqual(overall["replay_pct"], late/18)
            noon = [r for r in people if r["start"] == "12:00"]
            self.assertEqual(len(noon), 3)
            self.assertTrue(all(r["replay_pct"] == 100 and r["error_s"] < 0 for r in noon))
            self.assertAlmostEqual(group.track_scores(noon)["mae_s"], noon_mae, places=2)
            self.assertFalse(any(r["start"] == "12:05" for r in people))

    def test_track_risk_counts_strict_exceedances_per_draw(self):
        counts, tracks = self.tables
        tracks = [dict(t, W=240) for t in tracks]
        people = []
        fifo = group.fifo

        def boundary(*args):
            wait, times, used = fifo(*args)
            wait[:] = 240
            return wait, times, used

        with patch.object(group, "fifo", boundary):
            group.evaluate(counts, tracks, [group.BASE], days=data.DAYS[:1], reps=2, track_rows=people)
        self.assertEqual(len(people), 6)
        self.assertTrue(all(r["late"] == r["late_reps"] == 0 for r in people))

    def test_arrival_inverse_and_exact_tracks(self):
        slots = np.repeat([5, 6, 7, 8], 10)
        draws = np.tile((np.arange(10) + .5) / 10, 4)
        uniform = (slots + draws) * data.STEP
        for first in screen.PROFILES:
            times = group.arrival_times(slots, draws, [], [], first)
            untouched = (slots < 6) | (slots > 7)
            np.testing.assert_array_equal(times[untouched], uniform[untouched])
            if first == (.5, .5):
                np.testing.assert_array_equal(times, uniform)
            for j, prob in enumerate(first, 6):
                x = times[slots == j] / data.STEP - j
                self.assertEqual(sum(x < .5), round(prob * 10))
                self.assertTrue(np.all((x >= 0) & (x < 1)))
                cdf = np.where(x < .5, 2*x*prob, prob + (2*x - 1)*(1 - prob))
                np.testing.assert_allclose(cdf, draws[slots == j])
            ids, exact = [10, 20], [2088, 2176]
            tracked = group.arrival_times(slots, draws, ids, exact, first)
            times[ids] = exact
            np.testing.assert_array_equal(tracked, times)

    def test_paired_profiles_and_threshold_only_counting(self):
        policy = group.Policy("capped", 35)
        config = dict(days=data.DAYS[:1], reps=3)
        captured = []
        for profile, threshold in screen.SCENARIOS:
            with patch.object(group, "shift", wraps=group.shift) as shift, \
                    patch.object(group, "fifo", wraps=group.fifo) as fifo:
                row = group.evaluate(*self.tables, [policy], first_half=profile,
                                     threshold_s=threshold, **config)[0][0]
            captured.append((row, [c.args[2:] for c in shift.call_args_list],
                             [c.args[2] for c in fifo.call_args_list]))
        base, draws, opportunities = captured[0]
        for row, other, opp in captured[1:]:
            for left, right in zip(draws, other, strict=True):
                # 响应抽样、排序抽样与各格名额不变。
                for a, b in zip(left, right, strict=True):
                    np.testing.assert_array_equal(a, b)
            for a, b in zip(opportunities, opp, strict=True):
                np.testing.assert_array_equal(a, b)
            self.assertEqual(base["moved"], row["moved"])
        for row, _, _ in captured[-2:]:
            for key in ("wait_s", "private_net_s", "worst_s", "backlog_day"):
                self.assertEqual(row[key], base[key])
        self.assertGreater(captured[-2][0]["risk_pct"], base["risk_pct"])
        self.assertLess(captured[-1][0]["risk_pct"], base["risk_pct"])

    def test_noon_five_minute_positive_counts(self):
        policy = group.Policy("fixed", 5, .2, (6,))
        for seed, reps, moved, private, overall in (
                (screen.SENS_SEED, 60, 1211, 704, 830), (group.SEED, 100, 1949, 1176, 1388)):
            with self.subTest(seed=seed):
                row = group.evaluate(*self.tables, [policy], seed=seed, reps=reps)[0][0]
                self.assertAlmostEqual(row["moved"] * reps, moved)
                self.assertAlmostEqual(row["positive_pct"], 100 * private / moved)
                self.assertAlmostEqual(row["group_positive_pct"], 100 * overall / moved)

    def test_fifo_saving_bound_after_reordering(self):
        arrivals = np.array([1., 2.])
        opp = np.array([3., 5., 8.])
        w0, _, used0 = group.fifo(arrivals, 0, opp)
        # 第一人晚到，第二人由 5 秒提前至 3 秒点单。第一人若错过 5 秒的机会，上界不再取等。
        for delay, slack in ((2, 0), (5, 3)):
            adjusted = arrivals + [delay, 0]
            w1, _, used1 = group.fifo(adjusted, 0, opp)
            self.assertLess(w1[1], w0[1])
            self.assertTrue(np.all(opp[used1] >= opp[used0]))
            self.assertEqual((opp[used1] - opp[used0]).sum(), slack)
            self.assertEqual((w0 - w1).sum(), delay - slack)

    def test_replay_total_saving_bound(self):
        policies = group.POLICIES
        rows = group.evaluate(*self.tables, policies, reps=100)[0]
        base = rows[policies.index(group.BASE)]
        noon = group.Policy("fixed", 5, .2, (6,))
        self.assertIn(noon, policies)
        for policy, row in zip(policies, rows, strict=True):
            with self.subTest(policy=policy):
                saved = (base["wait_s"] - row["wait_s"]) * row["demand"]
                delayed = row["moved"] * (row["delay_s"] or 0)
                self.assertLessEqual(saved, delayed + 1e-8)
                if policy == noon:
                    self.assertAlmostEqual(delayed, 1949 * 300 / 100)
                    self.assertAlmostEqual(saved, delayed)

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
