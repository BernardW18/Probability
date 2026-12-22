# 现场数据与错峰方案结果

[数据来源与字段说明](../data/README.md) · [复算方法](../README.md) · [导入清单](import_manifest.json) · [运行清单](manifest.json)

| 问题 | 说明与表格 |
|---|---|
| 哪些记录需要回查 | [导入汇总](quality.json) · [原行与原因](issues.csv) |
| 三天的到达、入队和队长怎样变化 | [统计说明](stats/README.md) · [分日分时](stats/daily_slots.csv) · [同一时段合并](stats/slots.csv) · [分窗队长](stats/queues.csv) |
| 哪些时段有个人等待记录 | [跟踪汇总](stats/tracking.csv) · [逐人核对](audit/track_times.csv) |
| 人数与计时能否对上 | [核验说明](audit/README.md) · [逐时段核对](audit/slot_balance.csv) |
| 各窗从点单到拿餐用时多久 | [分窗计时](stats/service.csv) · [经验分布](stats/service_distribution.csv) |
| 留出一天估计队长的误差有多大 | [检验说明](validation/README.md) · [逐点结果](validation/points.csv) · [分日评分](validation/scores.csv) |

## 从估计等待到比较方案

| 研究问题 | 说明与表格 |
|---|---|
| 四个窗口能否合成单队 | [合计 FIFO 对照](reference/README.md) · [跟踪反例与误差](reference/checks.json) |
| 历史队长和现场队长各能解释多少等待 | [分窗检验](window/README.md) · [逐人误差](window/tracks.csv) · [分组评分](window/scores.csv) |
| 同一窗口晚到是否值得 | [个人决策](choice/README.md) · [候选时段](choice/options.csv) · [留出日队长](choice/holdout.csv) |
| 同一批顾客的等待能否由回放还原 | [逐人回放](group/tracks.csv) · [全体与正午对照](group/track_scores.csv) · [先到先点单核查](group/fifo.csv) |
| 参与者和其他人各有什么变化 | [配对回放](group/README.md) · [方案对比](group/policies.csv) · [分时转移与损益](group/slots.csv) · [回放误差](group/replay.csv) |
| 换一天或改变假设后，结论还成立吗 | [筛选条件](screen/README.md) · [训练日](screen/training.csv) · [留出日](screen/holdout.csv) · [逐日敏感性](screen/robustness.csv) · [三日合并的单因素分析](screen/sensitivity.csv) |

三种误差分别针对不同问题。给定开场队长和当天客流，留存递推估计四窗总队长的平均绝对误差为 1.18 人。对同一批 18 人，用历史分窗队长提前估计等待的平均绝对误差为 56.53 秒。用当日快照校准点单机会，按剩余客流等分回放等待的平均绝对误差为 176.98 秒。

按 10% 和 20% 两档响应率分别筛选，留出第 1、2、3 天时，两档依次选出正午推迟 10、15、20 分钟。六次复核中四次达标。将均匀到访改为正午到访偏晚、下一时段偏早，入选方案仅两次达标，固定推迟 5 分钟的正午对照方案由六次达标降至零次。现有模拟尚不足以支持统一引导。

## 主要图表

[入队与队长](../figures/congestion.png) · [四窗队长](../figures/queues.png) · [个人等待](../figures/tracking.png) · [按日留出检验](../figures/validation.png) · [个人收益](../figures/choice.png) · [分时入队量与未移动者等待增量](../figures/spillover.png) · [敏感性分析](../figures/sensitivity.png)

`track_n` 为 0 表示该时段没有跟踪样本。顾客等待和超时例数留空，不能当成无需等待。
