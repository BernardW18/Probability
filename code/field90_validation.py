"""四窗点单队的容量检验与按日留出的分时留存模型。"""
import csv
from itertools import pairwise
from math import isclose
from statistics import mean

import field90_audit as audit
import field90_data as field
import field90_policy as policy
import field90_sim as sim

OUTPUT = field.RESULTS / "validation"
METHODS = ("s0_full", "clock_mean", "s0_loo", "retention")


def capacity(base):
    """只针对 S0 主场景。限整数秒、制作不争用设备、顾客在场、就绪优先。"""
    h = sim.Scenario().delivery
    bounds = []
    for w in field.WINDOWS:
        m = base.calibration[w]["manual_s"]
        f = m - h
        if f <= 0:
            raise ValueError("前段人工须为正")
        # R-B = f + max(S*-m, 0)。最后一次接单时，较早未交的订单均未就绪。
        lag = max(m, max(s for _, s in base.samples[w])) - h
        pending = (lag - 1) // f
        front_cap = 1 + (field.STEP - 1) // f
        s0_cap = min(front_cap, 1 + (field.STEP - 1 + h*pending) // m)
        bounds.append(dict(window=w, manual_s=m, front_s=f, handoff_s=h,
                           ready_max_s=lag, pending_max=pending, front_cap=front_cap, s0_cap=s0_cap))
    return bounds


def capacity_checks(counts, services, bounds):
    """沿用原表行号。格首、格末分别只核对具有两端快照的区间。"""
    front = sum(r["front_cap"] for r in bounds)
    s0 = sum(r["s0_cap"] for r in bounds)
    slots, *_ = audit.queue_tables(counts, services)
    checks = []
    for r in slots:
        if r["N_plus_R"] is None:
            continue
        if r["N_plus_R"] < 0:
            raise ValueError("人数守恒不成立，无法推算接单数")
        required, lower = r["N_plus_R"], r["N_min_if_interval_cap"]
        checks.append(dict(**r, front_cap=front, s0_cap=s0,
                           exceeds_front=required > front, exceeds_s0=required > s0,
                           exceeds_front_with_exits=lower > front, exceeds_s0_with_exits=lower > s0))
    return checks


def retention(rows, day):
    """输入 base.rows 和留出日，返回 17 个留存比例、含初态的 18 个格首队长。"""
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


def read_table(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream)


def leave_one_out(counts, services, snapshots, groups=sim.GROUPS, seed=sim.SEED):
    """只重估可按日拆分的人工参数。留出日的格内入队总量和初始队伍仍由现场给定。"""
    original = {(r["day"], int(r["slot"])): float(r["sim_mean"]) for r in snapshots
                if r["alignment"] == "start" and r["window"] == "total"}
    points, calibration = [], []
    for day in field.DAYS:
        train = [d for d in field.DAYS if d != day]
        base = sim.calibrate(counts, (), services, train_days=train)
        for w, params in base.calibration.items():
            calibration.append(dict(day=day, train=" ".join(train), window=w, **params))
        rates, curve = retention(base.rows, day)
        times = [r["start_s"] for r in base.rows[day]]
        runs = []
        for i in range(groups):
            inputs = sim.generate_day(base, day, seed+i)
            runs.append(sim.snapshots(sim.simulate_day(inputs), times)["total"])
        for j, r in enumerate(base.rows[day]):
            points.append(dict(day=day, slot=r["slot"], clock=r["start"], count_row=r["source_row"],
                               scored=int(j > 0), observed=r["q_total"], joins=r["joins"],
                               rate_to_next=rates[j] if j < len(rates) else None,
                               s0_full=original[day, r["slot"]],
                               clock_mean=mean(base.rows[d][j]["q_total"] for d in train),
                               s0_loo=mean(run[j] for run in runs), retention=curve[j]))
    return points, calibration


def score(points):
    """先逐日计算，再合并所有逐日误差。另列同刻平均曲线以揭示正负偏差相抵。"""
    by_day = {d: [p for p in points if p["day"] == d and p["scored"]] for d in field.DAYS}
    average = [dict(clock=block[0]["clock"], **{
        k: mean(r[k] for r in block) for k in ("observed", *METHODS)
    }) for block in zip(*by_day.values(), strict=True)]
    combined = [r for day in by_day.values() for r in day]
    results = []
    for key in METHODS:
        # 逐日留出的同刻均值法跨三折再平均，必然还原原均值，不能作效果评价。
        blocks = {**by_day, "逐日合计": combined}
        if key != "clock_mean":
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


def decompose(pairs):
    """从每个三日组的未舍入概率求差，再对组内方案差估计标准误。"""
    rows = []
    for r in pairs:
        if r["case"] != "main" or r["cohort"] not in ("all", "during"):
            continue
        row = dict(case=r["case"], cohort=r["cohort"], seed=r["seed"])
        for side in ("S0_", "S1_"):
            for k in ("W", "D", "T", "W_gt240", "T_gt240"):
                row[side+k] = float(r[side+k])
            row[side+"after240"] = row[side+"T_gt240"] - row[side+"W_gt240"]
            if row[side+"after240"] < 0:
                raise ValueError("全程超时率小于点单前超时率")
        dw, dd, dt = (row["S1_"+k]-row["S0_"+k] for k in ("W", "D", "T"))
        if not isclose(dt, dw+dd, abs_tol=1e-10):
            raise ValueError("固定制作需求下的时间分解不成立")
        rows.append(row)
    return list(policy.summarize(rows, "customer"))


def plot_validation(points, path):
    import matplotlib as mpl
    import field90_stats as stats

    with mpl.rc_context({"font.family": "WenQuanYi Zen Hei", "font.weight": 500, "axes.labelweight": 500,
                         "font.size": 10, "text.color": stats.INK, "axes.titleweight": 500,
                         "ytick.color": stats.INK, "xtick.color": stats.MUTED}):
        fig = stats.canvas(3.28, "留出日仅提供初态与各格入队量。11:30 不计误差，S0 共用三批计时样本。")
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
            ax.plot([p["s0_loo"] for p in rows], color=stats.RUST, linestyle=":",
                    marker="^", markersize=3.5, label="重估人工时长的 S0")
        fig.legend(*ax.get_legend_handles_labels(), loc="upper center", ncol=3, frameon=False,
                   fontsize=11, bbox_to_anchor=(.515, 1.012))
        fig.savefig(path, dpi=300, facecolor="white")
        fig.clear()


def export_validation(output=OUTPUT, figures=sim.FIGURES):
    counts, tracks, services = field.load_field90()
    bounds = capacity(sim.calibrate(counts, tracks, services))
    points, calibration = leave_one_out(counts, services, read_table(sim.BASELINE / "snapshots.csv"))
    tables = dict(bounds=bounds, capacity=capacity_checks(counts, services, bounds),
                  calibration=calibration, points=points, scores=score(points),
                  decomposition=decompose(read_table(policy.OUTPUT / "pairs.csv")))
    output.mkdir(parents=True, exist_ok=True)
    figures.mkdir(parents=True, exist_ok=True)
    for name, rows in tables.items():
        field._csv(output / f"{name}.csv", rows)
    plot_validation(points, figures / "validation.png")


if __name__ == "__main__":
    export_validation()
    print(OUTPUT, sim.FIGURES / "validation.png", sep="\n")
