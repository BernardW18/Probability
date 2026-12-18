"""阶段 5。规则边界、同人配对、权重、模拟误差与可复现性。"""
import csv
from math import sqrt
from pathlib import Path
from statistics import mean, stdev
from tempfile import TemporaryDirectory
import unittest

import field90_policy as policy
from field90_policy import BEGIN, STOP, SEED, sim


class TestSwitch(unittest.TestCase):
    def test_half_open_and_previous(self):
        self.assertEqual((BEGIN, STOP), (42600, 44400))
        for w in sim.WINDOWS:
            for t in (BEGIN-1, BEGIN, STOP-1, STOP):
                for previous in (None, "order", "handoff"):
                    take_order = w == "W1" and t in (BEGIN, STOP-1) and previous == "handoff"
                    self.assertEqual(policy.alternate(w, t, previous), "order" if take_order else "handoff")

    def test_hand_check_conflict_and_no_preemption(self):
        # 第一份餐在测试时刻前 10 秒开始交付，上一动作跨入时段后仍有效。
        for t in (BEGIN, STOP-1, STOP):
            def ready(i, due):
                return sim.Person(i, "residual", sim.DAYS[0], "W1", None, None,
                                  0, due-sim.START, 10)
            new = sim.Person(1, "new", sim.DAYS[0], "W1", t, None, 22, 18, 10)
            inputs = sim.DayInput((ready(-2, t-10), ready(-1, t), new))
            a, b, c = sim.simulate_day(inputs)
            u, v, z = sim.simulate_day(inputs, policy.alternate)
            self.assertEqual((a.H, b.C, c.B), (t, t, t+10))
            self.assertEqual(a, u)
            if t < STOP:
                self.assertEqual((z.B, z.F, v.C, v.H), (t, t+22, t+22, t+32))
                self.assertIn("during", policy.cohorts(c))
                if t == STOP-1:
                    self.assertIn("carry0", policy.cohorts(c))
            else:
                self.assertEqual((b, c), (v, z))
                self.assertIn("after", policy.cohorts(c))
                self.assertNotIn("carry0", policy.cohorts(c))

    def test_strict_and_person_level_loss(self):
        row = policy.paired_metrics([((241, 300, 4), (240, 301, 6)),
                                     ((180, 360, 0), (181, 360, 0))])
        self.assertEqual((row["S0_W_gt240"], row["S1_W_gt240"], row["S1_W_gt180"]), (50, 0, 100))
        self.assertEqual((row["S0_T_gt300"], row["S1_T_gt300"], row["S1_T_gt360"]), (50, 100, 0))
        self.assertEqual((row["T_worse"], row["W_worse"], row["faster_order_slower_meal"]), (1, 1, 1))
        self.assertAlmostEqual(row["S1_T95"], 357.05)

    def test_group_weight_and_paired_error(self):
        rows = [dict(case="main", cohort="during", n=n, S0_W=w, S1_W=w+dw)
                for n, w, dw in [(5, 100, -2), (15, 10, 4)]]
        out = {r["metric"]: r for r in policy.summarize(rows, "customer")}
        self.assertEqual(out["n"]["estimate"], 10)
        self.assertEqual(out["W"]["S0"], 55)
        self.assertEqual(out["W"]["estimate"], 1)
        self.assertAlmostEqual(out["W"]["mcse"], 3)


class TestPairs(unittest.TestCase):
    def test_first_example_and_all_cases(self):
        base = sim.calibrate(*sim.field.load_field90())
        tables, cases = policy.compare(base, 3, 2)
        self.assertEqual(len(tables["work"]), 3+2*(len(cases)-1))
        self.assertEqual(len({w["seed"] for w in tables["work"]}), len(tables["work"]))
        self.assertGreater(SEED, sim.SEED+sim.GROUPS-1)
        for w in tables["work"]:
            self.assertEqual((w["S0_staff"], w["S1_staff"], w["S0_open_min"], w["S1_open_min"]),
                             (4, 4, 360, 360))
            self.assertEqual(w["S0_handed"], 1124/3)
            for side in ("S0_", "S1_"):
                self.assertAlmostEqual(w[side+"busy_s"]+w[side+"after_busy_s"],
                                       w[side+"front_busy_s"]+w[side+"handoff_busy_s"])
        for row in tables["pairs"]:
            if row["cohort"] == "all":
                self.assertEqual(row["n"], 1118)
            if row["case"] == "main":
                self.assertAlmostEqual(row["S1_T"]-row["S0_T"],
                                       row["S1_W"]-row["S0_W"]+row["S1_D"]-row["S0_D"])
            if row["cohort"] == "other":
                self.assertTrue(all(row[k] == row["S1_"+k[3:]] for k in row if k.startswith("S0_")))
        paths = tables["example"]
        self.assertEqual({p["day"] for p in paths}, set(sim.DAYS))
        p = next(x for x in paths if x["day"] == sim.DAYS[2] and x["id"] == 190)
        self.assertEqual((p["A"], p["S0_W"], p["S1_W"], p["S0_T"], p["S1_T"]),
                         (43769, 75, 55, 129, 151))
        expected = [x for x in paths if x["A"] and BEGIN <= x["A"] < STOP]
        row = next(r for r in tables["pairs"] if r["cohort"] == "during")
        self.assertEqual(row["n"], len(expected))
        self.assertAlmostEqual(row["S1_T"], mean(x["S1_H"]-x["A"] for x in expected))
        self.assertEqual(row["faster_order_slower_meal"],
                         sum(x["S1_B"] < x["S0_B"] and x["S1_H"] > x["S0_H"] for x in expected))

    def test_export_replay(self):
        with TemporaryDirectory() as temp:
            out = Path(temp)
            meta = policy.export_policy(out, out, 3, 2)
            replay = policy.export_policy(out, out, 3, 2)
            self.assertEqual(meta, replay)
            for name, digest in meta["outputs_sha256"].items():
                self.assertEqual(policy.digest(out / name), digest)

            def load(name):
                with (out / name).open(encoding="utf-8-sig") as f:
                    return [r for r in csv.DictReader(f) if r["case"] == "main" and r["cohort"] == "all"]
            diff = [float(r["S1_T"])-float(r["S0_T"]) for r in load("pairs.csv")]
            row = next(r for r in load("summary.csv") if r["metric"] == "T")
            self.assertAlmostEqual(float(row["mcse"]), stdev(diff)/sqrt(3))
            self.assertAlmostEqual(float(row["estimate"]), mean(diff))


if __name__ == "__main__":
    unittest.main()
