"""阶段 5。只比较预定的 S1 与现行 S0，每个配对重复包含原表完整三天。"""
from collections import defaultdict
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
from platform import python_version

import numpy as np

import field90_data as field
import field90_sim as sim
from field90_data import DAYS, END, START, STEP
from field90_sim import Scenario

OUTPUT = field.RESULTS / "policy"
BEGIN, STOP = START + 4*STEP, START + 10*STEP
SEED, REPEATS, CHECKS = 20270000, 500, 100
THRESHOLDS = (180, 240, 300, 360)
CASES = {
    "main": Scenario(),
    "manual80": Scenario(manual_scale=.8),
    "manual120": Scenario(manual_scale=1.2),
    "prep1": Scenario(prep_limit=1),
    "lag50": Scenario(prep_scale=.5),
    "share25": Scenario(shares=(.25, .32, .25, .18)),
    "share35": Scenario(shares=(.35, .22, .25, .18)),
    "early": Scenario(arrival="early"),
    "late": Scenario(arrival="late"),
    "handoff5": Scenario(delivery=5),
    "handoff15": Scenario(delivery=15),
}


def alternate(window, t, previous):
    """仅当员工空闲且两队均可服务时由模拟器调用。"""
    if window == "W1" and BEGIN <= t < STOP and previous == "handoff":
        return "order"
    return sim.prefer_ready(window, t, previous)


def cohorts(x):
    """以同一人入队时刻分层。另按基准路径固定 12:20 时尚未拿餐者。"""
    a = x.person.A
    if a is None:
        return
    yield "all"
    if x.person.window != "W1":
        yield "other"
        return
    yield "W1"
    yield "before" if a < BEGIN else "during" if a < STOP else "after"
    if STOP <= a < STOP+STEP:
        yield "next5"
    if a < STOP <= x.H:
        yield "carry0"


def outcomes(x):
    return x.W, x.T, x.C-x.R


def paired_metrics(pairs):
    # 行按同一人配对。W、T、就绪至交付开始 D 均以秒计。
    a, b = np.asarray(pairs, dtype=int).transpose(1, 2, 0)
    row = {"n": len(pairs)}
    for name, (w, t, d) in (("S0", a), ("S1", b)):
        measures = dict(W=w.mean(), T=t.mean(), T95=np.quantile(t, .95), D=d.mean(),
                        D95=np.quantile(d, .95), S=(t-w).mean())
        for threshold in THRESHOLDS:
            measures[f"W_gt{threshold}"] = 100*(w > threshold).mean()
            measures[f"T_gt{threshold}"] = 100*(t > threshold).mean()
        row.update({name+"_"+k: v for k, v in measures.items()})
    dw, dt, dd = b-a
    for key, delta in zip("WTD", (dw, dt, dd), strict=True):
        row[key+"_worse"] = int((delta > 0).sum())
        row[key+"_better"] = int((delta < 0).sum())
        row[key+"_max_loss"] = int(delta.max(initial=0))
    row["faster_order_slower_meal"] = int(((dw < 0) & (dt > 0)).sum())
    return row


def day_labor(lines):
    rows = sim.labor(lines)
    for w, r in rows.items():
        if (r["handed"] != r["opening_pending"]+r["opening_q"]+r["joins"]
                or r["handed"] != r["handed_by_end"]+r["q_end"]+r["pending_end"]
                or r["busy_s"]+r["after_busy_s"] != r["front_busy_s"]+r["handoff_busy_s"]):
            raise ValueError(f"{w} 人数或用工不守恒")
    keys = ("joins", "opening_q", "handed", "q_end", "pending_end", "busy_s", "after_busy_s",
            "after_span_s", "front_busy_s", "handoff_busy_s")
    totals = {k: sum(r[k] for r in rows.values()) for k in keys}
    return dict(staff=len(rows), open_min=len(rows)*(END-START)/60,
                **totals, last_delay_s=max(r["after_span_s"] for r in rows.values()),
                W1_busy_s=rows["W1"]["busy_s"], W1_after_busy_s=rows["W1"]["after_busy_s"],
                W1_after_span_s=rows["W1"]["after_span_s"],
                W1_order_over_ready=sum(x.order_conflict for x in lines if x.person.window == "W1"))


def trace(x, y):
    r = asdict(x.person)
    for side, z in (("S0", x), ("S1", y)):
        for k in ("B", "F", "P", "M", "R", "C", "H", "W", "S", "T",
                  "order_conflict", "handoff_conflict"):
            r[side+"_"+k] = getattr(z, k)
        r[side+"_D"] = z.C-z.R
    return r


def one_group(base, scenario, seed, example=None):
    people, days = defaultdict(list), []
    for day in DAYS:
        inputs = sim.generate_day(base, day, seed, scenario)
        a = sim.simulate_day(inputs)
        b = sim.simulate_day(inputs, policy=alternate)
        labor0, labor1 = day_labor(a), day_labor(b)
        if any(labor0[k] != labor1[k] for k in ("staff", "open_min", "joins", "handed",
                                                "front_busy_s", "handoff_busy_s")):
            raise ValueError("两方案的资源或工作量不一致")
        day_values = {name+"_"+k: v for name, totals in (("S0", labor0), ("S1", labor1))
                      for k, v in totals.items()}
        day_values["opening_later"] = 0
        day_values["opening_changed"] = 0
        for x, y in zip(a, b, strict=True):
            if x.person is not y.person or (x.person.window != "W1" and x != y):
                raise ValueError("配对身份不同或其他窗口路径发生变化")
            if y.order_conflict and not BEGIN <= y.B < STOP:
                raise ValueError("指定时段外抢先点单")
            if x.person.A is None:
                day_values["opening_later"] += y.H > x.H
                day_values["opening_changed"] += x != y
            else:
                pair = outcomes(x), outcomes(y)
                for key in cohorts(x):
                    people[key].append(pair)
            if example is not None and x.person.window == "W1":
                example.append(trace(x, y))
        days.append(day_values)
    work = {k: sum(day[k] for day in days)/len(DAYS) for k in days[0]}
    return {g: paired_metrics(p) for g, p in people.items()}, work


def summarize(rows, category):
    """每组三日先合并再作差，输出组均值和配对差的蒙特卡洛标准误。"""
    buckets = defaultdict(list)
    for r in rows:
        buckets[r["case"], r["cohort"]].append(r)
    for (case, cohort), block in buckets.items():
        common = dict(case=case, category=category, cohort=cohort, groups=len(block))
        for key in block[0]:
            if key in ("case", "cohort", "seed", "group") or key.startswith("S1_"):
                continue
            values = np.array([r[key] for r in block], dtype=float)
            if key.startswith("S0_"):
                metric = key[3:]
                candidate = np.array([r["S1_"+metric] for r in block])
                diff = candidate-values
                left, right = values.mean(), candidate.mean()
            else:
                metric, diff, left, right = key, values, None, None
            yield dict(**common, metric=metric, S0=left, S1=right, estimate=diff.mean(),
                       mcse=diff.std(ddof=1)/np.sqrt(len(block)) if len(block) > 1 else None,
                       minimum=diff.min(), maximum=diff.max(),
                       negative=int((diff < 0).sum()), positive=int((diff > 0).sum()))


def compare(base, repeats=REPEATS, checks=CHECKS, seed=SEED):
    if min(repeats, checks) < 2 or seed < sim.SEED+sim.GROUPS:
        raise ValueError("至少重复两次，使用阶段 4 以后的新种子")
    pairs, work, example, settings = [], [], [], {}
    for case, params in CASES.items():
        n = repeats if case == "main" else checks
        settings[case] = dict(seed=seed, groups=n, scenario=asdict(params))
        for j in range(n):
            tag = dict(case=case, group=j+1, seed=seed+j)
            paths = example if case == "main" and j == 0 else None
            grouped, labor = one_group(base, params, tag["seed"], paths)
            for cohort, metrics in sorted(grouped.items()):
                pairs.append(dict(**tag, cohort=cohort, **metrics))
            work.append(dict(**tag, cohort="daily", **labor))
        seed += n
    summary = [*summarize(pairs, "customer"), *summarize(work, "labor")]
    return dict(summary=summary, pairs=pairs, work=work, example=example), settings


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def plot_policy(summary, path, groups):
    import matplotlib as mpl
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    from matplotlib.font_manager import FontProperties, findfont

    family = "WenQuanYi Zen Hei"
    findfont(FontProperties(family=family, weight=500), fallback_to_default=False)
    data = {r["metric"]: r for r in summary if r["case"] == "main" and r["cohort"] == "during"}
    ink, blue, rust, muted = "#203546", "#136b82", "#b24b22", "#465e70"
    with mpl.rc_context({"font.family": family, "font.weight": 500, "axes.titleweight": 500,
                         "font.size": 11, "text.color": ink, "ytick.color": ink,
                         "xtick.color": muted, "axes.unicode_minus": False}):
        fig = Figure(figsize=(11, 5.45))
        FigureCanvasAgg(fig)
        fig.text(.04, .902, "W1 快餐   |   交替处理对 11:50–12:20 入队顾客的影响", fontsize=17)
        fig.text(.04, .836, "S1 减 S0，负值表示时间缩短。右图按同一位顾客的两次模拟结果计数。",
                 fontsize=10, color=muted)
        for x, title, names, labels in (
                (.17, "人均时间变化（秒）", ("W", "D", "T"),
                 ("点单前等待", "餐就绪至交付开始", "入队至拿餐")),
                (.665, "平均每三天涉及人数（人次）",
                 ("W_better", "T_worse", "faster_order_slower_meal"),
                 ("更早点单", "更晚拿餐", "更早点单\n且更晚拿餐"))):
            ax = fig.add_axes([x, .30, .29, .42])
            ax.set_title(title, loc="left", fontsize=12, pad=12)
            vals = np.array([data[k]["estimate"] for k in names])
            err = np.array([data[k]["mcse"] for k in names])
            scale = max(1, abs(vals).max())
            colors = [blue if k == "W_better" or v < 0 else rust for k, v in zip(names, vals)]
            ax.barh([2, 1, 0], vals, height=.43, color=colors, xerr=err,
                    error_kw={"ecolor": ink, "capsize": 4, "elinewidth": 1.3})
            for i, (v, se) in enumerate(zip(vals, err)):
                sign = 1 if v >= 0 else -1
                ax.text(v+sign*(se+.04*scale), 2-i, f"{v:+.2f}" if names[0] == "W" else f"{v:.2f}",
                        va="center", ha="left" if sign == 1 else "right", color=ink)
            ax.set_xlim(min(0, vals.min()-.4*scale) if vals.min() < 0 else 0,
                        max(0, vals.max())+.38*scale)
            ax.set_yticks([2, 1, 0], labels)
            ax.set_ylim(-.50, 2.50)
            ax.axvline(0, color=muted, linewidth=.9)
            ax.set_axisbelow(True)
            ax.grid(axis="x", color="#dbe2e7", linewidth=.7)
            ax.spines[:].set_visible(False)
            ax.tick_params(length=0, pad=6, labelsize=10)
        n = data["n"]["estimate"]
        fig.text(.04, .10, f"依据人数表和计时表作 {groups} 组配对试算，每组含三天，"
                 f"W1 当段平均 {n:.1f} 人次。误差线为正负一个模拟标准误。"
                 "\n右图第三项是前两项的交集。人工耗时与制作能力未实测，基准低估点单队峰值，图中差异仅在假设下成立。",
                 fontsize=9.5, color=muted, va="center", linespacing=1.65)
        fig.savefig(path, dpi=300, facecolor="white")
        fig.clear()


def export_policy(output=OUTPUT, figures=sim.FIGURES, repeats=REPEATS, checks=CHECKS, seed=SEED):
    import matplotlib

    source = [*(field.RAW / name for name in field.INPUTS),
              Path(field.__file__), Path(sim.__file__), Path(__file__).resolve()]
    hashes = {p.relative_to(field.ROOT).as_posix(): digest(p) for p in source}
    base = sim.calibrate(*field.load_field90())
    tables, settings = compare(base, repeats, checks, seed)
    output.mkdir(parents=True, exist_ok=True)
    figures.mkdir(parents=True, exist_ok=True)
    for name, rows in tables.items():
        field._csv(output / f"{name}.csv", rows)
    plot_policy(tables["summary"], figures / "policy.png", repeats)
    files = [*(output / f"{name}.csv" for name in tables), figures / "policy.png"]
    meta = dict(model="field90-S1-v1", days=DAYS, thresholds_s=THRESHOLDS, cases=settings,
                S0="交付优先，须顾客与餐均已到位",
                S1="仅 W1 在 [11:50,12:20) 两队均可服务且上一动作为交付时先点单，其余照 S0",
                timing_s=[BEGIN, STOP], stream="Random(f'{seed+group-1}/{day}')",
                paired_unit="同组完整三天。固定原表每格人数和开场队长，同一 DayInput 调用两次。",
                estimand="组内新客等权。两方案列为各组均值，estimate 为 S1-S0 或配对人数等单列量的均值。",
                mcse="配对组差或单列量的样本标准差除以有效组数平方根。人数为零的组不计该分层。",
                calibration=base.calibration, python=python_version(), numpy=np.__version__,
                matplotlib=matplotlib.__version__, source_sha256=hashes,
                outputs_sha256={p.name: digest(p) for p in files})
    field._json(output / "metadata.json", meta)
    return meta


if __name__ == "__main__":
    export_policy()
    print(OUTPUT, sim.FIGURES / "policy.png", sep="\n")
