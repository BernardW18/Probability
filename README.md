# 食堂午高峰排队：观测、建模与窗口排班（A 主 + B 副，单人采集）

《概率论》课程实践 · 题目一（校园公共服务）
主方向 **A 窗口排班**，副方向 **B 队列组织**；不做 C 错峰。

正式现场观测为 **11:40–13:00**，每天 80 分钟。采集与分析口径见[报告分册](report/README.md)，课程要求见[课程说明](probability_course_projects.pdf)。

## 交付内容

| 位置 | 内容 |
|---|---|
| `paper/main.pdf` | 按原 11:10–13:10 演示时段编排的论文最终版（84 页） |
| `paper/main.tex` | 论文 LaTeX 源 |
| [`paper/main.md`](paper/main.md) | 完整 Markdown 原稿，含公式和原版代码附录 |
| [`report/`](report/README.md) | 按建模流程组织的七个 Markdown 分册及总目录 |
| `figures/` | 论文插图（编号 1–14，共 14 张） |
| `code/` | 全部 Python 脚本与模块 |
| `data/templates/` | 三天现场采集用的中文空白模板 |
| `data/raw/` | 流程输入，当前为三张合成演示表 |
| `data/clean/` | 数据校验后导出的统一表 |
| `results/` | 数值结果、`summary.md` 与流程缓存 |
| `archive/` | 本地归档，含中间产物及用途说明 |
| `code/run_all.py` | 一键复现 |

## 单人采集方案（3 天，每天 11:40–13:00）

| 层 | 频率 | 每天量 | 3 天合计 | 用途 |
|---|---|---|---|---|
| 计数层 | 每 5 分钟一格 | 16 格 | **48 格** | 估计分时到达率、记录队长 |
| 跟踪层 | 每 15 分钟尝试跟踪下一名入队者，起点逐日轮换 | 6、5、5 个名额 | **16 个预定名额** | 核对入队者等待分布 |
| 服务计时层 | 跟踪后同窗连续计时，空档补记 | 每天预留 30 行 | 以实际记录条数为准 | 估计服务时长分布 |

11:40 先记各窗口已有的等待人数和在服状态，再从 11:40–11:45 开始计数；末格为 12:55–13:00。三天分别从 11:40、11:45、11:50 开始跟踪。13:00 停止纳入新到达者，已选中的顾客继续记到服务开始及结束；若无法继续观察，注明截止时刻和当时状态。

统计四分钟超时率时以入队者为分母。看队后未入队的人数另计。计数优先于跟踪，漏记须注明原因。已于 11:40 前入队的人只计入初始队列。

## 排班比较（A 主）

从现有合成计数表截取 11:40–13:00，三天共 813 次潜在到达、798 次入队。旧基准班表在这 80 分钟内累计 280 窗口·分钟，旧候选班表累计 300。正式比较须先按实测基准确定预算，在相同初始队列和相同窗内预算下重评，并单列 12:40–13:00 的减窗影响。原两小时模拟的 400 对 400 窗口·分钟、平均等待 5.39 对 1.13 分钟等数字保留为历史对照。[分时段分析](report/03_模型求解与方案比较.md#section-5-4)

## 队列组织（B 副）

在正式时段内，选择能提供同类服务的窗口，统一开窗数、期初状态和队长口径后比较等待与空间需求。原两小时演示及其适用条件见[队列组织对照](report/03_模型求解与方案比较.md#sec-pooling)。

## 复现原两小时演示

以下命令对应原 11:10–13:10 的 24 格模型，使用 WSL Ubuntu 24.04 中 `Mathmatics` 的共享虚拟环境。完整流程会重建论文，编译 PDF 需要 XeLaTeX。

```bash
cd /mnt/d/Mathmatics/Probability
/mnt/d/Mathmatics/.venv/bin/python -m pip install -r requirements.txt  # 仅在缺少依赖时运行
/mnt/d/Mathmatics/.venv/bin/python code/run_all.py
```

复用已有计算结果，重新生成插图、LaTeX 源和论文 PDF。

```bash
/mnt/d/Mathmatics/.venv/bin/python code/make_paper.py
```

单独查看已有结果中的关键数值。

```bash
/mnt/d/Mathmatics/.venv/bin/python code/verify_numbers.py
```

也可以通过 `/mnt/d/Mathmatics/.venv/bin/python code/pipeline.py --from-cache` 从已有的第三阶段缓存继续计算。

Markdown 原稿和分册中的代码附录沿用报告原版命令和路径。本节命令适用于整理后的项目。

## 数据说明（重要）

现场使用三张中文空表：[计数层](data/templates/01_计数层_三天.csv)、[跟踪层](data/templates/02_跟踪层_三天.csv)和[服务计时层](data/templates/03_服务计时层_三天.csv)。正式计数格按 11:40 起点编号 1–16；与旧表对照时，对应旧编号 7–22。

`data/raw/` 保存 11:10–13:10 的合成演示记录。正式现场记录应另行保存，按[附录 A](report/06_现场采集模板与补充结果.md#section-a)核对日期、时刻和缺失原因。现行估计程序预设 24 格，模拟默认从空队列开始。使用 16 格数据估计新结果前，需同步调整时间基准、期初队列以及工时约束。

## 目录结构

```
code/run_all.py          一键复现
code/make_paper.py       出图 + LaTeX + 编译
code/verify_numbers.py   读取结果并显示关键数值
code/schema.py           字段字典、校验、合成数据生成（单人三层）
code/estimate.py         到达强度 / 服务分布 / 分格二项 logit 放弃行为
code/analytics.py        M/M/c、Erlang C、全概率/全期望、分层方差、M/G/c 近似
code/simulate.py         离散事件模拟器（各自排队/共用一队/混合道，共用随机数）
code/optimize.py         排班优化（块模型 + 拉格朗日 + 全模拟复核 + 预算前沿）
code/check_sim.py        模拟器核对（M/D/1、M/D/c、M/M/c、Little 定律）
code/pipeline.py         主流程与分阶段缓存
code/cache.py            结果缓存的读写
code/figures.py          全部插图
code/paper_tpl.py        论文 LaTeX 模板
code/paper_build.py      论文构建器
code/paths.py            项目路径
data/templates/         现场采集空表
data/raw/               分析输入
data/clean/             校验后的数据
results/                数值结果与缓存
archive/                本地归档，Git 忽略
figures/                论文插图
paper/                  LaTeX 源、PDF 和完整 Markdown 原稿
report/                 七个 Markdown 分册及总目录
```

## 复现性

- 随机种子固定（数据 42，模拟主种子 20261119），重复运行结果一致（浮点末位除外）。
- 方案比较采用共用随机数（同一 replication 下所有方案看到同一批到达与服务样本）。
- 全部图表仅用 matplotlib 生成，无外部数据依赖。
