# 上海大学山明食堂午高峰错峰到访研究

概率论课程实践 · 题目一 · 方向 C

[课程论文 PDF（匿名版）](paper/main.pdf) · [论文导航](docs/README.md) · [课程题面（第 2 页）](docs/probability_course_projects.pdf) · [修订计划](docs/PLAN.md) · [数据说明](data/README.md) · [结果索引](results/README.md)

学生能灵活安排午饭时间时，晚到几分钟可以少排多久？如果许多人同时采纳建议，推荐时段还会有优势吗？

三天共记录 1118 次入队，18 名跟踪顾客只覆盖 6 个到访时段。以点单等待严格超过 4 分钟为超时。论文附录 D 逐条列出[原始观测记录](data/README.md)，包括 54 个计数时段、18 人次跟踪和 90 笔分窗计时。

**学生可按个人条件选时段。** 先确定窗口、原定时刻、最多能推迟多久和最晚取餐时刻，再衡量每晚到 5 分钟希望至少少排多少秒。以正午到快餐窗、最多推迟 35 分钟、晚到 5 分钟至少要少排 30 秒为例，最晚 12:20、12:30、12:40 取餐时，建议分别在 12:10、12:20、12:35 入队。论文表 8 比较了[八组个人条件](results/choice/README.md)。这些估计基于历史队长，假设其他人到访不变。

**食堂可提供各窗口的预计等待与取餐时刻，暂不统一指定推迟时长。** 假设响应率为 10% 和 20%，[按日筛选](results/screen/README.md)每次用两天选方案、一天复核。两档均只邀请原定 12:00–12:05 入队者，留出第 1、2、3 天时分别选推迟 10、15、20 分钟。[六次留出模拟](results/screen/holdout.csv)中四次达标，第 3 天两档的参与者平均加入净收益均为负。改变相邻时段内的到访分布，正午推迟 5 分钟的对照方案由六次达标降至零次。先逐窗补测正午入队和开始点单时刻，再用新增午市复核推迟 10 分钟的方案。

## 从哪里开始

- **改论文**　按[章节导航](docs/README.md)打开 `paper/sections/` 中对应的 TeX 文件。修改计划在 [docs/PLAN.md](docs/PLAN.md)。
- **查数字**　[data/](data/README.md) 保存原始记录和清洗表，[results/](results/README.md) 按研究问题归类计算结果，[figures/](figures/) 存放程序绘制的论文插图。
- **复算与演示**　所有程序都在 [code/](code/)，复算从 [run_field90.py](code/run_field90.py) 开始。

## 按问题查找材料

| 需要了解 | 入口 |
|---|---|
| 每条记录的含义、来源和缺失值 | [数据说明](data/README.md) · [原始值](data/raw/) · [清洗表](data/clean/) |
| 入队和队长的变化 | [分时统计](results/stats/README.md) · [客流与队长图](figures/congestion.png) |
| 个人等待有多少可用记录 | [计时核验](results/audit/README.md) · [样本覆盖](results/stats/slots.csv) |
| 已知当天客流时，队长估得有多准 | [按日留出检验](results/validation/README.md) · [逐日误差](results/validation/scores.csv) |
| 同一窗口晚到是否划算 | [分窗等待估计](results/window/README.md) · [到访选择](results/choice/README.md) |
| 多人同时错峰会怎样 | [四窗合并对照](results/reference/README.md) · [分窗回放](results/group/README.md) · [按日筛选与敏感性分析](results/screen/README.md) |

## 程序分工

| 目录 | 用途 |
|---|---|
| [code/observations/](code/observations/) | 导入原表，核对计时与人数，整理分时统计 |
| [code/models/](code/models/) | 检验等待模型，求解个人选择，模拟和筛选群体方案 |
| [code/report/](code/report/) | 绘制方案图，核对论文数表、引用和代码摘录 |
| [code/demo/](code/demo/) | 展示个人到访选择和群体错峰效果，调用论文使用的同一套模型 |
| [code/tests/](code/tests/) | 自动测试。例如 [test_group.py](code/tests/test_group.py) 检查 [group.py](code/models/group.py) 模拟错峰后总人数是否不变 |

## 交互演示

在 PowerShell 运行以下命令，打开 [本机演示](http://127.0.0.1:8765/)。结束时在终端按 `Ctrl+C`。如端口已占用，可将命令末尾改为 `--demo 8766`，并相应更改地址。

```powershell
wsl.exe -d Ubuntu-24.04 --cd /mnt/d/Mathmatics/Probability --exec /mnt/d/Mathmatics/.venv/bin/python -B code/run_field90.py --demo
```

- **个人选择**　演示从快餐窗正午入队开始。保持最多推迟 35 分钟、最晚 12:40 取餐，依次输入成本系数 0.10、0.20 和 0.23，核对表 8 中的 12:35、12:20 和按原计划入队。
- **群体方案**　默认复现第 6.2 节表 6 的“正午推迟 5 分钟”，三天合并回放 100 轮，加入净收益为正的占 1176/1949（60.34%）。将推迟成本系数从 0.10 提至 0.20，观察参与者净收益和获益比例如何变化。第 6.4 节逐日敏感性分析沿用第 6.3 节的留出日抽样，三天合并分析另用种子 82831 回放 60 轮，详见[筛选说明](results/screen/README.md)。

## 复算与测试

使用随文项目文件，或从有权访问的仓库 [BernardW18/Probability](https://github.com/BernardW18/Probability) 取得同版材料。在 WSL2 Ubuntu-24.04 的项目目录执行。[复算程序](code/run_field90.py)从[人数表](data/raw/食堂人数数据.csv)、[跟踪表](data/raw/跟踪观察数据.csv)、[分窗计时表](data/raw/服务时间数据.csv) 在临时目录重建清洗表、统计表、分窗检验、错峰模拟、方案筛选结果与论文插图，逐项比对[运行清单](results/manifest.json)中的文件内容，并核对分章 TeX 中的关键数值、插图、引用和代码摘录。绘图使用文泉驿正黑。

```bash
cd /mnt/d/Mathmatics/Probability
/mnt/d/Mathmatics/.venv/bin/python -B code/run_field90.py --reproduce
/mnt/d/Mathmatics/.venv/bin/python -B code/run_field90.py --test
```

在 PowerShell 中也可以直接复算。

```powershell
wsl.exe -d Ubuntu-24.04 --cd /mnt/d/Mathmatics/Probability --exec /mnt/d/Mathmatics/.venv/bin/python -B code/run_field90.py --reproduce
```

已提交的版本从 Git 历史读取。原始工作簿、独有草稿和队友来件放在本地 `archive/`，由 Git 忽略。常规复算无需该目录。
