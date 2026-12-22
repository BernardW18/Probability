# 分时客流、点单队长与个人等待

三天合并后，**11:55–12:00 入队最多，标为 12:05 的四窗点单队长均值最大**。两个五分钟时段都没有新入队者的直接跟踪。现有记录无法判断个人等待、入队至取餐总耗时或取餐队长何时达峰。

[数据来源与字段说明](../../data/README.md) · [计时与人数核对](../audit/README.md) · [复算程序](../../code/observations/stats.py) · [回归测试](../../code/tests/test_stats.py)

## 查表

时段按五分钟区间的起点标记。入队人次为区间内的累计数，队长为快照人数，记录快照的具体时刻未核实。行号含表头，多个行号以空格分隔。

| 文件 | 读法 |
|---|---|
| [daily_slots.csv](daily_slots.csv)、[slots.csv](slots.csv) | 分别按日分时、三天同一时段合并列出流量、队长、跟踪覆盖。`join_weight` 均以 1,118 为分母。`q_*` 为该日快照或三日同一时段均值。`track_W1` 至 `track_W4` 仅为各窗跟踪数。`count_rows` 与 `track_rows` 分指人数表、跟踪表 |
| [daily.csv](daily.csv)、[queues.csv](queues.csv) | 每日及三日合并的流量、入队峰、计时样本和分窗队长。`total` 为四窗相加。`peak_starts` 保留并列峰值，`half_start` 为空表示观察期内未见降至半峰 |
| [tracking.csv](tracking.csv) | 同一批人分别按日、窗口和目标时刻汇总。分组之间有重复，不能跨组求和。`gt240` 为超时例数，`crossings` 为仅全程超时的例数 |
| [service.csv](service.csv)、[service_distribution.csv](service_distribution.csv) | 分窗历时统计、方差分量及每一取值的频数和经验累计概率。`service_rows` 指服务计时表 |
| [summary.json](summary.json) | 无跟踪的时段序号、对应入队人次与权重、90 条计时的总方差及分解 |

## 核对图表

- [入队量与队长](../../figures/congestion.png)按同一时段合并。11:55 组入队共 39 + 40 + 34 = 113 人次，12:05 组的平均队长为 (37 + 42 + 35) / 3 = 38 人。
- [四窗队长](../../figures/queues.png)分别取三日均值。队长首次降至半峰的时刻从最后一个并列峰值之后查找。
- [跟踪记录](../../figures/tracking.png)每行对应同一人，点单等待与点单至取餐历时相加得到全程耗时。18 人仅覆盖 6 个时段，所涉时段共 364 次入队。[第 4 章](../../paper/sections/04_model.tex)给出加权方法和适用范围。
- [附录 B 的分窗计时表](../../paper/sections/B_results.tex)另取 [90 条计时的分窗统计](service.csv)。W4 最短 168 秒，其余三窗最长 96 秒。四分位数按排序后第 1 + (n − 1)p 个位置线性插值。按各窗样本量加权，窗内与窗间方差分别为 110.99 和 3,359.12 秒²，分母均按经验分布计算。

[复算与测试](../../README.md) · [文件校验值](../manifest.json)
