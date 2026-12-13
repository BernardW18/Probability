# 食堂午高峰提前开窗能减少长时间等待吗？

上海大学概率论课程实践，题目一方向 A。研究时段为 **11:40–13:00**，主指标为新入队者等待严格超过 240 秒的比例。

[报告正文](paper/main.md) · [TeX 源文件](paper/main.tex) · [七份主题笔记](report/README.md) · [阶段记录](PLAN.md) · [课程题面](probability_course_projects.pdf)

**目前是合成数据演示，现场试采尚未完成。** 三天合成切片共 48 格、798 次入队、16 条跟踪、77 条计时。模拟结果不能作为现场改班成效。原稿已在原文件上修订，保留七章正文与附录 A、B、C。[main.pdf](paper/main.pdf) 仍为旧版，需自行编译后才能查看本次修订。

## 怎么看结果

| 问题 | 核对文件 |
|---|---|
| 何时入队最多、何时排队最长 | [拥堵图](figures/synthetic80/congestion.png)、[有效分钟及强度](results/synthetic80/baseline_by_slot.csv)、[工作量](results/synthetic80/workload.csv) |
| 样本权重如何影响超时率 | [四层跟踪](results/synthetic80/tracking_strata.csv)、[分层汇总](results/synthetic80/weighted.csv) |
| 能否重现 S0 | [三次留日核验](figures/synthetic80/validation.png)、[误差表](results/synthetic80/validation_by_day.csv)、[同法选人](results/synthetic80/target_check.csv) |
| 调整了哪一窗，谁可能多等 | [逐窗班表](results/synthetic80/schedules.csv)、[分格变化](results/synthetic80/comparison_by_slot.csv)、[全段和末段比较](results/synthetic80/comparison.csv) |
| 结论是否随服务变化 | [减窗时的队长](results/synthetic80/queue_at_cut.csv)、[稳健性分析](report/04_模型检验与稳健性.md) |
| 如何复算 | [配对分子和人数](results/synthetic80/paired_runs.csv)、[首组事件](results/synthetic80/example_events.csv)、[运行清单](results/synthetic80/manifest.json) |

主情景的 W4 提前到 11:40 开窗，W3 从 12:50 停接。两边每日表定 280 窗口·分钟。800 组配对模拟中，全段平均等待减少 1.85 分钟，四分钟超时率下降 27.39 个百分点，末十分钟的 38 人平均多等约 12 秒。后两个留出日的队长明显低估，且服务时长增加 10% 时末段等待差反转。现阶段只将 A1 作为现场待验证方案。

## 现场试采

1. 复制[新版五张表](data/templates/field/)，按[试采核对单](data/field/pilot/试采核对.md)连续试记两个高峰格，观察一次开关窗。试采表保留 `pilot` 来源。原有三张中文模板为旧版本。
2. 按[记录手册](data/field/README.md)在正式观测前锁定选人、窗口组、交接和班次。将[规则样例](data/field/rule.example.json)复制为 `data/field/rule.json` 并换成已确认条件。手册说明每个字段。
3. 每个正式日有 16 格。三天目标数依次为 6、5、5，名额与完整记录分别统计。五张表按日期存入 `data/field/raw/YYYY-MM-DD/`，来源为 `field`。晚间先做清洗，按 `quality.csv` 回查原表，记录修订依据。
4. 确认哪些日期、窗口和服务样本可以使用，再运行现场分析。实际排班由开场状态和开关窗事件还原。缺少记录时不生成替代数据。现场结果保存在独立目录，不自动替换分册、图片引用或论文。

## 计算命令

仅使用 WSL2 Ubuntu-24.04 的共享环境。以下为 PowerShell 示例。

```powershell
wsl.exe -d Ubuntu-24.04 --cd /mnt/d/Mathmatics/Probability --exec /mnt/d/Mathmatics/.venv/bin/python -B code/run_all.py test
```

下列命令在 WSL 中执行。依赖及代码文件的 SHA-256 见运行清单。绘图使用文泉驿正黑。旧版 Markdown 表格导出另需 tabulate。

```bash
cd /mnt/d/Mathmatics/Probability
/mnt/d/Mathmatics/.venv/bin/python -B code/run_all.py test
/mnt/d/Mathmatics/.venv/bin/python -B code/run_all.py synthetic
/mnt/d/Mathmatics/.venv/bin/python -B code/run_all.py verify
/mnt/d/Mathmatics/.venv/bin/python -B code/verify_numbers.py --reproduce
```

- `test` 在内存和临时目录中测试时间边界、初态、删失、清队、同预算、稳态共用队、缓存及手工现场样例。
- `synthetic` 默认从三张旧原表和旧班表读取 80 分钟切片，执行三折核验、800 次配对、固定班表敏感性并重绘两图。输出到 `results/synthetic80/` 与 `figures/synthetic80/`。快速试算可加 `--reps 100 --tag trial`。不要覆盖报告所用的默认版本。
- `verify` 对照运行清单、输入回归值、逐人时间线、快照、配对重复和方案比较数据。`--reproduce` 另在空目录重算并逐字节比对，随后检查缓存命中。
- `synthetic` 与 `field` 默认不读缓存。可加 `--cache` 核对输入文件、计算代码、环境、参数、种子与输出散列后复用，或加 `--no-plot` 仅算表。加 `--tag 名称` 可以保留不同批次，清单仅列当轮有效产物。不会读取旧版 pkl。

有正式记录后，在同一 WSL 目录中执行以下命令。只有清洗和现场入口使用 `data/field/raw/`。

```bash
/mnt/d/Mathmatics/.venv/bin/python -B code/run_all.py clean
/mnt/d/Mathmatics/.venv/bin/python -B code/run_all.py field
```

清洗输出到 `data/field/clean/`，审核表在 `results/field/quality.csv`。现场分析表和图分别在 `results/field/` 和 `figures/field/`。若仅一日可还原，则没有独立训练日，不出留日估计。可用少于三日时应按实际输入缩小结论范围。

## 如何编辑与编译

直接编辑 [main.tex](paper/main.tex) 和 [main.md](paper/main.md)，两份主稿手工同步。第 5 章主表（`tab:compare`）列出全段收益、减窗代价与用工。取得实测记录后，需重新核对摘要、正文、图表来源和结论。[七份分册](report/README.md) 按主题保存推导、试采细节和实验记录，供写作时查阅。

在项目根目录执行以下命令，只读检查两份主稿，不重写文件，也不调用 TeX。

```bash
/mnt/d/Mathmatics/.venv/bin/python -B code/run_all.py paper
```

自行编译时保留项目内的 `figures/` 目录及子目录，在 `paper/` 下用 XeLaTeX 编译 `main.tex`，按提示再次编译以更新目录和交叉引用。编译后核查图例、分页和参考文献。

## 历史版本

旧两小时模拟的原表和实验结果仍可查阅。旧 S3 截到研究时段后工时为 300，不能与 S0 的 280 作等工时比较。`code/run_all.py legacy` 只用于重跑历史 24 格流程，会更新旧结果和中间表。历史脚本 `make_paper.py`、`paper_build.py` 的旧稿输出放在 `archive/legacy-paper/`，不会覆盖现行主稿。
