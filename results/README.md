# 现场研究结果

[返回项目与复算说明](../README.md) · [配对试算主表](policy/summary.csv) · [数据来源](../docs/00_来源与口径.md) · [复算程序](../code/run_field90.py)

| 问题 | 说明 | 直接查表 |
|---|---|---|
| 原表有哪些疑点 | [导入汇总](quality.json) | [原行与原因](issues.csv) |
| 等待和全程如何分解，人数能否对上 | [计时与守恒](audit/README.md) | [逐人耗时](audit/track_times.csv) · [点单人数下界](audit/bounds.csv) |
| 何时入队最多，哪一窗排得最长 | [实测统计](stats/README.md) | [分时](stats/slots.csv) · [分窗](stats/queues.csv) · [跟踪覆盖](stats/tracking.csv) |
| 现行规则能否重现队伍 | [基准诊断](baseline/README.md) | [偏差](baseline/queue_errors.csv) · [跟踪对照](baseline/targets.csv) |
| 模型能否解释退峰，留出一天表现如何 | [容量与留日检验](validation/README.md) | [区间核对](validation/capacity.csv) · [逐日评分](validation/scores.csv) · [超时分解](validation/decomposition.csv) |
| 改变处理次序会影响谁 | [配对试算](policy/README.md) | [主表与敏感性](policy/summary.csv) · [逐组顾客](policy/pairs.csv) · [用工](policy/work.csv) |

前三项来自现场记录。后三项含条件模拟，参数假设与适用范围见各自说明。[导入清单](import_manifest.json)连接原始值与清洗表，[运行清单](manifest.json)记录程序版本、输入和计算产物。
