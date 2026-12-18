"""手工维护的两份主稿的只读检查。检查源码结构与数表，不生成文件或调用 TeX。"""
import csv
import json
import re
from collections import Counter
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from urllib.parse import unquote, urlsplit

CODE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = CODE_DIR.parent

PAPER = PROJECT_ROOT / "paper"
SNIPPETS = (("field90_audit.py", "track_times"), ("field90_sim.py", "snapshots"),
            ("field90_policy.py", "alternate"), ("field90_policy.py", "paired_metrics"))
FIGURES = {"congestion", "queues", "service", "tracking", "baseline", "policy"}
LISTING = re.compile(r"\\begin\{lstlisting\}[^\n]*\n(.*?)^[ \t]*\\end\{lstlisting\}", re.M | re.S)
FENCE = re.compile(r"^[ \t]*(\x60{3,}|~{3,})[^\n]*\n(.*?)^[ \t]*\1[ \t]*$", re.M | re.S)


def without_code(text, tex):
    """忽略代码内的命令、注释、链接及数学符号，保留近似行号。"""
    pattern = LISTING if tex else FENCE

    def omit(match):
        if not match[pattern.groups].strip():
            raise ValueError("代码块为空")
        return "\n" * match[0].count("\n")

    text = pattern.sub(omit, text)
    if tex:
        if re.search(r"\\(?:begin|end)\{lstlisting\}", text):
            raise ValueError("lstlisting 未配对")
        # 奇数个反斜杠后面的百分号是正文，其他百分号开始注释。
        return re.sub(r"(?<!\\)((?:\\\\)*)%[^\n]*", r"\1", text)
    if re.search(r"^[ \t]*(?:\x60{3,}|~{3,})", text, re.M):
        raise ValueError("Markdown 代码围栏未配对")
    return re.sub(r"\x60[^\x60\n]*\x60", "", text)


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


def figure(path):
    if path not in {f"../figures/{key}.png" for key in FIGURES} or not (PAPER / path).is_file():
        raise ValueError(f"图路径错误或文件缺失 {path}")
    return (PAPER / path).resolve()


def check_tex(tex):
    if not LISTING.search(tex):
        raise ValueError("TeX 附录缺少 lstlisting")
    text = without_code(tex, True)
    check_pairs(text, "main.tex")
    if text.count(r"\begin{document}") != 1 or text.count(r"\appendix") != 1:
        raise ValueError("正文或附录边界异常")
    counts = [len(re.findall(r"\\section\s*(?:\[[^\]]*\])?\s*\{", part))
              for part in text.split(r"\appendix")]
    if counts != [7, 3]:
        raise ValueError(f"TeX 应有七节正文、三节附录，读到 {counts}")
    labels = re.findall(r"\\label\s*\{([^{}]+)\}", text)
    refs = re.findall(r"\\(?:eqref|ref|pageref|autoref)\*?\s*\{([^{}]+)\}", text)
    check_references(labels, refs, "TeX 标签")
    bibliography = re.findall(r"\\bibitem(?:\[[^\]]*\])?\s*\{([^{}]+)\}", text)
    citations = re.findall(r"\\cite[pt]?\*?(?:\[[^\]]*\])*\s*\{([^{}]+)\}", text)
    check_references(bibliography, [k.strip() for c in citations for k in c.split(",")], "参考文献")
    images = re.findall(r"\\includegraphics\*?\s*(?:\[[^\]]*\])?\s*\{([^{}]+)\}", text)
    if len(images) != len(FIGURES) or len(set(images)) != len(images):
        raise ValueError("TeX 主稿缺少插图")
    return [figure(path) for path in images]


def anchors(text):
    # 兼容原稿在同一个 <a> 上同时使用 id 与 name 的格式。
    return [key for tag in re.findall(r"<a\s+[^>]+>", text, re.I)
            for key in set(re.findall(r"""(?:id|name)=["']([^"']+)["']""", tag, re.I))]


def check_markdown(md):
    text = without_code(md, False)
    check_pairs(text, "main.md")
    sections = re.findall(r"^##\s+(?:附录\s*)?([0-9]+|[A-Z])(?=[\s.、])", text, re.M)
    if sections != list("1234567ABC"):
        raise ValueError(f"Markdown 正文和附录编号异常 {sections}")
    images, refs = [], []
    for image, link in re.findall(r"(!?)\[[^\]\n]*\]\(([^)\n]+)\)", text):
        url = urlsplit(link)
        if url.scheme or url.netloc:
            continue
        path, anchor = unquote(url.path), unquote(url.fragment)
        target = PAPER / path if path else PAPER / "main.md"
        if not target.exists():
            raise ValueError(f"Markdown 本地链接缺失 {link}")
        if image:
            images.append(figure(path))
        if anchor and target == PAPER / "main.md":
            refs.append(anchor)
        elif anchor and target.suffix == ".md":
            other = without_code(target.read_text(encoding="utf-8"), False)
            if anchor not in anchors(other):
                raise ValueError(f"跨文件锚点缺失 {link}")
    check_references(anchors(text), refs, "Markdown 锚点")
    return images


def snippet(filename, name):
    """摘录完整函数，只略去首行中文说明，供 listings 原样呈现。"""
    import ast
    source = (CODE_DIR / filename).read_text(encoding="utf-8")
    node = next(x for x in ast.parse(source).body if isinstance(x, ast.FunctionDef) and x.name == name)
    lines = source.splitlines()
    return "\n".join([lines[node.lineno - 1], *lines[node.body[bool(ast.get_docstring(node))].lineno-1:node.end_lineno]])


def row_values(text, tex):
    for line in without_code(text, tex).splitlines():
        if ("&" if tex else "|") in line:
            plain = line.strip().removesuffix(r"\\").strip("|").replace("$", "").replace(r"\%", "%")
            yield tuple(cell.strip().replace("−", "-") for cell in plain.split("&" if tex else "|"))


def check_numbers(source, tex):
    """两张核心表和同一位顾客的轨迹逐行匹配。分组、量纲、正负号和 MCSE 同时核对。"""
    root = PROJECT_ROOT / "results"
    rows = Counter(row_values(source, tex))

    def expect(*values):
        if rows[tuple(values)] != 1:
            raise ValueError(f"数表缺失、重复或有误 {values}")

    timing = json.loads((root / "audit/summary.json").read_text(encoding="utf-8"))["tracks"]
    for k, r in timing.items():
        expect(k, str(r["sum_s"]), f"{r['mean_s']:.2f}", f"{r['median_s']:g}", f"{r['gt240']}/{r['n']}")
    with (root / "policy/summary.csv").open(encoding="utf-8-sig") as stream:
        data = {(r["cohort"], r["metric"]): r for r in csv.DictReader(stream) if r["case"] == "main"}
    measures = {"W": "平均 W（秒）", "W_gt240": "W 超时率（%）", "T": "平均 T（秒）",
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


def check_paper():
    tex = (PAPER / "main.tex").read_text(encoding="utf-8")
    md = (PAPER / "main.md").read_text(encoding="utf-8")
    images = check_tex(tex)
    if check_markdown(md) != images:
        raise ValueError("两份主稿中的插图文件或顺序不一致")
    expected = [snippet(*spec) for spec in SNIPPETS]
    for name, source, pattern in (("main.tex", tex, LISTING), ("main.md", md, FENCE)):
        if [m[pattern.groups].rstrip() for m in pattern.finditer(source)] != expected:
            raise ValueError(f"{name} 的 Python 摘录与源码不一致")
        check_numbers(source, name.endswith(".tex"))
    print("主稿静态检查通过，七节正文、三节附录、公式定界、交叉引用、六图、四段源码、跟踪与配对主表、同人算例。未编译。")


if __name__ == "__main__":
    check_paper()
