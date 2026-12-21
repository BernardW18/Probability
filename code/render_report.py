"""按 main.tex 的输入顺序只读核验分章 TeX、数表与代码摘录，不调用编译器。"""
import csv
import json
import re
from collections import Counter
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from pathlib import Path

CODE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = CODE_DIR.parent

PAPER = PROJECT_ROOT / "paper"
CHAPTERS = ("01_problem", "02_analysis", "03_assumptions", "04_model", "05_validation",
            "06_policy", "07_conclusion")
APPENDICES = ("A_data", "B_results", "C_code")
PARTS = ("00_front", *CHAPTERS, "references", *APPENDICES)
INPUTS = ["preamble.tex", *(f"sections/{name}.tex" for name in PARTS)]
SNIPPETS = (("field90_audit.py", "track_times"), ("field90_sim.py", "snapshots"),
            ("field90_policy.py", "alternate"), ("field90_policy.py", "paired_metrics"))
FIGURES = ("congestion", "queues", "service", "tracking", "baseline", "validation", "policy")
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
        visible = LISTING.sub(omit, source)
        # 奇数个反斜杠后的百分号是正文。注释、代码不参与命令匹配，保留原行号。
        visible = re.sub(r"(?<!\\)((?:\\\\)*)%[^\n]*", r"\1", visible)
        if re.search(r"\\(?:begin|end)\{lstlisting\}", visible):
            raise ValueError(f"{name} 的 lstlisting 未配对")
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
    if len(re.findall(r"\\subsection\b", text.split(r"\appendix")[0])) != 26:
        raise ValueError("正文应有 26 个二级标题")
    labels = re.findall(r"\\label\s*\{([^{}]+)\}", text)
    refs = re.findall(r"\\(?:eqref|ref|pageref|autoref)\*?\s*\{([^{}]+)\}", text)
    check_references(labels, refs, "TeX 标签")
    bibliography = re.findall(r"\\bibitem(?:\[[^\]]*\])?\s*\{([^{}]+)\}", text)
    citations = re.findall(r"\\cite[pt]?\*?(?:\[[^\]]*\])*\s*\{([^{}]+)\}", text)
    check_references(bibliography, [k.strip() for c in citations for k in c.split(",")], "参考文献")
    images = re.findall(r"\\includegraphics\*?\s*(?:\[[^\]]*\])?\s*\{([^{}]+)\}", text)
    if images != [f"../figures/{key}.png" for key in FIGURES]:
        raise ValueError("插图路径或顺序异常")
    for path in images:
        if not (folder / path).is_file():
            raise ValueError(f"图文件缺失 {path}")
    for env, prefix, count in (("table", "tab:", 17), ("figure", "fig:", 7)):
        blocks = re.findall(r"\\begin\{" + env + r"\}(.*?)\\end\{" + env + r"\}", text, re.S)
        if len(blocks) != count or any(r"\caption{" not in s or r"\label{" + prefix not in s for s in blocks):
            raise ValueError(f"{env} 的数量、标题或标签异常")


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
    section = source.partition(r"\label{sec:4-1}")[2].partition(r"\subsection")[0]
    text = "".join(section.split())
    expected = ("、".join(map(str, joins)), "、".join(map(str, counts)), f"{missing}人次",
                rf"{over}/{n}\approx{100 * over / n:.2f}\%",
                f"{full}/{total}", rf"\frac{{{terms}}}{{{total}}}=",
                rf"\frac{{{weighted}}}{{{total}}}\approx{100 * float(weighted) / total:.2f}\%")
    for value in expected:
        if value not in text:
            raise ValueError(f"分时加权示例缺失或有误 {value}")


def check_numbers(source):
    """按原始计算精度核对主表、检验结果及模拟个例。"""
    root = PROJECT_ROOT / "results"
    rows = Counter(row_values(source))

    def expect(*values):
        if rows[tuple(values)] != 1:
            raise ValueError(f"数表缺失、重复或有误 {values}")

    timing = json.loads((root / "audit/summary.json").read_text(encoding="utf-8"))["tracks"]
    for k, r in timing.items():
        expect(k, str(r["sum_s"]), f"{r['mean_s']:.2f}", f"{r['median_s']:g}", f"{r['gt240']}/{r['n']}")
    with (root / "stats/slots.csv").open(encoding="utf-8-sig") as stream:
        check_weighting(source, list(csv.DictReader(stream)))
    with (root / "policy/summary.csv").open(encoding="utf-8-sig") as stream:
        policy = list(csv.DictReader(stream))
    data = {(r["cohort"], r["metric"]): r for r in policy if r["case"] == "main"}
    with (root / "validation/decomposition.csv").open(encoding="utf-8-sig") as stream:
        data.update({(r["cohort"], "after240"): r for r in csv.DictReader(stream) if r["metric"] == "after240"})
    measures = {"W": "平均 W（秒）", "W_gt240": "W 超时率（%）", "T": "平均 T（秒）",
                "after240": "点单后才超时（%）",
                "T95": "T 的 95% 分位（秒）", "T_gt240": "T 超时率（%）", "D": "平均 D（秒）"}
    work = {"staff": "在岗人数", "open_min": "开放（窗口·分钟）", "busy_s": "窗内忙时（人·秒）",
            "after_busy_s": "收尾忙时（人·秒）", "after_span_s": "收尾合计（人·秒）",
            "last_delay_s": "末窗延时（秒）", "W1_order_over_ready": "冲突先接单（次）"}
    for cohort, group, fields in (("all", "全体", measures), ("during", "W1 当段", measures),
                                  ("daily", "日均", work)):
        for key, label in fields.items():
            r = data[cohort, key]
            if r["groups"] != "500":
                raise ValueError(f"组数异常 {key}")
            digits = 0 if key in ("staff", "open_min") else 3
            # 线性插值后取均值会留下浮点尾差。先保留 9 位，再用十进制四舍五入。
            unit = Decimal(1).scaleb(-digits)
            vals = [str(Decimal(f"{float(r[k]):.9f}").quantize(unit, rounding=ROUND_HALF_UP))
                    for k in ("S0", "S1", "estimate", "mcse")]
            if float(vals[2]) > 0:
                vals[2] = "+" + vals[2]
            expect(group, label, *vals)
    with (root / "policy/example.csv").open(encoding="utf-8-sig") as stream:
        row = next(r for r in csv.DictReader(stream) if r["day"] == "第3天" and r["id"] == "190")
    for rule in ("S0", "S1"):
        expect(rule, *(row[rule + "_" + k] for k in "BRCHWDT"))

    with (root / "validation/bounds.csv").open(encoding="utf-8-sig") as stream:
        for r in csv.DictReader(stream):
            expect(*(r[k] for k in ("window", "front_s", "manual_s", "ready_max_s",
                                    "pending_max", "front_cap", "s0_cap")))
    with (root / "validation/scores.csv").open(encoding="utf-8-sig") as stream:
        scores = {(r["method"], r["day"]): r for r in csv.DictReader(stream)}
    for key, label in (("s0_full", "S0 全样本拟合"), ("s0_loo", "S0 留日重估人工"),
                       ("clock_mean", "另两天同刻均值"), ("retention", "分时留存递推")):
        block = [scores[key, d] for d in ("第1天", "第2天", "第3天", "逐日合计")]
        if [r["n"] for r in block] != ["17", "17", "17", "51"]:
            raise ValueError("队长误差评分点数异常")
        expect(label, *(f"{float(r['mae']):.2f}" for r in block))
    for h in (5, 15):
        block = {r["metric"]: r for r in policy
                 if r["case"] == f"handoff{h}" and r["cohort"] == "during"}

        def value(key, digits=2, error=False):
            r = block[key]
            s = f"{float(r['estimate']):+.{digits}f}"
            return s + (f"（{float(r['mcse']):.2f}）" if error else "")

        expect(f"交付 {h} 秒", value("W", error=True), value("W_gt240", 3),
               value("D"), value("T", error=True), value("T95"))


def check_paper(folder=PAPER):
    text, snippets = read_paper(folder)
    check_tex(text, folder)
    if snippets != [snippet(*spec) for spec in SNIPPETS]:
        raise ValueError("附录 C 的 Python 摘录与源码不一致")
    check_numbers(text)
    print("分章 TeX 静态核验通过，含七章、26 个二级标题、三份附录、公式定界、交叉引用、"
          "七图、十七表、四段源码、分时加权、容量、逐日检验、跟踪与配对数表。未编译。")


if __name__ == "__main__":
    check_paper()
