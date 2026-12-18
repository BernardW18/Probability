"""11:40 起计秒的排班与排队实验。随机数由外层逐人准备，模拟器本身确定。"""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from math import isclose, isfinite
from typing import NamedTuple

from lunch_config import END, GRID


class Event(NamedTuple):
    id: object
    join: float
    start: float
    end: float
    window: str


@dataclass
class Result:
    events: list[Event]                       # 只列观察期新入队者
    queues: list[dict[str, int]]              # 分窗等待人数，共用队时仅有 pool 一项
    last: dict[str, float | None]             # 末次交付，空窗为 None
    overtime: dict[str, list[tuple[float, float]]]  # 表定时段外仍在服务的互斥区间
    drain: float                              # 13:00 之前的撤窗清队秒
    after_end: float                          # 13:00 之后的服务秒

    @property
    def extra(self):
        return self.drain + self.after_end


def _normalize(schedule, horizon=END):
    """每窗可有若干左闭右开区间，合并相接区间，拒绝重叠。"""
    shifts = {}
    for w, spans in schedule.items():
        line = shifts[w] = []
        for a, b in sorted(spans):
            if not 0 <= a < b <= horizon or (line and a < line[-1][1]):
                raise ValueError(f"{w} 开窗区间重叠或越界 {(a, b)}")
            if line and line[-1][1] == a:
                a = line.pop()[0]
            line.append((a, b))
    return shifts


def budget(schedule):
    """表定窗口秒，按实际开关时刻积分。"""
    return sum(b - a for spans in _normalize(schedule).values() for a, b in spans)


def _profile(shifts):
    """开关时刻及各段可接客窗口，按窗号固定并列顺序。"""
    times = sorted({0} | {t for spans in shifts.values() for span in spans for t in span})
    states = [tuple(w for w in sorted(shifts) if any(a <= t < b for a, b in shifts[w]))
              for t in times]
    return times, states


def validate_a1(baseline, candidate, *, max_staff, available=None,
                min_open=600, max_change=1, transferable=True):
    """检查表定工时、人手、窗口可用性和交接。清队增加的工时另按服务轨迹核算。

    available 指逐窗可开放区间。若未指定，则限于基准中列出的窗口。
    max_change 是同一时刻增开或关闭的窗口数上限，开场和收尾除外。
    """
    base, plan = _normalize(baseline), _normalize(candidate)
    if not transferable:
        raise ValueError("未确认人员和服务可以交接")
    if max_staff < 1 or min_open < 0 or max_change < 0:
        raise ValueError("人手或换班约束非法")
    if not isclose(budget(base), budget(plan), abs_tol=1e-7, rel_tol=0):
        raise ValueError("与当日 S0 不等工时")
    allowed = (_normalize(available) if available is not None
               else {w: [(0, END)] for w in base})
    for w, spans in plan.items():
        for a, b in spans:
            if b - a < min_open:
                raise ValueError(f"{w} 不满足最短开窗时长")
            if not any(s <= a and b <= e for s, e in allowed.get(w, [])):
                raise ValueError(f"{w} 在拟定时间不可用")
    times, states = _profile(plan)
    prev = set()
    for t, state in zip(times, states):
        if t == END:
            break
        if not state or len(state) > max_staff:
            raise ValueError(f"第 {t} 秒无可接客窗口或超过人手上限")
        current = set(state)
        if t and max(len(current - prev), len(prev - current)) > max_change:
            raise ValueError(f"第 {t} 秒换班幅度超限")
        prev = current


def make_a1(schedule, add=("W4", 0, 600), remove=("W3", END - 600, END), **constraints):
    """移动一段工时。不可行时抛出原因，不擅自回退至 S0。"""
    plan = _normalize(schedule)
    w, a, b = remove
    v, s, e = add
    if not (0 <= a < b <= END and 0 <= s < e <= END):
        raise ValueError("移班区间越界")
    if any(x < e and s < y for x, y in plan.get(v, [])):
        raise ValueError(f"增窗段 {v} 已经开放")
    for i, (x, y) in enumerate(plan.get(w, [])):
        if x <= a and b <= y:
            plan[w][i:i+1] = [(l, r) for l, r in ((x, a), (b, y)) if l < r]
            break
    else:
        raise ValueError(f"减窗段 {w} 未全程开放")
    plan.setdefault(v, []).append((s, e))
    plan = _normalize(plan)
    validate_a1(schedule, plan, **constraints)
    return plan


def enumerate_counts(first=None, max_staff=6):
    """旧样例的八个十分钟块，仅检验数量约束，不代表员工可调配。"""
    def extend(prefix, left):
        blocks = 8 - len(prefix)
        if not 2 * blocks <= left <= max_staff * blocks:
            return
        if not blocks:
            yield prefix
            return
        for n in range(2, max_staff + 1):
            if not prefix and first is not None and n != first:
                continue
            if prefix and abs(n - prefix[-1]) > 1:
                continue
            yield from extend(prefix + (n,), left - n)
    return list(extend((), 28))


def _pooled_assignment(shifts, ends, join, horizon, u):
    """队首先选最早能服务的工位，含等待过程中将新开的窗口。"""
    best, choices = float("inf"), []
    for w in sorted(shifts):
        ready = max(join, ends[w][-1]) if ends[w] else join
        for a, b in shifts[w]:
            # 观察期末仍开着的窗口接着清空公共队列。
            if ready < b or b == horizon:
                t = max(ready, a)
                if t < best:
                    best, choices = t, [w]
                elif t == best:
                    choices.append(w)
                break
    if not choices:
        raise ValueError("共用队没有可继续清队的窗口")
    return choices[int(u * len(choices))], best


def run(schedule, initial, customers, snapshots=GRID, pooled=False, *, horizon=END):
    """给定班表、初态和固定顾客列表，运行一日，所有单位均为秒。

    initial[w] = (在服剩余秒或空闲时的 0, 旧队逐人服务秒序列)，未列窗视为空窗。
    customers 每项为 (唯一编号, 入队秒, 服务秒, 选队分位 u ∈ [0,1))。
    分窗时计入在服者选最短队，停接后不转队。共用队初始等待者按窗号拼接。
    同一秒先交付、开关窗和接续旧队，再快照，最后按输入顺序处理同秒新客。
    """
    shifts = _normalize(schedule, horizon)
    for w in initial:
        shifts.setdefault(w, [])
    times, states = _profile(shifts)
    # 各窗交付时刻递增。未交付人数等于总数减去截至入队秒已交付的人数。
    ends = {w: [] for w in shifts}
    starts = {w: [] for w in shifts}
    queues = {"pool": ([], [])} if pooled else {w: ([], []) for w in shifts}
    events = []

    def assign(w, join, start, duration):
        if not (isfinite(duration) and duration > 0):
            raise ValueError("服务时长必须有限且为正")
        starts[w].append(start)
        end = start + duration
        ends[w].append(end)
        if join < start:
            arrived, served = queues["pool" if pooled else w]
            arrived.append(join)
            served.append(start)
        return end

    for w, (remaining, _) in initial.items():
        if not isfinite(remaining) or remaining < 0:
            raise ValueError(f"{w} 初始余时非法")
        if remaining:
            assign(w, 0, 0, remaining)
    for origin in sorted(initial):
        for duration in initial[origin][1]:
            if pooled:
                w, start = _pooled_assignment(shifts, ends, 0, horizon, 0)
            else:
                w, start = origin, ends[origin][-1] if ends[origin] else 0
            assign(w, -1, start, duration)

    seen = set()
    for cid, join, duration, u in sorted(customers, key=lambda row: row[1]):
        if not isfinite(join) or join < 0 or not 0 <= u < 1:
            raise ValueError("入队秒或选队分位非法")
        if join >= horizon:
            continue
        if cid in seen:
            raise ValueError(f"顾客编号重复 {cid}")
        seen.add(cid)
        active = states[bisect_right(times, join) - 1]
        if not active:
            raise ValueError(f"第 {join} 秒入队时没有开放窗口")
        if pooled:
            w, start = _pooled_assignment(shifts, ends, join, horizon, u)
        else:
            shortest, choices = float("inf"), []
            for window in active:
                line = ends[window]
                size = len(line) - bisect_right(line, join)
                if size < shortest:
                    shortest, choices = size, [window]
                elif size == shortest:
                    choices.append(window)
            w = choices[int(u * len(choices))]
            start = max(join, ends[w][-1]) if ends[w] else join
        end = assign(w, join, start, duration)
        events.append(Event(cid, join, start, end, w))

    # 仅统计 join < t < start 的等待者，排除同秒新客、在服者和零等待者。
    counts = [{w: bisect_left(arrived, t) - bisect_right(served, t)
               for w, (arrived, served) in queues.items()} for t in snapshots]
    last = {w: line[-1] if line else None for w, line in ends.items()}
    overtime = {w: [] for w in shifts}
    drain = after_end = 0.0
    for w, spans in shifts.items():
        # 每段停接期间只有原队可能连续清队，重开时截断，避免重复计入表定工时。
        stop = 0
        for reopen, next_stop in [*spans, (horizon, horizon)]:
            if stop < reopen:
                i = bisect_left(starts[w], reopen) - 1
                if i >= 0 and ends[w][i] > stop:
                    finish = min(reopen, ends[w][i])
                    overtime[w].append((stop, finish))
                    drain += finish - stop
            stop = next_stop
        if last[w] is not None and last[w] > horizon:
            overtime[w].append((horizon, last[w]))
            after_end += last[w] - horizon
    return Result(events, counts, last, overtime, drain, after_end)


def mmc_check(seed=20261213, warmup=2000, n=100000):
    """独立长时钟的 M/M/2 数值核对，不向午峰模型套用稳态公式。"""
    from random import Random
    from analytics import mmc

    rng = Random(seed)
    lam, mu, c = 1.2, 1.0, 2  # 每分钟
    theory = mmc(lam, mu, c)
    t = 0
    customers = []
    for i in range(n + warmup):
        t += rng.expovariate(lam / 60)
        customers.append((i, t, rng.expovariate(mu / 60), rng.random()))
    plan = {f"W{i+1}": [(0, t + 1)] for i in range(c)}
    result = run(plan, {}, customers, snapshots=(), pooled=True, horizon=t + 1)
    waits = [e.start - e.join for e in result.events[warmup:]]
    return dict(seed=seed, warmup=warmup, n=n, p_wait=sum(w > 0 for w in waits) / n,
                mean_sec=sum(waits) / n, theory_p_wait=theory["p_wait"],
                theory_mean_sec=60 * theory["mean_w"])
