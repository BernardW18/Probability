"""四窗条件回放。输入实际总量与快照，配对比较到访安排。"""
from dataclasses import dataclass
from statistics import mean

import numpy as np

from models import choice
from observations import data as field
from models import window as window_model
from models.reference import fifo, positive_net, stayed_wait

OUTPUT = field.RESULTS / "group"
REPS, SEED = 100, 314159
SIZE, STEP = choice.SIZE, field.STEP
CUTS = np.arange(1, SIZE + 1) * STEP
WINDOWS = tuple(field.WINDOWS)


@dataclass(frozen=True)
class Policy:
    mode: str = "fixed"
    minutes: int = 10
    p: float = .2
    sources: tuple = tuple(choice.SOURCES)
    window: str = "all"

    def __post_init__(self):
        if self.mode not in ("baseline", "fixed", "concentrated", "spread", "capped"):
            raise ValueError("未知推荐方式")
        if not 0 <= self.p <= 1 or self.window not in ("all", *WINDOWS):
            raise ValueError("参与概率或窗口不合法")
        if self.minutes not in range(0, 36, 5) or not set(self.sources).issubset(choice.SOURCES):
            raise ValueError("推迟量或来源格越界")


BASE = Policy("baseline", 0, 0)
POLICIES = (BASE, *(Policy("fixed", m) for m in (5, 10, 15, 20)),
            Policy("fixed", 5, sources=(6,)),
            *(Policy(m, 35) for m in ("concentrated", "spread", "capped")))


def allocate(joins, queues, marked, split):
    """给定 18×4 队长、格内跟踪人数，以最大余数法分配每格总入队。"""
    growth = np.diff(queues, axis=0, append=queues[-1:])
    lower = np.maximum(growth, marked)
    remaining = joins - lower.sum(axis=1)
    if min(remaining) < 0 or split not in ("equal", "queue"):
        raise ValueError("分窗下限不可行或分配规则未知")
    weights = queues + 1 if split == "queue" else np.ones_like(queues)
    expected = weights * remaining[:, None] / weights.sum(axis=1, keepdims=True)
    result = lower + np.floor(expected).astype(int)
    # 同余数优先次序逐格轮换，避免总是偏向第一窗。
    for j, extra in enumerate(joins - result.sum(axis=1)):
        order = np.roll(np.arange(len(WINDOWS)), j)
        rank = order[np.argsort(-(expected[j, order] % 1), kind="stable")]
        result[j, rank[:extra]] += 1
    return result


def limits(counts, tracks, window, train_days, slope_scale):
    """新加入 k 人中，最后一人的队前人数为预估队长 + k - 1。"""
    slope = window_model.fit_window(tracks, window, train_days)["slope"] * slope_scale
    q = np.asarray(window_model.clock_queues(counts, window, train_days))
    return np.maximum(0, np.floor(window_model.LIMIT / slope - q + 1)).astype(int)


def prepare(policy, w, slots):
    """预先确定每一来源可达的时段。集中、分散两种方式共享同一组受邀者。"""
    moves = np.zeros((SIZE, 2), dtype=int)
    if policy.mode != "baseline" and policy.window in ("all", w):
        for origin in policy.sources:
            valid = choice.targets(origin, policy.minutes)[1:]
            if policy.mode == "fixed":
                valid = valid[-1:]
            else:
                last = SIZE if policy.mode == "capped" else 12
                valid = [j for j in valid if 9 <= j < last]
            if valid:
                moves[origin] = valid[0], valid[-1] + 1
    ids = np.flatnonzero(moves[slots, 1])
    return ids, moves[slots[ids], 0], moves[slots[ids], 1]


def shift(policy, plan, u, v, quotas):
    """同窗、同人保留格内偏移。限额不足时按随机顺序分配最早可用格。"""
    ids, low, high = plan
    accept = u[ids] < policy.p
    willing = ids[accept]
    lo, hi = low[accept], high[accept]
    if policy.mode == "capped":
        remain = quotas.copy()
        target = np.full(len(willing), -1)
        for i in np.argsort(v[willing]):
            for j in range(lo[i], hi[i]):
                if remain[j]:
                    target[i] = j
                    remain[j] -= 1
                    break
        ok = target >= 0
        return len(willing), willing[ok], target[ok]
    if policy.mode == "spread":
        return len(willing), willing, lo + (v[willing] * (hi - lo)).astype(int)
    return len(willing), willing, lo


def opportunities(flow, scale, size, phase):
    """累计机会均匀分布，强度为零的时段没有机会。末格及收尾沿用最后正值。"""
    tail = flow[flow > 0][-1]
    extra = int(np.ceil(size / (tail * scale))) + 2
    cumulative = np.r_[0, np.cumsum(np.r_[flow, np.full(extra, tail)] * scale)]
    return np.interp(np.arange(phase, cumulative[-1]), cumulative,
                     np.arange(len(cumulative)) * STEP)


def fifo_checks(daily, tagged, arrivals, split):
    """逐人检查仍在等候时的快照。只计入队所在格之后、快照之前的完整时段。"""
    for t in tagged:
        w = t["window"]
        later = 0
        for row, n in zip(daily, arrivals, strict=True):
            if t["joined_s"] < row["start_s"] < t["ordered_s"]:
                q = row["q_" + w]
                yield dict(split=split, day=t["day"], window=w, track_row=t["source_row"],
                           joined=t["joined"], ordered=t["ordered"], snapshot_row=row["source_row"],
                           clock=row["start"], later_joins=later, minimum=later + 1, observed=q,
                           conflict=int(later + 1 > q))
                later += int(n)


def track_scores(rows):
    """同一情景中每人等权。先逐人平均等待再算误差，先逐轮判定超时再算比例。"""
    return dict(n=len(rows), observed_s=mean(t["observed_s"] for t in rows),
                replay_s=mean(t["replay_s"] for t in rows),
                mae_s=mean(abs(t["error_s"]) for t in rows),
                observed_pct=100 * mean(t["late"] for t in rows),
                replay_pct=100 * mean(t["late_reps"] / t["reps"] for t in rows))


def arrival_times(slots, draws, ids, exact, first_half):
    """同一均匀抽样作分段线性逆变换。12:00、12:05 各自前半段内、后半段内均匀。"""
    times = (slots + draws) * STEP
    for j, prob in enumerate(first_half, start=6):
        if prob != .5:
            mask = slots == j
            u = draws[mask]
            offset = np.where(u < prob, u / prob, 1 + (u - prob) / (1 - prob))
            times[mask] = (j + offset / 2) * STEP
    times[ids] = exact
    return times


def evaluate(counts, tracks, policies, *, days=field.DAYS, train_days=None,
             reps=REPS, seed=SEED, split="equal", scale=1., slope_scale=1., beta=.1,
             first_half=(.5, .5), threshold_s=window_model.LIMIT,
             track_rows=None, fifo_rows=None):
    """返回策略、分时影响与分窗诊断。可另传空列表收集现状逐人对照与 FIFO 检验。"""
    if not days or not policies or reps < 2 or not 0 < scale <= 5 or not 0 < slope_scale <= 5:
        raise ValueError("请指定回放日、方案、至少两次重复和有效倍率")
    if not np.isfinite(beta) or beta < 0:
        raise ValueError("延迟成本须有限且非负")
    if len(first_half) != 2 or not all(0 < p < 1 for p in first_half):
        raise ValueError("需给出 12:00、12:05 两个时段的前半段概率，各严格介于 0 与 1 之间")
    if not np.isfinite(threshold_s) or threshold_s <= 0:
        raise ValueError("超时阈值须为正且有限")
    # 逐轮先把观察日和四窗相加，保持同一重复内的配对关系。
    base_late = np.zeros(reps)
    base_wait = np.zeros(reps)
    total = np.zeros((len(policies), reps, 11))
    stay = np.zeros((len(policies), 2, SIZE))
    transfers = np.zeros((len(policies), SIZE, SIZE), dtype=int)
    initial_joins = np.zeros(SIZE, dtype=int)
    diagnostics = []
    demand = 0
    for day in days:
        train = tuple(d for d in field.DAYS if d != day) if train_days is None else train_days
        daily = [r for r in counts if r["day"] == day]
        joins = np.array([r["joins"] for r in daily])
        initial_joins += joins
        queues = np.array([[r["q_" + w] for w in WINDOWS] for r in daily])
        tagged = [[r for r in tracks if r["day"] == day and r["window"] == w] for w in WINDOWS]
        marked = np.zeros_like(queues)
        for i, group in enumerate(tagged):
            for t in group:
                marked[(t["joined_s"] - field.START) // STEP, i] += 1
        arrivals = allocate(joins, queues, marked, split)
        demand += int(joins.sum())
        for i, w in enumerate(WINDOWS):
            rng = np.random.default_rng([seed, field.DAYS.index(day), i])
            n = arrivals[:, i]
            q = queues[:, i]
            flow = n[:-1] - np.diff(q)
            slots = np.repeat(np.arange(SIZE), n)
            # threshold_s 只影响超时计数，不改用 240 秒确定的名额。
            quotas = limits(counts, tracks, w, train, slope_scale)
            plans = [prepare(p, w, slots) for p in policies]
            exact = np.array([r["joined_s"] - field.START for r in tagged[i]], dtype=int)
            ids = np.searchsorted(slots, exact // STEP)
            if len(set(ids)) != len(ids):
                raise ValueError("本回放每窗每格最多一名已知跟踪者")
            snapshots = np.zeros(SIZE - 1)
            estimates = np.zeros(len(ids))
            late_reps = np.zeros(len(ids), dtype=int)
            for r in range(reps):
                a = arrival_times(slots, rng.random(len(slots)), ids, exact, first_half)
                u, v = rng.random((2, len(a)))
                opp = opportunities(flow, scale, len(a) + q[0], rng.random())
                w0, _, used = fifo(a, q[0], opp)
                served = np.searchsorted(opp[used], CUTS)
                snapshots += (q[0] + n.cumsum() - served)[:-1]
                estimates += w0[ids]
                is_late = w0 > threshold_s
                late = is_late.sum()
                if track_rows is not None:
                    late_reps += is_late[ids]
                backlog = len(used) - served[-1]
                base_late[r] += late
                base_wait[r] += w0.sum()
                for k, (p, plan) in enumerate(zip(policies, plans, strict=True)):
                    row = total[k, r]
                    row[0] += len(plan[0])
                    stay[k, 0] += n
                    row[9] += backlog
                    if not len(plan[0]):
                        continue
                    willing, movers, target = shift(p, plan, u, v, quotas)
                    row[1] += willing
                    row[2] += len(movers)
                    if not len(movers):
                        continue
                    delay = STEP * (target - slots[movers])
                    np.add.at(transfers[k], (slots[movers], target), 1)
                    adjusted = a.copy()
                    adjusted[movers] += delay
                    wait, times, used1 = fifo(adjusted, q[0], opp)
                    gain = w0 - wait
                    private = stayed_wait(a[movers], times, used1, opp) - wait[movers]
                    # 各量先累加分子，避免小规模转移的轮次获得过高权重。
                    row[3] += delay.sum()
                    row[4] += gain[movers].sum()
                    row[5] += private.sum()
                    row[6] += positive_net(private - beta * delay).sum()
                    row[7] += gain.sum()
                    row[8] += (wait > threshold_s).sum() - late
                    row[9] += len(used1) - np.searchsorted(opp[used1], SIZE * STEP) - backlog
                    row[10] += positive_net(gain[movers] - beta * delay).sum()
                    gain[movers] = 0
                    stay[k, 0] -= np.bincount(slots[movers], minlength=SIZE)
                    stay[k, 1] -= np.bincount(slots, weights=gain, minlength=SIZE)
            actual = np.array([t["W"] for t in tagged[i]])
            diagnostic = dict(split=split, day=day, window=w, joins=int(n.sum()),
                              queue_mae=np.mean(abs(snapshots / reps - q[1:])),
                              tracked=len(ids), abs_error_sum_s=abs(estimates / reps - actual).sum())
            diagnostics.append(diagnostic)
            if track_rows is not None:
                for t, value, count in zip(tagged[i], estimates / reps, late_reps, strict=True):
                    start = choice.clock((t["joined_s"] - field.START) // STEP)
                    track_rows.append(dict(split=split, day=day, window=w, track_row=t["source_row"],
                                           start=start, joined=t["joined"], ordered=t["ordered"],
                                           observed_s=t["W"], replay_s=float(value),
                                           error_s=float(value - t["W"]), late=int(t["W"] > threshold_s),
                                           late_reps=int(count), reps=reps, replay_pct=100 * count / reps))
            if fifo_rows is not None:
                fifo_rows.extend(fifo_checks(daily, tagged[i], n, split))
    summaries, slots_out = [], []
    for k, p in enumerate(policies):
        z = total[k].mean(axis=0)
        size = z[2]
        qty, delta = stay[k] / reps
        key = dict(split=split, policy=k, mode=p.mode, minutes=p.minutes, p=p.p,
                   window=p.window, origins=" ".join(choice.clock(j) for j in p.sources))
        slot_means = np.divide(delta, qty, out=np.zeros(SIZE), where=qty > 0)
        worst = int(np.argmax(np.where(qty > 0, slot_means, -np.inf)))
        def average(value):
            return float(value / size) if size else None

        row = dict(**key, demand=demand, invited=z[0], willing=z[1], moved=size,
                   moved_day=size / len(days), wait_s=(base_wait.mean() - z[7]) / demand,
                   risk_pct=100 * (base_late.mean() + z[8]) / demand,
                   risk_diff_pp=100 * z[8] / demand,
                   mcse_pp=100 * total[k, :, 8].std(ddof=1) / (np.sqrt(reps) * demand),
                   group_saving_s=average(z[4]), private_saving_s=average(z[5]),
                   delay_s=average(z[3]), group_net_s=average(z[4] - beta*z[3]),
                   private_net_s=average(z[5] - beta*z[3]), positive_pct=average(100*z[6]),
                   group_positive_pct=average(100*z[10]), backlog_day=z[9] / len(days),
                   worst_start=choice.clock(worst), worst_s=slot_means[worst],
                   tail_delta_s=delta[16:].sum() / qty[16:].sum())
        summaries.append(row)
        flows = transfers[k] / reps
        arriving, leaving = flows.sum(axis=0), flows.sum(axis=1)
        for j in range(SIZE):
            slots_out.append(dict(split=split, policy=k, start=choice.clock(j),
                                  original=int(initial_joins[j]), removed=leaving[j],
                                  received=arriving[j], adjusted=qty[j] + arriving[j],
                                  destinations=" ".join(f"{choice.clock(t)}={flows[j, t]}"
                                                        for t in np.flatnonzero(flows[j])),
                                  stay_n=qty[j], delta_s=slot_means[j] if qty[j] else None))
    return summaries, slots_out, diagnostics


if __name__ == "__main__":
    tables = field.load_field90()[:2]
    OUTPUT.mkdir(parents=True, exist_ok=True)
    results, tracks, checks, scores = [], [], [], []
    for split in ("equal", "queue"):
        people = []
        results.append(evaluate(*tables, POLICIES, split=split, track_rows=people, fifo_rows=checks))
        tracks.extend(sorted(people, key=lambda t: t["track_row"]))
        for start in ("all", "12:00"):
            subset = [t for t in people if start == "all" or t["start"] == start]
            scores.append(dict(split=split, start=start, **track_scores(subset)))
    field._csv(OUTPUT / "tracks.csv", tracks)
    field._csv(OUTPUT / "track_scores.csv", scores)
    field._csv(OUTPUT / "fifo.csv", checks)
    for name, blocks in zip(("policies", "slots", "replay"), zip(*results, strict=True), strict=True):
        field._csv(OUTPUT / (name + ".csv"), [row for block in blocks for row in block])
