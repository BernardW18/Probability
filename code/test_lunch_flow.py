"""80 分钟主流程。只在临时目录中建立手工输入、清单和结果。"""
from contextlib import redirect_stdout
from io import StringIO
import json
from math import log
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from cache import matched
from lunch_config import TARGETS, clock, seconds
from lunch_data import STATE, TRACK, _write, load_field
from lunch_experiment import compare, plans
from lunch_stats import rate, read_csv, strata
import run_all
from test_lunch_data import example


class TestStatistics(unittest.TestCase):
    def test_observed_minutes_and_poisson_limits(self):
        self.assertEqual(rate([6, 2, 4])["minutes"], 15)
        observed = rate([6, None, 4])
        self.assertEqual((observed["n"], observed["minutes"], observed["rate"]), (10, 10, 1))
        zero = rate([0, None, 0])
        self.assertEqual((zero["rate"], zero["low"]), (0, 0))
        self.assertAlmostEqual(zero["high"], -log(.025) / 10)
        self.assertIsNone(rate([None] * 3)["rate"])

    def test_weights_empty_stratum_and_zero_denominator(self):
        day = SimpleNamespace(counts=[1, 0, 0, 0, 3] + [0] * 11, tracks=[
            dict(target=30, join=32, start=392, timeout=True, status="仅见开始"),
            dict(target=1350, join=1350, start=1590, timeout=False, status="仅见开始"),
        ])
        _, full = strata([day])
        self.assertEqual((full["risk"], full["wait"], full["excess"], full["conditional_wait"]),
                         (.25, 4.5, .5, 6))
        day.tracks.pop()
        _, partial = strata([day])
        self.assertIsNone(partial["risk"])
        self.assertEqual((partial["low"], partial["high"]), (.25, 1.))
        day.tracks[0].update(start=32, timeout=False)
        day.counts[4] = 0
        _, on_time = strata([day])
        self.assertEqual((on_time["risk"], on_time["excess"]), (0, 0))
        self.assertIsNone(on_time["conditional_wait"])
        day.tracks.clear()
        day.counts[0] = 0
        rows, empty = strata([day])
        self.assertTrue(all(row["weight"] is None for row in rows))
        self.assertTrue(all(value is None for value in empty.values()))

    def test_censored_lost_and_departed(self):
        day = SimpleNamespace(counts=[2] * 16, tracks=[
            dict(target=60, join=60, start=300, timeout=False, status="仅见开始"),
            dict(target=350, join=360, start=None, timeout=True, status="仍在等待", last=601),
            dict(target=640, join=650, start=None, timeout=None, status="失访", last=710),
            dict(target=950, join=955, start=None, timeout=None, status="中途离队", last=964),
            dict(target=970, join=None, start=None, timeout=None, status="忙碌漏跟"),
        ])
        rows, summary = strata([day])
        first = rows[0]
        self.assertEqual([first[k] for k in ("planned", "selected", "complete", "known",
                                             "over", "abandoned")], [5, 4, 1, 2, 1, 1])
        # 等待界限取未中途离队的 3 人，四分钟内实际获服务的界限取全部 4 人。
        self.assertEqual((first["low"], first["high"]), (1/3, 2/3))
        self.assertEqual((first["served_4_low"], first["served_4_high"]), (.25, .5))
        self.assertIsNone(first["wait"])
        self.assertIsNone(summary["risk"])


class TestFieldFlow(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.field = self.root / "data" / "field"
        self.rule = dict(site="手工算例", locked_on="2025-12-31", split="12:05",
                         add=["W2", "11:40", "11:45:20"], remove=["W2", "12:52:40", "12:58"],
                         available={w: [["11:40", "13:00"]] for w in ("W1", "W2")},
                         max_staff=2, min_open=600, max_change=1, transferable=True)
        for i in TARGETS:
            tables = example(i)
            first, second = tables[TRACK][:2]
            first.update(窗口="W1", 入队=first["目标"], 开始=first["目标"], 结束状态="仅见开始")
            second.update(窗口="W1", 入队=second["目标"], 结束状态="失访",
                          最后观察=clock(seconds(second["目标"]) + 241))
            for name, rows in tables.items():
                _write(self.field / "raw" / tables[STATE][0]["日期"] / name, rows)
        self.rule_path = self.field / "rule.json"
        self.rule_path.write_text(json.dumps(self.rule), encoding="utf-8")

    def test_reproduce_and_reuse_cache(self):
        # main() 使用一份隔离的项目路径。复制源码供真实的版本散列检查。
        code = self.root / "code"
        code.mkdir()
        for source in run_all.CODE_DIR.glob("*.py"):
            shutil.copyfile(source, code / source.name)
        self.enterContext(patch.multiple(run_all, ROOT=self.root, FIELD=self.field, CODE_DIR=code))

        def execute(tag, *flags):
            argv = ["run_all.py", "field", "--tag", tag, "--seed", "17", "--reps", "3",
                    "--no-plot", *flags]
            with patch.object(sys, "argv", argv), redirect_stdout(StringIO()):
                run_all.main()
            return self.root / "results" / "field" / tag

        out, repeat = execute("one"), execute("two")
        for path in out.glob("*.csv"):
            self.assertEqual(path.read_bytes(), (repeat / path.name).read_bytes(), path.name)
        validation = read_csv(out / "validation_by_day.csv")
        self.assertEqual(len(validation), 3)
        for row in validation:
            self.assertEqual((int(row["training_n"]), int(row["snapshots"])), (2, 15))
            self.assertEqual((int(row["known_n"]), float(row["known_risk"])), (2, .5))
        paired = read_csv(out / "paired_runs.csv")
        self.assertEqual(len(paired), 6)
        for row in paired:
            n = int(row["n"])
            if row["group"] == "full":
                self.assertEqual(n, 3 * 16 * 12)
            if n:
                self.assertAlmostEqual(float(row["diff_pp"]),
                                       100 * (int(row["over_S0"]) - int(row["over_A1"])) / n)

        manifest = out / "manifest.json"
        with patch("lunch_experiment.compare", side_effect=AssertionError("缓存命中后不应重算")):
            execute("one", "--cache")
        args = SimpleNamespace(reps=3, seed=17, no_plot=True)

        def hit():
            return matched(self.root, manifest, run_all.identity(args, False))

        self.assertTrue(hit())
        args.seed += 1
        self.assertFalse(hit())
        args.seed -= 1
        args.reps += 1
        self.assertFalse(hit())
        args.reps -= 1
        for path in [self.rule_path, next((self.field / "raw").glob("*/*.csv")),
                     code / "lunch_stats.py", out / "comparison.csv"]:
            with self.subTest(path=path.name):
                original = path.read_bytes()
                path.write_bytes(original + b"\n")
                self.assertFalse(hit())
                path.write_bytes(original)
                self.assertTrue(hit())

    def test_keep_s0_and_cut_without_customers(self):
        days = load_field(self.field / "raw", self.field / "clean", self.root / "quality.csv")
        # 第二天交接不可行，第三天能实施且减窗段没人入队。
        days[2].counts[-2:] = [0, 0]
        self.rule["exceptions"] = {days[1].date: "无法交接"}
        with redirect_stdout(StringIO()):
            candidates, doable, cut = plans(days, self.rule, self.root)
        self.assertEqual(doable.tolist(), [True, False, True])
        self.assertEqual(candidates[1], days[1].schedule)
        self.assertEqual(candidates[2]["W2"], [(0, 4360)])
        schedules = read_csv(self.root / "schedules.csv")
        self.assertTrue(any(r["policy"] == "retain_S0" and "无法交接" in r["exception"]
                            for r in schedules))
        rows = compare(days, candidates, doable, cut, 3, 17, self.root)
        retained = [r for r in rows if r["date"] == days[1].date and r["group"] != "cut"]
        self.assertTrue(retained and all(r["diff"] == 0 for r in retained))
        empty = [r for r in rows if r["date"] == days[2].date and r["group"] == "cut"]
        self.assertTrue(empty and all(r["n"] == r["reps"] == 0 and r.get("diff") is None
                                      for r in empty))
        subset = next(r for r in rows if r["date"] == "eligible" and r["group"] == "full")
        self.assertEqual((subset["usable"], subset["n"]), (2, (16 + 14) * 12))


if __name__ == "__main__":
    unittest.main(verbosity=2)
