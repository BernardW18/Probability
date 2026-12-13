"""手工维护的两份主稿的只读检查。只检查源码结构，不生成文件或调用 TeX。"""
import re
from collections import Counter
from urllib.parse import unquote, urlsplit

from paths import CODE_DIR, PROJECT_ROOT

PAPER = PROJECT_ROOT / "paper"
MODULES = ("lunch_config.py", "lunch_data.py", "lunch_stats.py", "lunch_sim.py",
           "lunch_experiment.py", "run_all.py")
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
    if not path.startswith("../figures/synthetic80/") or not (PAPER / path).is_file():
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
    if not images:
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


def check_paper():
    tex = (PAPER / "main.tex").read_text(encoding="utf-8")
    md = (PAPER / "main.md").read_text(encoding="utf-8")
    images = check_tex(tex)
    if check_markdown(md) != images:
        raise ValueError("两份主稿中的插图文件或顺序不一致")
    for name, source, pattern in (("main.tex", tex, LISTING), ("main.md", md, FENCE)):
        blocks = [m[pattern.groups].rstrip() for m in pattern.finditer(source)]
        if len(blocks) < len(MODULES):
            raise ValueError(f"{name} 代码附录不完整")
        for filename, code in zip(MODULES, blocks[-len(MODULES):]):
            original = (CODE_DIR / filename).read_text(encoding="utf-8").rstrip()
            if code != original:
                raise ValueError(f"{name} 代码附录与 code/{filename} 不一致")
    print(f"主稿静态检查通过，七节正文、三节附录、公式定界、交叉引用、{len(images)} 幅插图与六份源码。未编译。")


if __name__ == "__main__":
    check_paper()
