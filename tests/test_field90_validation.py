"""容量反证、延迟分解与按日验证的边界检查。"""
from math import sqrt
from statistics import mean, stdev
import unittest

import field90_data as field
import field90_policy as policy
import field90_sim as sim
import field90_validation as check


class ValidationChecks(unittest.TestCase):
    def setUp(self):
        self.counts, tracks, self.services = field.load_field90()
        self.base = sim.calibrate(self.counts, tracks, self.services)

    def test_bounds_for_s0_and_elapsed_identity(self):
        bounds = check.capacity(self.base)
        for key, expected in (("front_cap", [14, 12, 11, 7]), ("pending_max", [2, 3, 2, 5]),
                              ("s0_cap", [10, 10, 9, 7])):
            self.assertEqual([r[key] for r in bounds], expected)
        draws = dict(pair for pool in self.base.samples.values() for pair in pool)
        for day in field.DAYS:
            lines = sim.simulate_day(sim.generate_day(self.base, day, sim.SEED))
            for line in lines:
                self.assertEqual(line.S, draws[line.person.service_row] + line.C - line.R)
            for r in bounds:
                starts = sorted(x.B for x in lines if x.person.window == r["window"])
                for t in starts:
                    self.assertLessEqual(sum(t <= b < t + field.STEP for b in starts), r["s0_cap"])

    def test_half_open_capacity_and_ready_ties(self):
        # 每 30 秒可接一单，300 不属于本格。60 秒前的单恰已就绪，必须先交付。
        self.base.calibration["W1"]["manual_s"] = 40
        self.base.samples["W1"] = [(1, 70)]
        w = check.capacity(self.base)[0]
        self.assertEqual((w["front_cap"], w["pending_max"]), (10, 1))
        self.base.calibration["W1"]["manual_s"] = 10
        with self.assertRaises(ValueError):
            check.capacity(self.base)

    def test_counts_exits_and_snapshot_conventions(self):
        rows = check.capacity_checks(self.counts, self.services, check.capacity(self.base))
        self.assertEqual(len(rows), 102)
        peak = [r for r in rows if r["alignment"] == "格首" and r["start"] == "12:05"]
        self.assertEqual([r["N_plus_R"] for r in peak], [42, 46, 41])
        self.assertEqual([r["N_min_if_interval_cap"] for r in peak], [41, 44, 39])
        self.assertTrue(peak[1]["exceeds_front"])
        self.assertFalse(peak[1]["exceeds_front_with_exits"])
        self.assertTrue(all(r["exceeds_s0_with_exits"] for r in peak))
        end = [r for r in rows if r["day"] == "第2天" and r["alignment"] == "格末"]
        self.assertEqual([r["N_plus_R"] for r in end if r["slot"] in (8, 9)], [36, 39])
        self.assertTrue(next(r for r in end if r["slot"] == 9)["exceeds_s0_with_exits"])

    def test_no_held_out_queue_or_future_joins(self):
        for day in field.DAYS:
            rows = self.base.rows
            rates, curve = check.retention(rows, day)
            self.assertEqual((len(rates), len(curve)), (17, 18))
            self.assertTrue(all(0 <= v <= 1 for v in rates))
            self.assertEqual(curve[0], rows[day][0]["q_total"])
            altered = {**rows, day: [dict(r) for r in rows[day]]}
            for r in altered[day][1:]:
                del r["q_total"]
            del altered[day][-1]["joins"]
            self.assertEqual(check.retention(altered, day), (rates, curve))
            altered[day][8]["joins"] += 1
            changed_rates, updated = check.retention(altered, day)
            self.assertEqual(changed_rates, rates)
            self.assertEqual(curve[:9], updated[:9])
            self.assertAlmostEqual(updated[9] - curve[9], rates[8])

    def test_pooled_ratio_and_invalid_training_data(self):
        train1, train2, held = field.DAYS
        rows = self.base.rows
        r, q = check.retention(rows, held)
        self.assertEqual(r[0], (3 + rows[train2][1]["q_total"]) / (2 + 8 + 3 + 9))
        self.assertEqual(q[2], (q[1]+rows[held][1]["joins"])*r[1])
        rows[train1][1]["q_total"] = 11
        with self.assertRaises(ValueError):
            check.retention(rows, held)
        for d in train1, train2:
            rows[d][0].update(q_total=0, joins=0)
            rows[d][1]["q_total"] = 0
        with self.assertRaises(ValueError):
            check.retention(rows, held)

    def test_train_only_manual_and_holdout_inputs(self):
        held, *train = field.DAYS
        rows = [dict(r) for r in self.counts]
        for r in rows:
            if r["day"] == held and r["slot"] != 1:
                r["joins"] += 1
                for w in field.WINDOWS:
                    del r["q_"+w]
        fit = sim.calibrate(rows, (), self.services, train_days=train)
        self.assertAlmostEqual(fit.calibration["W1"]["raw_manual_s"], 4800/(11+489*.3-8))
        for invalid in ((), (held, held), ("未知",)):
            with self.assertRaises(ValueError):
                sim.calibrate(rows, (), self.services, train_days=invalid)

    def test_error_and_peak_denominators(self):
        points, fits = check.leave_one_out(self.counts, self.services,
                                          check.read_table(sim.BASELINE / "snapshots.csv"), groups=3)
        self.assertEqual((len(points), len(fits)), (54, 12))
        self.assertEqual([r["manual_s"] for r in fits], [32, 36, 39, 53, 33, 36, 39, 55, 32, 35, 38, 52])
        for p in points:
            if p["slot"] == 1:
                self.assertEqual(p["observed"], p["s0_loo"])
                p["observed"] = 1000  # 不得被计入峰值或误差
        result = {(r["method"], r["day"]): r for r in check.score(points)}
        for key in check.METHODS:
            self.assertEqual(result[key, "逐日合计"]["n"], 51)
            self.assertAlmostEqual(result[key, "逐日合计"]["mae"],
                                   mean(result[key, d]["mae"] for d in field.DAYS))
        self.assertNotIn(("clock_mean", "同刻平均曲线"), result)
        self.assertEqual(result["s0_full", "同刻平均曲线"]["obs_peak"], 38)
        self.assertAlmostEqual(result["s0_full", "同刻平均曲线"]["mae"], 7.43735294117647)
        self.assertAlmostEqual(result["clock_mean", "逐日合计"]["mae"], 1.88235294117647)
        self.assertAlmostEqual(result["retention", "逐日合计"]["mae"], 1.18069691743221)
        self.assertTrue(all(result["retention", d]["peak_clock"] == "12:05" for d in field.DAYS))

    def test_paired_decomposition(self):
        pairs = [r for r in check.read_table(policy.OUTPUT / "pairs.csv")
                 if r["case"] == "main" and r["cohort"] in ("all", "during")]
        data = {(r["cohort"], r["metric"]): r for r in check.decompose(pairs)}
        for cohort in ("all", "during"):
            delta = [float(r["S1_T_gt240"])-float(r["S0_T_gt240"])
                     -float(r["S1_W_gt240"])+float(r["S0_W_gt240"])
                     for r in pairs if r["cohort"] == cohort]
            row = data[cohort, "after240"]
            self.assertEqual(row["groups"], 500)
            self.assertAlmostEqual(row["estimate"], mean(delta))
            self.assertAlmostEqual(row["mcse"], stdev(delta)/sqrt(500))
        for key, value in (("S1_D", 0), ("S0_T_gt240", 0)):
            with self.assertRaises(ValueError):
                check.decompose([{**pairs[0], key: value}])

    def test_shift_front_time_to_handoff(self):
        for h in (5, 15):
            scenario = policy.CASES[f"handoff{h}"]
            people = sim.generate_day(self.base, field.DAYS[0], policy.SEED, scenario).people
            for p in people:
                self.assertEqual(p.handoff, h)
                self.assertEqual(p.front+h, self.base.calibration[p.window]["manual_s"])
