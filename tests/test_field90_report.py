"""检查文稿、复算清单及主要统计量。反例只在内存或临时目录中构造。"""
import csv
import math
from pathlib import Path
from statistics import mean, stdev
import tempfile
import unittest

import render_report as paper
import run_field90 as run


class ReportChecks(unittest.TestCase):
    def test_full_paper(self):
        paper.check_paper()

    def test_wrong_paired_sign_and_group(self):
        for ext in ("md", "tex"):
            text = (paper.PAPER / f"main.{ext}").read_text(encoding="utf-8")
            for a, b in [("+2.376", "-2.376"), ("W1 当段", "W1 后段"),
                         ("0.141", "0.142"), ("43920", "43898"), ("10/18", "9/18")]:
                with self.subTest(ext=ext, value=a), self.assertRaises(ValueError):
                    paper.check_numbers(text.replace(a, b), ext == "tex")

    def test_missing_or_foreign_figure_and_reference(self):
        source = (paper.PAPER / "main.tex").read_text(encoding="utf-8")
        for old, new in [("figures/policy.png", "figures/queues.png"),
                         ("figures/baseline.png", "legacy/figures/synthetic80/validation.png"),
                         (r"\ref{tab:compare}", r"\ref{tab:missing}")]:
            with self.subTest(old=old), self.assertRaises(ValueError):
                paper.check_tex(source.replace(old, new))

    def test_clean_output_integrity(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            folder = root / run.OUT
            folder.mkdir(parents=True)
            result = folder / "sample.csv"
            result.write_bytes(b"a\n")
            original = run.products(root)
            self.assertEqual(list(original), ["results/sample.csv"])
            (folder / "README.md").write_bytes(b"manual")
            run.compare(original, run.products(root), "手写说明独立于计算产物")
            for p in (result, folder / "stale.csv"):
                p.write_bytes(b"x\n")
                with self.assertRaises(ValueError):
                    run.compare(original, run.products(root), "替换或混入旧文件")
                result.write_bytes(b"a\n")

    def test_pairs_independently(self):
        folder = run.ROOT / run.OUT / "policy"

        def records(name):
            with (folder / name).open(encoding="utf-8-sig") as stream:
                return [r for r in csv.DictReader(stream) if r["case"] == "main"]

        summary = records("summary.csv")
        pairs, work = records("pairs.csv"), records("work.csv")
        for cohort in ("all", "during", "daily"):
            rows = [r for r in (work if cohort == "daily" else pairs) if r["cohort"] == cohort]
            self.assertEqual(len(rows), 500)
            self.assertEqual({int(r["seed"]) for r in rows}, set(range(20270000, 20270500)))
            for r in summary:
                if r["cohort"] != cohort:
                    continue
                key = r["metric"]
                if r["S0"]:
                    a, b = [[float(x[rule + "_" + key]) for x in rows] for rule in ("S0", "S1")]
                    self.assertAlmostEqual(mean(a), float(r["S0"]), places=8)
                    self.assertAlmostEqual(mean(b), float(r["S1"]), places=8)
                    v = [y-x for x, y in zip(a, b, strict=True)]
                else:
                    v = [float(x[key]) for x in rows]
                self.assertAlmostEqual(mean(v), float(r["estimate"]), places=8)
                self.assertAlmostEqual(stdev(v)/math.sqrt(len(v)), float(r["mcse"]), places=8)


if __name__ == "__main__":
    unittest.main()
