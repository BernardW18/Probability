"""用个人选择明细和群体敏感性结果重绘论文第六章两图。"""
import csv

import matplotlib as mpl
import numpy as np
from matplotlib.colors import LinearSegmentedColormap, TwoSlopeNorm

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
    palette = LinearSegmentedColormap.from_list("gain", [stats.RUST, "#FAFAF7", stats.TEAL])
    palette.set_bad("#DDE4EA")
    norm = TwoSlopeNorm(0, vmin=-400, vmax=280)
    fig = stats.canvas(3.3, "净收益以秒计。青色表示获益，棕色表示损失，灰格超过取餐时限。* 表示队长超出跟踪范围。")
    ax = stats.axes(fig, [.132, .162, .85, .678], grid=None)
    ax.imshow(matrix, cmap=palette, aspect="auto", norm=norm, interpolation="nearest")
    ax.xaxis.tick_top()
    ax.set_xticks(range(len(delays)), [str(d) for d in delays])
    ax.set_yticks(range(len(origins)), origins)
    ax.set_ylabel("原定时刻")
    ax.set_title("推迟时间（分钟）", pad=6, fontsize=11)
    ax.vlines(np.arange(.5, len(delays)), -.5, len(origins)-.5, color="white", linewidth=1.7)
    ax.hlines(np.arange(.5, len(origins)), -.5, len(delays)-.5, color="white", linewidth=1.7)
    for (i, j), value in np.ndenumerate(matrix):
        if np.isfinite(value):
            tag = "*" if int(cells[origins[i], delays[j]]["outside"]) else ""
            label = f"{value:+.0f}" if value else "0"
            ax.text(j, i, label+tag, ha="center", va="center", fontsize=11,
                    color="white" if abs(norm(value) - .5) > .26 else stats.INK)
    return fig


def sensitivity(rows):
    cases = {(r["split"], float(r["scale"]), float(r["beta"]), float(r["p"])): r
             for r in rows if r["origins"] == "12:00" and int(r["minutes"]) == 5
             and float(r["slope_scale"]) == 1 and float(r["tolerance_s"]) == 12}
    labels = ["基准", "参与率 10%", "参与率 30%", "延迟成本 0.05", "延迟成本 0.20",
              "按队长分配", "点单机会减 10%", "点单机会增 10%"]
    data = [cases[k] for k in [("equal", 1, .1, .2), ("equal", 1, .1, .1),
                               ("equal", 1, .1, .3), ("equal", 1, .05, .2),
                               ("equal", 1, .2, .2), ("queue", 1, .1, .2),
                               ("equal", .9, .1, .2), ("equal", 1.1, .1, .2)]]
    fig = stats.canvas(3.61, "每次只调整一个条件。基准采用剩余客流等分、参与率 20%、单位延迟成本 0.10，每种情景模拟 60 次。")
    y = np.arange(len(data))
    for i, (title, key, bounds, ticks, left, width) in enumerate([
        ("总体超时率下降（百分点）", "risk_diff_pp", (0, 7.1), [0, 2, 4, 6], .188, .335),
        ("参与者人均加入净收益（秒）", "private_net_s", (-56, 72), [-40, 0, 40], .575, .42),
    ]):
        ax = stats.axes(fig, [left, .203, width, .696], grid="x")
        values = np.array([float(r[key]) for r in data]) * (1 if i else -1)
        ax.set_title(title, fontsize=11.4, pad=7)
        ax.set_xlim(*bounds)
        ax.set_xticks(ticks)
        ax.set_ylim(len(y)-.5, -.5)
        ax.set_yticks(y, labels if i == 0 else [""]*len(y))
        ax.axvline(0, color=stats.MUTED, linewidth=.8)
        ax.set_axisbelow(True)
        ax.barh(y, values, height=.55, color=[stats.RUST if v < 0 else
                (stats.TEAL if i else stats.BLUE) for v in values])
        for pos, value in enumerate(values):
            ax.annotate(f"{value:.2f}", (value, pos), textcoords="offset points",
                        xytext=(4 if value >= 0 else -4, 0), va="center",
                        ha="left" if value >= 0 else "right", color=stats.INK, fontsize=9.4)
    return fig


def export_figures(results=field.RESULTS, figures=stats.FIGURES):
    figures.mkdir(parents=True, exist_ok=True)
    with mpl.rc_context({"font.family": "WenQuanYi Zen Hei", "font.weight": 500,
                         "font.size": 10, "text.color": stats.INK, "axes.titleweight": 500,
                         "axes.unicode_minus": False, "axes.labelweight": 500,
                         "axes.labelcolor": stats.INK, "ytick.color": stats.INK,
                         "xtick.color": stats.MUTED}):
        for draw, source in [(choice, "choice/options.csv"), (sensitivity, "screen/sensitivity.csv")]:
            fig = draw(read_rows(results / source))
            fig.savefig(figures / f"{draw.__name__}.png", dpi=300, facecolor="white")
            fig.clear()


if __name__ == "__main__":
    export_figures()
