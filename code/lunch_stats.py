"""输入适配、分层描述及工时核算。旧记录仅通过 synthetic_days 进入。"""
import csv
from collections import Counter
from itertools import combinations
from statistics import mean, stdev

from scipy.stats import chi2

from lunch_config import END, GRID, OLD_PLAN, RAW, STEP, clock, seconds, slot
from lunch_data import Day


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path, rows):
    rows = list(rows)
    if not rows:
        raise ValueError(f"无可写记录 {path}")
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
        writer.writeheader()
        writer.writerows(rows)


def synthetic_days():
    """保留旧表的小数秒。时钟只用于归格、同窗重叠和跟踪定位。"""
    def cut(name, key):
        return [r for r in read_csv(RAW / (name + ".csv")) if slot(seconds(r[key]))]

    counts = cut("arrivals", "slot_start")
    tracked = cut("tracking", "arrive")
    timed = cut("service", "clock_start")
    schedule = [r for r in read_csv(OLD_PLAN) if slot(seconds(r["t_start"]))]
    if [seconds(r["t_start"]) for r in schedule] != list(GRID[:-1]):
        raise ValueError("旧班表缺格或顺序错误")
    windows = [f"W{i}" for i in range(1, 5)]
    shifts = {w: [] for w in windows}
    for a, r in zip(GRID, schedule):
        for w in windows[:int(r["baseline"])]:
            intervals = shifts[w]
            if intervals and intervals[-1][1] == a:
                a0, _ = intervals.pop()
            else:
                a0 = a
            intervals.append((a0, a + STEP))
    days = []
    for index, date in enumerate(sorted({r["date"] for r in counts}), 1):
        rows = [r for r in counts if r["date"] == date]
        if [seconds(r["slot_start"]) for r in rows] != list(GRID[:-1]) or any(
                r["n_window_est"] != s["baseline"] for r, s in zip(rows, schedule)):
            raise ValueError(f"{date} 合成格或基准班表不一致")
        queues = [{w: int(r["q_" + w.lower()]) for w in windows} for r in rows]
        # 旧切片没有精确开场状态。三扇有积压的窗口假设正在忙，余时未知。
        initial = {w: (q, None if q else 0, None) for w, q in queues[0].items()}
        tracks = []
        for r in tracked:
            if r["date"] == date:
                t, wait = seconds(r["arrive"]), float(r["wait_sec"])
                tracks.append(dict(target=t // STEP * STEP, join=t, start=t + wait,
                                   end=t + wait + float(r["service_sec"]), window=r["window"],
                                   status="完成", timeout=wait > 240, id=r["seq"]))
        samples = [(r["window"], seconds(r["clock_start"]), float(r["service_sec"]))
                   for r in timed if r["date"] == date]
        days.append(Day(date=date, index=index, counts=[int(r["n_join"]) for r in rows],
                        schedule=shifts, queues=queues + [dict.fromkeys(windows)], initial=initial,
                        services=samples, tracks=tracks))

    def overlap(a, b):
        return (a["date"] == b["date"] and a["window"] == b["window"]
                and a["clock_start"] < b["clock_end"] and b["clock_start"] < a["clock_end"])

    audit = dict(slots=len(counts), arrivals=sum(int(r["n_arrive"]) for r in counts),
                 joined=sum(sum(d.counts) for d in days), balked=sum(int(r["n_leave"]) for r in counts),
                 tracked=len(tracked), samples=len(timed), service_s=mean(float(r["service_sec"]) for r in timed),
                 overlaps=sum(overlap(a, b) for a, b in combinations(timed, 2)),
                 s0_min=5 * sum(int(r["baseline"]) for r in schedule),
                 old_s3_min=5 * sum(int(r["proposed"]) for r in schedule))
    return days, audit


def capacity(schedule, a=0, b=END):
    """窗口·分钟，保留非整格换班。"""
    return sum(max(0, min(y, b) - max(x, a)) for spans in schedule.values()
               for x, y in spans) / 60


def rate(counts):
    valid = [x for x in counts if x is not None]
    n, exposure = sum(valid), len(valid) * STEP / 60
    if not exposure:
        return dict(n=None, minutes=0, rate=None, low=None, high=None)
    return dict(n=n, minutes=exposure, rate=n / exposure,
                low=chi2.ppf(.025, 2 * n) / (2 * exposure) if n else 0.,
                high=chi2.ppf(.975, 2 * (n + 1)) / (2 * exposure))


def strata(days, width=4):
    """完整样本点估计和删失界限分列。无人入样的正权重层不作重归一。"""
    total = sum(sum(d.counts) for d in days)
    rows = []
    for i in range(0, 16, width):
        a, b = i * STEP, (i + width) * STEP
        n = sum(sum(d.counts[i:i+width]) for d in days)
        tracks = [t for d in days for t in d.tracks if a <= t["target"] < b]
        selected = [t for t in tracks if t["join"] is not None]
        group = [t for t in selected if t["status"] != "中途离队"]
        waits = [(t["start"] - t["join"]) / 60 for t in group if t["start"] is not None]
        known = [t["timeout"] for t in group if t["timeout"] is not None]
        m, hits = len(group), sum(known)
        on_time = len(known) - hits
        picked = len(selected)
        rows.append(dict(start=clock(a), end=clock(b), n=n, weight=n / total if total else None,
                         planned=len(tracks), selected=len(selected), abandoned=len(selected) - m,
                         complete=len(waits), known=len(known), over=hits,
                         served_4_low=on_time/picked if picked else None,
                         served_4_high=(on_time+m-len(known))/picked if picked else None,
                         low=hits/m if m else 0., high=(hits + m - len(known))/m if m else 1.,
                         risk=hits/m if m and len(known) == m else None,
                         wait=mean(waits) if m and len(waits) == m else None,
                         excess=mean(max(0., w - 4) for w in waits) if m and len(waits) == m else None,
                         waits_min=" / ".join(f"{w:.3f}" for w in waits),
                         status=str(dict(Counter(t["status"] for t in tracks)))))
    summary = {}
    for k in ("risk", "wait", "excess", "low", "high"):
        complete = total and all(not r["n"] or r[k] is not None for r in rows)
        if any(r["abandoned"] for r in rows):
            complete = False
        summary[k] = sum(r["weight"] * r[k] for r in rows if r["n"]) if complete else None
    summary["conditional_wait"] = (4 + summary["excess"] / summary["risk"]
                                   if summary["risk"] and summary["excess"] is not None else None)
    return rows, summary


def describe(days, out, split):
    if split not in GRID[1:-1]:
        raise ValueError("工作量分界须在 11:40 与 13:00 之间的五分钟格边界")
    samples = [s for d in days for s in d.services]
    if not samples:
        raise ValueError("缺少可用的完整服务计时")
    mu = mean(s[2] for s in samples)
    stats = []
    for window in ["all"] + sorted({w for d in days for w in d.schedule}):
        for a, b in [(0, END)] + [(t, t + 1200) for t in range(0, END, 1200)]:
            group = [s for w, t, s in samples if (w == window or window == "all") and a <= t < b]
            stats.append(dict(window=window, start=clock(a), end=clock(b), n=len(group),
                              mean_sec=mean(group) if group else None,
                              sd_sec=stdev(group) if len(group) > 1 else None))
    write_csv(out / "service_summary.csv", stats)
    rows, summary = strata(days)
    write_csv(out / "tracking_strata.csv", rows)
    write_csv(out / "weighted.csv", [summary])
    work = []
    for a, b in [(0, split), (split, END), (0, END)]:
        n = sum(sum(d.counts[a//STEP:b//STEP]) for d in days)
        c = mean(capacity(d.schedule, a, b) for d in days)
        effort = n * mu / 60 / len(days)
        work.append(dict(start=clock(a), end=clock(b), n=n, daily_work_min=effort,
                         daily_capacity_min=c, ratio=effort/c if c else None))
    write_csv(out / "workload.csv", work)
    by_slot = []
    for i, a in enumerate(GRID[:-1]):
        totals = [sum(q.values()) for d in days if None not in (q := d.queues[i]).values()]
        by_slot.append(dict(slot=i+1, time=clock(a), **rate([d.counts[i] for d in days]),
                            capacity_per_min=mean(capacity(d.schedule, a, a+STEP) for d in days)
                            * 60 / mu / (STEP / 60), queue_days=len(totals),
                            mean_queue=mean(totals) if totals else None))
    write_csv(out / "baseline_by_slot.csv", by_slot)
    write_csv(out / "observations.csv", (dict(date=d.date, time=clock(t), **q,
              joined=d.counts[i] if i < 16 else None,
              total=sum(q.values()) if None not in q.values() else None)
              for d in days for i, (t, q) in enumerate(zip(GRID, d.queues))))
    return mu
