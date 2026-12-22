"""四窗点单队总长的分时留存递推与按日留出检验。"""
from statistics import mean
import unittest

from observations import data as field
from models import validation as check


class ValidationChecks(unittest.TestCase):
    def setUp(self):
        self.counts, _, _ = field.load_field90()
        self.rows = {d: [r for r in self.counts if r["day"] == d] for d in field.DAYS}

    def test_no_held_out_queue_or_future_joins(self):
        for day in field.DAYS:
            rates, curve = check.retention(self.rows, day)
            self.assertEqual((len(rates), len(curve)), (17, 18))
            self.assertTrue(all(0 <= v <= 1 for v in rates))
            self.assertEqual(curve[0], self.rows[day][0]["q_total"])
            altered = {**self.rows, day: [dict(r) for r in self.rows[day]]}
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
        rows = self.rows
        rates, curve = check.retention(rows, held)
        self.assertEqual(rates[0], (3 + rows[train2][1]["q_total"]) / (2 + 8 + 3 + 9))
        self.assertEqual(curve[2], (curve[1] + rows[held][1]["joins"]) * rates[1])
        rows[train1][1]["q_total"] = 11
        with self.assertRaises(ValueError):
            check.retention(rows, held)
        for d in train1, train2:
            rows[d][0].update(q_total=0, joins=0)
            rows[d][1]["q_total"] = 0
        with self.assertRaises(ValueError):
            check.retention(rows, held)

    def test_estimates_and_scoring(self):
        points = check.leave_one_out(self.counts)
        self.assertEqual(len(points), 54)
        for p in points:
            j = p["slot"] - 1
            others = [self.rows[d][j]["q_total"] for d in field.DAYS if d != p["day"]]
            self.assertEqual(p["clock_mean"], mean(others))
            self.assertEqual(p["scored"], int(j > 0))
            if j == 0:
                self.assertEqual(p["observed"], p["retention"])
                p["observed"] = 1000  # 初始化点不得计入峰值或误差
        result = {(r["method"], r["day"]): r for r in check.score(points)}
        for key in check.METHODS:
            for d in field.DAYS:
                self.assertEqual(result[key, d]["n"], 17)
                self.assertEqual(result[key, d]["obs_clock"], "12:05")
                self.assertEqual(result[key, d]["peak_clock"], "12:05")
            self.assertEqual(result[key, "逐日合计"]["n"], 51)
            self.assertAlmostEqual(result[key, "逐日合计"]["mae"],
                                   mean(result[key, d]["mae"] for d in field.DAYS))
        self.assertNotIn(("clock_mean", "同刻平均曲线"), result)
        self.assertAlmostEqual(result["retention", "同刻平均曲线"]["mae"], 0.02048819459674)
        self.assertAlmostEqual(result["clock_mean", "逐日合计"]["mae"], 1.88235294117647)
        self.assertAlmostEqual(result["retention", "逐日合计"]["mae"], 1.18069691743221)
