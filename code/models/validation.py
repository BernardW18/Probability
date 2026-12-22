"""按日留出，比较四窗点单队总长的同刻均值与分时留存递推估计。"""
from itertools import pairwise
from statistics import mean

from observations import data as field

OUTPUT = field.RESULTS / "validation"
FIGURES = field.ROOT / "figures"
METHODS = ("clock_mean", "retention")


def retention(rows, day):
    """按日分组的计数表中留出一天，返回 17 个留存比例与含初态的 18 个格首队长。"""
    test = rows[day]
    training = [rows[d] for d in field.DAYS if d != day]
    rates, curve = [], [test[0]["q_total"]]
    for j, pairs in enumerate(zip(*(pairwise(day_rows) for day_rows in training), strict=True)):
        pool = remaining = 0
        for a, b in pairs:
            available = a["q_total"] + a["joins"]
            if not 0 <= b["q_total"] <= available:
                raise ValueError("训练日下一格队长超出可留存人数")
            pool += available
            remaining += b["q_total"]
        if not pool:
            raise ValueError("该时段训练日无人排队或入队，留存比例不可识别")
        rates.append(remaining / pool)
        curve.append(rates[-1] * (curve[-1] + test[j]["joins"]))
    return rates, curve


def leave_one_out(counts):
    """同刻均值仅用另两天的队长。递推还使用留出日的初态和逐格入队量。"""
    rows = {d: [r for r in counts if r["day"] == d] for d in field.DAYS}
    points = []
    for day in field.DAYS:
        train = [d for d in field.DAYS if d != day]
        rates, curve = retention(rows, day)
        for j, r in enumerate(rows[day]):
            points.append(dict(day=day, slot=r["slot"], clock=r["start"], count_row=r["source_row"],
                               scored=int(j > 0), observed=r["q_total"], joins=r["joins"],
                               rate_to_next=rates[j] if j < len(rates) else None,
                               clock_mean=mean(rows[d][j]["q_total"] for d in train),
                               retention=curve[j]))
    return points


def score(points):
    """先逐日计算，再合并所有逐日误差。另列同刻平均曲线以揭示正负偏差相抵。"""
    by_day = {d: [p for p in points if p["day"] == d and p["scored"]] for d in field.DAYS}
    average = [dict(clock=block[0]["clock"], **{
        k: mean(r[k] for r in block) for k in ("observed", "retention")
    }) for block in zip(*by_day.values(), strict=True)]
    combined = [r for day in by_day.values() for r in day]
    results = []
    for key in METHODS:
        # 逐日留出的同刻均值法跨三折再平均，必然还原原均值，不能作效果评价。
        blocks = {**by_day, "逐日合计": combined}
        if key == "retention":
            blocks["同刻平均曲线"] = average
        for day, rows in blocks.items():
            score_row = dict(method=key, day=day, n=len(rows),
                             mae=mean(abs(r[key]-r["observed"]) for r in rows))
            if day != "逐日合计":
                obs = max(rows, key=lambda r: r["observed"])
                peak = max(rows, key=lambda r: r[key])
                score_row.update(obs_peak=obs["observed"], obs_clock=obs["clock"],
                                 peak=peak[key], peak_clock=peak["clock"])
            results.append(score_row)
    return results


def plot_validation(points, path):
    import matplotlib as mpl
    from observations import stats

    with mpl.rc_context({"font.family": "WenQuanYi Zen Hei", "font.weight": 500, "axes.labelweight": 500,
                         "font.size": 10, "text.color": stats.INK, "axes.titleweight": 500,
                         "ytick.color": stats.INK, "xtick.color": stats.MUTED}):
        fig = stats.canvas(3.28, "同刻均值仅用另两天队长。递推还用当天初始队长和分时入队量。11:30 不计误差。")
        for i, day in enumerate(field.DAYS):
            rows = [p for p in points if p["day"] == day]
            ax = stats.axes(fig, [.083+.31*i, .208, .278, .535])
            ax.set_title(day, fontsize=11, color=stats.INK, pad=6)
            ax.set_ylim(-1, 45)
            ax.set_yticks([0, 10, 20, 30, 40])
            if i:
                ax.tick_params(labelleft=False)
            else:
                ax.set_ylabel("四窗点单队长（人）", color=stats.INK)
            ax.set_xlim(-.5, 17.5)
            ax.set_xticks([0, 6, 12, 17], [rows[j]["clock"] for j in (0, 6, 12, 17)], fontsize=8.5)
            ax.plot([p["observed"] for p in rows], color=stats.INK, linewidth=2.2, label="实测")
            ax.plot([p["retention"] for p in rows], color=stats.TEAL, linestyle="--",
                    marker="o", markersize=3.5, markerfacecolor="white", label="分时留存递推")
            ax.plot([p["clock_mean"] for p in rows], color=stats.RUST, linestyle=":",
                    marker="^", markersize=3.5, label="另两天同刻均值")
        fig.legend(*ax.get_legend_handles_labels(), loc="upper center", ncol=3, frameon=False,
                   fontsize=11, bbox_to_anchor=(.515, 1.012))
        fig.savefig(path, dpi=300, facecolor="white")
        fig.clear()


def export_validation(output=OUTPUT, figures=FIGURES):
    counts, _, _ = field.load_field90()
    points = leave_one_out(counts)
    output.mkdir(parents=True, exist_ok=True)
    figures.mkdir(parents=True, exist_ok=True)
    field._csv(output / "points.csv", points)
    field._csv(output / "scores.csv", score(points))
    plot_validation(points, figures / "validation.png")


if __name__ == "__main__":
    export_validation()
    print(OUTPUT, FIGURES / "validation.png", sep="\n")
