"""复算队友的四窗合计 FIFO 对照。所有时间相对 11:30，单位为秒。"""
import numpy as np

from observations import data as field

OUTPUT = field.RESULTS / "reference"
REPS, SEED = 800, 271828
P, DELAY, BETA = .2, 600, .1
GAIN_EPS_S = 1e-9


def positive_net(net_s):
    """以秒计，理论收支相抵时，时刻相减产生的舍入误差不算获益。"""
    return net_s > GAIN_EPS_S


def fifo(arrivals, initial, opportunities):
    """返回原人序等待、入队顺序时刻和各自用到的机会序号。"""
    order = np.argsort(arrivals, kind="stable")
    times = np.r_[np.zeros(initial), arrivals[order]]
    # 第 i 人至少要晚于上一人一个机会，且机会不能早于本人到访。
    rank = np.arange(len(times))
    first = np.searchsorted(opportunities, times)
    used = np.maximum.accumulate(first - rank) + rank
    if used[-1] >= len(opportunities):
        raise ValueError("收尾点单机会不足")
    waits = np.empty(len(order))
    waits[order] = opportunities[used[initial:]] - arrivals[order]
    return waits, times, used


def stayed_wait(original, times, used, opportunities):
    """每个推迟者单独回到原时刻，其他人不变。格内连续到达，等时概率为零。"""
    # 本人调整后的时刻晚于原时刻，重新插入不会改变原时刻之前的分配。
    before = np.searchsorted(times, original)
    previous = np.r_[-1, used][before]
    slot = np.maximum(previous + 1, np.searchsorted(opportunities, original))
    return opportunities[slot] - original


def lower_bounds(counts, tracks):
    """同队无退出时，跟踪者仍在等待意味着后到者均未点单。仅计完整后续格。"""
    for person in tracks:
        day = [r for r in counts if r["day"] == person["day"]]
        later = 0
        for row in day:
            if person["joined_s"] < row["start_s"] < person["ordered_s"]:
                if later + 1 > row["q_total"]:
                    yield dict(day=row["day"], track_row=person["source_row"],
                               snapshot_row=row["source_row"], clock=row["start"],
                               later_joins=later, minimum=later + 1, observed=row["q_total"])
                later += row["joins"]


def compare(counts, tracks, reps=REPS, seed=SEED):
    rng = np.random.default_rng(seed)
    joins, queues = (np.array([r[key] for r in counts]).reshape(len(field.DAYS), -1)
                     for key in ("joins", "q_total"))
    flow = queues[:, :-1] + joins[:, :-1] - queues[:, 1:]
    cuts = field.STEP * np.arange(1, joins.shape[1])
    predicted = np.zeros_like(flow, dtype=float)
    errors = []
    totals = np.zeros((2, 2))
    moved = group_gain = private_gain = group_positive = private_positive = 0
    tail = np.zeros(reps)
    for d, day in enumerate(field.DAYS):
        capacity = np.delete(flow, d, axis=0).mean(axis=0)
        if min(capacity) <= 0:
            raise ValueError("机会插值要求各格训练日平均流出量为正")
        slots = np.repeat(np.arange(joins.shape[1]), joins[d])
        initial = queues[d, 0]
        extra = max(13, int(np.ceil((len(slots) + initial) / capacity[-1])) + 2)
        cumulative = np.r_[0, np.cumsum(np.r_[capacity, np.repeat(capacity[-1], extra)])]
        clocks = field.STEP * np.arange(len(cumulative))
        observed = [t for t in tracks if t["day"] == day]
        exact = np.array([t["joined_s"] - field.START for t in observed])
        ids = np.searchsorted(slots, exact // field.STEP)
        if len(set(ids)) != len(ids) or not np.array_equal(slots[ids], exact // field.STEP):
            raise ValueError("跟踪核对要求每个跟踪格内有入队者且只跟踪一人")
        tagged = np.zeros(len(ids))
        for r in range(reps):
            a = (slots + rng.random(len(slots))) * field.STEP
            u, _ = rng.random((2, len(slots)))  # 保留原配对实验中用于分散推荐的随机数位置
            opp = np.interp(np.arange(rng.random(), cumulative[-1]), cumulative, clocks)
            w0, t0, used0 = fifo(a, initial, opp)
            predicted[d] += np.searchsorted(t0, cuts) - np.searchsorted(opp[used0], cuts)
            # 单独诊断个人等待，替换格内一人的到访时刻，不增加客流。
            pinned = a.copy()
            pinned[ids] = exact
            tagged += fifo(pinned, initial, opp)[0][ids]
            m = (slots >= 4) & (slots < 9) & (u < P)
            w1, t1, used1 = fifo(a + DELAY * m, initial, opp)
            for line, w in zip(totals, (w0, w1)):
                line += w.sum(), (w > 240).sum()
            group = w0[m] - w1[m]
            private = stayed_wait(a[m], t1, used1, opp) - w1[m]
            moved += len(group)
            group_gain += group.sum()
            private_gain += private.sum()
            group_positive += positive_net(group - BETA * DELAY).sum()
            private_positive += positive_net(private - BETA * DELAY).sum()
            tail[r] += (w1 - w0)[slots >= 16].sum()
        errors.extend(abs(tagged / reps - [t["W"] for t in observed]))

    tail /= joins[:, 16:].sum()
    rows = []
    for i, policy in enumerate(("baseline", "fixed10")):
        wait, risk = totals[i] / (reps * joins.sum())
        rows.append(dict(policy=policy, mean_wait_s=wait, risk_pct=100*risk,
                         moved_per_day=i*moved/(reps*len(field.DAYS)), tail_delta_s=i*tail.mean(),
                         **{name: value/moved if i and moved else None for name, value in (
                             ("group_saving_s", group_gain), ("private_saving_s", private_gain),
                             ("group_positive_pct", 100*group_positive),
                             ("private_positive_pct", 100*private_positive))}))
    checks = dict(seed=seed, reps=reps, p=P, delay_s=DELAY, beta=BETA, joins=int(joins.sum()),
                  eligible=int(joins[:, 4:9].sum()), tail_n=int(joins[:, 16:].sum()),
                  snapshots=int(flow.size), queue_mae=float(abs(predicted/reps - queues[:, 1:]).mean()),
                  tracks=len(errors), tagged_mae_s=float(np.mean(errors)),
                  contradictions=list(lower_bounds(counts, tracks)))
    return rows, checks


if __name__ == "__main__":
    results, summary = compare(*field.load_field90()[:2])
    OUTPUT.mkdir(parents=True, exist_ok=True)
    field._csv(OUTPUT / "comparison.csv", results)
    field._json(OUTPUT / "checks.json", summary)
