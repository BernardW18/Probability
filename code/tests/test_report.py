"""检查文稿、复算清单及主要统计量。反例只在内存或临时目录中构造。"""
from pathlib import Path
import re
import tempfile
import unittest

from report import verify as paper
import run_field90 as run


class ReportChecks(unittest.TestCase):
    def test_full_paper(self):
        paper.check_paper()

    def test_chapter_navigation(self):
        index = (paper.PROJECT_ROOT / "docs/README.md").read_text(encoding="utf-8")
        for name in paper.INPUTS:
            with self.subTest(file=name):
                self.assertEqual(index.count(f"(../paper/{name})"), 1)
                chapter = (paper.PAPER / name).read_text(encoding="utf-8")
                for title in re.findall(r"\\section\{([^{}]+)\}", chapter):
                    row = next(line for line in index.splitlines() if f"(../paper/{name})" in line)
                    self.assertIn(title, row)

    def test_observations_and_appendix(self):
        source, _ = paper.read_paper()
        for label, value in (("days", "382"), ("slots", "9.75"),
                             ("services", "59.25"), ("coverage", "733.33")):
            with self.subTest(label=label), self.assertRaisesRegex(ValueError, "数表 tab:" + label):
                paper.check_numbers(source.replace(value, "999.99"))
        with self.assertRaisesRegex(ValueError, "窗口开放时间"):
            paper.check_numbers(source.replace("360 窗口分钟", "300 窗口分钟"))

    def test_wrong_tracking_and_queue_scores(self):
        text, _ = paper.read_paper()
        for a, b, table in [("10/18", "9/18", "track"), ("420.83", "420.82", "track"),
                            ("1.18", "1.19", "scores"), ("1.88", "1.89", "scores"),
                            ("1.60", "1.61", "scores"), ("2.56", "2.57", "scores"),
                            ("另两天同刻均值", "分时留存递推", "scores")]:
            with self.subTest(value=a), self.assertRaisesRegex(ValueError, f"数表 tab:{table}"):
                paper.check_numbers(text.replace(a, b))

    def test_waiting_policy_and_holdout_evidence(self):
        source, _ = paper.read_paper()
        for label, value in (("errors", "56.53"), ("policies", "24.26"), ("holdout", "27.90")):
            with self.subTest(label=label):
                self.assertIn(value, source)
                with self.assertRaisesRegex(ValueError, "数表 tab:" + label):
                    paper.check_numbers(source.replace(value, "999.99"))

    def test_scores_must_be_in_validation_section(self):
        text, _ = paper.read_paper()
        label = r"\label{sec:5-2}"
        with self.assertRaisesRegex(ValueError, "数表 tab:scores"):
            paper.check_numbers(text.replace(label, label + r"\section{下一章}"))

    def test_wrong_weighting(self):
        text, _ = paper.read_paper()
        for old, new in [("55.56", "55.55"), ("71.70", "71.71"), ("754 人次", "755 人次"),
                         (r"\frac{261}{364}", r"\frac{261}{1118}"), ("24、81、101", "24、81、102"),
                         ("0、1、3、3、3、0", "0、2、3、3、3、0"),
                         ("81/3+101", "81/2+101"), ("234/364", "235/364")]:
            with self.subTest(value=old), self.assertRaisesRegex(ValueError, "分时加权"):
                paper.check_numbers(text.replace(old, new))

    def test_missing_or_foreign_figure_and_reference(self):
        source, _ = paper.read_paper()
        for old, new in [("figures/tracking.png", "figures/queues.png"),
                         ("figures/service.png", "figures/unlisted.png"),
                         ("figures/validation.png", "figures/tracking.png"),
                         ("fig:validation", "fig:other"),
                         (r"\ref{tab:scores}", r"\ref{tab:missing}"),
                         (r"\label{tab:track}", r"\label{tab:scores}"),
                         (r"\cite{course}", r"\cite{missing}"),
                         (r"\cite{mao}", r"\cite{course}"),
                         (r"\bibitem{mao}", r"\bibitem{extra} 补充文献 \bibitem{mao}")]:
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
        self.check_change(chapter, r"\subsection{总队长的按日留出结果}\label{sec:5-2}", "", "二级标题")
        self.check_change(chapter, "sec:5-2", "sec:5-3", "二级标题")
        self.check_change(chapter, r"\caption{", r"\nocaption{", "table")
        self.check_change(chapter, "0.70 & 1.18", "0.70 & 1.19", "数表")
        self.check_change(chapter, "1.88", "$1.88", "05_validation")
        for _, name in paper.SNIPPETS:
            self.check_change("sections/C_code.tex", f"def {name}", "def wrong", "摘录")

    def test_new_subsection_and_table(self):
        original, _ = paper.read_paper(self.folder)
        chapter = "sections/04_model.tex"
        n = (self.folder / chapter).read_text(encoding="utf-8").count(r"\subsection{") + 1
        with (self.folder / chapter).open("a", encoding="utf-8") as stream:
            stream.write(rf"\subsection{{补充检验}}\label{{sec:4-{n}}}")
            stream.write(r"""
\begin{table}
\begin{tabular}{r}1\\\end{tabular}
\caption{补充表}\label{tab:extra}
\end{table}
""")
        updated, _ = paper.read_paper(self.folder)
        self.assertEqual(paper.check_tex(updated, self.folder), paper.check_tex(original, self.folder) + 1)
        self.check_change(chapter, f"sec:4-{n}", f"sec:4-{n+1}", "二级标题")
        self.check_change(chapter, r"\caption{补充表}", "", "table")
        self.check_change(chapter, r"\label{tab:extra}", "", "table")

    def test_extra_or_misplaced_listing(self):
        listing = "\n" + r"\begin{lstlisting}" + "\npass\n" + r"\end{lstlisting}"
        for name, error in [("C_code", "摘录"), ("B_results", "附录 C")]:
            root = "% !TeX root = ../main.tex"
            self.check_change(f"sections/{name}.tex", root, root + listing, error)

    def test_comments_and_listings_are_not_inputs(self):
        path = self.folder / "sections/C_code.tex"
        fake = r"\input{not_a_file.tex}%"
        source = path.read_text(encoding="utf-8")
        source = source.replace("def retention", fake + "\ndef retention")
        path.write_text("% " + fake + "\n" + source, encoding="utf-8")
        text, listings = paper.read_paper(self.folder)
        self.assertNotIn("not_a_file", text)
        self.assertIn(fake, listings[1])


if __name__ == "__main__":
    unittest.main()
