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
        text, _ = paper.read_paper()
        for a, b in [("+2.376", "-2.376"), ("W1 当段", "W1 后段"),
                     ("0.141", "0.142"), ("43920", "43898"), ("10/18", "9/18"),
                     ("1.18", "1.19"), ("+1.016", "+1.015"), ("8.09", "8.10"),
                     ("+5.43", "+5.42"), ("+1.33", "+1.34")]:
            with self.subTest(value=a), self.assertRaisesRegex(ValueError, "数表"):
                paper.check_numbers(text.replace(a, b))

    def test_wrong_weighting(self):
        text, _ = paper.read_paper()
        for old, new in [("55.56", "55.55"), ("71.70", "71.71"), ("754 人次", "755 人次"),
                         (r"\frac{261}{364}", r"\frac{261}{1118}"), ("24、81、101", "24、81、102"),
                         ("81/3+101", "81/2+101"), ("234/364", "235/364")]:
            with self.subTest(value=old), self.assertRaisesRegex(ValueError, "分时加权"):
                paper.check_numbers(text.replace(old, new))

    def test_missing_or_foreign_figure_and_reference(self):
        source, _ = paper.read_paper()
        for old, new in [("figures/policy.png", "figures/queues.png"),
                         ("figures/baseline.png", "figures/unlisted.png"),
                         ("figures/validation.png", "figures/baseline.png"),
                         (r"\ref{tab:compare}", r"\ref{tab:missing}"),
                         (r"\cite{course}", r"\cite{missing}")]:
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


class SplitPaperChecks(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name) / "paper"
        (self.folder / "sections").mkdir(parents=True)
        (self.folder.parent / "figures").symlink_to(paper.PROJECT_ROOT / "figures")
        for name in ["main.tex", *paper.INPUTS]:
            (self.folder / name).write_bytes((paper.PAPER / name).read_bytes())

    def check_change(self, name, old, new, error):
        with self.subTest(file=name, change=new):
            path = self.folder / name
            original = path.read_text(encoding="utf-8")
            self.assertIn(old, original)
            path.write_text(original.replace(old, new, 1), encoding="utf-8")
            try:
                with self.assertRaisesRegex(ValueError, error):
                    paper.check_paper(self.folder)
            finally:
                path.write_text(original, encoding="utf-8")

    def test_main_input_order(self):
        a, b = r"\input{sections/04_model.tex}%", r"\input{sections/05_validation.tex}%"
        self.check_change("main.tex", a, "% " + a, "漏引")
        self.check_change("main.tex", a, a + "\n" + a, "重复输入")
        self.check_change("main.tex", a + "\n\n" + b, b + "\n\n" + a, "顺序")
        self.check_change("main.tex", a, a[:-1], "单独写成")
        self.check_change("main.tex", r"\tableofcontents", "", "目录")

    def test_cycle_and_outside_input(self):
        self.check_change("preamble.tex", "% !TeX root = main.tex", r"\input{main.tex}%", "循环引用")
        self.check_change("main.tex", "preamble.tex", "../outside.tex", "越界")

    def test_missing_chapter_file(self):
        chapter = self.folder / "sections/05_validation.tex"
        chapter.rename(chapter.with_suffix(".bak"))
        with self.assertRaisesRegex(ValueError, "缺少文件 sections/05_validation"):
            paper.check_paper(self.folder)

    def test_section_contents(self):
        chapter = "sections/05_validation.tex"
        self.check_change(chapter, "sec:5}", "sec:4}", "章标题")
        self.check_change(chapter, r"\subsection{误差来源分析与模型改进}\label{sec:5-4}", "", "26")
        self.check_change(chapter, "sec:5-4", "sec:5-3", "二级标题")
        self.check_change(chapter, r"\caption{", r"\nocaption{", "table")
        self.check_change(chapter, "1.18", "1.19", "数表")
        self.check_change(chapter, "8.09", "$8.09", "05_validation")
        self.check_change("sections/C_code.tex", "def track_times", "def wrong", "摘录")

    def test_comments_and_listings_are_not_inputs(self):
        path = self.folder / "sections/C_code.tex"
        fake = r"\input{not_a_file.tex}%"
        source = path.read_text(encoding="utf-8")
        source = source.replace("def snapshots", fake + "\ndef snapshots")
        path.write_text("% " + fake + "\n" + source, encoding="utf-8")
        text, listings = paper.read_paper(self.folder)
        self.assertNotIn("not_a_file", text)
        self.assertIn(fake, listings[1])


if __name__ == "__main__":
    unittest.main()
