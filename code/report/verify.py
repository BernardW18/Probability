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
APPENDICES = ("A_data", "B_results", "C_code")
PARTS = ("00_front", *CHAPTERS, "references", *APPENDICES)
INPUTS = ["preamble.tex", *(f"sections/{name}.tex" for name in PARTS)]
SNIPPETS = (
    ("observations/audit.py", "track_times"), ("models/validation.py", "retention"),
    ("models/choice.py", "choose"), ("models/reference.py", "fifo"),
    ("models/reference.py", "stayed_wait"), ("models/screen.py", "passes"),
    ("models/screen.py", "select"),
)
FIGURES = ("congestion", "queues", "service", "tracking", "validation", "choice", "sensitivity")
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


def check_tex(text, folder=PAPER):
    order = [r"\begin{document}", r"\begin{titlepage}", r"\begin{abstract}", r"\tableofcontents",
             r"\label{sec:1}", r"\label{sec:7}", r"\begin{thebibliography}", r"\appendix",
             r"\label{sec:A}", r"\label{sec:C}", r"\end{document}"]
    if any(text.count(key) != 1 for key in order) or sorted(order, key=text.index) != order:
        raise ValueError("封面、摘要、目录、正文、参考文献或附录边界异常")
    labels = re.findall(r"\\label\s*\{([^{}]+)\}", text)
    refs = re.findall(r"\\(?:eqref|ref|pageref|autoref)\*?\s*\{([^{}]+)\}", text)
    check_references(labels, refs, "TeX 标签")
    bibliography = re.findall(r"\\bibitem(?:\[[^\]]*\])?\s*\{([^{}]+)\}", text)
    citations = re.findall(r"\\cite[pt]?\*?(?:\[[^\]]*\])*\s*\{([^{}]+)\}", text)
    cited = [k.strip() for c in citations for k in c.split(",")]
    check_references(bibliography, cited, "参考文献")
    if set(bibliography) != {"course", "mao"} or set(cited) != set(bibliography):
        raise ValueError("参考文献及正文引用应为 course 和 mao")
    images = GRAPHIC.findall(text)
    if images != [f"../figures/{key}.png" for key in FIGURES]:
        raise ValueError("插图路径或顺序异常")
    for path in images:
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
    """只在有跟踪的格内重算两种权重下的超时比例。"""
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


def check_numbers(source):
    """将正文和附录的九张数据表逐行对回结果文件。"""
    root = PROJECT_ROOT / "results"

    def expect_table(section, label, expected):
        body = subsection(source, section)
        tables = [s for s in TABLE.findall(body) if rf"\label{{tab:{label}}}" in s]
        if len(tables) != 1 or list(row_values(tables[0]))[1:] != expected:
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
    expect_table("B", "services", [
        (r["window"], r["n"], r["min_s"], *(f"{float(r[k]):g}" for k in ("p25_s", "p50_s", "p75_s")),
         r["max_s"], fmt(r["mean_s"])) for r in read_csv("stats/service.csv")
    ])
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

    labels = ("现状", "五格延后5分", "五格延后10分", "五格延后15分", "五格延后20分",
              "单格延后5分", "集中", "分散", "限额")
    policies = [r for r in read_csv("group/policies.csv") if r["split"] == "equal"]
    metrics = ("moved_day", "wait_s", "risk_pct", "private_net_s", "worst_s", "backlog_day")
    expect_table("6-2", "policies", [
        (name, *(fmt(row[k]) for k in metrics)) for name, row in zip(labels, policies, strict=True)
    ])

    held = read_csv("screen/holdout.csv")
    minutes, = {row["window_minutes_day"] for row in held}
    if f"{minutes} 窗口分钟" not in subsection(source, "6-2"):
        raise ValueError("方案比较缺少每日窗口开放时间")
    rows = []
    for day in days:
        base, = (r for r in held if r["held"] == day and r["mode"] == "baseline")
        choice, = (r for r in held if r["held"] == day and r["selected"] == "1")
        rows.append((day, fmt(choice["moved_day"]), fmt(base["risk_pct"]),
                     fmt(choice["risk_pct"]), fmt(-Decimal(choice["risk_diff_pp"])),
                     fmt(choice["mcse_pp"]), fmt(choice["private_net_s"])))
    expect_table("6-3", "holdout", rows)


def check_paper(folder=PAPER):
    text, snippets = read_paper(folder)
    tables = check_tex(text, folder)
    if snippets != [snippet(*spec) for spec in SNIPPETS]:
        raise ValueError("附录 C 的 Python 摘录与源码不一致")
    check_numbers(text)
    subsections = len(re.findall(r"\\subsection\b", text.partition(r"\appendix")[0]))
    print(f"分章 TeX 静态核验通过，正文 {len(CHAPTERS)} 章、{subsections} 个二级标题，"
          f"附录 {len(APPENDICES)} 份、插图 {len(FIGURES)} 幅、表格 {tables} 张、源码 {len(snippets)} 段。"
          "已核对九张数据表、交叉引用、分时加权和窗口开放时间。未编译。")


if __name__ == "__main__":
    check_paper()
