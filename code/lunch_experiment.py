"""固定逐格需求，先留日核验 S0，再对锁定班表做配对比较。"""
from bisect import bisect_left
from statistics import mean

import numpy as np

from lunch_config import END, GRID, STEP, clock, seconds
from lunch_sim import make_a1, run
from lunch_stats import capacity, write_csv

SCENARIOS = ("base", "fast", "slow", "short", "long", "cluster", "heldout")
DEMO_RULE = dict(add=["W4", "11:40", "11:50"], remove=["W3", "12:50", "13:00"],
                 max_staff=4, min_open=600, max_change=1, transferable=True, split="12:05",
                 available={f"W{i}": [["11:40", "13:00"]] for i in range(1, 5)})


def plans(days, rule, out):
    def shift(key):
        window, start, end = rule[key]
        return window, seconds(start), seconds(end)

    add, remove = shift("add"), shift("remove")
    available = {w: [(seconds(a), seconds(b)) for a, b in spans]
                 for w, spans in rule["available"].items()}
    if not 0 <= remove[1] < remove[2] <= END:
        raise ValueError("减窗段须在研究时段内")
    schedules, reasons, rows = [], [], []
    for d in days:
        limits = {k: rule[k] for k in ("max_staff", "min_open", "max_change", "transferable")}
        if type(limits["transferable"]) is not bool:
            raise ValueError("transferable 需要布尔值")
        try:
            if d.date in rule.get("exceptions", {}):
                raise ValueError("当日例外 " + rule["exceptions"][d.date])
            candidate = make_a1(d.schedule, add, remove, available=available, **limits)
            reason = ""
        except ValueError as exc:
            reason = str(exc)
            candidate = d.schedule
            print(f"{d.date} A1 不可行，保留 S0。{reason}")
        reasons.append(reason)
        schedules.append(candidate)
        for name, schedule in [("S0", d.schedule), ("A1" if not reason else "retain_S0", candidate)]:
            for w, periods in schedule.items():
                for a, b in periods:
                    rows.append(dict(date=d.date, policy=name, window=w, start=clock(a), end=clock(b),
                                     min=(b-a)/60, daily_budget=capacity(schedule),
                                     feasible=not reason, exception=reason,
                                     staff_extra_observed_min=(d.staff_extra/60 if name == "S0"
                                     and getattr(d, "staff_extra", None) is not None else None)))
    write_csv(out / "schedules.csv", rows)
    return schedules, np.array([not r for r in reasons]), remove[1:]


def draws(d, sample, seed, reps, scenario="base"):
    """每人固定分位数与选队数。改服务速度时，实测开场余时保持不变。"""
    rng = np.random.default_rng([seed, int(d.date.replace("-", ""))])
    n = sum(d.counts)
    scale = {"fast": .9, "slow": 1.1}.get(scenario, 1.)
    residual = {"short": 15, "long": 60}.get(scenario, 30)
    durations = np.sort(sample) * scale
    offsets = np.repeat(GRID[:-1], d.counts)
    available = {}
    for w, (_, rem, age) in d.initial.items():
        if rem is None and age is not None:
            available[w] = durations[durations > age] - age
    for _ in range(reps):
        initial = {}
        for w, (q, rem, age) in sorted(d.initial.items()):
            p = rng.random()
            if rem is None:
                values = available.get(w, ())
                rem = float(values[int(p * len(values))]) if len(values) else residual
            initial[w] = (rem, durations[(rng.random(q) * len(sample)).astype(int)].tolist())
        u, p, tie = rng.random((3, n))
        if scenario == "cluster":
            # 各人独立以 1/2 的概率集中到本格头两分钟。
            u = np.where(u < .5, .8*u, 2*u-1)
        times = np.sort(offsets + STEP * u)
        service = durations[(p * len(sample)).astype(int)]
        yield initial, list(zip(range(1, n+1), times.tolist(), service.tolist(), tie.tolist()))


def observed_queue(d, sim, synthetic):
    if not synthetic:
        return [sum(q.values()) for q in sim.queues]
    # 与旧生成器相同，逐窗取三次中位数，已停接的队在旧记录中不可见。
    totals = []
    for i, t in enumerate(GRID[:-1]):
        triples = sim.queues[i*3:i*3+3]
        totals.append(sum(sorted(q[w] for q in triples)[1] for w, spans in d.schedule.items()
                          if any(a <= t < b for a, b in spans)))
    return totals + [sum(sim.queues[-1].values())]


def validate(days, reps, seed, out, synthetic):
    times = [a + delta for a in GRID[:-1] for delta in (0, 90, 180)] + [END] if synthetic else GRID
    rows, curves, checks = [], [], []
    for d in days:
        sample = [s for other in days if other.date != d.date for _, _, s in other.services]
        if not sample:
            rows.append(dict(date=d.date, status="无独立训练日"))
            continue
        qs, picked, all_wait = [], [], []
        tracks = [t for t in d.tracks if t["start"] is not None]
        # 比较同一批有完整等待的目标。另记每个目标在模拟中的实际命中次数。
        matched = [[] for _ in tracks]
        for initial, customers in draws(d, sample, seed, reps):
            sim = run(d.schedule, initial, customers, snapshots=times)
            qs.append(observed_queue(d, sim, synthetic))
            joins = [e.join for e in sim.events]
            all_wait.extend((e.start-e.join)/60 for e in sim.events)
            for t, values in zip(tracks, matched):
                target = t["target"]
                j = bisect_left(joins, target)
                stop = END if synthetic else min(target+120, (target//STEP+1)*STEP)
                if j < len(joins) and joins[j] < stop:
                    e = sim.events[j]
                    values.append((e.start-e.join)/60)
        lo, med, hi = np.quantile(qs, (.025, .5, .975), axis=0)
        obs = np.array([sum(q.values()) if None not in q.values() else np.nan for q in d.queues])
        for i, t in enumerate(GRID):
            curves.append(dict(date=d.date, time=clock(t), observed=obs[i] if np.isfinite(obs[i]) else None,
                               q025=lo[i], median=med[i], q975=hi[i], in_error=0 < i < 16 and np.isfinite(obs[i])))
        valid = np.where(np.isfinite(obs[1:-1]))[0] + 1
        row = dict(date=d.date, training_n=len(sample), status="ok" if len(valid) else "无核验快照",
                   snapshots=len(valid), observed_end=obs[-1] if np.isfinite(obs[-1]) else None, sim_end=med[-1])
        if len(valid):
            err = med[valid] - obs[valid]
            x, y = valid[np.argmax(obs[valid])], valid[np.argmax(med[valid])]
            row.update(mae=np.abs(err).mean(), bias=err.mean(), peak_diff=med[y]-obs[x],
                       peak_obs=obs[x], peak_sim=med[y], time_diff_min=(y-x)*5,
                       peak_obs_time=clock(GRID[x]), peak_sim_time=clock(GRID[y]))
        observed = []
        for t, vals in zip(tracks, matched):
            wait = (t["start"] - t["join"])/60
            checks.append(dict(date=d.date, target=clock(t["target"]), observed_min=wait,
                               hits=len(vals), reps=reps, sim_min=mean(vals) if vals else None,
                               sim_risk=np.mean(np.array(vals) > 4) if vals else None))
            if vals:
                observed.append(wait)
                picked.append(mean(vals))
        known = [int(t["timeout"]) for t in d.tracks if t["timeout"] is not None]
        row.update(known_n=len(known), known_risk=mean(known) if known else None,
                   complete=len(tracks), matched=len(picked), observed_min=mean(observed) if observed else None,
                   picked_min=mean(picked) if picked else None, all_min=mean(all_wait) if all_wait else None,
                   observed_risk=np.mean(np.array(observed)>4) if observed else None,
                   picked_risk=mean(float(np.mean(np.array(v)>4)) for v in matched if v) if picked else None,
                   all_risk=np.mean(np.array(all_wait)>4) if all_wait else None)
        rows.append(row)
    write_csv(out / "validation_by_day.csv", rows)
    if curves:
        write_csv(out / "validation_curves.csv", curves)
    if checks:
        write_csv(out / "target_check.csv", checks)
    return curves


def summary_row(meta, metric, pair):
    s0, a1 = pair
    delta = s0 - a1
    lo, hi = np.quantile(delta, (.025, .975))
    return dict(**meta, metric=metric, S0=s0.mean(), A1=a1.mean(), diff=delta.mean(),
                q025=lo, q975=hi, mcse=delta.std(ddof=1) / np.sqrt(len(delta)) if len(delta)>1 else None,
                reps=len(delta))


def summarize(totals, labor, meta):
    """先在一次重复中合并顾客，随后按重复汇总。无减窗入队者时保留空值。"""
    for group, by_group in zip(("full", "cut"), totals):
        n = by_group[0, :, 0]
        if not np.array_equal(n, by_group[1, :, 0]):
            raise ValueError("配对人数不一致")
        valid = n > 0
        labels = dict(**meta, group=group, n=n.mean(), n_min=n.min(), n_max=n.max())
        for k, metric in enumerate(("wait_min", "risk_pct", "excess_min"), 1):
            if valid.any():
                yield summary_row(labels, metric, by_group[:, valid, k] / n[valid])
            else:
                yield dict(**labels, metric=metric, reps=0)
    for k, metric in enumerate(("scheduled", "drain", "after_end", "extra")):
        yield summary_row(dict(**meta, group="labor"), metric, labor[:, :, k])


def compare(days, candidates, doable, cut, reps, seed, out):
    """数组维度为日期、时段、方案、重复、损失项。减窗人群只纳入实际执行调整的日期。"""
    rows, events, trace, rep_rows, backlog, by_slot = [], [], [], [], [], []
    for scenario in SCENARIOS:
        train = [[s for donor in days if scenario != "heldout" or donor.date != d.date
                  for _, _, s in donor.services] for d in days]
        if not all(train) or (scenario in ("short", "long") and
                              all(r is not None for d in days for _, r, _ in d.initial.values())):
            continue
        thresholds = [4, 3, 5, 6] if scenario == "base" else [4]
        losses = np.zeros((len(thresholds), len(days), 2, 2, reps, 4))
        labor = np.zeros((len(days), 2, reps, 4))
        at_cut = np.zeros((len(days), 2, reps))
        per_slot = np.zeros((2, 16, 3))
        for i, (d, alt) in enumerate(zip(days, candidates)):
            slots = np.repeat(np.arange(16), d.counts)
            for r, (initial, people) in enumerate(draws(d, train[i], seed, reps, scenario)):
                record = scenario == "base" and r == 0
                for j, schedule in enumerate((d.schedule, alt)):
                    sim = run(schedule, initial, people, snapshots=(*GRID, cut[0]) if record else (cut[0],))
                    at_cut[i, j, r] = sum(sim.queues[-1].values())
                    labor[i, j, r] = [capacity(schedule), sim.drain/60, sim.after_end/60, sim.extra/60]
                    w = np.array([e.start-e.join for e in sim.events])
                    if scenario == "base":
                        for h, values in enumerate((w/60, 100.*(w>240), np.maximum(w-240, 0)/60)):
                            per_slot[j, :, h] += np.bincount(slots, weights=values, minlength=16)
                    joins = np.array([e.join for e in sim.events])
                    sub = w[(joins >= cut[0]) & (joins < cut[1]) & doable[i]]
                    for g, waits in enumerate((w, sub)):
                        for k, tau in enumerate(thresholds):
                            over = waits - tau * 60
                            losses[k, i, g, j, r] = [len(waits), waits.sum()/60,
                                                      100*np.count_nonzero(over > 0), over.clip(min=0).sum()/60]
                    if record:
                        tag = dict(date=d.date, policy="S0" if j == 0 else "A1" if doable[i] else "retain_S0")
                        events.extend(dict(**tag, id=e.id, window=e.window, join_s=e.join, start_s=e.start,
                                           end_s=e.end, tie_u=people[e.id-1][-1]) for e in sim.events)
                        trace.extend(dict(**tag, time=clock(t), **q) for t, q in zip(GRID, sim.queues))
                        if not j:
                            write_csv(out / f"initial_{d.date}.csv",
                                      (dict(window=w, residual_s=rem, waiting_s=str(q))
                                       for w, (rem, q) in initial.items()))
        if scenario == "base":
            for i, t in enumerate(GRID[:-1]):
                n = sum(d.counts[i] for d in days)
                for h, metric in enumerate(("wait_min", "risk_pct", "excess_min")):
                    s0, a1 = per_slot[:, i, h] / (n * reps) if n else (None, None)
                    by_slot.append(dict(time=clock(t), n=n, metric=metric, S0=s0, A1=a1,
                                        diff=s0-a1 if n else None))
        for d, pair in zip(days, at_cut):
            backlog.append(summary_row(dict(scenario=scenario, date=d.date, time=clock(cut[0])),
                                       "waiting", pair))
        if doable.any():
            backlog.append(summary_row(dict(scenario=scenario, date="eligible", time=clock(cut[0])),
                                       "waiting", at_cut[doable].mean(axis=0)))
        for k, tau in enumerate(thresholds):
            for i, d in enumerate(days):
                rows.extend(summarize(losses[k, i], labor[i], dict(scenario=scenario, tau=tau, date=d.date,
                                      usable=int(doable[i]))))
            merged = losses[k].sum(axis=0)
            rows.extend(summarize(merged, labor.sum(axis=0), dict(scenario=scenario, tau=tau,
                                  date="all", usable=int(doable.sum()))))
            if 0 < doable.sum() < len(days):
                rows.extend(summarize(losses[k, doable].sum(axis=0), labor[doable].sum(axis=0),
                            dict(scenario=scenario, tau=tau, date="eligible", usable=int(doable.sum()))))
            if scenario == "base" and tau == 4:
                for r in range(reps):
                    for g, group in enumerate(("full", "cut")):
                        n, waits, pct, excess = merged[g, :, r, :].T
                        rep_rows.append(dict(rep=r+1, group=group, n=int(n[0]), over_S0=int(pct[0]/100),
                                             over_A1=int(pct[1]/100), diff_pp=(pct[0]-pct[1])/n[0] if n[0] else None,
                                             wait_sum_S0=waits[0], wait_sum_A1=waits[1],
                                             excess_sum_S0=excess[0], excess_sum_A1=excess[1]))
    write_csv(out / "comparison.csv", rows)
    write_csv(out / "comparison_by_slot.csv", by_slot)
    write_csv(out / "queue_at_cut.csv", backlog)
    write_csv(out / "paired_runs.csv", rep_rows)
    if events:
        write_csv(out / "example_events.csv", events)
    write_csv(out / "example_queues.csv", trace)
    return rows
