# 食堂午高峰排队系统的概率建模与服务调度研究

[阅读论文 PDF](paper/main.pdf) · [按章查阅 TeX](docs/README.md) · [编译入口](paper/main.tex) · [课程题面](docs/probability_course_projects.pdf) · [课程要求核查](docs/PLAN.md#r6)

**建议上海大学山明食堂四窗保持开放，快餐窗继续优先交付已就绪的餐。** 三天 11:30–13:00 的记录显示，四窗每天都已开足 360 窗口·分钟。固定这四窗和时段，没有多余开窗工时能调到高峰。进一步讨论跨时段调班还需要相邻班次记录。

[按日留出的队长检验](results/validation/README.md)中，给定开场队长和实际入队量，分时留存递推在 51 个时点上的平均绝对误差为 1.18 人，另两天同刻均值的误差为 1.88 人，另两天重估人工的两阶段模拟误差为 8.09 人。留存比例只适用于现状总队长估计，无法估计个人等待与规则改变的效果。

在 500 组配对试算中，快餐窗于 11:50–12:20 交替点单与交餐，当段新客平均早 1.21 秒点单，却晚 2.38 秒拿餐。点单超时率下降 0.275 个百分点，全程超时率上升 0.741 个百分点。两阶段模型低估了实际拥堵，仅据此讨论两种次序的取舍。

## 目录怎么用

| 目录 | 何时打开 |
|---|---|
| [paper/](paper/) | 在 [sections/](paper/sections/) 修改目标章，从 `main.tex` 编译整篇论文 |
| [docs/](docs/README.md) | 定位章节和相关数据，查看[维护与验收记录](docs/PLAN.md)及[数据来源](docs/00_来源与口径.md) |
| [data/raw/](data/raw/) → [data/clean/](data/clean/) | 从三张原始值 CSV 追到清洗后的计数、跟踪与服务计时 |
| [code/](code/) · [tests/](tests/) | [复算入口](code/run_field90.py)中的 `STAGES` 列出六个计算模块的执行顺序。[文稿核验](code/render_report.py)与独立测试检查结果 |
| [results/](results/README.md) | 查疑点、分时统计、服务能力、逐日检验和配对结果。先读各目录的 README |
| [figures/](figures/) | 论文直接引用的七幅图 |
| `archive/` | 本地原件、队友来件、旧合成实验、备份和构建文件。Git 忽略整个目录，复算时无需提供 |

工作簿含作者、个人目录等文档属性，只保留在本地。两张工作表逐格导出为 CSV，原行号和单元格文本均保留。清洗表里的工作簿名用于追溯来源。

## 验证当前论文

在 PowerShell 中运行以下命令。它从三张输入表在临时目录重算，核对 [49 个产物的散列](results/manifest.json)、图表、关键数值和代码摘录，不覆盖已有结果。

```powershell
wsl.exe -d Ubuntu-24.04 --cd /mnt/d/Mathmatics/Probability --exec /mnt/d/Mathmatics/.venv/bin/python -B code/run_field90.py --reproduce
```

在 WSL2 Ubuntu-24.04 中可分项检查。第一条 Python 命令只核验已有文件，第二条运行现场研究测试。

```bash
cd /mnt/d/Mathmatics/Probability
/mnt/d/Mathmatics/.venv/bin/python -B code/run_field90.py
/mnt/d/Mathmatics/.venv/bin/python -B -m unittest
```

绘图使用文泉驿正黑，版本和随机种子见运行清单。改动计算逻辑后先查看结果差异，确认有意更新计算版时再使用 `--write-manifest`。

## 修改与编译

论文只维护分章 TeX。从[章节导航](docs/README.md)打开目标章，需要核对数值时再查同一行的结果表。全局排版在 [preamble.tex](paper/preamble.tex)，[main.tex](paper/main.tex) 管理编排顺序、目录和附录切换。

在 WSL 的项目根目录运行文稿核验，再进入论文目录编译。

```bash
/mnt/d/Mathmatics/.venv/bin/python -B code/render_report.py
cd paper
latexmk -xelatex -file-line-error -interaction=nonstopmode -halt-on-error main.tex
```

定稿共 25 页，含七章、三份附录、七幅图与十七张表。可从[模型的建立与求解](paper/sections/04_model.tex)进入推导，再看[模型检验与误差分析](paper/sections/05_validation.tex)与[服务调度方案的设计与比较](paper/sections/06_policy.tex)。
