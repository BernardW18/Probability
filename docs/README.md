# 论文导航

[方向 C 研究底稿](../paper/main.pdf) · [课程题面](probability_course_projects.pdf) · [研究计划](PLAN.md) · [编译入口](../paper/main.tex) · [排版设置](../paper/preamble.tex)

| 章节 TeX | 核对材料 |
|---|---|
| [封面与摘要](../paper/sections/00_front.tex) | [数据来源与字段说明](../data/README.md) |
| [1　问题重述](../paper/sections/01_problem.tex) | [课程题面第 2 页](probability_course_projects.pdf) · [逐人计时](../results/audit/track_times.csv) |
| [2　问题分析](../paper/sections/02_analysis.tex) | [分时客流与队长](../results/stats/README.md) |
| [3　模型假设与符号说明](../paper/sections/03_assumptions.tex) | [现场口径](../data/README.md) · [快照与入队人数](../results/audit/slot_balance.csv) |
| [4　分时等待概率与队长估计](../paper/sections/04_model.tex) | [分时权重](../results/stats/slots.csv) · [留存递推](../code/field90_validation.py) |
| [5　队长估计的检验](../paper/sections/05_validation.tex) | [按日留出](../results/validation/README.md) |
| [6　错峰到访的比较思路](../paper/sections/06_policy.tex) | [各时段跟踪样本](../results/stats/tracking.csv) · [待完成的比较](PLAN.md) |
| [7　阶段性结论](../paper/sections/07_conclusion.tex) | [队长误差](../results/validation/scores.csv) · [分时样本覆盖](../results/stats/slots.csv) |
| [参考文献](../paper/sections/references.tex) | 按 `\cite` 的键查 `\bibitem` |
| [附录 A　原始数据与采集说明](../paper/sections/A_data.tex) | [原始值](../data/raw/) · [清洗表](../data/clean/) |
| [附录 B　分时客流与跟踪样本统计](../paper/sections/B_results.tex) | [统计表](../results/stats/README.md) |
| [附录 C　主要算法与程序代码](../paper/sections/C_code.tex) | [复算入口](../code/run_field90.py) · [文稿核验](../code/render_report.py) |

在 WSL 项目根目录核对数表并编译。

```bash
/mnt/d/Mathmatics/.venv/bin/python -B code/render_report.py
cd paper
latexmk -xelatex -file-line-error -interaction=nonstopmode -halt-on-error main.tex
```
