"""第二轮阶段 4。只跑现行规则 S0 的条件诊断。时钟从午夜起算，单位为秒。"""
from bisect import bisect_left, bisect_right
from collections import Counter
from dataclasses import asdict, dataclass
from heapq import heappop, heappush, heapreplace
from itertools import accumulate
from math import isclose
from random import Random
from statistics import mean

import numpy as np

import field90_data as field
from field90_data import DAYS, END, START, STEP, WINDOWS

BASELINE = field.RESULTS / "baseline"
FIGURES = field.ROOT / "figures"
SHARES = (.30, .27, .25, .18)
SEED, GROUPS = 20261218, 200
ALL = "三天合并"


@dataclass(frozen=True)
class Scenario:
    shares: tuple = SHARES
    manual_scale: float = 1.
    prep_scale: float = 1.
    prep_limit: int | None = None
    arrival: str = "uniform"
    delivery: int = 10
    opening_residual: tuple = (0, 0, 0, 0)
    pickup_delay: int = 0

    def __post_init__(self):
        if len(self.shares) != 4 or min(self.shares) < 0 or not isclose(sum(self.shares), 1):
            raise ValueError("选窗比例需非负且和为 1")
        if self.arrival not in ("uniform", "early", "late", "even"):
            raise ValueError("未知的格内到达方式")
        if self.manual_scale <= 0 or self.prep_scale < 0 or self.delivery <= 0 or self.pickup_delay < 0:
            raise ValueError("时间参数超界")
        if len(self.opening_residual) != 4 or any(type(x) is not int or x < 0 for x in self.opening_residual):
            raise ValueError("需提供四窗非负的开场未交付单数")
        if self.prep_limit is not None and (type(self.prep_limit) is not int or
                                            self.prep_limit < max(1, *self.opening_residual)):
            raise ValueError("每窗自主制作位置须能容纳开场在制订单")


@dataclass
class Base:
    rows: dict
    samples: dict
    calibration: dict


def calibrate(counts, tracks, services, *, train_days=DAYS):
    """仅用指定日期推算人工。跟踪记录不用作输入，无日期的计时池各折共用。"""
    train_days = tuple(train_days)
    if not train_days or len(set(train_days)) != len(train_days) or not set(train_days) <= set(DAYS):
        raise ValueError("需指定非空、不重复的观察日")
    if any(r["open_windows"] != 4 for r in counts):
        raise ValueError("需重新核实四窗开放前提")
    rows = {d: [r for r in counts if r["day"] == d] for d in DAYS}
    samples = {w: [(r["source_row"], r["S"]) for r in services if r["window"] == w] for w in WINDOWS}
    calibration = {}
    joins = sum(r["joins"] for d in train_days for r in rows[d] if 5 <= r["slot"] <= 12)
    for w, p in zip(WINDOWS, SHARES, strict=True):
        q5, q13 = (sum(rows[d][j-1]["q_" + w] for d in train_days) for j in (5, 13))
        starts = q5 + joins*p - q13
        raw = len(train_days) * 8 * STEP / starts
        calibration[w] = dict(Q5=q5, Q13=q13, J=joins, p=p, expected_starts=starts,
                              raw_manual_s=raw, manual_s=round(raw))
    return Base(rows, samples, calibration)


@dataclass(frozen=True, slots=True)
class Person:
    id: int
    source: str
    day: str
    window: str
    A: int | None
    slot: int | None
    front: int
    prep: int
    handoff: int
    pickup_delay: int = 0
    service_row: int | None = None


@dataclass(frozen=True)
class DayInput:
    people: tuple[Person, ...]
    start: int = START
    prep_limit: int | None = None

    def end_alignment(self):
        return DayInput(tuple(p for p in self.people if p.A is None or p.A >= START+STEP),
                        START+STEP, self.prep_limit)


def generate_day(base, day, seed, scenario=Scenario(), *, alignment="start"):
    """同组同日固定随机流，策略执行时不再抽样。格末对照保留相同的后 17 格。"""
    if alignment not in ("start", "end"):
        raise ValueError(alignment)
    rng = Random(f"{seed}/{day}")
    cuts = tuple(accumulate(scenario.shares))[:-1]
    names = tuple(WINDOWS)
    rows = base.rows[day]
    people = []
    front = {w: round((c["manual_s"]-scenario.delivery)*scenario.manual_scale)
             for w, c in base.calibration.items()}
    handoff = round(scenario.delivery*scenario.manual_scale)
    if min(*front.values(), handoff) <= 0:
        raise ValueError("前段人工和交付都需至少一秒")

    def add(i, kind, w, a=None, slot=None):
        pool = base.samples[w]
        ref, s = pool[int(rng.random()*len(pool))]
        # 自主等待的代理量固定扣基准人工。缩放人工不改变这项需求。
        lag = max(0, s - base.calibration[w]["manual_s"])
        residual = kind == "residual"
        prep = round(lag * scenario.prep_scale * (0.5 if residual else 1))
        people.append(Person(i, kind, day, w, a, slot, 0 if residual else front[w],
                             prep, handoff, scenario.pickup_delay, ref))

    # 先生成所有新客，再生成开场状态，改变开场积压不改变新客输入。
    i = 0
    for r in rows:
        for j in range(r["joins"]):
            i += 1
            u = rng.random()
            if scenario.arrival == "early":
                u = u*u
            elif scenario.arrival == "late":
                u = 1 - (1-u)**2
            elif scenario.arrival == "even":
                u = (j + .5)/r["joins"]
            a = r["start_s"] + min(STEP-1, int(STEP*u))
            w = names[bisect_right(cuts, rng.random())]
            add(i, "new", w, a, r["slot"])
    k = 0
    for kind in ("opening_q", "residual"):
        for w, n in zip(names, scenario.opening_residual, strict=True):
            for _ in range(rows[0]["q_"+w] if kind == "opening_q" else n):
                k -= 1
                add(k, kind, w)
    inputs = DayInput(tuple(people), START, scenario.prep_limit)
    return inputs.end_alignment() if alignment == "end" else inputs


@dataclass(frozen=True, slots=True)
class Line:
    person: Person
    B: int | None  # 开始点单
    F: int | None  # 前段人工结束
    P: int         # 顾客进入取餐队
    M: int         # 自主制作开始，开场余单取模拟起点
    R: int         # 餐就绪
    C: int         # 开始交付
    H: int         # 拿到餐
    order_conflict: bool
    handoff_conflict: bool

    @property
    def W(self):
        return None if self.person.A is None else self.B - self.person.A

    @property
    def S(self):
        return None if self.B is None else self.H - self.B

    @property
    def T(self):
        return None if self.person.A is None else self.H - self.person.A


def prefer_ready(window, t, previous):
    return "handoff"


def _window(people, w, start, limit, policy):
    """决策时跳至下一次可操作时刻。在制订单按人餐均到位的时刻转为可交付。"""
    orders, pickup = [], []
    machines = [start]*limit if limit else None

    def prepare(p, b, f, conflict):
        base = start if f is None else f
        m = max(base, machines[0]) if machines else base
        r, present = m + p.prep, base + p.pickup_delay
        if machines:
            heapreplace(machines, r)
        heappush(pickup, (max(r, present), p.id, p, b, f, present, m, r, conflict))

    for p in people:
        if p.source == "residual":
            prepare(p, None, None, False)
        else:
            orders.append((start if p.A is None else p.A, p.id, p))
    orders.sort(reverse=True)
    previous, t = None, start
    while orders or pickup:
        next_order = orders[-1][0] if orders else float("inf")
        next_pickup = pickup[0][0] if pickup else float("inf")
        t = max(t, min(next_order, next_pickup))
        conflict = max(next_order, next_pickup) <= t
        if conflict:
            action = policy(w, t, previous)
        else:
            action = "order" if next_order <= t else "handoff"
        if action == "order":
            _, _, p = orders.pop()
            prepare(p, t, t+p.front, conflict)
            t += p.front
        elif action == "handoff":
            _, _, p, b, f, present, m, r, prior = heappop(pickup)
            yield Line(p, b, f, present, m, r, t, t+p.handoff, prior, conflict)
            t += p.handoff
        else:
            raise ValueError("策略只能在冲突时选 order 或 handoff")
        previous = action


def simulate_day(inputs, policy=prefer_ready):
    """按单号输出。传同一个 DayInput 可直接配对；不修改输入。"""
    groups = {w: [] for w in WINDOWS}
    for p in inputs.people:
        groups[p.window].append(p)
    lines = [x for w, people in groups.items()
             for x in _window(people, w, inputs.start, inputs.prep_limit, policy)]
    return tuple(sorted(lines, key=lambda x: x.person.id))


def operations(lines):
    for x in lines:
        if x.B is not None:
            yield x.B, x.F, "order", x.person.id
        yield x.C, x.H, "handoff", x.person.id


def labor(lines, start=START):
    """一日四窗分别核对 13:00 存量、清队人数与人工秒。截点完成的交付归窗内。"""
    rows = {}
    for w in WINDOWS:
        group = [x for x in lines if x.person.window == w]
        kinds = Counter(x.person.source for x in group)
        starts = sum(x.B is not None and x.B < END for x in group)
        handed = sum(x.H <= END for x in group)
        busy = after = peak_busy = 0
        by_action = Counter()
        free = start
        for a, b, action, _ in sorted(operations(group)):
            if not free <= a < b:
                raise ValueError("人工操作时序冲突")
            busy += min(b, END)-min(a, END)
            after += max(b, END)-max(a, END)
            peak_busy += max(0, min(b, START+12*STEP)-max(a, START+4*STEP))
            by_action[action] += b-a
            free = b
        rows[w] = dict(opening_q=kinds["opening_q"], opening_pending=kinds["residual"],
                       joins=kinds["new"], starts_before_end=starts, handed_by_end=handed,
                       q_end=sum(x.B is not None and x.B >= END for x in group),
                       pending_end=sum((x.B is None or x.B < END) and x.H > END for x in group),
                       front_done_by_end=sum(x.F is not None and x.F <= END for x in group),
                       entered_pickup_by_end=sum(x.P <= END for x in group),
                       ready_by_end=sum(x.R <= END for x in group),
                       handoff_starts_before_end=sum(x.C < END for x in group),
                       starts=sum(x.B is not None for x in group), handed=len(group),
                       front_done=sum(x.F is not None for x in group),
                       entered_pickup=len(group), ready=len(group),
                       front_busy_s=by_action["order"], handoff_busy_s=by_action["handoff"],
                       peak_busy_s=peak_busy, busy_s=busy, idle_s=END-start-busy, after_busy_s=after,
                       after_span_s=max(0, free-END),
                       conflicts=sum(x.order_conflict + x.handoff_conflict for x in group))
    return rows


def snapshots(lines, times):
    """取 t 左极限，排除恰在 t 入队的新客，保留到 t 才开始点单者。"""
    q = {}
    for w in WINDOWS:
        group = [x for x in lines if x.person.window == w and x.B is not None]
        joins = sorted(x.person.A for x in group if x.person.A is not None)
        starts = sorted(x.B for x in group)
        q[w] = [len(group)-len(joins)+bisect_left(joins, t)-bisect_left(starts, t) for t in times]
    q["total"] = [sum(row) for row in zip(*q.values(), strict=True)]
    return q


def next_joiners(lines, targets):
    """按四窗合并的实际加入时刻取目标时刻起第一位新客，同秒取最小单号。"""
    arrivals = sorted((x.person.A, x.person.id, x) for x in lines if x.person.source == "new")
    return [arrivals[bisect_left(arrivals, (t,))][2] for t in targets]


def _example(x):
    row = asdict(x.person)
    for key in ("B", "F", "P", "M", "R", "C", "H", "W", "S", "T", "order_conflict", "handoff_conflict"):
        row[key] = getattr(x, key)
    for key in "ABFPMRCH":
        t = row[key]
        row[key+"_clock"] = None if t is None else f"{t//3600:02}:{t//60%60:02}:{t%60:02}"
    return row


def _profile(curve, clocks):
    peak = max(curve)
    at = [i for i, q in enumerate(curve) if q == peak]
    half = next((i for i in range(at[-1]+1, len(curve)) if curve[i]*2 <= peak), None)
    return dict(peak=peak, peak_times=" ".join(clocks[i] for i in at), last_peak_slot=at[-1]+1,
                half_time=clocks[half] if half is not None else None,
                half_slot=half+1 if half is not None else None,
                half_lag_min=(half-at[-1])*5 if half is not None else None, last=curve[-1])


def _queue_tables(base, runs):
    details, errors = [], []
    for alignment, paths in runs.items():
        clocks = [r[alignment] for r in base.rows[DAYS[0]]]
        for day in (*DAYS, ALL):
            days = DAYS if day == ALL else (day,)
            for w in (*WINDOWS, "total"):
                # 先在同组内按天平均，再计算随机区间。合计列先在同一条路径上相加。
                sim = np.mean([[q[w] for q in paths[d]] for d in days], axis=0)
                obs = np.mean([[r["q_"+w] for r in base.rows[d]] for d in days], axis=0)
                expected = sim.mean(axis=0)
                lo, hi = np.quantile(sim, [.05, .95], axis=0)
                bias = expected-obs
                for i, clock in enumerate(clocks):
                    refs = " ".join(str(base.rows[d][i]["source_row"]) for d in days)
                    details.append(dict(alignment=alignment, day=day, window=w, slot=i+1, clock=clock,
                                        count_rows=refs, scored=int(i != 0), observed=obs[i],
                                        sim_mean=expected[i], bias=bias[i], sim_p05=lo[i], sim_p95=hi[i]))
                a, b = _profile(obs, clocks), _profile(expected, clocks)
                half_diff = None if None in (a["half_slot"], b["half_slot"]) else (
                    b["half_slot"]-a["half_slot"])*5
                errors.append(dict(alignment=alignment, day=day, window=w, scored_slots=len(bias)-1,
                                   mean_bias=bias[1:].mean(), mae=abs(bias[1:]).mean(),
                                   rmse=np.sqrt(np.mean(bias[1:]**2)),
                                   peak_bias=b["peak"]-a["peak"],
                                   peak_shift_min=(b["last_peak_slot"]-a["last_peak_slot"])*5,
                                   half_shift_min=half_diff,
                                   **{"obs_"+k: v for k, v in a.items()},
                                   **{"sim_"+k: v for k, v in b.items()}))
    return details, errors


def _targets(tracks, selected):
    rows, summary = [], {}
    for r in tracks:
        path = selected[r["source_row"]]
        row = dict(track_row=r["source_row"], day=r["day"], target=r["target"],
                   obs_window=r["window"], obs_joined=r["joined"],
                   sim_delay_s=mean(x.person.A-r["target_s"] for x in path))
        for w in WINDOWS:
            row["sim_n_"+w] = sum(x.person.window == w for x in path)
        for k in "WT":
            y = np.array([getattr(x, k) for x in path])
            row.update({k+"_obs_s": r[k], k+"_sim_s": y.mean(), k+"_bias_s": y.mean()-r[k],
                        k+"_sim_p05_s": np.quantile(y, .05), k+"_sim_p95_s": np.quantile(y, .95),
                        k+"_sim_gt240": (y > 240).mean()})
        rows.append(row)
    for k in "WT":
        obs = np.array([r[k] for r in tracks])
        sim = np.array([[getattr(x, k) for x in path] for path in selected.values()])
        summary[k] = dict(obs_mean_s=obs.mean(), sim_mean_s=sim.mean(), bias_s=sim.mean()-obs.mean(),
                          obs_gt240_rate=(obs > 240).mean(), sim_gt240_rate=(sim > 240).mean())
    return rows, summary


def _distribution(samples, simulated):
    def stats(values):
        p25, p50, p75, p95 = np.quantile(values, [.25, .5, .75, .95])
        return dict(n=len(values), mean_s=mean(values), min_s=min(values), p25_s=p25,
                    median_s=p50, p75_s=p75, p95_s=p95, max_s=max(values))

    for w in WINDOWS:
        a = stats([s for _, s in samples[w]])
        b = stats(simulated[w])
        yield dict(window=w, service_rows=" ".join(str(i) for i, _ in samples[w]),
                   mean_bias_s=b["mean_s"]-a["mean_s"], **{"obs_"+k: v for k, v in a.items()},
                   **{"sim_"+k: v for k, v in b.items()})


def diagnose(counts, tracks, services, groups=GROUPS, seed=SEED):
    base = calibrate(counts, tracks, services)
    settings = Scenario()
    runs = {a: {d: [] for d in DAYS} for a in ("start", "end")}
    selected = {r["source_row"]: [] for r in tracks}
    simulated = {w: [] for w in WINDOWS}
    balances, example = [], []
    for j in range(groups):
        for day in DAYS:
            inputs = generate_day(base, day, seed+j, settings)
            lines = simulate_day(inputs)
            times = [r["start_s"] for r in base.rows[day]]
            runs["start"][day].append(snapshots(lines, times))
            # 只移动快照解释，复用同一组第 2 格起的输入；开场状态不外推至未知的首格。
            end_inputs = inputs.end_alignment()
            runs["end"][day].append(snapshots(simulate_day(end_inputs), [t+STEP for t in times]))
            for w, values in labor(lines).items():
                balances.append(dict(group=j+1, seed=seed+j, day=day, window=w, **values))
            day_tracks = [r for r in tracks if r["day"] == day]
            targets = next_joiners(lines, [r["target_s"] for r in day_tracks])
            for r, x in zip(day_tracks, targets, strict=True):
                selected[r["source_row"]].append(x)
            for x in lines:
                if x.person.source == "new":
                    simulated[x.person.window].append(x.S)
            if j == 0:
                example.extend(_example(x) for x in sorted(lines, key=lambda x: (x.person.A or 0, x.person.id)))
    details, errors = _queue_tables(base, runs)
    targets, summary = _targets(tracks, selected)
    tables = dict(snapshots=details, queue_errors=errors, targets=targets,
                  service=list(_distribution(base.samples, simulated)), balances=balances,
                  example=example)
    meta = dict(model="field90-S0-v1", groups=groups, seed=seed, days=DAYS,
                random_stream="每组偏移 j 从 0 开始。Random(f'{seed+j}/{day}')，三天为一组。",
                scenario=asdict(settings), calibration=base.calibration, target_summary=summary,
                assumptions=[
                    "每窗一人。人工动作不可抢占，冲突时优先交付已就绪且顾客在场的餐。切换零耗时。",
                    "每格固定原表入队总数，每人首次入队一次，每人一单。格内秒数独立均匀，选窗比例为假设，无换队或退出。",
                    "格首 Q1 初态不打分，无前段操作在途或未交付单。格末对照另从 11:35 的 Q1 起算，复用后 17 格输入。",
                    "三日 11:50–12:30 各窗近似饱和，忽略边界未完成工作净变化，人工秒数取 round(7200/(Q5+729p-Q13))。",
                    "人工固定分为前段和交付。按窗有放回抽取 max(S-人工,0) 作为自主等待代理，可与人工和其他订单重叠。",
                    "前段后即进入取餐队。人餐均到位者按可交付时刻依次领取，同秒按单号。",
                    "取左极限快照，再结算同秒动作和到达后派工。13:00 停止新增，交付完毕为止，收尾另计。",
                    "仅为同批输入的条件诊断。无留日验证，取餐队未测，S 残差可能重复计入既有等待。",
                ])
    return tables, meta


def plot_baseline(rows, path, groups):
    import matplotlib as mpl
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    from matplotlib.font_manager import FontProperties, findfont

    family = "WenQuanYi Zen Hei"
    findfont(FontProperties(family=family, weight=500), fallback_to_default=False)
    ink, blue, rust, muted = "#203546", "#136b82", "#b24b22", "#465e70"
    with mpl.rc_context({"font.family": family, "font.weight": 500, "axes.titleweight": 500,
                         "axes.labelweight": 500,
                         "font.size": 11, "text.color": ink, "axes.labelcolor": ink,
                         "xtick.color": muted, "ytick.color": muted, "axes.unicode_minus": False}):
        fig = Figure(figsize=(10.8, 6.8))
        FigureCanvasAgg(fig)
        ax = fig.add_axes([.078, .46, .88, .415])
        diff = fig.add_axes([.078, .165, .88, .20])
        total = [r for r in rows if r["alignment"] == "start" and r["day"] == ALL and r["window"] == "total"]
        index = np.arange(len(total))
        for key, label, color, marker in (("observed", "实测", blue, "o"),
                                          ("sim_mean", "S0 模拟均值", rust, "s")):
            ax.plot(index, [r[key] for r in total], label=label, color=color, marker=marker,
                    linewidth=2.2, markersize=4.5)
        ax.fill_between(index, [r["sim_p05"] for r in total], [r["sim_p95"] for r in total],
                        color=rust, alpha=.14, linewidth=0, label="模拟组间第 5 至 95 百分位")
        ax.set_ylabel("等待点单人数")
        ax.set_ylim(bottom=0)
        ax.legend(frameon=False, loc="upper right", fontsize=10)
        diff.axhline(0, linewidth=.9, color=muted)
        delta = [r["bias"] for r in total[1:]]
        diff.bar(index[1:], delta, color=[blue if x >= 0 else rust for x in delta], width=.63)
        diff.set_ylabel("偏差（人）")
        diff.set_title("模拟均值减实测值", loc="left", pad=7, fontsize=11)
        for panel in (ax, diff):
            panel.spines[:].set_visible(False)
            panel.set_axisbelow(True)
            panel.grid(axis="y", color="#dbe2e7", linewidth=.7)
            panel.set_xticks(index, [r["clock"] for r in total], fontsize=9)
            panel.set_xlim(-.4, 17.4)
            panel.tick_params(length=0, pad=5)
        ax.tick_params(labelbottom=False)
        fig.text(.078, .93, "四窗合计点单队长  |  三天同格平均", fontsize=16)
        fig.text(.078, .049, f"人数表 54 格与 {groups} 组 S0 条件模拟。按格首取快照，11:30 为输入，不计偏差。"
                 "\n阴影只反映固定条件下的模拟波动。分窗入队比例、人工耗时和制作并行度均未实测，取餐队长未记录。",
                 fontsize=9.5, color=muted, va="center", linespacing=1.55)
        fig.savefig(path, dpi=300, facecolor="white")
        fig.clear()


def export_baseline(output=BASELINE, figures=FIGURES, groups=GROUPS, seed=SEED):
    tables, meta = diagnose(*field.load_field90(), groups=groups, seed=seed)
    output.mkdir(parents=True, exist_ok=True)
    figures.mkdir(parents=True, exist_ok=True)
    for name, rows in tables.items():
        field._csv(output / f"{name}.csv", rows)
    field._json(output / "assumptions.json", meta)
    plot_baseline(tables["snapshots"], figures / "baseline.png", groups)
    return meta


if __name__ == "__main__":
    export_baseline()
    print(BASELINE, FIGURES / "baseline.png", sep="\n")
