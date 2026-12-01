# 食堂午高峰排队：观测、建模与窗口排班（A 主 + B 副，单人采集）

《概率论》课程实践 · 题目一（校园公共服务）
主方向 **A 窗口排班**，副方向 **B 队列组织**；不做 C 错峰。

课程选题与论文要求见 [课程说明](probability_course_projects.pdf)。

## 交付内容

| 位置 | 内容 |
|---|---|
| `paper/main.pdf` | **完整论文（可直接提交）**：84 页，含推导、表格、14 张图、参考文献、**单人采集模板**、代码附录 |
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

## 单人采集方案（3 天 × 2 小时）

| 层 | 频率 | 每天量 | 3 天合计 | 用途 |
|---|---|---|---|---|
| 计数层 | 每 5 分钟一格 | 24 格 | **72 格** | 估 λ(t)、队伍长度 |
| 跟踪层 | 每 15 分钟 1 人 | 8 人 | **23 人次** | 验证模型重现 |
| 服务计时层 | 跟踪后顺手记 4 条 + 空档补记 | 约 40 条 | **120 条** | 估服务时长分布 |

现场节奏：整点做“各窗口等待人数快照”，随后 5 分钟用正字记到达/入队/离开；
每 15 分钟插入一次跟踪；**计数永远优先于跟踪**，数不过来就放弃这次跟踪并备注。

主指标由“全部到达者 + 服务分布”模拟得到（等效样本约 1000 人次），
跟踪样本只用于验证；因此单人采集不影响结论方向，只影响观测值的区间宽度。

## 关键结论（A 主）

- 现行：平均等待 **5.39 分钟**，超时（>4 分钟）风险 **58.9%**，期望短缺 **2.47 分钟**。
- 排班优化（同 400 窗口·分钟）：平均等待 **1.13 分钟**，超时风险 **4.7%**，
  期望短缺 **0.06 分钟**，`P90` 从 9.49 降到 2.81 分钟。
- 7 种稳健性设定下方向不变（改进倍数 1.06–16.6）。

## 关键结论（B 副）

- 现行排班下共用一队：等待 5.39 → 4.80 分钟，但放弃率 1.58% → 2.34%，
  排队空间峰值 11.2 → 39.8 人；单独推 B 性价比不高。
- **在 A 之后推 B**：等待 1.09 → 0.85 分钟（再降 22.7%），超时风险 4.3% → 1.7%，
  排队空间 4.9 → 14.2 人。结论：A 先把系统拉出过载区，B 的池化收益才兑现。

## 一键复现

在 WSL Ubuntu 24.04 中，进入项目目录并使用 `Mathmatics` 的共享虚拟环境。编译 PDF 需要 XeLaTeX。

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

`data/templates/` 的三份空白表供现场填写。[计数层](data/templates/01_计数层_三天.csv)每天预留 18 个五分钟时段（11:30–13:00），[跟踪层](data/templates/02_跟踪层_三天.csv)每天预留 6 条，[服务计时层](data/templates/03_服务计时层_三天.csv)每天预留 30 条。按上文的两小时采集方案使用时，需要补齐时段和记录行。

`data/raw/` 是按论文第 2 章字段口径生成的**合成演示记录**（生成器见
`code/schema.py` 的 `GroundTruth` / `generate_raw_data`），用于跑通全流程、
演示参数不确定性的传播。换成真实数据的步骤：

1. 按附录 A 采集，再根据 `code/schema.py` 的 `FIELDS` 将记录转换为三张流程输入表，核对时段编号与时间基准；
2. 覆盖 `data/raw/arrivals.csv`、`tracking.csv`、`service.csv`；
3. 用上面的共享环境重跑 `code/run_all.py`，更新论文的数字、表格与图；
4. 若数据校验失败，流程会报出 `code/schema.py` 中 `validate` 返回的问题。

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
