# 现场记录、分时统计与队长检验

[数据来源与字段说明](../data/README.md) · [复算方法](../README.md) · [导入清单](import_manifest.json) · [运行清单](manifest.json)

| 问题 | 说明与表格 |
|---|---|
| 哪些记录需要回查 | [导入汇总](quality.json) · [原行与原因](issues.csv) |
| 三天的到达、入队和队长怎样变化 | [统计说明](stats/README.md) · [分日分时](stats/daily_slots.csv) · [同一时段合并](stats/slots.csv) · [分窗队长](stats/queues.csv) |
| 哪些时段有个人等待记录 | [跟踪汇总](stats/tracking.csv) · [逐人核对](audit/track_times.csv) |
| 人数与计时能否对上 | [核验说明](audit/README.md) · [逐格核对](audit/slot_balance.csv) |
| 各窗从点单到拿餐用时多久 | [分窗计时](stats/service.csv) · [经验分布](stats/service_distribution.csv) |
| 留出一天估计队长的误差有多大 | [检验说明](validation/README.md) · [逐点结果](validation/points.csv) · [分日评分](validation/scores.csv) |

[入队与队长](../figures/congestion.png) · [四窗队长](../figures/queues.png) · [个人等待](../figures/tracking.png) · [分窗计时](../figures/service.png) · [按日留出检验](../figures/validation.png)

`track_n` 为 0 表示该时段没有跟踪样本。顾客等待和超时例数留空，不能当成无需等待。
