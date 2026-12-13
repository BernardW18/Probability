"""用同一时钟绘制入队、队长及 S0 留日核验。"""
from collections import defaultdict

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.ticker import MaxNLocator

from lunch_config import END, GRID, STEP, clock, seconds
from lunch_stats import read_csv

INK, DIM, TEAL, RUST = "#142F47", "#455F72", "#00796F", "#AC431E"
DAYS = ("#7889A4", "#B86630", "#438B90")
SCALE = LinearSegmentedColormap.from_list("queue", ["#F0F6F6", "#95CFC4", "#17665F"])
STYLE = {
    "font.family": "WenQuanYi Zen Hei", "font.size": 10, "text.color": INK,
    "font.weight": 500, "axes.titleweight": 500, "axes.labelweight": 500,
    "axes.labelcolor": INK, "axes.edgecolor": "#B9C8CE", "axes.axisbelow": True,
    "xtick.color": DIM, "ytick.color": DIM, "xtick.major.size": 0, "ytick.major.size": 0,
    "axes.spines.top": False, "axes.spines.right": False, "axes.spines.left": False,
    "legend.frameon": False, "legend.fontsize": 9.5, "legend.handlelength": 2.0,
    "legend.columnspacing": 1.3, "legend.handletextpad": .4, "axes.unicode_minus": False,
}


def _time(t):
    return clock(t)[:5]


def _axis(ax, top, unit):
    # 各图的格首、终点和下方分窗表的数字中心对齐。
    ax.set_xlim(-STEP / 2, END + STEP / 2)
    ax.set_ylim(0, max(1, top) * 1.12)
    ax.set_xticks(GRID[::2], [_time(t) for t in GRID[::2]])
    ax.set_ylabel(unit, labelpad=7)
    ax.yaxis.set_major_locator(MaxNLocator(nbins=4, min_n_ticks=2, integer=True))
    ax.grid(axis="y", linewidth=.75, color="#DCE5EA")
    ax.tick_params(pad=4)


def _header(f, title, source, dates):
    f.text(.045, .975, title, va="top", fontsize=15)
    f.text(.96, .967, f"{source}   /   {dates}", va="top", ha="right", color=DIM, fontsize=10)


def _finish(f, path, note):
    f.text(.045, .018, note, va="bottom", fontsize=10, color=DIM)
    f.savefig(path, dpi=300, facecolor="white")
    plt.close(f)


def _mean(values):
    good = [x for x in values if x is not None]
    return np.mean(good) if good else np.nan


def _capacity(days, ax):
    """三日开放窗数取均值后换算为人/分钟。保留半格换班和同时开停。"""
    mu = np.mean([s for day in days for _, _, s in day.services])
    events = defaultdict(set)
    shifts = [(a, b) for d in days for spans in d.schedule.values() for a, b in spans]
    for a, b in shifts:
        if 0 < a < END:
            events[a].add("开")
        if 0 < b < END:
            events[b].add("停")
    times = [0, *sorted(events), END]
    cap = [sum(a <= t < b for a, b in shifts) * 60 / (len(days) * mu) for t in times[:-1]]
    ax.stairs(cap, times, baseline=None, color=RUST, lw=2, label="名义容量", zorder=3)
    for kind, marker, name in [("开", "^", "开窗"), ("停", "v", "停接")]:
        selected = [i for i, t in enumerate(times[:-1]) if kind in events.get(t, ())]
        if selected:
            ax.plot([times[i] for i in selected],
                    [max(cap[i-1:i+1]) if kind == "开" else min(cap[i-1:i+1]) for i in selected],
                    ls="", marker=marker, ms=7, color=RUST, label=name, zorder=4)
    return max(cap)


def _window_table(ax, days, windows):
    # 每扇窗口只对有记录的日期取平均。停接后若仍有等待者，保留实际人数。
    cells, labels = np.full((len(windows), len(GRID)), np.nan), {}
    for i, w in enumerate(windows):
        for j, t in enumerate(GRID):
            v = _mean(d.queues[j].get(w) for d in days)
            open_any = any(a <= t < b for d in days for a, b in d.schedule.get(w, ()))
            if np.isnan(v):
                labels[i, j] = "—"
            elif not open_any and not v and t < END:
                labels[i, j] = "停"
            else:
                cells[i, j] = v
                labels[i, j] = f"{v:.1f}"
    top = max(1., np.max(cells, where=np.isfinite(cells), initial=0.))
    ax.pcolormesh(np.arange(-STEP/2, END + STEP, STEP), np.arange(len(windows)+1),
                  cells, cmap=SCALE, edgecolors="white", linewidth=.9, vmin=0, vmax=top)
    for (i, j), label in labels.items():
        ax.text(GRID[j], i+.5, label, ha="center", va="center", fontsize=10,
                color="white" if cells[i, j] > .78*top else INK)
    ax.set_yticks(np.arange(len(windows))+.5, windows)
    ax.invert_yaxis()
    ax.set_xticks(GRID[::2], [_time(t) for t in GRID[::2]])
    ax.spines["bottom"].set_visible(False)
    ax.set_title("分窗平均等待人数（人）", loc="left", fontsize=10.5, pad=5)


def _congestion(days, out, fig, synthetic):
    windows = sorted({w for d in days for w in d.schedule})
    slots = read_csv(out / "baseline_by_slot.csv")
    rate = np.array([float(r["rate"]) for r in slots])
    queues = [[sum(q.values()) if None not in q.values() else None for q in d.queues] for d in days]
    avg = np.array([_mean(row) for row in zip(*queues)])
    f, (a, b, c) = plt.subplots(3, 1, figsize=(9.4, 6.7 + len(windows)*.24),
                                gridspec_kw=dict(height_ratios=[2, 2, len(windows)*.24],
                                                 left=.094, right=.973, top=.862, bottom=.105, hspace=.58))
    label = "合成记录" if synthetic else "现场记录"
    _header(f, "午市入队强度与等待人数", label, "、".join(d.date for d in days))
    peak = int(np.argmax(rate))
    colors = ["#8ABDB4"] * len(rate)
    colors[peak] = TEAL
    a.bar(GRID[:-1], rate, width=STEP, align="edge", color=colors, edgecolor="white", lw=.9,
          label="入队强度")
    cap = _capacity(days, a)
    _axis(a, max(cap, max(rate)), "人/分钟")
    a.set_title(f"入队高峰   {_time(GRID[peak])}–{_time(GRID[peak+1])}   {rate[peak]:.2f} 人/分钟",
                fontsize=11.5, loc="left", pad=11)
    a.legend(loc="lower right", ncols=4, bbox_to_anchor=(1., 1.025), borderaxespad=0)
    for i, (d, counts) in enumerate(zip(days, queues)):
        b.plot(GRID, counts, color=DAYS[i % len(DAYS)], lw=1.2, ls=("--", ":", "-.")[i % 3],
               marker=("o", "^", "s")[i % 3], ms=3.4, label=d.date[5:])
    b.plot(GRID, avg, color=INK, lw=2.35, marker="o", ms=4, label="各日均值")
    top = max((x for row in queues for x in row if x is not None), default=1)
    _axis(b, top, "等待人数（人）")
    if np.isfinite(avg).any():
        peak = int(np.nanargmax(avg))
        b.set_title(f"平均队长峰值   {_time(GRID[peak])}   {avg[peak]:.1f} 人",
                    fontsize=11.5, loc="left", pad=11)
        b.scatter([GRID[peak]], [avg[peak]], zorder=5, s=62, fc="white", ec=INK, lw=1.8)
    b.legend(loc="lower right", ncols=4, bbox_to_anchor=(1., 1.025), borderaxespad=0)
    _window_table(c, days, windows)
    note = ("合成队长取格首及其后 90、180 秒的逐窗中位数，停接窗不显示原队。"
            if synthetic else "队长取格首快照，13:00 单列收尾。均值按各时刻有效记录计算。")
    _finish(f, fig / "congestion.png", f"队长不含在服者。“停”表示未接客，“—”表示缺测。\n{note}")


def _validation(days, out, fig, synthetic):
    path = out / "validation_curves.csv"
    if len(days) < 2 or not path.is_file():
        return
    by_day = defaultdict(dict)
    for r in read_csv(path):
        by_day[r["date"]][seconds(r["time"])] = r
    curves = {}
    for d in days:
        rows = by_day.get(d.date)
        if not rows:
            continue
        curves[d.date] = np.array([[float(rows.get(t, {}).get(k) or "nan") for t in GRID]
                                   for k in ("observed", "median", "q025", "q975")])
    if not curves:
        return
    source = "合成" if synthetic else "现场"
    f, axes = plt.subplots(len(curves), 1, figsize=(9.4, 1.75+2.15*len(curves)), squeeze=False)
    f.subplots_adjust(left=.094, right=.973, top=1-.98/f.get_figheight(), bottom=.72/f.get_figheight(),
                      hspace=.66)
    _header(f, "现行排班 S0 的留日核验", f"{source}记录与模拟", "固定各格入队人数")
    top = max(np.nanmax(x) for x in curves.values())
    for ax, (date, (obs, med, lo, hi)) in zip(axes[:, 0], curves.items()):
        _axis(ax, top, "等待人数（人）")
        ax.fill_between(GRID, lo, hi, color="#C6E6E1", label="模拟 2.5%–97.5% 分位区间")
        ax.plot(GRID, med, lw=1.9, color=TEAL, ls="--", label="模拟中位数")
        ax.plot(GRID, obs, lw=1.9, color=INK, marker="o", ms=4.5, label=f"{source}记录")
        gap = np.abs(obs - med)[1:-1]
        mae = (f"平均绝对误差 {np.nanmean(gap):.1f} 人" if np.isfinite(gap).any()
               else "无可对照快照")
        ax.set_title(f"{date}     {mae}", fontsize=11.2, loc="left", pad=7)
    axes[0, 0].legend(loc="lower right", bbox_to_anchor=(1., 1.015), ncols=3, borderaxespad=0)
    note = ("开场取合成快照近似值，按旧表规则汇总模拟队长。"
            if synthetic else "开场由当日记录给定。")
    _finish(f, fig / "validation.png",
            f"{note}误差仅使用 11:45–12:55 有记录的时刻。\n"
            "带状区域表示给定各格人数、开场状态和其他日期服务样本后的模拟波动。")


def plot(days, out, fig, synthetic):
    """在分析结果生成后调用。单日数据或无可用训练样本时只绘制拥堵图。"""
    fig.mkdir(parents=True, exist_ok=True)
    with plt.rc_context(STYLE):
        _congestion(days, out, fig, synthetic)
        _validation(days, out, fig, synthetic)
