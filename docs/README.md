# 论文导航

[方向 C 课程论文](../paper/main.pdf) · [课程题面](probability_course_projects.pdf) · [研究计划](PLAN.md) · [编译入口](../paper/main.tex) · [排版设置](../paper/preamble.tex)

| 章节 TeX | 核对材料 |
|---|---|
| [封面与摘要](../paper/sections/00_front.tex) | [数据来源](../data/README.md) · [个人估计](../results/choice/options.csv) · [分窗事前误差](../results/window/scores.csv) · [高峰推迟 10 分钟模拟](../results/group/policies.csv) |
| [1　问题重述](../paper/sections/01_problem.tex) | [课程题面第 2 页](probability_course_projects.pdf) · [快餐窗正午到访算例](../results/choice/README.md) |
| [2　问题分析](../paper/sections/02_analysis.tex) | [2.1 观测记录](../data/README.md) · [2.2 时段与窗口差异（图 1、2）](../results/stats/README.md) · [2.3 个人择时](../results/choice/README.md) · [2.4 多人响应](../results/group/README.md) |
| [3　模型假设与符号说明](../paper/sections/03_assumptions.tex) | [现场口径](../data/README.md) · [逐人计时与超时口径](../results/audit/track_times.csv) |
| [4　分时等待与错峰决策模型](../paper/sections/04_model.tex) | [分时权重](../results/stats/slots.csv) · [留存递推](../code/models/validation.py) · [分窗估计](../code/models/window.py) · [个人选择](../code/models/choice.py) |
| [5　模型检验与误差分析](../paper/sections/05_validation.tex) | [合计队长](../results/validation/README.md) · [分窗误差](../results/window/README.md) · [单队反例](../results/reference/checks.json) · [快照校准](../results/group/replay.csv) · [第 5.4 节全体与正午跟踪者的回放对照](../results/group/track_scores.csv) · [排队顺序核对](../results/group/fifo.csv) |
| [6　错峰方案的比较与筛选](../paper/sections/06_policy.tex) | [图 5 个人选择](../results/choice/README.md) · [表 6 和图 6 配对回放](../results/group/README.md) · [两种比较基准下的参与收益](../results/group/policies.csv) · [表 7 和图 7 筛选与敏感性](../results/screen/README.md) |
| [7　个人错峰建议与适用条件](../paper/sections/07_conclusion.tex) | [表 8 个人择时](../results/choice/README.md) · [留出结果](../results/screen/holdout.csv) · [逐日敏感性](../results/screen/robustness.csv) |
| [参考文献](../paper/sections/references.tex) | 按正文首次引用排序，题面、教材及五项研究，文献含出版链接 |
| [附录 A　原始数据与采集说明](../paper/sections/A_data.tex) | [原始值](../data/raw/) · [清洗表](../data/clean/) · [两种快照对齐方式](../results/audit/slot_balance.csv) · 表 9 补测记录卡 |
| [附录 B　分时客流与跟踪样本统计](../paper/sections/B_results.tex) | [表 10 分时客流](../results/stats/slots.csv) · [表 11 分窗计时](../results/stats/service.csv) · [表 12 跟踪覆盖](../results/stats/README.md) |
| [附录 C　复算说明与核心代码](../paper/sections/C_code.tex) | [三张输入表](../data/README.md) · [复算入口](../code/run_field90.py) · [参数清单](../results/manifest.json) · [文稿核验](../code/report/verify.py) |
| [附录 D　上海大学山明食堂原始观测数据](../paper/sections/D_raw.tex) | [表 D.1–D.3 客流与队长](../data/raw/食堂人数数据.csv) · [表 D.4 个人跟踪](../data/raw/跟踪观察数据.csv) · [表 D.5–D.7 分窗计时](../data/raw/服务时间数据.csv) |

## 编译论文

公开版使用成员代号，默认编译不读取个人信息。附录 D 在编译时直接读取 `data/raw/` 下的三张 CSV，保留原表顺序和空白备注。请保留 `paper/` 与 `data/`、`figures/` 的相对位置。

在 WSL 项目根目录核对数表并编译公开版 `paper/main.pdf`。

```bash
/mnt/d/Mathmatics/.venv/bin/python -B code/run_field90.py --check-paper
cd paper
latexmk -xelatex -file-line-error -interaction=nonstopmode -halt-on-error main.tex
```

本地交稿版使用被 Git 忽略的 `paper/private/identity.tex`。其中以 `\newcommand` 定义 `\CourseTeacher`、`\HandInDate`、`\StudentOne` 至 `\StudentThree`、`\NumberOne` 至 `\NumberThree`。在 `paper/` 目录执行下列命令，成品及编译中间文件均保留在 `private/` 目录内。

```bash
latexmk -xelatex -jobname=submission -outdir=private -file-line-error -interaction=nonstopmode -halt-on-error main.tex
```
