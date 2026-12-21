# 上海大学山明食堂午高峰错峰到访研究

概率论课程实践 · 题目一 · 方向 C

[研究底稿 PDF](paper/main.pdf) · [论文导航](docs/README.md) · [课程题面（第 2 页）](docs/probability_course_projects.pdf) · [研究计划](docs/PLAN.md) · [数据说明](data/README.md) · [结果索引](results/README.md)

对就餐时间可以调整的学生，晚到多久能少排多久？如果许多人同时采纳建议，推荐时段还会有优势吗？

三天的午市共记录 1,118 次入队。11:55–12:00 入队最多，点单队长的三日均值在 12:05 达到峰值。个人跟踪仅覆盖 18 个五分钟时段中的 6 个。[第 6 章](paper/sections/06_policy.tex)以两组跟踪记录说明如何比较到访时段。个人错峰收益和多人采纳后的影响尚待估计。

## 查阅材料

| 需要了解 | 入口 |
|---|---|
| 每条记录的含义、来源和缺失值 | [数据说明](data/README.md) · [原始值](data/raw/) · [清洗表](data/clean/) |
| 入队和队长的变化 | [分时统计](results/stats/README.md) · [客流与队长图](figures/congestion.png) |
| 个人等待有多少可用记录 | [计时核验](results/audit/README.md) · [样本覆盖](results/stats/slots.csv) |
| 已知当天客流时，队长估得有多准 | [按日留出检验](results/validation/README.md) · [逐日误差](results/validation/scores.csv) |
| 怎样复算 | [复算程序](code/run_field90.py) · [运行清单](results/manifest.json) · [测试](tests/) |

## 复算与测试

从 WSL2 Ubuntu-24.04 的项目目录执行。复算程序从三张 CSV 在临时目录重建清洗表、统计表、队长检验结果与五幅图，逐项比对文件内容，并核对分章 TeX 中的关键数值、插图、引用和代码摘录。绘图使用文泉驿正黑。

```bash
cd /mnt/d/Mathmatics/Probability
/mnt/d/Mathmatics/.venv/bin/python -B code/run_field90.py --reproduce
/mnt/d/Mathmatics/.venv/bin/python -B -m unittest
```

在 PowerShell 中也可以直接复算。

```powershell
wsl.exe -d Ubuntu-24.04 --cd /mnt/d/Mathmatics/Probability --exec /mnt/d/Mathmatics/.venv/bin/python -B code/run_field90.py --reproduce
```

原始工作簿、历史版本和队友来件放在本地 `archive/`，由 Git 忽略。常规复算无需该目录。
