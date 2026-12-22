"""从候选时段、分时回放与单因素比较表绘制第六章三幅图。"""
import csv

import matplotlib as mpl
import numpy as np
from matplotlib.colors import LinearSegmentedColormap, Normalize

from models import group
from observations import data as field
from observations import stats


def read_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def choice(rows):
    cells = {(r["origin"], int(r["delay_min"])): r for r in rows if r["window"] == "W1"}
    origins = sorted({key[0] for key in cells})
    delays = sorted({key[1] for key in cells})
    matrix = np.array([[float(cells[t, d]["net_s"]) if int(cells[t, d]["feasible"])
                        else np.nan for d in delays] for t in origins])
    palette = LinearSegmentedColormap.from_list("gain", [stats.RUST, "#FAFAF7", "#095D5B"])
    palette = palette.with_extremes(bad="#E3E7E9")
    norm = Normalize(vmin=-400, vmax=400)
    # 按底色的相对亮度选择对比度较高的黑字或白字。
    rgb = palette(norm(matrix))[..., :3]
    linear = np.where(rgb <= .04045, rgb / 12.92, ((rgb + .055) / 1.055) ** 2.4)
    luminance = linear @ [.2126, .7152, .0722]
    fig = stats.canvas(3.43, "* 表示原时段或目标时段的队长超出 W1 跟踪样本范围。逾期表示至少一天预计晚于 12:40 取餐。",
                       note_size=10.6)
    fig.text(.5, .104, "● 表示有 W1 跟踪，没有圆点表示无跟踪。行名对应原时段，格内对应目标时段。",
             ha="center", fontsize=10.8, color=stats.MUTED)
    ax = stats.axes(fig, [.155, .195, .835, .612], grid=None)
    ax.imshow(matrix, cmap=palette, aspect="auto", norm=norm, interpolation="nearest")
    ax.xaxis.tick_top()
    ax.set_xticks(range(len(delays)), [str(d) for d in delays])
    ax.set_yticks(range(len(origins)), [t + (" ●" if int(cells[t, 0]["source_n"]) else " \u3000")
                                      for t in origins])
    ax.set_ylabel("原定时刻")
    ax.set_title("推迟时间（分钟）      净收益（秒）= 少等秒数 减去 0.10 × 推迟秒数", pad=6, fontsize=12)
    ax.vlines(np.arange(.5, len(delays)), -.5, len(origins)-.5, color="white", linewidth=1.7)
    ax.hlines(np.arange(.5, len(origins)), -.5, len(delays)-.5, color="white", linewidth=1.7)
    for (i, j), value in np.ndenumerate(matrix):
        row = cells[origins[i], delays[j]]
        color = "black" if luminance[i, j] > .179 else "white"
        label = "逾期" if not np.isfinite(value) else (f"{value:+.0f}" if value else "0")
        if int(row["target_n"]):
            label += " ●"
        if int(row["outside"]):
            label += "*"
        ax.text(j, i, label, ha="center", va="center", fontsize=11.7, color=color)
    return fig


def spillover(rows):
    """入队按实际到访时段计，未移动者的等待差按原时段计。均为三日配对回放。"""
    series = {mode: [] for mode in ("baseline", "concentrated", "spread")}
    for row in rows:
        mode = group.POLICIES[int(row["policy"])].mode
        if row["split"] == "equal" and mode in series:
            series[mode].append(row)
    starts = [r["start"] for r in series["baseline"]]
    for mode, data in series.items():
        if len(data) != group.SIZE or [r["start"] for r in data] != starts:
            raise ValueError(f"分时回放缺失或时间轴不符 {mode}")
    fig = stats.canvas(4.05, "横轴为五分钟时段的起始时刻。等待增量按原定时段分组，相对现状，正值为多等，负值为少等。",
                       note_size=10.7)
    x = np.arange(len(starts))
    top = stats.axes(fig, [.086, .552, .903, .332])
    bottom = stats.axes(fig, [.086, .15, .903, .29])
    ticks = [0, 2, 4, 6, 9, 11, 13, 15, 17]
    for ax, title, bounds, levels in (
            (top, "入队量（三天合计，人次）", (0, 210), [0, 50, 100, 150, 200]),
            (bottom, "未移动者人均等待增量（秒）", (-260, 785), [-240, 0, 240, 480, 720])):
        ax.set_title(title, loc="left", fontsize=12, pad=7)
        ax.set_xticks(ticks, [starts[i] for i in ticks])
        ax.set_xlim(-.5, len(starts)-.5)
        ax.set_ylim(*bounds)
        ax.set_yticks(levels)
        ax.axhline(0, color=stats.MUTED, linewidth=.9)
    top.tick_params(labelbottom=False)
    for i, (mode, label, fill, edge, hatch) in enumerate((
            ("baseline", "现状", "#B8C5CC", "#8297A1", None),
            ("concentrated", "集中", stats.BLUE, stats.BLUE, None),
            ("spread", "分散", "white", stats.RUST, "////"))):
        values = [float(r["adjusted"]) for r in series[mode]]
        style = dict(facecolor=fill, edgecolor=edge, linewidth=.8, hatch=hatch)
        top.bar(x + (i-1)*.275, values, width=.24, label=label, **style)
        if i:
            delta = [float(r["delta_s"]) for r in series[mode]]
            bottom.bar(x + (i-1.5)*.34, delta, width=.3, **style)
    top.legend(loc="lower right", bbox_to_anchor=(1, 1.015), ncol=3, frameon=False,
               borderaxespad=0, handlelength=1.7, columnspacing=1.6)
    return fig


def sensitivity(rows):
    cases = {(float(r["first_1200"]), float(r["first_1205"]), float(r["beta"]), float(r["scale"])): r
             for r in rows if r["mode"] == "fixed" and r["origins"] == "12:00" and int(r["minutes"]) == 5
             and r["split"] == "equal" and float(r["p"]) == .2 and int(r["threshold_s"]) == 240
             and float(r["slope_scale"]) == 1 and float(r["tolerance_s"]) == 12}
    labels = ["基准  50% / 50%", "40% / 60%", "60% / 40%", "成本系数升至 0.20", "点单机会减少 10%"]
    data = [cases[key] for key in ((.5, .5, .1, 1), (.4, .6, .1, 1), (.6, .4, .1, 1),
                                   (.5, .5, .2, 1), (.5, .5, .1, .9))]
    fig = stats.canvas(2.92, "两项概率依次指 12:00、12:05 开始的时段内，未跟踪者在前半段到访的概率。基准成本系数为 0.10。",
                       note_size=10.6)
    y = np.arange(len(data))
    for i, (title, key, bounds, ticks, left, width) in enumerate([
        ("总体超时率降幅（百分点）", "risk_diff_pp", (0, 5.3), [0, 1, 2, 3, 4], .212, .322),
        ("参与者人均加入净收益（秒）", "private_net_s", (-60, 75), [-40, -20, 0, 20, 40, 60], .55, .44),
    ]):
        ax = stats.axes(fig, [left, .232, width, .65], grid="x")
        values = np.array([float(r[key]) for r in data]) * (1 if i else -1)
        ax.set_title(title, fontsize=11.8, pad=7)
        ax.set_xlim(*bounds)
        ax.set_xticks(ticks)
        ax.set_ylim(len(y)-.5, -.5)
        ax.set_yticks(y, labels if i == 0 else [""]*len(y))
        ax.axvline(0, color=stats.MUTED, linewidth=1)
        ax.barh(y, values, height=.52, color=[stats.RUST if v < 0 else
                (stats.TEAL if i else stats.BLUE) for v in values])
        for pos, value in enumerate(values):
            ax.annotate(f"{value:.2f}", (value, pos), textcoords="offset points",
                        xytext=(4 if value >= 0 else -4, 0), va="center",
                        ha="left" if value >= 0 else "right", color=stats.INK, fontsize=11)
    return fig


def export_figures(results=field.RESULTS, figures=stats.FIGURES):
    figures.mkdir(parents=True, exist_ok=True)
    with mpl.rc_context({"font.family": "WenQuanYi Zen Hei", "font.weight": 500,
                         "font.size": 11, "text.color": stats.INK, "axes.titleweight": 500,
                         "axes.unicode_minus": False, "axes.labelweight": 500,
                         "axes.labelcolor": stats.INK, "ytick.color": stats.INK,
                         "xtick.color": stats.MUTED}):
        for draw, source in [(choice, "choice/options.csv"), (spillover, "group/slots.csv"),
                             (sensitivity, "screen/sensitivity.csv")]:
            fig = draw(read_rows(results / source))
            fig.savefig(figures / f"{draw.__name__}.png", dpi=300, facecolor="white")
            fig.clear()


if __name__ == "__main__":
    export_figures()
