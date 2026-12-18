# 上海大学山明食堂午高峰的点单等待与窗口排班

[阅读论文 PDF](paper/main.pdf) · [Markdown 正文](paper/main.md) · [TeX 源稿](paper/main.tex) · [课程题面](docs/probability_course_projects.pdf) · [课程要求核查](docs/PLAN.md#r6)

**研究建议是四窗保持开放，快餐窗继续优先交付已就绪的餐。** 三天 11:30–13:00 的记录显示，四窗每天都已开足 360 窗口·分钟。固定这四窗和时段，没有多余开窗工时能调到高峰。进一步讨论跨时段调班还需要相邻班次记录。

在 500 组配对试算中，快餐窗于 11:50–12:20 交替点单与交餐，当段新客平均早 1.21 秒点单，却晚 2.38 秒拿餐。点单超时率下降 0.275 个百分点，全程超时率上升 0.741 个百分点。模型低估了实际拥堵，仅据此讨论两种次序的取舍。

## 目录怎么用

| 目录 | 何时打开 |
|---|---|
| [paper/](paper/) | 交论文或改正文。PDF、TeX、Markdown 是同一份论文的三种格式 |
| [docs/](docs/README.md) | 查题面、[执行记录](docs/PLAN.md)、[数据来源](docs/00_来源与口径.md)和七份主题笔记 |
| [data/raw/](data/raw/) → [data/clean/](data/clean/) | 从三张原始值 CSV 追到清洗后的计数、跟踪与服务计时 |
| [code/](code/) · [tests/](tests/) | [复算入口](code/run_field90.py)、五个计算模块、文稿核验与独立测试。[程序索引](docs/07_代码附录.md)列出执行顺序 |
| [results/](results/README.md) | 查疑点、分时统计、现行规则偏差和配对结果。先读各目录的 README |
| [figures/](figures/) | 论文直接引用的六幅图 |
| [legacy/](legacy/README.md) | 运行旧合成实验、查前一轮模板和计划。当前研究不读取这个目录 |
| `archive/` | 本地原件、队友来件、历史备份和构建文件。Git 忽略整个目录，复算时无需提供 |

工作簿含作者、个人目录等文档属性，只保留在本地。两张工作表逐格导出为 CSV，原行号和单元格文本均保留。清洗表里的工作簿名用于追溯来源。

## 验证当前论文

在 PowerShell 中运行以下命令。它从三张输入表在临时目录重算，核对 [42 个产物的散列](results/manifest.json)、两份主稿的图表、关键数值和代码摘录，不覆盖已有结果。

```powershell
wsl.exe -d Ubuntu-24.04 --cd /mnt/d/Mathmatics/Probability --exec /mnt/d/Mathmatics/.venv/bin/python -B code/run_field90.py --reproduce
```

在 WSL2 Ubuntu-24.04 中可分项检查。第一条 Python 命令只核验已有文件，第二条运行现场研究测试。

```bash
cd /mnt/d/Mathmatics/Probability
/mnt/d/Mathmatics/.venv/bin/python -B code/run_field90.py
/mnt/d/Mathmatics/.venv/bin/python -B -m unittest
```

绘图使用文泉驿正黑，版本和随机种子见运行清单。改动计算逻辑后先查看结果差异，确认有意更新计算版时再使用 `--write-manifest`。旧实验的复算方法见[历史说明](legacy/README.md)。

## 修改与编译

同步编辑 `paper/main.tex` 和 `paper/main.md`。在 WSL 的项目根目录运行文稿核验，再进入论文目录编译。

```bash
/mnt/d/Mathmatics/.venv/bin/python -B code/render_report.py
cd paper
latexmk -xelatex -file-line-error -interaction=nonstopmode -halt-on-error main.tex
```

当前 PDF 共 25 页，含七章正文、三份附录、六幅图和十四张表。编译日志中的四条 Fandol 字体脚本提示未导致缺字。
