"""按 main.tex 的输入顺序只读核验分章 TeX、数表与代码摘录，不调用编译器。"""
import csv
import json
import re
from collections import Counter
from decimal import Decimal, ROUND_HALF_UP
from fractions import Fraction
from pathlib import Path

CODE_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = CODE_DIR.parent

PAPER = PROJECT_ROOT / "paper"
CHAPTERS = ("01_problem", "02_analysis", "03_assumptions", "04_model", "05_validation",
            "06_policy", "07_conclusion")
APPENDICES = ("A_data", "B_results", "C_code", "D_raw")
PARTS = ("00_front", *CHAPTERS, "references", *APPENDICES)
INPUTS = ["preamble.tex", *(f"sections/{name}.tex" for name in PARTS)]
SNIPPETS = (
    ("models/choice.py", "choose"), ("models/screen.py", "passes"), ("models/screen.py", "select"),
)
FIGURES = ("congestion", "queues", "tracking", "validation", "choice", "spillover", "sensitivity")
COVER_IMAGES = ["assets/distribution.jpg", "assets/shu.png"]
# 第七章个人选择表的给定条件。原计划均为 12:00。
PERSONAL_CASES = (
    ("W1", 35, "12:10", .10), ("W1", 35, "12:20", .10), ("W1", 35, "12:30", .10),
    ("W1", 10, "12:40", .10), ("W1", 35, "12:40", .10), ("W1", 35, "12:40", .20),
    ("W3", 35, "12:40", .20), ("W1", 35, "12:40", .23),
)
GRAPHIC = re.compile(r"\\includegraphics\*?\s*(?:\[[^\]]*\])?\s*\{([^{}]+)\}")
TABLE = re.compile(r"\\begin\{table\}(.*?)\\end\{table\}", re.S)
LISTING = re.compile(r"^[ \t]*\\begin\{lstlisting\}[^\n]*\n(.*?)^[ \t]*\\end\{lstlisting\}", re.M | re.S)


def check_part(name, text):
    """每章独立核对标签，防止标题挪到了相邻文件而全文次序没变。"""
    stem = Path(name).stem
    if stem in CHAPTERS:
        key = str(CHAPTERS.index(stem) + 1)
    elif stem in APPENDICES:
        key = stem[0]
    else:
        key = None
    headings = re.findall(r"\\section\b", text)
    if len(headings) != int(key is not None):
        raise ValueError(f"{name} 的章标题数异常")
    if key and not re.search(r"\\section\s*\{[^{}]+\}\s*\\label\{sec:" + key + r"\}", text):
        raise ValueError(f"{name} 缺少章标题或标签 sec:{key}")
    if stem not in APPENDICES:
        count = len(re.findall(r"\\subsection\b", text))
        labels = re.findall(r"\\subsection\s*\{[^{}]+\}\s*\\label\{sec:([^{}]+)\}", text)
        if labels != [f"{key}-{j+1}" for j in range(count)]:
            raise ValueError(f"{name} 二级标题或编号异常")
        if stem == "05_validation" and count != 4:
            raise ValueError(f"{name} 应有四个二级标题")


def read_paper(folder=PAPER):
    """解析本稿逐行书写的静态输入，按 XeLaTeX 工作目录解析相对路径。"""
    root = folder.resolve()
    inputs, snippets = [], []

    def omit(match):
        snippets.append(match[1].rstrip())
        return "\n" * match[0].count("\n")

    def expand(name, parents):
        path = (root / name).resolve()
        if not path.is_relative_to(root):
            raise ValueError(f"输入路径越界 {name}")
        if name in parents:
            raise ValueError("循环引用 " + " -> ".join((*parents, name)))
        if parents:
            if name not in INPUTS:
                raise ValueError(f"未列入论文的输入 {name}")
            if name in inputs:
                raise ValueError(f"重复输入 {name}")
            inputs.append(name)
        if not path.is_file():
            raise ValueError(f"缺少文件 {name}")
        source = path.read_text(encoding="utf-8")
        visible = LISTING.sub(omit, source) if name == "sections/C_code.tex" else source
        # 奇数个反斜杠后的百分号是正文。注释、代码不参与命令匹配，保留原行号。
        visible = re.sub(r"(?<!\\)((?:\\\\)*)%[^\n]*", r"\1", visible)
        if re.search(r"\\(?:begin|end)\{lstlisting\}", visible):
            raise ValueError(f"{name} 的 lstlisting 未配对或不在附录 C 中")
        check_pairs(visible, name)
        check_part(name, visible)
        lines = []
        for i, (raw, line) in enumerate(zip(source.split("\n"), visible.split("\n"), strict=True), 1):
            if not re.search(r"\\(?:input|include)\b", line):
                lines.append(line)
                continue
            # 行末 % 防止输入命令引入额外空格，改变章末段落的字距。
            target = re.fullmatch(r"\s*\\input\{([^{}]+)\}%.*", raw)
            if not target:
                raise ValueError(f"{name} 第 {i} 行须单独写成 " + r"\input{文件.tex}%")
            lines.append(expand(target[1], (*parents, name)))
            if parents:
                raise ValueError(f"请在 main.tex 中引用 {target[1]}")
        return "\n".join(lines)

    text = expand("main.tex", ())
    if inputs != INPUTS:
        raise ValueError(f"主文件漏引或输入顺序异常 {inputs}")
    return text, snippets


def check_pairs(text, name):
    """按嵌套次序检查环境、花括号和数学定界符，跳过换行命令及转义符号。"""
    tokens = re.compile(r"\\(?:begin|end)\{[^{}\n]+\}|\\\\|\\[{}$]|\\[][()]|\$\$?|[{}]")
    math = {"$": "$", "$$": "$$", r"\(": r"\)", r"\[": r"\]"}
    stack, in_math = [], False
    for n, line in enumerate(text.splitlines(), 1):
        for token in tokens.findall(line):
            if token.startswith(r"\begin"):
                stack.append((token.replace(r"\begin", r"\end", 1), n))
            elif token == "{":
                stack.append(("}", n))
            elif token in math and not in_math:
                stack.append((math[token], n))
                in_math = True
            elif token in math or token in (r"\)", r"\]", "}") or token.startswith(r"\end"):
                if not stack or stack[-1][0] != token:
                    raise ValueError(f"{name} 第 {n} 行的 {token} 未配对")
                stack.pop()
                if token in math.values():
                    in_math = False
    if stack:
        expected, n = stack[-1]
        raise ValueError(f"{name} 第 {n} 行开始的结构缺少 {expected}")


def check_references(keys, refs, kind):
    duplicates = [k for k, count in Counter(keys).items() if count > 1]
    missing = sorted(set(refs) - set(keys))
    if duplicates or missing:
        raise ValueError(f"{kind} 重复 {duplicates}，未解析 {missing}")


def check_bibliography(text):
    """全文引文须可解析。文献按正文首次引用排序，允许同一篇多次引用。"""
    def citations(source):
        groups = re.findall(r"\\cite[pt]?\*?(?:\[[^\]]*\])*\s*\{([^{}]*)\}", source)
        return [key.strip() for group in groups for key in group.split(",")]

    before, _, rest = text.partition(r"\begin{thebibliography}")
    references = rest.partition(r"\end{thebibliography}")[0]
    bibliography = re.findall(r"\\bibitem(?:\[[^\]]*\])?\s*\{([^{}]+)\}", references)
    check_references(bibliography, citations(text), "参考文献")
    if not {"course", "mao"}.issubset(bibliography):
        raise ValueError("参考文献须包含 course 和 mao")
    body = before.partition(r"\label{sec:1}")[2]
    if bibliography != list(dict.fromkeys(citations(body))):
        raise ValueError("参考文献须在正文中使用，并按首次引用顺序排列")


def check_raw_tables(text):
    """附录 D 的表号按页连续，行号按各 CSV 去掉表头后的实际记录顺序计算。"""
    from observations import data

    body = text.partition(r"\label{sec:D}")[2]
    sections = re.split(r"\\subsection\b(?!\*)", body)
    if len(sections) != 4 or TABLE.search(sections[0]):
        raise ValueError("附录 D 应按三类原始观测数据分节")
    number = 0
    for section, name, records, size in zip(sections[1:], data.INPUTS, data.load_field90(),
                                            (18, 18, 30), strict=True):
        tables = TABLE.findall(section)
        if len(tables) * size != len(records):
            raise ValueError(f"附录 D 的 {name} 表数与原始记录数不符")
        for start, table in enumerate(tables):
            number += 1
            first, last = start * size + 1, (start + 1) * size
            rows = re.findall(r"\\RawRows\s*\{([^{}]+)\}\s*\{(\d+)\}\s*\{(\d+)\}", table)
            if rf"\label{{tab:raw{number}}}" not in table or rows != [(name, str(first), str(last))]:
                raise ValueError(f"附录 D 表 D.{number} 的表号、来源或记录范围有误")


def check_tex(text, folder=PAPER):
    order = [r"\begin{document}", r"\begin{titlepage}", r"\begin{abstract}", r"\tableofcontents",
             r"\label{sec:1}", r"\label{sec:7}", r"\begin{thebibliography}", r"\appendix",
             r"\label{sec:A}", r"\label{sec:C}", r"\label{sec:D}", r"\end{document}"]
    if any(text.count(key) != 1 for key in order) or sorted(order, key=text.index) != order:
        raise ValueError("封面、摘要、目录、正文、参考文献或附录边界异常")
    labels = re.findall(r"\\label\s*\{([^{}]+)\}", text)
    refs = re.findall(r"\\(?:eqref|ref|pageref|autoref)\*?\s*\{([^{}]+)\}", text)
    check_references(labels, refs, "TeX 标签")
    check_bibliography(text)
    before, _, rest = text.partition(r"\begin{titlepage}")
    cover, _, body = rest.partition(r"\end{titlepage}")
    if GRAPHIC.findall(cover) != COVER_IMAGES:
        raise ValueError("封面素材路径或顺序异常")
    images = GRAPHIC.findall(before + body)
    if images != [f"../figures/{key}.png" for key in FIGURES]:
        raise ValueError("插图路径或顺序异常")
    for path in COVER_IMAGES + images:
        if not (folder / path).is_file():
            raise ValueError(f"图文件缺失 {path}")
    figures = re.findall(r"\\begin\{figure\}(.*?)\\end\{figure\}", text, re.S)
    tables = TABLE.findall(text)
    for env, prefix, blocks in (("table", "tab:", tables), ("figure", "fig:", figures)):
        if sum(label.startswith(prefix) for label in labels) != len(blocks):
            raise ValueError(f"{env} 环境与标签数量不符")
        for block in blocks:
            caption = re.search(r"\\caption\s*\{(?!\s*\})", block)
            label = re.search(r"\\label\s*\{" + prefix + r"[^{}]+\}", block)
            if not caption or not label or caption.start() > label.start():
                raise ValueError(f"{env} 的标题或标签异常")
    if len(figures) != len(FIGURES):
        raise ValueError("figure 环境与插图数量不符")
    for block, key, path in zip(figures, FIGURES, images, strict=True):
        if GRAPHIC.findall(block) != [path] or rf"\label{{fig:{key}}}" not in block:
            raise ValueError(f"插图与标签不符 {key}")
    for section, key in (("2-2", "fig:congestion"), ("2-2", "fig:queues"), ("2-2", "tab:services"),
                         ("4-1", "fig:tracking"), ("5-2", "fig:validation"), ("6-1", "fig:choice"),
                         ("6-2", "fig:spillover"), ("6-4", "fig:sensitivity"), ("7", "tab:personal")):
        body = subsection(text, section)
        if rf"\ref{{{key}}}" not in body or (key.startswith("fig:") and rf"\label{{{key}}}" not in body):
            raise ValueError(f"第 {section} 节图表引用异常 {key}")
    check_raw_tables(text)
    return len(tables)


def snippet(filename, name):
    """摘录完整函数，只略去首行中文说明，供 listings 原样呈现。"""
    import ast
    source = (CODE_DIR / filename).read_text(encoding="utf-8")
    node = next(x for x in ast.parse(source).body if isinstance(x, ast.FunctionDef) and x.name == name)
    lines = source.splitlines()
    return "\n".join([lines[node.lineno - 1], *lines[node.body[bool(ast.get_docstring(node))].lineno-1:node.end_lineno]])


def row_values(text):
    for line in text.splitlines():
        if "&" in line:
            plain = line.strip().removesuffix(r"\\").replace("$", "").replace(r"\%", "%")
            yield tuple(cell.strip().replace("−", "-") for cell in plain.split("&"))


def subsection(source, key):
    """按小节和章边界截取正文，避免其他章节的同值行掩盖遗漏。"""
    body = source.partition(rf"\label{{sec:{key}}}")[2]
    return re.split(r"\\(?:sub)?section\b|\\begin\{thebibliography\}", body, maxsplit=1)[0]


def check_weighting(source, slots):
    """只在有跟踪的时段内重算两种权重下的超时比例。"""
    covered = [r for r in slots if int(r["track_n"])]
    joins = [int(r["joins"]) for r in covered]
    counts = [int(r["W_gt240"]) for r in covered]
    sizes = [int(r["track_n"]) for r in covered]
    groups = list(zip(joins, counts, sizes, strict=True))
    weighted = sum(Fraction(j * c, n) for j, c, n in groups)
    terms = "+".join(str(j) if c == n else f"{j*c}/{n}" for j, c, n in groups if c)
    full = sum(j for j, c, n in groups if c == n)
    total, n, over = sum(joins), sum(sizes), sum(counts)
    missing = sum(int(r["joins"]) for r in slots) - total
    text = "".join(subsection(source, "4-1").split())
    expected = ("、".join(map(str, joins)), "、".join(map(str, counts)), f"{missing}人次",
                rf"{over}/{n}\approx{100 * over / n:.2f}\%",
                f"{full}/{total}", rf"\frac{{{terms}}}{{{total}}}=",
                rf"\frac{{{weighted}}}{{{total}}}\approx{100 * float(weighted) / total:.2f}\%")
    for value in expected:
        if value not in text:
            raise ValueError(f"分时加权示例缺失或有误 {value}")


def check_track_replay(source, tracks, scores, checks):
    """两种分配都须与同一批计时逐行对应。正文按实测、等分、加权的次序核对。"""
    text = "".join(subsection(source, "5-4").split())
    splits = ("equal", "queue")
    for split in splits:
        sample = [r for r in checks if r["split"] == split]
        if (f"{len(sample)}个后续快照" not in text or
                f"{sum(int(r['conflict']) for r in sample)}处" not in text):
            raise ValueError("分窗 FIFO 核查次数或冲突数有误")
    for start in ("all", "12:00"):
        pair = [next(r for r in scores if r["split"] == s and r["start"] == start) for s in splits]
        sample = [t for t in tracks if start == "all" or t["start"] == start]
        cohorts = [sorted((r["track_row"], r["observed_s"]) for r in sample if r["split"] == s)
                   for s in splits]
        if cohorts[0] != cohorts[1] or any(len(cohorts[0]) != int(r["n"]) for r in pair):
            raise ValueError("分窗回放跟踪样本不一致")
        required = [f"{float(pair[0]['observed_s']):.2f}"]
        for key in ("replay_s", "mae_s"):
            required.append("、".join(f"{float(r[key]):.2f}" for r in pair))
        if start == "all":
            risks = [pair[0]["observed_pct"], *(r["replay_pct"] for r in pair)]
            required.append("、".join(rf"{float(p):.2f}\%" for p in risks))
        elif any(float(r["error_s"]) >= 0 or r["late_reps"] != r["reps"] for r in sample):
            raise ValueError("正午逐人低估或全部超时的判断有误")
        if any(v not in text for v in required):
            raise ValueError(f"分窗回放的等待或超时对照有误 {start}")


def check_choice(source, rows):
    text = "".join(subsection(source, "6-1").split())
    pair = [r for r in rows if r["window"] == "W1" and r["origin"] == "12:00"
            and r["target"] in ("12:25", "12:35")]
    def clock(seconds):
        t = int(float(seconds))
        return f"{t//3600:02d}:{t//60%60:02d}:{t%60:02d}"

    required = ("和".join(f"{float(r['beta_star']):.3f}" for r in pair),
                "、".join(clock(r["latest_s"]) for r in pair),
                r"4h_1/3-600\beta", r"\beta<h_1/450", "45秒/人", "3h_1+52>300")
    if len(pair) != 2 or any(v not in text for v in required):
        raise ValueError("W1 候选切换、盈亏平衡或取餐期限有误")


def noon_choice(options, window, cap, deadline, beta):
    """从原始候选重算。表内的 feasible 和 net_s 只适用于默认期限与成本。"""
    hour, minute = map(int, deadline.split(":"))
    deadline_s = (hour * 60 + minute) * 60
    candidates = []
    for row in options:
        if row["window"] != window or row["origin"] != "12:00":
            continue
        delay = int(row["delay_min"])
        if not 0 <= delay <= cap or float(row["latest_s"]) > deadline_s:
            continue
        saving = float(row["saving_s"])
        candidates.append(dict(row, saving_s=saving, pickup_delta_s=60 * delay - saving,
                               net_s=saving - 60 * delay * beta))
    return max(candidates, key=lambda r: (round(r["net_s"], 9), -int(r["delay_min"])), default=None)


def personal_rows(options):
    for window, cap, deadline, beta in PERSONAL_CASES:
        inputs = window, str(cap), deadline, f"{beta:.2f}"
        best = noon_choice(options, window, cap, deadline, beta)
        if best is None:
            yield (*inputs, "无可行时刻", "--", "--", "--")
        else:
            if int(best["delay_min"]) and int(best["target_n"]):
                raise ValueError(f"{window} 推迟后的跟踪覆盖有误")
            seconds = (f"{best[k]:.2f}".removesuffix(".00") for k in ("saving_s", "pickup_delta_s", "net_s"))
            yield (*inputs, best["target"], *seconds)


def check_spillover(source, policies, slots):
    """核对集中与分散的入队峰、未移动者由少等转为多等的时刻及后续最大增量。"""
    text = "".join(subsection(source, "6-2").split())
    peaks, worst = [], []
    for mode in ("concentrated", "spread"):
        policy, = (r for r in policies if r["mode"] == mode)
        rows = [r for r in slots if r["split"] == "equal" and r["policy"] == policy["policy"]]
        peak = max(rows, key=lambda r: float(r["adjusted"]))
        high = max(rows, key=lambda r: float(r["delta_s"]))
        peaks.append(peak)
        worst.append(f"{float(high['delta_s']):.2f}")
        if (peak["start"] != "12:15" or high["start"] != "12:55" or
                any(float(r["adjusted"]) != int(r["original"]) for r in rows if r["start"] >= "12:30")):
            raise ValueError("分时入队峰、恢复原值时段或最大等待增量时段有误")
        if mode == "concentrated":
            first = next(r["start"] for r in rows if float(r["delta_s"]) > 0)
    required = ("12:15", f"从{peaks[0]['original']}增至", f"{float(peaks[0]['adjusted']):.2f}人次",
                f"少等{-float(peaks[0]['delta_s']):.2f}秒", f"到{first}一组才转为多等",
                f"降至{float(peaks[1]['adjusted']):.2f}人次", "12:30", "12:55", "、".join(worst))
    if any(value not in text for value in required):
        raise ValueError("集中与分散的分时入队量或未移动者等待增量有误")


def check_sensitivity(source, checks, pooled, held):
    """先按日期和外给响应率锁定选择，再逐次检查到访分布和计数阈值。"""
    profiles = [("0.5", "0.5"), ("0.4", "0.6"), ("0.6", "0.4")]
    text = "".join(subsection(source, "6-4").split()).replace("$", "")

    def profile(r):
        return r["first_1200"], r["first_1205"]

    def key(r):
        return r["held"], r["scenario_p"]

    def status(flag, pair=profiles[0], limit="240"):
        rows = [r for r in checks if r[flag] == "1" and profile(r) == pair and r["threshold_s"] == limit]
        expected = {key(r): r for r in held if r["selected"] == "1"}
        if len(rows) != len(expected) or {key(r) for r in rows} != set(expected):
            raise ValueError("留出日复核的日期或响应率不全")
        for r in rows:
            minutes = expected[key(r)]["minutes"] if flag == "selected" else "5"
            if (r["mode"], r["origins"], r["minutes"], r["p"]) != ("fixed", "12:00", minutes, r["scenario_p"]):
                raise ValueError("留出日复核改变了方案")
        return {key(r): int(r["passes"]) for r in rows}

    for flag, label in (("original", "正午推迟5分钟"), ("selected", "入选方案")):
        counts = "、".join(str(sum(status(flag, pair).values())) for pair in profiles)
        if label + "依次有" + counts + "次达标" not in text:
            raise ValueError("到访分布与达标次数不符")
        if any(status(flag, limit=t) != status(flag) for t in ("180", "300")):
            raise ValueError("改变超时阈值影响了逐次达标状态")
    if not all(status("selected", pair)["第1天", p] for pair in profiles for p in ("0.1", "0.2")):
        raise ValueError("第 1 天入选方案在三种到访分布下未全部达标")
    if not all(status("original").values()) or any(status("original", profiles[1]).values()):
        raise ValueError("正午推迟五分钟的到访分布反转不符")
    rows = [r for r in pooled if r["origins"] == "12:00" and r["minutes"] == "5" and r["p"] == "0.2"
            and r["threshold_s"] == "240" and r["split"] == "equal" and r["tolerance_s"] == "12"]
    samples = [r for r in rows if r["scale"] == "1.0" and r["beta"] == "0.1"]
    if ([profile(r) for r in samples] != profiles or {r["track_n"] for r in samples} != {"18"}
            or len({r["moved_day"] for r in samples}) != 1):
        raise ValueError("三天合并的到访分布或配对样本异常")
    for name in ("track_mae_s", "private_net_s"):
        if "、".join(f"{float(r[name]):.2f}" for r in samples) not in text:
            raise ValueError("到访分布的跟踪误差或净收益有误")
    for r in rows:
        if r["beta"] == "0.2" or r["scale"] == "0.9":
            if r["passes"] != "0" or f"{float(r['private_net_s']):.2f}" not in text:
                raise ValueError("延迟成本或点单机会的净收益反转有误")


def check_summary(source, options, queue, windows, replay, held):
    """按证据所在位置核对摘要、留出结果和结论，不限定建议措辞。"""
    abstract = source.partition(r"\begin{abstract}")[2].partition(r"\end{abstract}")[0]
    abstract = "".join(abstract.split())
    equal = {r["start"]: float(r["mae_s"]) for r in replay if r["split"] == "equal"}
    choices = [r for r in held if r["selected"] == "1"]
    minutes = {r["held"]: r["minutes"] for r in choices}
    if (len(choices) != 6 or len(set(minutes.values())) != 3 or minutes.get("第1天") != "10" or
            any(r["minutes"] != minutes[r["held"]] or float(r["risk_diff_pp"]) >= 0
                or (r["passes"] == "1") != (r["held"] != "第3天")
                or (r["held"] == "第3天" and float(r["private_net_s"]) >= 0) for r in choices)):
        raise ValueError("六次留出复核的入选时长或达标结论有误")

    def require(name, text, values):
        for value in values:
            # 数值要完整，例如 11.18 人不能通过 1.18 人的检查。
            if not re.search(r"(?<![\d.])" + re.escape(value) + r"(?![\d.])", text):
                raise ValueError(f"{name} 的证据或条件有误 {value}")

    require("摘要", abstract, (
        "12:00--12:05", r"10\%", r"20\%", "用当日快照校准点单机会", "六次复核中四次达标",
        "由六次达标降至零次", f"{float(queue['mae']):.2f}人", f"{float(windows['advance_mae_s']):.2f}秒",
        f"{equal['all']:.2f}秒",
    ))
    sentences = abstract.split("。")
    for cap in (10, 35):
        best = noon_choice(options, "W1", cap, "12:40", .10)
        if best is None:
            raise ValueError("摘要 W1 在 12:40 前无可行时刻")
        saving, delay = (f"{best[k]:,.2f}".removesuffix(".00") for k in ("saving_s", "pickup_delta_s"))
        sentence = next((s for s in sentences if f"{cap}分钟" in s and "少等" in s), "")
        if cap == 10:
            require("摘要", sentence, ("12:00", "W1", "12:40", "0.10"))
        require("摘要", sentence, (f"{cap}分钟", best["target"], f"少等{saving}秒", f"晚取餐{delay}秒"))
    early = noon_choice(options, "W1", 35, "12:30", .10)
    if early is None:
        raise ValueError("摘要 W1 在 12:30 前无可行时刻")
    require("摘要", next((s for s in sentences if "12:30" in s), ""), ("12:30", "35分钟", early["target"]))
    selected = "、".join(minutes[d] for d in sorted(minutes)) + "分钟"
    policy = "".join(subsection(source, "6-3").split())
    # 备选时长 5、10、15、20 分钟不能代替入选结果。
    if not re.search(r"(?<![\d、])" + re.escape(selected), policy):
        raise ValueError(f"第 6-3 节的入选时长有误 {selected}")
    conclusion = "".join(subsection(source, "7").split())
    require("第 7 章", conclusion, (f"平均低估{equal['12:00']:.2f}秒", "12:00--12:10",
                                  selected, "六次复核中四次达标"))


def check_instructions(source):
    from observations.data import INPUTS as raw
    from models import screen

    appendix = source.partition(r"\label{sec:C}")[2].partition(r"\label{sec:D}")[0]
    appendix = appendix.replace(r"\_", "_").replace("{-}", "-")
    required = (*raw, "data/raw/", "BernardW18/Probability", "code/run_field90.py --reproduce",
                "results/manifest.json", f"训练 {screen.TRAIN_REPS} 轮、复核 {screen.CHECK_REPS} 轮",
                f"{screen.TRAIN_SEED}+d-1", f"{screen.CHECK_SEED}+d-1",
                f"271828、314159、{screen.SENS_SEED}", f"800、100、{screen.SENS_REPS} 轮")
    for value in required:
        if value not in appendix:
            raise ValueError(f"附录 C 缺少复算材料、参数或入口 {value}")


def check_numbers(source):
    """将正文和附录的十张数据表逐行对回结果文件。"""
    root = PROJECT_ROOT / "results"

    def expect_table(section, label, expected):
        body = subsection(source, section)
        tables = [s for s in TABLE.findall(body) if rf"\label{{tab:{label}}}" in s]
        rows = list(row_values(tables[0])) if len(tables) == 1 else []
        if not rows or len(rows[0]) != len(expected[0]) or rows[1:] != expected:
            raise ValueError(f"第 {section} 节的数表 tab:{label} 缺失、重复或有误")

    def read_csv(name):
        with (root / name).open(encoding="utf-8-sig", newline="") as stream:
            return list(csv.DictReader(stream))

    def fmt(value):
        if value == "":
            return "--"
        return str(Decimal(value).quantize(Decimal(".01"), rounding=ROUND_HALF_UP))

    timing = json.loads((root / "audit/summary.json").read_text(encoding="utf-8"))["tracks"]
    expect_table("4-1", "track", [
        (k, str(r["sum_s"]), f"{r['mean_s']:.2f}", f"{r['median_s']:g}", f"{r['gt240']}/{r['n']}")
        for k, r in timing.items()
    ])
    slots = read_csv("stats/slots.csv")
    check_weighting(source, slots)
    scores = {(r["method"], r["day"]): r for r in read_csv("validation/scores.csv")}
    days = [f"第{i+1}天" for i in range(int(slots[0]["n_days"]))]
    daily = read_csv("stats/daily.csv")
    details = read_csv("stats/daily_slots.csv")
    expect_table("2-1", "days", [
        (f"第 {i} 天", d["arrivals"], d["joins"], d["leaves"], d["peak_starts"],
         str(max(int(r["q_total"]) for r in details if r["day"] == d["day"])))
        for i, d in enumerate(daily, 1) if d["day"] in days
    ])
    expect_table("B", "slots", [
        (r["slot"], r["start"], r["joins"], fmt(100 * Decimal(r["join_weight"])),
         fmt(r["q_total"]), r["track_n"]) for r in slots
    ])
    services = read_csv("stats/service.csv")
    expect_table("B", "services", [
        (r["window"], r["n"], r["min_s"], *(f"{float(r[k]):g}" for k in ("p25_s", "p50_s", "p75_s")),
         r["max_s"], fmt(r["mean_s"])) for r in services
    ])
    w4, = (r for r in services if r["window"] == "W4")
    others = max(int(r["max_s"]) for r in services if r["window"] != "W4")
    analysis = "".join(subsection(source, "2-2").split())
    if any(v not in analysis for v in (f"最短用时{w4['min_s']}秒", f"最长用时{others}秒")):
        raise ValueError("W4 与其余三窗的分窗计时比较有误")
    expect_table("B", "coverage", [
        (r["start"], r["joins"], " / ".join(r[f"track_W{i}"] for i in range(1, 5)),
         fmt(r["W_mean_s"]), fmt(r["T_mean_s"]),
         *(r[k] + "/" + r["track_n"] for k in ("W_gt240", "T_gt240")))
        for r in slots if int(r["track_n"])
    ])
    per_day = len(slots) - 1  # 每天第一条队长快照用于初始化。
    rows = []
    for key, label in (("clock_mean", "另两天同刻均值"), ("retention", "分时留存递推")):
        block = [scores[key, d] for d in (*days, "逐日合计")]
        if [int(r["n"]) for r in block] != [per_day] * len(days) + [per_day * len(days)]:
            raise ValueError("队长误差评分点数异常")
        rows.append((label, *(f"{float(r['mae']):.2f}" for r in block)))
    expect_table("5-2", "scores", rows)

    all_windows, = (r for r in read_csv("window/scores.csv") if r["group"] == "all")
    methods = (("mean", "窗口均值"), ("advance", "提前估计"), ("onsite", "现场估计"))
    expect_table("5-3", "errors", [
        (label, fmt(all_windows[key + "_mae_s"]), all_windows[key + "_fp"], all_windows[key + "_fn"])
        for key, label in methods
    ])
    replay = read_csv("group/track_scores.csv")
    check_track_replay(source, read_csv("group/tracks.csv"), replay, read_csv("group/fifo.csv"))
    options = read_csv("choice/options.csv")
    check_choice(source, options)
    expect_table("7", "personal", list(personal_rows(options)))

    labels = ("现状", "高峰推迟5分", "高峰推迟10分", "高峰推迟15分", "高峰推迟20分",
              "正午推迟5分", "集中", "分散", "限额")
    if "& 最大等待增量 &" not in subsection(source, "6-2"):
        raise ValueError("表 6 缺少最大等待增量")
    policies = [r for r in read_csv("group/policies.csv") if r["split"] == "equal"]
    metrics = ("moved_day", "wait_s", "risk_pct", "private_net_s", "worst_s", "backlog_day")
    expect_table("6-2", "policies", [
        (name, *(fmt(row[k]) for k in metrics)) for name, row in zip(labels, policies, strict=True)
    ])
    check_spillover(source, policies, read_csv("group/slots.csv"))

    training = read_csv("screen/training.csv")
    held = read_csv("screen/holdout.csv")
    minutes, = {row["window_minutes_day"] for row in held}
    if f"{minutes} 窗口分钟" not in subsection(source, "6-2"):
        raise ValueError("方案比较缺少每日窗口开放时间")
    rows = []
    for day in days:
        for rate in ("0.1", "0.2"):
            train = [r for r in training if r["held"] == day and r["scenario_p"] == rate]
            test = [r for r in held if r["held"] == day and r["scenario_p"] == rate]
            if len(train) != 28 or train[0]["mode"] != "baseline" or any(r["p"] != rate for r in train[1:]):
                raise ValueError("训练日须在每档响应率下比较现状和 27 个候选")
            winner, = (r for r in train if r["selected"] == "1")
            choice, = (r for r in test if r["selected"] == "1")
            if (choice["origins"] != "12:00" or choice["mode"] != "fixed"
                    or any(winner[k] != choice[k] for k in ("mode", "origins", "minutes", "p"))):
                raise ValueError("训练日与留出日的选择不符")
            rows.append((day, f"{float(rate):.0%}", f"{choice['origins']} 推迟{choice['minutes']}分",
                         fmt(-Decimal(choice["risk_diff_pp"])), fmt(choice["mcse_pp"]),
                         fmt(choice["private_net_s"]), "是" if choice["passes"] == "1" else "否"))
    expect_table("6-3", "holdout", rows)
    check_sensitivity(source, read_csv("screen/robustness.csv"), read_csv("screen/sensitivity.csv"), held)
    check_summary(source, options, scores["retention", "逐日合计"], all_windows, replay, held)


def check_paper(folder=PAPER):
    text, snippets = read_paper(folder)
    tables = check_tex(text, folder)
    if snippets != [snippet(*spec) for spec in SNIPPETS]:
        raise ValueError("附录 C 的 Python 摘录与源码不一致")
    check_instructions(text)
    check_numbers(text)
    subsections = len(re.findall(r"\\subsection\b", text.partition(r"\appendix")[0]))
    print(f"分章 TeX 静态核验通过，正文 {len(CHAPTERS)} 章、{subsections} 个二级标题，"
          f"附录 {len(APPENDICES)} 份、插图 {len(FIGURES)} 幅、表格 {tables} 张、源码 {len(snippets)} 段。"
          "已核对封面素材、摘要与结论、十张数表、七张原表的记录范围、交叉引用、分时加权、窗口开放时间和复算说明。未编译。")


if __name__ == "__main__":
    check_paper()
