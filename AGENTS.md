# Probability 论文维护

- 从[章节导航](docs/README.md)打开本次要改的 `paper/sections/*.tex`。核对数字时按同一行查结果表，再按需追到程序和原始数据。跨章问题按 `\label` 和 `\ref` 定位到相关段落。
- 论文只维护分章 TeX。排版设置在 `paper/preamble.tex`，整篇编译入口为 `paper/main.tex`。保留各分文件首行的根文件标记及主文件 `\input{…}%` 行尾的 `%`，防止章末字距变化。

沿用上级 Mathmatics 的虚拟环境，在 WSL2 Ubuntu-24.04 的 `/mnt/d/Mathmatics/Probability` 下按改动范围执行。

| 任务 | 命令 |
|---|---|
| 核对文稿、图表、数值和代码摘录 | `/mnt/d/Mathmatics/.venv/bin/python -B code/render_report.py` |
| 编译并检查受影响的 PDF 页面 | `(cd paper && latexmk -xelatex -file-line-error -interaction=nonstopmode -halt-on-error main.tex)` |
| 测试程序 | `/mnt/d/Mathmatics/.venv/bin/python -B -m unittest` |
| 从原始数据复算并核对清单 | `/mnt/d/Mathmatics/.venv/bin/python -B code/run_field90.py --reproduce` |
