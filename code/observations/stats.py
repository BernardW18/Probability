"""从三张输入表分别统计分时客流、队长、个人跟踪和无日期的分窗计时。"""
from collections import Counter
from statistics import mean, median, pvariance

import matplotlib as mpl
import numpy as np
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.figure import Figure
from matplotlib.font_manager import FontProperties, findfont

from observations import data as field

STATS = field.RESULTS / "stats"
FIGURES = field.ROOT / "figures"
LIMIT = 240
SLOTS = range(1, (field.END - field.START) // field.STEP + 1)
ALL = "三天合并"
FLOWS = ("arrivals", "joins", "leaves", "gap")


def references(rows):
    return " ".join(str(r["source_row"]) for r in rows)


def track_stats(rows):
    """跟踪缺测时只保留样本数 0，不能把等待或超时例数填成 0。"""
    out = dict(track_n=len(rows), track_rows=references(rows))
    for w in field.WINDOWS:
        out["track_" + w] = sum(r["window"] == w for r in rows)
    for k in "WST":
        values = [r[k] for r in rows]
        out[k + "_mean_s"] = mean(values) if values else None
        out[k + "_median_s"] = median(values) if values else None
        out[k + "_gt240"] = sum(v > LIMIT for v in values) if values else None
    out["crossings"] = sum(r["W"] <= LIMIT < r["T"] for r in rows) if rows else None
    return out


def slot_of(seconds):
    if not field.START <= seconds < field.END:
        raise ValueError("跟踪实际入队时刻超出 11:30–13:00")
    return 1 + (seconds - field.START) // field.STEP


def slot_stats(counts, tracks, denominator):
    for i in SLOTS:
        rows = [r for r in counts if r["slot"] == i]
        observed = [r for r in tracks if slot_of(r["joined_s"]) == i]
        flow = {k: sum(r[k] for r in rows) for k in FLOWS}
        queues = {"q_" + w: mean(r["q_" + w] for r in rows) for w in (*field.WINDOWS, "total")}
        yield dict(slot=i, start=rows[0]["start"], end=rows[0]["end"], count_rows=references(rows),
                   n_days=len(rows), **flow, join_weight=flow["joins"]/denominator, **queues,
                   **track_stats(observed))


def peaks(slots, key):
    high = max(r[key] for r in slots)
    return [r for r in slots if r[key] == high]


def queue_stats(day, slots):
    """保留全部并列峰。退峰以最后一个峰值格之后首次回落到峰值一半或以下为记号。"""
    for w in (*field.WINDOWS, "total"):
        key = "q_" + w
        top = peaks(slots, key)
        last = top[-1]
        half = next((r for r in slots if r["slot"] > last["slot"] and 2*r[key] <= last[key]), None)
        yield dict(day=day, window=w, dish=field.WINDOWS.get(w, "四窗合计"),
                   n_snapshots=sum(r["n_days"] for r in slots),
                   q_first=slots[0][key], q_mean=mean(r[key] for r in slots), q_peak=last[key],
                   peak_slots=" ".join(str(r["slot"]) for r in top),
                   peak_starts=" ".join(r["start"] for r in top),
                   half_slot=half["slot"] if half else None, half_start=half["start"] if half else None,
                   q_at_half=half[key] if half else None,
                   half_lag_min=(half["slot"]-last["slot"])*field.STEP//60 if half else None,
                   q_last=slots[-1][key])


def service_stats(services):
    """按 90 条记录等概率抽一条的经验分布，全方差各项均使用分母 n。"""
    by_window, distribution = [], []
    values = [r["S"] for r in services]
    mu = mean(values)
    for w, dish in field.WINDOWS.items():
        rows = [r for r in services if r["window"] == w]
        seconds = [r["S"] for r in rows]
        n = len(rows)
        avg = mean(seconds)
        var = pvariance(seconds)
        quantiles = {f"p{p}_s": float(np.percentile(seconds, p, method="linear")) for p in (10, 25, 50, 75, 90)}
        by_window.append(dict(window=w, dish=dish, n=n, sample_share=n/len(values),
                              sum_s=sum(seconds), sum_squares_s2=sum(s*s for s in seconds),
                              mean_s=avg, min_s=min(seconds), **quantiles, max_s=max(seconds),
                              var_s2=var, within_s2=n/len(values)*var, between_s2=n/len(values)*(avg-mu)**2))
        cumulative = 0
        for s, freq in sorted(Counter(seconds).items()):
            cumulative += freq
            distribution.append(dict(window=w, S_s=s, count=freq, cdf=cumulative/n,
                                     service_rows=references([r for r in rows if r["S"] == s])))
    decomp = dict(n=len(values), mean_s=mu, variance_s2=pvariance(values),
                  within_s2=sum(r["within_s2"] for r in by_window),
                  between_s2=sum(r["between_s2"] for r in by_window))
    return by_window, distribution, decomp


def analyze(counts, tracks, services):
    total = sum(r["joins"] for r in counts)
    daily_slots, daily, queues = [], [], []
    for day in (*field.DAYS, ALL):
        rows = [r for r in counts if day == ALL or r["day"] == day]
        seen = [r for r in tracks if day == ALL or r["day"] == day]
        block = list(slot_stats(rows, seen, total))
        if day != ALL:
            daily_slots.extend(dict(day=day, **r) for r in block)
        else:
            slots = block
        queues.extend(queue_stats(day, block))
        top = peaks(block, "joins")
        daily.append(dict(day=day, **{k: sum(r[k] for r in rows) for k in FLOWS},
                          join_peak=top[0]["joins"], peak_starts=" ".join(r["start"] for r in top),
                          **track_stats(seen)))
    groups = [dict(group="all", value=ALL, **track_stats(tracks))]
    for key in ("day", "window", "target"):
        for value in sorted({r[key] for r in tracks}):
            rows = [r for r in tracks if r[key] == value]
            groups.append(dict(group=key, value=value, **track_stats(rows)))
    by_window, distribution, decomp = service_stats(services)
    tables = dict(daily_slots=daily_slots, slots=slots, daily=daily, queues=queues,
                  tracking=groups, service=by_window, service_distribution=distribution)
    missing = [r for r in slots if not r["track_n"]]
    uncovered = sum(r["joins"] for r in missing)
    summary = dict(joins=total, tracks=len(tracks), slots=len(slots),
                   slots_without_tracks=[r["slot"] for r in missing],
                   joins_in_untracked_slots=uncovered, weight_in_untracked_slots=uncovered/total,
                   service=decomp)
    return tables, summary


# 统一纸面字号和边距。PNG 用无界面后端渲染，所有数值均来自本次读入的原表。
INK, MUTED, GRID = "#15354C", "#40586A", "#D4E1E5"
TEAL, BLUE, RUST, GOLD = "#167A78", "#265B88", "#AE411E", "#F2AF50"


def canvas(height, note):
    fig = Figure(figsize=(8.2, height), dpi=300)
    FigureCanvasAgg(fig)
    fig.text(.5, .055/height, note, ha="center", va="bottom", fontsize=9.5, color=MUTED)
    return fig


def axes(fig, box, grid="y"):
    ax = fig.add_axes(box)
    ax.spines[:].set_visible(False)
    ax.tick_params(length=0, pad=5)
    ax.set_axisbelow(True)
    if grid:
        ax.grid(axis=grid, color=GRID, linewidth=.7)
    return ax


def clock_ticks(ax, slots):
    ax.set_xticks(range(0, len(slots), 2), [r["start"] for r in slots[::2]])
    ax.set_xlim(-.5, len(slots)-.5)
    ax.set_xlabel("五分钟格的起始时刻", labelpad=5)


def congestion(slots):
    fig = canvas(4.5, "食堂人数数据  ·  三天各 18 格。快照只计尚未开始点单者，格内时刻未核实，取餐队人数未记。")
    x = np.arange(len(slots))
    for key, bottom, title, color, ticks in (
            ("joins", .605, "入队人次（三天合计）", TEAL, [0, 40, 80, 120]),
            ("q_total", .205, "四窗点单队总长（三日平均，人）", BLUE, [0, 10, 20, 30, 40])):
        ax = axes(fig, [.08, bottom, .902, .305])
        ax.set_title(title, loc="left", fontsize=12, pad=7)
        ax.set_yticks(ticks)
        ax.set_ylim(0, ticks[-1]*1.15)
        values = [r[key] for r in slots]
        top = peaks(slots, key)[0]
        i = top["slot"]-1
        clock_ticks(ax, slots)
        if key == "joins":
            bars = ax.bar(x, values, color=color, width=.72)
            bars[i].set_color(RUST)
            ax.set_xlabel("")
            ax.tick_params(labelbottom=False)
            unit = "人次"
        else:
            ax.plot(x, values, color=color, linewidth=2.1, marker="o", markersize=5)
            ax.scatter(i, values[i], s=58, facecolor=RUST, edgecolor="white", zorder=3)
            unit = "人"
        ax.annotate(f"{top['start']}–{top['end']}   {top[key]:g} {unit}",
                    xy=(i, top[key]), xytext=(0, 6), textcoords="offset points",
                    ha="center", va="bottom", color=RUST, fontsize=11.5)
    return fig


def heatmap(slots):
    fig = canvas(2.9, "食堂人数数据  ·  每格取三天同窗快照的均值。只计尚未开始点单者，格内时刻未核实，取餐队人数未记。")
    ax = axes(fig, [.144, .31, .846, .535], grid=None)
    matrix = np.array([[r["q_"+w] for r in slots] for w in field.WINDOWS])
    palette = LinearSegmentedColormap.from_list(
        "queue", [(0, "#F0F7F7"), (.52, "#75BFB8"), (.60, "#167570"), (1, "#123753")])
    ax.imshow(matrix, cmap=palette, vmin=0, vmax=matrix.max(), aspect="auto", interpolation="none")
    ax.set_title("各窗口点单队长（三日平均，人）", loc="left", pad=9, fontsize=12)
    ax.set_yticks(range(len(matrix)), [f"{w}  {dish}" for w, dish in field.WINDOWS.items()])
    clock_ticks(ax, slots)
    ax.vlines(np.arange(.5, len(slots)-1), -.5, len(matrix)-.5, color="white", linewidth=1.1)
    ax.hlines(np.arange(.5, len(matrix)-1), -.5, len(slots)-.5, color="white", linewidth=1.1)
    for (y, x), v in np.ndenumerate(matrix):
        label = f"{v:.1f}".removesuffix(".0")
        ax.text(x, y, label, ha="center", va="center",
                color="white" if v >= .58*matrix.max() else INK, fontsize=10.3)
    return fig


def service_intervals(rows):
    fig = canvas(3.35, "服务时间数据  ·  90 条计时，批次日期未知。历时包含制作与等餐，无法单独识别取餐排队或员工操作时长。")
    ax = axes(fig, [.204, .26, .655, .59], "x")
    ax.set_xlim(0, 240)
    ax.set_xticks(range(0, 241, 30))
    ax.set_xlabel("开始点单至取餐的历时（秒）", labelpad=5)
    ax.set_yticks(range(len(rows)), [f"{r['window']}  {r['dish']}（{r['n']} 条）" for r in rows])
    ax.set_ylim(len(rows)-.5, -.5)
    ax.text(.5, 1.07, "细线表示最短至最长历时，粗线表示中间 50%，白点表示中位数",
            transform=ax.transAxes, ha="center", fontsize=10.8)
    ax.text(1.105, 1.07, "均值（秒）", transform=ax.transAxes, ha="center", fontsize=10.8)
    for y, r in enumerate(rows):
        ax.hlines(y, r["min_s"], r["max_s"], color=INK, linewidth=1.5)
        ax.vlines([r["min_s"], r["max_s"]], y-.09, y+.09, color=INK, linewidth=1.4)
        ax.hlines(y, r["p25_s"], r["p75_s"], color=TEAL, linewidth=10)
        ax.scatter(r["p50_s"], y, s=38, facecolors="white", edgecolors=INK, zorder=3)
        ax.text(1.105, y, f"{r['mean_s']:.2f}", transform=ax.get_yaxis_transform(),
                va="center", ha="center", color=INK, fontsize=12)
    return fig


def track_comparison(tracks):
    fig = canvas(3.9, "跟踪观察数据  ·  每天 6 人，按目标时刻排列。选人及计时方法未核实，无法分离取餐排队时长。")
    for i, day in enumerate(field.DAYS):
        rows = [r for r in tracks if r["day"] == day]
        ax = axes(fig, [.12+.304*i, .246, .253, .555], "x")
        y = np.arange(len(rows))
        ax.set_title(day, fontsize=12, pad=8)
        ax.set_xlim(0, 870)
        ax.set_xticks([0, LIMIT, 480, 720])
        ax.set_ylim(len(rows)-.5, -.5)
        ax.set_yticks(y, [(r["target"]+"   " if not i else "") + r["window"] for r in rows])
        ax.barh(y, [r["W"] for r in rows], height=.48, color=BLUE, label="点单前等待 W")
        ax.barh(y, [r["S"] for r in rows], left=[r["W"] for r in rows], height=.48,
                color=GOLD, label="点单至取餐 S")
        ax.axvline(LIMIT, color=RUST, linewidth=1.45, linestyle=(0, (3, 2)), label="240 秒")
        for j, r in enumerate(rows):
            if r["W"] <= LIMIT <= r["T"]:
                ax.text(r["T"]+18, j, f"{r['W']} + {r['S']} = {r['T']}", va="center", fontsize=10)
    fig.legend(*ax.get_legend_handles_labels(), loc="upper center", frameon=False, ncol=3,
               bbox_to_anchor=(.5, 1.017), fontsize=11.3, handlelength=1.6)
    fig.text(.5, .115, "从入队起计时（秒）    每条横柱的总长为当事人入队至取餐的总耗时 T", ha="center")
    return fig


def plot_all(tables, tracks, folder):
    family = "WenQuanYi Zen Hei"
    findfont(FontProperties(family=family, weight=500), fallback_to_default=False)
    with mpl.rc_context({"font.family": family, "font.weight": 500, "axes.labelweight": 500,
                         "axes.titleweight": 500, "font.size": 11, "text.color": INK,
                         "axes.labelcolor": INK, "xtick.color": MUTED, "ytick.color": INK}):
        for name, plot, data in (("congestion", congestion, tables["slots"]),
                                 ("queues", heatmap, tables["slots"]),
                                 ("service", service_intervals, tables["service"]),
                                 ("tracking", track_comparison, tracks)):
            fig = plot(data)
            fig.savefig(folder / (name+".png"), dpi=300, facecolor="white")
            fig.clear()


def export_stats(output=STATS, figures=FIGURES):
    counts, tracks, services = field.load_field90()
    tables, summary = analyze(counts, tracks, services)
    output.mkdir(parents=True, exist_ok=True)
    figures.mkdir(parents=True, exist_ok=True)
    for name, rows in tables.items():
        field._csv(output / f"{name}.csv", rows)
    field._json(output / "summary.json", summary)
    plot_all(tables, tracks, figures)
    return summary


if __name__ == "__main__":
    export_stats()
    print(STATS, FIGURES, sep="\n")
