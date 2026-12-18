# 历史排班研究

[返回当前现场研究](../README.md) · [第一轮计划](PLAN.md) · [课程题面](../docs/probability_course_projects.pdf)

本目录保留两套合成演示和第一轮试采设计。第二轮 11:30–13:00 现场研究使用独立的原始记录。

| 材料 | 从哪里看 |
|---|---|
| 11:40–13:00 合成切片 | [运行清单](results/synthetic80/manifest.json)、[分日班表](results/synthetic80/schedules.csv)、[800 组配对](results/synthetic80/paired_runs.csv)、[比较主表](results/synthetic80/comparison.csv)、[留日核验图](figures/synthetic80/validation.png) |
| 第一轮试采设计 | [五表手册](data/field/README.md)、[空白模板](data/templates/field/)、[试采核对单](data/field/pilot/试采核对.md) |
| 更早的两小时演示 | [合成输入](data/raw/)、[排班表](results/schedule.csv)、[结果摘要](results/summary.md)、[计算流程](code/pipeline.py) |

## 验证历史结果

在 WSL2 Ubuntu-24.04 中运行以下命令。测试和复算使用临时目录，保留现有数表和图片。

```bash
cd /mnt/d/Mathmatics/Probability/legacy
/mnt/d/Mathmatics/.venv/bin/python -B code/run_all.py test
/mnt/d/Mathmatics/.venv/bin/python -B code/verify_numbers.py --reproduce
```

第一条 Python 命令运行 23 项测试。第二条先核对合成清单、轨迹和配对数值，再在空目录复算，逐字节比较 21 张 CSV 和 2 张图，并检查缓存复用。仅核验现有结果可省略 `--reproduce`。清单按文件原始字节计算散列，请保留各文件的换行符。

**重算前先留副本。** `run_all.py synthetic` 默认覆盖原合成结果。`run_all.py legacy` 和 `make_paper.py --legacy` 会改写两套演示共用的 `results/schedule.csv`，使合成清单可能失效。`clean` 和 `field` 仅适用于第一轮五表。

旧入口 `code/run_all.py paper` 通过[兼容程序](code/render_report.py)调用[当前检查程序](../code/render_report.py)，只读核对第二轮现场稿。第一轮主稿与分册可从 Git 历史查看，检索方法见[第一轮计划](PLAN.md)。
