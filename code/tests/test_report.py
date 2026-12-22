"""检查文稿、复算清单及主要统计量。反例只在内存或临时目录中构造。"""
from pathlib import Path
import re
import tempfile
import unittest

from report import figures, verify as paper
import run_field90 as run


class ReportChecks(unittest.TestCase):
    def test_full_paper(self):
        paper.check_paper()
        source, _ = paper.read_paper()
        self.assertEqual(len(paper.TABLE.findall(source)), 19)

    def test_raw_appendix_coverage(self):
        source, _ = paper.read_paper()
        body = source.partition(r"\label{sec:D}")[2]
        tables = [m.group() for m in paper.TABLE.finditer(body)]
        self.assertEqual(len(tables), 7)
        for index, table in enumerate(tables, 1):
            with self.subTest(missing=index), self.assertRaisesRegex(ValueError, "附录 D"):
                paper.check_raw_tables(source.replace(table, ""))
        # 跟踪表和首日人数表的行号相同，须能发现取错文件。
        for old, new in (
            (r"\RawRows{跟踪观察数据.csv}{1}{18}", r"\RawRows{食堂人数数据.csv}{1}{18}"),
            (r"\RawRows{食堂人数数据.csv}{19}{36}", r"\RawRows{食堂人数数据.csv}{18}{36}"),
            (r"\RawRows{服务时间数据.csv}{61}{90}", r"\RawRows{服务时间数据.csv}{61}{89}"),
            (r"\label{tab:raw7}", r"\label{tab:raw8}"),
        ):
            with self.subTest(change=new), self.assertRaisesRegex(ValueError, "附录 D"):
                paper.check_raw_tables(source.replace(old, new))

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
                            ("另 2 天同刻均值", "分时留存递推", "scores")]:
            with self.subTest(value=a), self.assertRaisesRegex(ValueError, f"数表 tab:{table}"):
                paper.check_numbers(text.replace(a, b))

    def test_waiting_policy_and_holdout_evidence(self):
        source, _ = paper.read_paper()
        for label, value in (("errors", "56.53"), ("policies", "24.26"), ("holdout", "17.84"),
                             ("holdout", "12:00 推迟 15 分钟"), ("holdout", "0.41 & $-15.29$ & 否")):
            with self.subTest(label=label):
                self.assertIn(value, source)
                with self.assertRaisesRegex(ValueError, "数表 tab:" + label):
                    paper.check_numbers(source.replace(value, "999.99"))

    def test_equivalent_wording_and_order(self):
        source, _ = paper.read_paper()
        abstract = source.partition(r"\begin{abstract}")[2].partition(r"\end{abstract}")[0]
        # 先报基准，合并两对期限与建议，再调换摘要段落顺序。
        revised = r"""
在 W1 原定 12:00 入队，最多推迟 35 分钟，取 $\beta=0.10$。
取餐期限由 12:40 提前至 12:30，入队建议也从 12:35 提前至 12:20。

18 人的平均绝对误差，窗口均值为 197.11 秒，事前估计为 56.53 秒。

高峰推迟 10 分钟且响应率为 20\% 时，平均加入净收益为 $-18.38$ 秒。
全体平均少等 46.46 秒。
"""
        source = source.replace(abstract, revised)
        for old, new in (
            ("从 82 增至", "由原来的 82 人次升为"), ("到 12:20 一组才转为多等", "从 12:20 起反而多等"),
            ("降至 116.52", "减为 116.52"), ("集中、分散时分别多等 595.27、718.40", "分散和集中分别多等 718.40 和 595.27"),
            ("固定方案和原入选方案分别有 $6/6$ 和 $4/6$", "原入选方案与固定方案依次有 $4/6$ 和 $6/6$"),
            ("每日 11:30--13:00 均开放四窗，共 360 窗口分钟", "每日合计 360 窗口分钟，4 个窗口均在 11:30--13:00 开放"),
        ):
            source = source.replace(old, new)
        paper.check_numbers(source)

    def test_waiting_errors_in_prose(self):
        source, _ = paper.read_paper()
        abstract = source.partition(r"\begin{abstract}")[2].partition(r"\end{abstract}")[0]
        validation = paper.subsection(source, "5-3")
        for part, other, message in ((abstract, "197.11", "摘要"), (validation, "3.33", "第 5-3 节")):
            # 保留表 5 和后文重述的正确数值。
            changed = re.sub(re.escape(other) + r"(?=\$?\s*秒)", "56.53", part, count=1)
            changed = changed.replace("56.53 秒", other + " 秒", 1)
            for wrong in (changed, part.replace("56.53 秒", "56.53 分钟", 1)):
                self.assertNotEqual(part, wrong)
                with self.subTest(section=message), self.assertRaisesRegex(ValueError, message):
                    paper.check_numbers(source.replace(part, wrong))

    def test_summary_conditions(self):
        source, _ = paper.read_paper()
        abstract = source.partition(r"\begin{abstract}")[2].partition(r"\end{abstract}")[0]
        for wrong in (abstract.replace("12:35", "@@").replace("12:20", "12:35").replace("@@", "12:20"),
                      abstract.replace("12:40", "112:40"), abstract.replace("-18.38", "18.38"),
                      abstract.replace("46.46", "@@").replace("-18.38", "46.46").replace("@@", "-18.38")):
            with self.assertRaisesRegex(ValueError, "摘要"):
                paper.check_numbers(source.replace(abstract, wrong))

    def test_policy_note_and_units(self):
        source, _ = paper.read_paper()
        for label, old, new in (
            ("policies", "四窗", "三窗"), ("policies", "11:30", "11:35"),
            ("policies", "360 窗口分钟", "1360 窗口分钟"), ("policies", "百分数", "百分点"),
            ("holdout", "百分点", "百分数"), ("personal", "上限（分钟）", "上限（秒）"),
            ("errors", "误差（秒）", "误差（分钟）"),
        ):
            table, = (t for t in paper.TABLE.findall(source) if rf"\label{{tab:{label}}}" in t)
            self.assertIn(old, table)
            with self.subTest(label=label, unit=new), self.assertRaises(ValueError):
                paper.check_numbers(source.replace(table, table.replace(old, new)) + old)

    def test_arrival_and_holdout_sensitivity(self):
        source, _ = paper.read_paper()
        part = paper.subsection(source, "6-4")
        for value in ("0.62", "19.66", "-10.87", "6/6", "4/6", "0/6", "2/6"):
            self.assertIn(value, part)
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "到访分布"):
                paper.check_numbers(source.replace(part, part.replace(value, "999.99", 1)))
        swapped = part.replace("0/6", "tmp").replace("2/6", "0/6").replace("tmp", "2/6")
        with self.assertRaisesRegex(ValueError, "到访分布"):
            paper.check_numbers(source.replace(part, swapped))

    def test_wait_increment_column(self):
        source, _ = paper.read_paper()
        with self.assertRaisesRegex(ValueError, "最大等待增量"):
            paper.check_numbers(source.replace("& 最大等待增量 &", "& 平均等待 &"))

    def test_gain_comparison(self):
        source, _ = paper.read_paper()
        body = paper.subsection(source, "6-2").partition(r"\end{table}")[2]
        # 同样的两个数仍在文中，互换比较基准必须失败。
        wrong = body.replace("+69.61", "@OLD@").replace("-18.38", "+69.61").replace("@OLD@", "-18.38")
        for changed in (wrong, body.replace("+69.61", "-69.61"), body.replace("129.61", "1129.61"),
                        body.replace("-18.38", "18.38"),
                        body.replace("41.62 秒", "41.62 分钟"), body.replace("44.66", "44.65"),
                        body.replace("87.99", "78.99")):
            self.assertNotEqual(body, changed)
            with self.assertRaisesRegex(ValueError, "参与者|高峰方案"):
                paper.check_numbers(source.replace(body, changed))

    def test_figures_and_service_comparison(self):
        source, _ = paper.read_paper()
        for value in ("184.13", "116.52", "55.61", "到 12:20 一组", "595.27、718.40"):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "分时入队量"):
                paper.check_numbers(source.replace(value, "999.99"))
        for key in ("tab:services", "tab:personal", *(f"fig:{name}" for name in paper.FIGURES)):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "图表引用"):
                paper.check_tex(source.replace(rf"\ref{{{key}}}", r"\ref{tab:days}"))

    def test_window_evidence_in_congestion_section(self):
        source, _ = paper.read_paper()
        analysis = paper.subsection(source, "2-2")
        for seconds in ("168", "96"):
            with self.subTest(seconds=seconds), self.assertRaisesRegex(ValueError, "分窗计时"):
                paper.check_numbers(source.replace(analysis, analysis.replace(seconds, "1" + seconds)))
        # 图、表引用或数值即使仍在正文，也不能落到下一小节。
        boundary = r"\subsection{下一节}"
        for token, check, message in (
            (r"\begin{figure}", paper.check_tex, "图表引用.*fig:queues"),
            (r"\ref{tab:services}", paper.check_tex, "图表引用.*tab:services"),
            ("168", paper.check_numbers, "分窗计时"),
        ):
            at = analysis.rindex(token)
            misplaced = source.replace(analysis, analysis[:at] + boundary + analysis[at:])
            with self.subTest(token=token), self.assertRaisesRegex(ValueError, message):
                check(misplaced)

    def test_scores_must_be_in_validation_section(self):
        text, _ = paper.read_paper()
        label = r"\label{sec:5-2}"
        with self.assertRaisesRegex(ValueError, "数表 tab:scores"):
            paper.check_numbers(text.replace(label, label + r"\section{下一章}"))

    def test_tracked_replay_and_choice(self):
        source, _ = paper.read_paper()
        for value in ("244.92", "52.67", "253.17", "269.45", "14 个后续快照", "12:38:37",
                      "0.220", r"\beta<h_1/450", "45 秒/人"):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "分窗|W1"):
                paper.check_numbers(source.replace(value, "999.99"))

    def test_replay_cohorts_and_metrics(self):
        source, _ = paper.read_paper()
        body = paper.subsection(source, "5-4")
        for a, b in (("等分回放", "加权回放"), ("176.98", "253.17"), ("全部 18 人", "全部 3 人"),
                     ("MAE（秒）", "MAE（人）"), (r"100\%", "100"), ("4 处", "14 处")):
            changed = body.replace(a, b, 1)
            if a in ("等分回放", "176.98"):
                changed = body.replace(b, a, 1).replace(a, b, 1)
            self.assertNotEqual(changed, body)
            with self.subTest(value=a), self.assertRaisesRegex(ValueError, "分窗"):
                paper.check_numbers(source.replace(body, changed))

    def test_personal_boundaries(self):
        # 故意不给出默认成本和期限下的结果。恰好按时、推迟达到上限都可选。
        late = dict(window="W1", origin="12:00", target="12:10", delay_min="10",
                    latest_s="44400", saving_s="110")
        early = dict(late, target="12:00", delay_min="0", latest_s="43857", saving_s="0")

        def pick(*rows, cap=10, beta=.10):
            result = paper.noon_choice(rows, "W1", cap, "12:20", beta)
            return result["target"] if result else None

        self.assertEqual(pick(late, early), "12:10")
        self.assertEqual(pick(late, early, cap=9), "12:00")
        self.assertEqual(pick(late, early, beta=110 / 600), "12:00")
        self.assertIsNone(pick(dict(late, latest_s="44400.5")))
        self.assertIsNone(pick(dict(late, origin="11:55"), dict(late, window="W3")))

    def test_personal_table(self):
        source, _ = paper.read_paper()
        table, = (block for block in paper.TABLE.findall(source) if r"\label{tab:personal}" in block)
        rows = [line for line in table.splitlines() if "&" in line]
        self.assertEqual(len(rows), 9)
        for row in rows[1:]:
            with self.subTest(row=row), self.assertRaisesRegex(ValueError, "数表 tab:personal"):
                paper.check_numbers(source.replace(row, row.rsplit("&", 1)[0] + r"& 999 \\"))
        for original, wrong in (("无可行时刻", "12:00"), ("--", "0"), ("W3", "W1"),
                                ("0.23", "0.20"), ("403.33", "403.34"), ("1696.67", "1,696.67")):
            with self.subTest(value=original), self.assertRaisesRegex(ValueError, "数表 tab:personal"):
                paper.check_numbers(source.replace(table, table.replace(original, wrong, 1)))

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
                         ("figures/spillover.png", "figures/unlisted.png"),
                         ("figures/validation.png", "figures/tracking.png"),
                         ("fig:validation", "fig:other"),
                         (r"\ref{tab:scores}", r"\ref{tab:missing}"),
                         (r"\label{tab:track}", r"\label{tab:scores}")]:
            with self.subTest(old=old), self.assertRaises(ValueError):
                paper.check_tex(source.replace(old, new))

    def test_bibliography_coverage_and_order(self):
        source, _ = paper.read_paper()
        start, end = r"\begin{thebibliography}", r"\end{thebibliography}"
        extra = r"\bibitem{extra} 补充文献"
        unused = source.replace(end, extra + end)
        updated = unused.replace(start, r"\cite{mao, extra}，再见\cite{extra}。" + start)
        paper.check_tex(updated)
        for name, wrong in [
            ("正文引用缺项", source.replace(start, r"\cite{missing}" + start)),
            ("附录引用缺项", source.replace(end, end + r"\cite{missing}")),
            ("缺少课程题面", source.replace("{course}", "{other}")),
            ("缺少教材", source.replace("{mao}", "{other}")),
            ("未引用", unused), ("仅在附录引用", unused.replace(end, end + r"\cite{extra}")),
            ("重复条目", updated.replace(end, extra + end)),
            ("首次引用乱序", updated.replace(r"\label{sec:1}", r"\label{sec:1}\cite{extra}")),
        ]:
            with self.subTest(case=name), self.assertRaisesRegex(ValueError, "参考文献"):
                paper.check_tex(wrong)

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


class FigureChecks(unittest.TestCase):
    def test_choice_coverage_extrapolation_and_deadline(self):
        rows = figures.read_rows(paper.PROJECT_ROOT / "results/choice/options.csv")
        ax, = figures.choice(rows).axes
        labels = {t.get_position(): t.get_text() for t in ax.texts}
        self.assertEqual(len(labels), 40)
        self.assertIn("●", ax.get_yticklabels()[2].get_text())
        self.assertEqual(labels[2, 0], "-317 ●")  # 11:50 推迟 10 分钟的目标有跟踪。
        self.assertEqual(labels[1, 2], "-67*")
        self.assertEqual(labels[7, 2], "+193")
        self.assertEqual(labels[7, 3], "逾期*")
        self.assertEqual(labels[7, 4], "逾期")

    def test_spillover_time_axis_and_groups(self):
        rows = figures.read_rows(paper.PROJECT_ROOT / "results/group/slots.csv")
        top, bottom = figures.spillover(rows).axes
        self.assertEqual(top.get_xticks().tolist(), bottom.get_xticks().tolist())
        self.assertEqual(top.get_xlim(), bottom.get_xlim())
        self.assertEqual([bar.get_label() for bar in top.containers], ["现状", "集中", "分散"])
        for i, key in enumerate(("0", "6", "7")):
            sample = [r for r in rows if r["policy"] == key and r["split"] == "equal"]
            self.assertEqual(len(sample), 18)
            self.assertEqual(top.containers[i].datavalues.tolist(), [float(r["adjusted"]) for r in sample])
            if i:
                self.assertEqual(bottom.containers[i-1].datavalues.tolist(),
                                 [float(r["delta_s"]) for r in sample])
        with self.assertRaisesRegex(ValueError, "时间轴"):
            figures.spillover(rows[1:])

    def test_sensitivity_at_four_minutes(self):
        rows = figures.read_rows(paper.PROJECT_ROOT / "results/screen/sensitivity.csv")
        risk, gain = figures.sensitivity(rows).axes
        self.assertEqual([t.get_text() for t in risk.texts], ["3.73", "3.73", "3.46", "3.73", "0.12"])
        self.assertEqual([t.get_text() for t in gain.texts], ["19.66", "-10.87", "49.91", "-10.34", "-34.78"])


class SplitPaperChecks(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name) / "paper"
        (self.folder / "sections").mkdir(parents=True)
        (self.folder.parent / "figures").symlink_to(paper.PROJECT_ROOT / "figures")
        (self.folder / "assets").symlink_to(paper.PAPER / "assets", target_is_directory=True)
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

    def test_cover_assets(self):
        for path in paper.COVER_IMAGES:
            self.check_change("sections/00_front.tex", path, "assets/missing.png", "封面素材")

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

    def test_summary_and_reproduction(self):
        for value in ("56.53", "197.11", "12:00", "W1", "35 分钟", "12:40", "12:35",
                      "12:30", "12:20", "46.46", "-18.38", r"20\%", "10 分钟"):
            self.check_change("sections/00_front.tex", value, "错误", "摘要")
        self.check_change("sections/00_front.tex", "56.53", "156.53", "摘要")
        self.check_change("sections/00_front.tex", "12:35", "12:20", "摘要")
        self.check_change("sections/06_policy.tex", "推迟 10、15、20", "推迟 10、20、15", "第 6-3 节")
        for value in ("104.71 秒", "120 秒", "12.50 秒"):
            self.check_change("sections/06_policy.tex", value, "错误", "第 6-3 节")
        for value in ("低估 253.17", "12:00--12:10"):
            self.check_change("sections/07_conclusion.tex", value, "错误", "第 7 章")
        for value in ("食堂人数数据.csv", "跟踪观察数据.csv", "服务时间数据.csv",
                      "reproduce", "42831", "120 轮", "314159"):
            self.check_change("sections/C_code.tex", value, "错误", "复算材料")

    def test_comments_and_listings_are_not_inputs(self):
        path = self.folder / "sections/C_code.tex"
        fake = r"\input{not_a_file.tex}%"
        source = path.read_text(encoding="utf-8")
        source = source.replace("def passes", fake + "\ndef passes")
        path.write_text("% " + fake + "\n" + source, encoding="utf-8")
        text, listings = paper.read_paper(self.folder)
        self.assertNotIn("not_a_file", text)
        self.assertIn(fake, listings[1])


if __name__ == "__main__":
    unittest.main()
