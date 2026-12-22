# 论文导航

[方向 C 课程论文](../paper/main.pdf) · [课程题面](probability_course_projects.pdf) · [研究计划](PLAN.md) · [编译入口](../paper/main.tex) · [排版设置](../paper/preamble.tex)

| 章节 TeX | 核对材料 |
|---|---|
| [封面与摘要](../paper/sections/00_front.tex) | [数据来源与字段说明](../data/README.md) |
| [1　问题重述](../paper/sections/01_problem.tex) | [课程题面第 2 页](probability_course_projects.pdf) · [逐人计时](../results/audit/track_times.csv) |
| [2　问题分析](../paper/sections/02_analysis.tex) | [分时客流与队长](../results/stats/README.md) |
| [3　模型假设与符号说明](../paper/sections/03_assumptions.tex) | [现场口径](../data/README.md) · [快照与入队人数](../results/audit/slot_balance.csv) |
| [4　分时等待与错峰决策模型](../paper/sections/04_model.tex) | [分时权重](../results/stats/slots.csv) · [留存递推](../code/models/validation.py) · [分窗估计](../code/models/window.py) · [个人选择](../code/models/choice.py) |
| [5　模型检验与误差分析](../paper/sections/05_validation.tex) | [合计队长](../results/validation/README.md) · [分窗误差](../results/window/README.md) · [单队反例](../results/reference/checks.json) · [四窗回放](../results/group/replay.csv) |
| [6　错峰方案的比较与筛选](../paper/sections/06_policy.tex) | [个人时段](../results/choice/README.md) · [配对回放](../results/group/README.md) · [方案筛选](../results/screen/README.md) |
| [7　结论与试点建议](../paper/sections/07_conclusion.tex) | [留出结果](../results/screen/holdout.csv) · [适用条件](../results/screen/sensitivity.csv) |
| [参考文献](../paper/sections/references.tex) | 按 `\cite` 的键查 `\bibitem` |
| [附录 A　原始数据与采集说明](../paper/sections/A_data.tex) | [原始值](../data/raw/) · [清洗表](../data/clean/) |
| [附录 B　分时客流与跟踪样本统计](../paper/sections/B_results.tex) | [统计表](../results/stats/README.md) |
| [附录 C　主要算法与程序代码](../paper/sections/C_code.tex) | [复算入口](../code/run_field90.py) · [文稿核验](../code/report/verify.py) |

在 WSL 项目根目录核对数表并编译。

```bash
/mnt/d/Mathmatics/.venv/bin/python -B code/run_field90.py --check-paper
cd paper
latexmk -xelatex -file-line-error -interaction=nonstopmode -halt-on-error main.tex
```
