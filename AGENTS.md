# Probability 论文维护

- 当前选题为[题目一方向 C](docs/probability_course_projects.pdf)，研究上海大学山明食堂的错峰到访。[计划](docs/PLAN.md)只保留现行工作。
- 论文只维护分章 TeX。从[章节导航](docs/README.md)定位要改的 `paper/sections/*.tex`。排版设置在 `paper/preamble.tex`，编译入口为 `paper/main.tex`。保留分文件的根文件标记及主文件 `\input{…}%` 行尾的 `%`。
- 字段含义和采集限制见[数据说明](data/README.md)，数值按[结果索引](results/README.md)追到原表。常规复算仅依赖仓库中的输入表和程序。

沿用上级 Mathmatics 的虚拟环境，在 WSL2 Ubuntu-24.04 的 `/mnt/d/Mathmatics/Probability` 下按改动范围执行。

| 任务 | 命令 |
|---|---|
| 核对文稿、图表、数值和代码摘录 | `/mnt/d/Mathmatics/.venv/bin/python -B code/render_report.py` |
| 核对分时队长、现场统计与清单 | `/mnt/d/Mathmatics/.venv/bin/python -B code/run_field90.py` |
| 在空目录复算并核对清单 | `/mnt/d/Mathmatics/.venv/bin/python -B code/run_field90.py --reproduce` |
| 测试程序 | `/mnt/d/Mathmatics/.venv/bin/python -B -m unittest` |
| 编译并检查受影响的页面 | `(cd paper && latexmk -xelatex -file-line-error -interaction=nonstopmode -halt-on-error main.tex)` |
