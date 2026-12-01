# -*- coding: utf-8 -*-
"""
figures.py —— 出版级图表（matplotlib only；色盲友好；统一风格）

图表清单
  fig1  到达强度 vs 服务能力（供不应求区间）——解释"为什么堵"
  fig2  拥堵热力图（时段 × 窗口 等待人数）——回答"堵在哪"
  fig3  分时段等待与超时（双轴，标注 τ）
  fig4  服务时长分布拟合 + 分窗口箱线
  fig5  等待时间 CDF（观测 vs 模拟，标 τ 与 P90）
  fig6  三种组织方式的斜率图（平行坐标）
  fig7  现行 vs 建议排班（窗口级甘特图）
  fig8  预算–绩效前沿（标注现行点与建议点）
  fig9  峰值时段边际收益
  fig10 稳健性龙虎图
  fig11 稳定性（随机种子 + 自助重采样）
  fig12 到达的 Poisson 检验（离散度）
  fig13 方案差的配对区间（forest plot）
  fig14 建议排班卡（时段 × 窗口 开/关矩阵）
"""
from __future__ import annotations

import os
from typing import Dict

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm
import matplotlib.patches as mpatches
import numpy as np
import pandas as pd

# ---------------------------------------------------------------------------
# 风格
# ---------------------------------------------------------------------------
C_BLUE, C_ORANGE, C_GREEN, C_RED, C_PURPLE, C_GRAY = (
    "#2E5A88", "#D98A3D", "#4F8A5B", "#B54A4A", "#7A6BA8", "#8A8A8A")
PALETTE = [C_BLUE, C_ORANGE, C_GREEN, C_RED, C_PURPLE, C_GRAY]
GRID = dict(color="#DDDDDD", lw=0.6, alpha=0.9)


def setup_style():
    for name in ("Microsoft YaHei", "SimHei", "Noto Sans CJK SC"):
        try:
            fm.findfont(name, fallback_to_default=False)
            plt.rcParams["font.sans-serif"] = [name]
            break
        except Exception:
            continue
    plt.rcParams.update({
        "axes.unicode_minus": False,
        "figure.dpi": 120,
        "savefig.dpi": 300,
        "font.size": 10.5,
        "axes.titlesize": 11.5,
        "axes.labelsize": 10.5,
        "axes.edgecolor": "#4A4A4A",
        "axes.linewidth": 0.8,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "legend.frameon": False,
        "legend.fontsize": 9.5,
        "xtick.labelsize": 9.5,
        "ytick.labelsize": 9.5,
        "figure.constrained_layout.use": True,
    })


def _save(fig, path: str):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def clock_of(minutes_from_1110: float) -> str:
    tot = 11 * 60 + 10 + int(round(minutes_from_1110))
    return f"{tot // 60}:{tot % 60:02d}"


# ---------------------------------------------------------------------------
# fig1 到达 vs 能力
# ---------------------------------------------------------------------------
def fig_capacity_gap(by_slot: pd.DataFrame, mean_service_min: float, path: str):
    setup_style()
    fig, ax = plt.subplots(figsize=(7.6, 3.7))
    t = np.arange(len(by_slot)) * 5.0
    lam = by_slot["lam"].to_numpy(float)
    win = by_slot["windows"].to_numpy(int)
    cap = win / mean_service_min
    ax.fill_between(t, 0, lam, step="mid", color=C_BLUE, alpha=0.18)
    ax.plot(t, lam, color=C_BLUE, lw=2.2, label="到达强度 $\\lambda(t)$")
    ax.step(t, cap, where="mid", color=C_ORANGE, lw=2.0, ls="--",
            label="服务能力 $c(t)/E[S]$")
    over = lam > cap
    ax.fill_between(t, cap, lam, where=over, step="mid", color=C_RED, alpha=0.30,
                    label="供不应求时段")
    ax.set_xlabel("时间")
    ax.set_ylabel("人 / 分钟")
    ax.set_ylim(0, 6.2)
    ax.set_xticks(np.arange(0, 125, 15))
    ax.set_xticklabels([clock_of(x) for x in np.arange(0, 125, 15)])
    ax.grid(axis="y", **GRID)
    ax.legend(loc="upper left", ncol=3)
    ax.set_title("午高峰的拥堵根源：到达强度超过服务能力")
    _save(fig, path)


# ---------------------------------------------------------------------------
# fig2 拥堵热力图
# ---------------------------------------------------------------------------
def fig_congestion_heatmap(arrivals: pd.DataFrame, by_slot: pd.DataFrame, path: str):
    setup_style()
    qcols = ["q_w1", "q_w2", "q_w3", "q_w4"]
    piv = (arrivals.groupby("slot")[qcols].mean()
           .reindex(range(1, 25)).fillna(0.0))
    nwin = (arrivals.groupby("slot")["n_window_est"].median()
            .reindex(range(1, 25)).fillna(3).to_numpy(int))
    mat = piv.to_numpy(float)
    for i in range(mat.shape[0]):
        for j in range(mat.shape[1]):
            if j >= nwin[i]:
                mat[i, j] = np.nan

    fig, axes = plt.subplots(2, 1, figsize=(8.0, 5.6), sharex=True,
                             gridspec_kw=dict(height_ratios=[2.5, 1.0]))
    ax = axes[0]
    im = ax.imshow(mat.T, aspect="auto", cmap="YlOrRd", origin="lower",
                   extent=[0.5, 24.5, 0.5, 4.5], vmin=0, vmax=np.nanmax(mat))
    ax.set_yticks(range(1, 5))
    ax.set_yticklabels([f"W{k}" for k in range(1, 5)])
    ax.set_ylabel("窗口")
    cb = fig.colorbar(im, ax=ax, pad=0.012, fraction=0.035)
    cb.set_label("平均等待人数（人）")
    ij = np.unravel_index(np.nanargmax(mat), mat.shape)
    ax.add_patch(mpatches.Rectangle((ij[0] + 0.5, ij[1] + 0.5), 1, 1, fill=False,
                                    edgecolor=C_BLUE, lw=2.0))
    ax.annotate(f"最堵：{clock_of((ij[0]-1)*5)}  W{ij[1]+1}\n平均 {mat[ij]:.1f} 人等待",
                xy=(ij[0] + 0.5, ij[1] + 0.5), xytext=(max(1.2, ij[0] - 6.5), 3.95),
                fontsize=8.5, color=C_BLUE,
                bbox=dict(boxstyle="round,pad=0.3", fc="white", ec=C_BLUE, lw=0.8, alpha=0.9),
                arrowprops=dict(arrowstyle="->", color=C_BLUE, lw=1.0))
    ax.set_title("拥堵位置图：各时段、各窗口前的平均等待人数（空白 = 窗口未开放）", pad=10)

    ax2 = axes[1]
    t = np.arange(24)
    ax2.bar(t, by_slot["lam"].to_numpy(float), color=C_BLUE, alpha=0.75, width=0.7,
            label="到达强度（人/分钟）")
    ax2.plot(t, by_slot["mean_w"].to_numpy(float), "o-", color=C_RED, ms=4, lw=1.6,
             label="平均等待（分钟）")
    ax2.set_xticks(t)
    ax2.set_xticklabels([clock_of(x * 5) for x in t], rotation=90, fontsize=7.5)
    ax2.set_xlabel("时段起点")
    ax2.grid(axis="y", **GRID)
    ax2.legend(loc="upper left", ncol=2, fontsize=8.5)
    ax2.set_title("同一时段上的到达强度与平均等待", fontsize=10)
    _save(fig, path)


# ---------------------------------------------------------------------------
# fig3 分时段等待 + 超时
# ---------------------------------------------------------------------------
def fig_slot_profile(track: pd.DataFrame, tau: float, path: str):
    """按 20 分钟块聚合（每块约 4 个跟踪样本），均值与超时率一起看。"""
    setup_style()
    d = track.copy()
    rel = []
    for x in d["arrive"]:
        hh, mm, ss = (int(v) for v in x.split(":"))
        rel.append((hh * 60 + mm + ss / 60.0) - (11 * 60 + 10))
    d["blk"] = np.clip((np.asarray(rel) // 20).astype(int), 0, 5)
    g = d.groupby("blk").agg(n=("wait_sec", "size"),
                             mw=("wait_sec", lambda v: np.mean(v) / 60.0),
                             po=("wait_sec", lambda v: np.mean(v / 60.0 > tau)))
    g = g.reindex(range(6)).fillna({"n": 0, "mw": np.nan, "po": np.nan})
    labels = [f"{11 + (10 + b*20)//60}:{(10 + b*20)%60:02d}--" +
              f"{11 + (10 + b*20 + 20)//60}:{(10 + b*20 + 20)%60:02d}" for b in range(6)]
    x = np.arange(6)

    fig, ax = plt.subplots(figsize=(7.8, 3.8))
    bars = ax.bar(x, g["mw"].to_numpy(float), color=C_BLUE, alpha=0.85, width=0.55,
                  label="平均等待（分钟）")
    for b, p in zip(bars, g["po"]):
        if np.isfinite(p) and p > 0.5:
            b.set_color(C_RED)
        elif np.isfinite(p) and p > 0.3:
            b.set_color(C_ORANGE)
    for xi, row in zip(x, g.itertuples()):
        if np.isfinite(row.mw):
            ax.text(xi, row.mw + 0.25, f"n={int(row.n)}", ha="center", fontsize=8,
                    color="#555555")
    ax.set_ylabel("平均等待（分钟）")
    ax.set_xlabel("时段（20 分钟一块）")
    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=20, ha="right", fontsize=8.2)
    ax.grid(axis="y", **GRID)

    ax2 = ax.twinx()
    ax2.plot(x, 100 * g["po"].to_numpy(float), "o-", color=C_GREEN, ms=6, lw=1.6,
             label="超时概率 $P(W>\\tau)$（%）")
    ax2.set_ylim(0, 105)
    ax2.set_ylabel("超时概率（%）", color=C_GREEN)
    ax2.tick_params(axis="y", colors=C_GREEN)

    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc="upper left", ncol=1, fontsize=8.4)
    ax.set_title(f"按 20 分钟块分解的等待与超时风险（$\\tau={tau:g}$ 分钟）")
    _save(fig, path)


# ---------------------------------------------------------------------------
# fig4 服务时长：拟合 + 分窗口
# ---------------------------------------------------------------------------
def fig_service(svc: np.ndarray, mu: float, sigma: float, service_df: pd.DataFrame,
                path: str):
    from scipy import stats
    setup_style()
    fig, axes = plt.subplots(1, 2, figsize=(8.2, 3.4))
    ax = axes[0]
    ax.hist(svc, bins=22, density=True, color=C_BLUE, alpha=0.55, edgecolor="white",
            label="经验分布")
    xs = np.linspace(max(svc.min(), 1), np.quantile(svc, 0.995), 300)
    ax.plot(xs, stats.lognorm.pdf(xs, s=sigma, scale=np.exp(mu)), color=C_RED, lw=1.9,
            label="对数正态拟合")
    ax.plot(xs, stats.expon.pdf(xs, scale=svc.mean()), color=C_GREEN, lw=1.6, ls="--",
            label="指数（对照）")
    ax.set_xlabel("服务时长（秒）")
    ax.set_ylabel("密度")
    ax.legend()
    ax.set_title("服务时长的分布拟合")

    ax = axes[1]
    if service_df is not None and "window" in service_df.columns:
        labels = sorted(service_df.window.dropna().unique())
        groups = [service_df.loc[service_df.window == w, "service_sec"].dropna()
                  for w in labels]
        bp = ax.boxplot(groups, tick_labels=labels, patch_artist=True, widths=0.55,
                        medianprops=dict(color=C_RED, lw=1.5))
        for i, b in enumerate(bp["boxes"]):
            b.set_facecolor(PALETTE[i % len(PALETTE)])
            b.set_alpha(0.55)
        ax.set_ylabel("服务时长（秒）")
        ax.set_xlabel("窗口")
        ax.grid(axis="y", **GRID)
        ax.set_title("各窗口服务时长（检查窗口同质假设）")
    _save(fig, path)


# ---------------------------------------------------------------------------
# fig5 等待 CDF
# ---------------------------------------------------------------------------
def fig_wait_cdf(obs: np.ndarray, sim: np.ndarray, tau: float, path: str):
    setup_style()
    fig, ax = plt.subplots(figsize=(6.4, 3.5))

    def cdf(x):
        v = np.sort(np.asarray(x, float))
        return v, np.arange(1, len(v) + 1) / len(v)

    xo, yo = cdf(obs)
    xs_, ys = cdf(sim)
    ax.step(xo, yo, where="post", color=C_BLUE, lw=1.8, label=f"观测（n={len(obs)}）")
    ax.step(xs_, ys, where="post", color=C_RED, lw=1.8, label="模拟（同排班）")
    ax.axvline(tau, color=C_GREEN, ls="--", lw=1.2)
    ax.text(tau + 0.12, 0.08, f"$\\tau={tau:g}$", color=C_GREEN, fontsize=9)
    ax.axhline(0.9, color=C_GRAY, ls=":", lw=1.0)
    ax.set_xlabel("等待时间 W（分钟）")
    ax.set_ylabel("累积概率")
    ax.set_xlim(0, max(np.quantile(obs, 0.99), np.quantile(sim, 0.99)) * 1.05)
    ax.set_ylim(0, 1.02)
    ax.grid(**GRID)
    ax.legend(loc="lower right")
    ax.set_title("等待时间累积分布：模型是否重现了现场")
    _save(fig, path)


# ---------------------------------------------------------------------------
# fig6 斜率图
# ---------------------------------------------------------------------------
def fig_slope(comp: pd.DataFrame, name_map: Dict[str, str], path: str):
    setup_style()
    metrics = [("mean_w", "平均等待"), ("p_over", "超时风险"),
               ("es", "期望短缺"), ("abandon", "放弃率"),
               ("max_queue", "排队空间")]
    names = list(comp["scheme"])
    short = [name_map.get(n, n) for n in names]
    base = comp.iloc[0]
    fig, ax = plt.subplots(figsize=(8.4, 3.8))
    n_m = len(metrics)
    n_s = len(comp)
    w = 0.8 / n_s
    for k, (col, lab) in enumerate(metrics):
        vals = comp[col].to_numpy(float) / max(base[col], 1e-9) * 100
        xs = k + (np.arange(n_s) - (n_s - 1) / 2) * w
        ax.bar(xs, vals, width=w, color=[PALETTE[i % len(PALETTE)] for i in range(n_s)],
               alpha=0.9 if k == 0 else 0.85)
        for x, v, raw in zip(xs, vals, comp[col].to_numpy(float)):
            ax.text(x, v + 2.5, f"{raw:.2f}", ha="center", fontsize=7.2, rotation=90)
    ax.axhline(100, color=C_GRAY, ls="--", lw=1.0)
    ax.set_xticks(range(n_m))
    ax.set_xticklabels([lab for _, lab in metrics])
    ax.set_ylabel("相对现行做法的百分比（现行=100）")
    ax.set_ylim(0, max(260, ax.get_ylim()[1]))
    handles = [mpatches.Patch(color=PALETTE[i % len(PALETTE)], label=short[i])
               for i in range(n_s)]
    ax.legend(handles=handles, ncol=1, loc="upper left", fontsize=8.4)
    ax.grid(axis="y", **GRID)
    ax.set_title("三种排队组织方式：五个指标的相对水平（柱顶为绝对值）")
    _save(fig, path)


# ---------------------------------------------------------------------------
# fig7 窗口级甘特
# ---------------------------------------------------------------------------
def fig_gantt(schedule: pd.DataFrame, path: str):
    setup_style()
    fig, axes = plt.subplots(2, 1, figsize=(8.2, 4.6), sharex=True)
    for ax, col, title in ((axes[0], "baseline", "现行排班"),
                           (axes[1], "proposed", "建议排班")):
        c = schedule[col].to_numpy(int)
        for k in range(1, int(c.max()) + 1):
            for s in range(len(c)):
                if c[s] >= k:
                    ax.add_patch(mpatches.Rectangle(
                        (s * 5, k - 0.36), 5, 0.72,
                        facecolor=PALETTE[(k - 1) % len(PALETTE)],
                        alpha=0.85, edgecolor="white", lw=0.6))
        ax.set_yticks(range(1, int(c.max()) + 1))
        ax.set_yticklabels([f"W{k}" for k in range(1, int(c.max()) + 1)])
        ax.set_ylim(0.4, int(c.max()) + 0.7)
        ax.set_xlim(0, len(c) * 5)
        ax.grid(axis="x", **GRID)
        ax.set_title(f"{title}：每个窗口何时开、何时关", fontsize=10)
    axes[1].set_xlabel("相对 11:10 的时间（分钟）")
    axes[1].set_xticks(np.arange(0, 125, 15))
    axes[1].set_xticklabels([clock_of(x) for x in np.arange(0, 125, 15)])
    _save(fig, path)


# ---------------------------------------------------------------------------
# fig8 前沿
# ---------------------------------------------------------------------------
def fig_frontier(front: pd.DataFrame, baseline_wm: int, rec_wm: int,
                 base_over: float, rec_over: float, path: str):
    setup_style()
    fig, ax = plt.subplots(figsize=(6.8, 3.6))
    ax.plot(front["window_minutes"], 100 * front["sim_p_over"], "o-", color=C_BLUE,
            lw=1.9, label="优化排班（模拟）")
    ax.axvline(baseline_wm, color=C_ORANGE, ls=":", lw=1.3)
    ax.scatter([baseline_wm], [100 * base_over], s=120, color=C_ORANGE, zorder=3,
               edgecolor="white", linewidth=1.3, label="现行做法")
    ax.scatter([rec_wm], [100 * rec_over], s=120, color=C_GREEN, zorder=3,
               edgecolor="white", linewidth=1.3, label="建议做法")
    ax.annotate(f"现行 {100*base_over:.0f}%", (baseline_wm, 100 * base_over),
                textcoords="offset points", xytext=(8, 8), fontsize=9, color=C_ORANGE)
    ax.annotate(f"建议 {100*rec_over:.1f}%", (rec_wm, 100 * rec_over),
                textcoords="offset points", xytext=(8, -14), fontsize=9, color=C_GREEN)
    ax.set_xlabel("窗口工时（窗口·分钟）")
    ax.set_ylabel("超时风险 $P(W>\\tau)$（%）")
    ax.grid(**GRID)
    ax.legend()
    ax.set_title("预算–绩效前沿：同预算下换排班，超时风险大幅下降")
    _save(fig, path)


# ---------------------------------------------------------------------------
# fig9 边际收益
# ---------------------------------------------------------------------------
def fig_marginal(marg: np.ndarray, peak_slot: int, path: str):
    setup_style()
    fig, ax = plt.subplots(figsize=(5.8, 3.3))
    c = np.arange(2, 2 + len(marg))
    ax.plot(c, 100 * marg, "o-", color=C_BLUE, lw=2.0, ms=6)
    for i in range(len(c) - 1):
        ax.text((c[i] + c[i + 1]) / 2, 100 * (marg[i] + marg[i + 1]) / 2 + 1.2,
                f"−{100*(marg[i]-marg[i+1]):.1f}", fontsize=8, color=C_RED, ha="center")
    ax.set_xlabel("峰值时段开放窗口数 c")
    ax.set_ylabel("$P(W>\\tau)$（%）")
    ax.grid(**GRID)
    ax.set_title(f"峰值时段（第 {peak_slot} 格）加窗的边际收益递减")
    _save(fig, path)


# ---------------------------------------------------------------------------
# fig10 龙虎图
# ---------------------------------------------------------------------------
def fig_tornado(robust: pd.DataFrame, path: str):
    setup_style()
    piv = robust.pivot(index="scenario", columns="scheme", values="p_over")
    s0 = [c for c in piv.columns if c.startswith("S0")][0]
    s3 = [c for c in piv.columns if c.startswith("S3")][0]
    df = pd.DataFrame(dict(s0=100 * piv[s0], s3=100 * piv[s3]))
    df["gain"] = df["s0"] - df["s3"]
    df = df.sort_values("gain")
    fig, ax = plt.subplots(figsize=(7.2, 3.6))
    y = np.arange(len(df))
    ax.barh(y - 0.18, df["s0"], height=0.34, color=C_GRAY, label="S0 现行")
    ax.barh(y + 0.18, df["s3"], height=0.34, color=C_BLUE, label="S3 建议")
    for i, (a, b) in enumerate(zip(df["s0"], df["s3"])):
        ax.text(a + 1.0, i - 0.18, f"{a:.0f}", va="center", fontsize=8, color="#555555")
        ax.text(b + 1.0, i + 0.18, f"{b:.0f}", va="center", fontsize=8, color=C_BLUE)
    ax.set_yticks(y)
    ax.set_yticklabels(df.index, fontsize=8.6)
    ax.set_xlabel("超时风险 $P(W>\\tau)$（%）")
    ax.grid(axis="x", **GRID)
    ax.legend(loc="lower right")
    ax.set_title("稳健性：七种设定下，建议做法始终低于现行做法")
    _save(fig, path)


# ---------------------------------------------------------------------------
# fig11 稳定性
# ---------------------------------------------------------------------------
def fig_stability(seeds: pd.DataFrame, boot: pd.DataFrame, path: str):
    setup_style()
    fig, axes = plt.subplots(1, 2, figsize=(8.0, 3.2))
    ax = axes[0]
    ax.hist(100 * seeds["d_p_over"], bins=12, color=C_BLUE, alpha=0.85,
            edgecolor="white")
    ax.axvline(100 * seeds["d_p_over"].mean(), color=C_RED, ls="--", lw=1.2,
               label=f"均值 {100*seeds['d_p_over'].mean():.1f} 个百分点")
    ax.set_xlabel("配对差 $\\Delta P(W>\\tau)$（百分点，S0 − S3）")
    ax.set_ylabel("频数")
    ax.legend()
    ax.grid(axis="y", **GRID)
    ax.set_title("20 个随机种子下的方案差")

    ax = axes[1]
    ax.scatter(100 * boot["p_over_S0"], 100 * boot["p_over_S3"], s=14,
               color=C_ORANGE, alpha=0.7)
    lim = [0, 100 * max(boot[["p_over_S0", "p_over_S3"]].values.max(), 0.5) * 1.05]
    ax.plot(lim, lim, color=C_GRAY, ls=":", lw=0.9)
    ax.set_xlabel("S0 的超时风险（%）")
    ax.set_ylabel("S3 的超时风险（%）")
    ax.grid(**GRID)
    ax.set_title("到达率自助重采样：点全部落在对角线下方")
    _save(fig, path)


# ---------------------------------------------------------------------------
# fig12 Poisson 检验
# ---------------------------------------------------------------------------
def fig_poisson_check(arrivals: pd.DataFrame, path: str):
    setup_style()
    d = arrivals.copy()
    mean_by_slot = d.groupby("slot")["n_arrive"].transform("mean")
    d["pearson"] = (d["n_arrive"] - mean_by_slot) / np.sqrt(mean_by_slot.clip(lower=1))
    fig, axes = plt.subplots(1, 2, figsize=(8.0, 3.2))
    ax = axes[0]
    for i, (dt, g) in enumerate(d.groupby("date")):
        ax.scatter(g["slot"], g["n_arrive"], s=14, color=PALETTE[i % len(PALETTE)],
                   alpha=0.75, label=str(dt))
    ax.plot(sorted(d.slot.unique()), d.groupby("slot")["n_arrive"].mean().values,
            color="black", lw=1.2, label="时段均值")
    ax.set_xlabel("时段编号")
    ax.set_ylabel("到达数")
    ax.grid(axis="y", **GRID)
    ax.legend(fontsize=8, ncol=2)
    ax.set_title("各时段到达数（三天叠加）")

    ax = axes[1]
    ax.hist(d["pearson"], bins=14, density=True, color=C_BLUE, alpha=0.75,
            edgecolor="white", label="标准化残差")
    xs = np.linspace(-5, 5, 200)
    ax.plot(xs, np.exp(-xs ** 2 / 2) / np.sqrt(2 * np.pi), color=C_RED, lw=1.6,
            label="$N(0,1)$")
    ax.set_xlabel("$(N_{s,d}-\\bar N_s)/\\sqrt{\\bar N_s}$")
    ax.set_ylabel("密度")
    ax.legend()
    ax.set_title("Poisson 离散度检验的直观形式")
    _save(fig, path)


# ---------------------------------------------------------------------------
# fig13 forest
# ---------------------------------------------------------------------------
def fig_forest(paired: pd.DataFrame, path: str):
    setup_style()
    df = paired.copy()
    fig, axes = plt.subplots(1, 2, figsize=(8.2, 3.0))
    specs = [("d_mean_w", "d_mean_w_lo", "d_mean_w_hi", "平均等待差（分钟，S0 − 方案）", 1.0),
             ("d_p_over", "d_p_over_lo", "d_p_over_hi", "超时风险差（百分点，S0 − 方案）", 100.0)]
    for ax, (col, lo, hi, lab, sc) in zip(axes, specs):
        y = np.arange(len(df))
        vals = sc * df[col].to_numpy(float)
        los = sc * np.minimum(df[lo].to_numpy(float), df[hi].to_numpy(float))
        his = sc * np.maximum(df[lo].to_numpy(float), df[hi].to_numpy(float))
        ax.hlines(y, los, his, color=C_BLUE, lw=2.4, alpha=0.55)
        ax.plot(vals, y, "o", color=C_BLUE, ms=8, zorder=3)
        for yi, v in zip(y, vals):
            dy = -18 if yi == len(y) - 1 else 9
            ax.annotate(f"{v:+.2f}", (v, yi), textcoords="offset points",
                        xytext=(0, dy), ha="center", fontsize=8.5, color=C_BLUE)
        ax.axvline(0, color=C_GRAY, ls="--", lw=1.0)
        ax.set_yticks(y)
        _names = {"S1 共用一队": "S1 共用一队", "S2 混合道（1 快取窗口）": "S2 混合道"}
        ax.set_yticklabels([_names.get(x, x) for x in df["scheme"]], fontsize=9)
        ax.set_xlabel(lab)
        ax.grid(axis="x", **GRID)
        m = max(np.max(np.abs(los)), np.max(np.abs(his))) * 1.25
        ax.set_xlim(-m, m)
        ax.set_title("配对差与 95% 区间", fontsize=9.5)
    _save(fig, path)


# ---------------------------------------------------------------------------
# fig14 排班卡
# ---------------------------------------------------------------------------
def fig_schedule_card(schedule: pd.DataFrame, path: str):
    setup_style()
    c = schedule["proposed"].to_numpy(int)
    base = schedule["baseline"].to_numpy(int)
    fig, ax = plt.subplots(figsize=(8.4, 3.8))
    for k in range(1, max(c.max(), base.max()) + 1):
        for s in range(len(c)):
            cur = c[s] >= k
            old = base[s] >= k
            x0 = s * 5
            if cur and old:
                color, alpha = C_BLUE, 0.85
            elif cur and not old:
                color, alpha = C_GREEN, 0.95
            elif old and not cur:
                color, alpha = C_RED, 0.75
            else:
                continue
            ax.add_patch(mpatches.Rectangle((x0, k - 0.34), 5, 0.68, facecolor=color,
                                            alpha=alpha, edgecolor="white", lw=0.6))
    ax.set_yticks(range(1, max(c.max(), base.max()) + 1))
    ax.set_yticklabels([f"W{k}" for k in range(1, max(c.max(), base.max()) + 1)])
    ax.set_xlim(0, len(c) * 5)
    ax.set_xticks(np.arange(0, 125, 15))
    ax.set_xticklabels([clock_of(x) for x in np.arange(0, 125, 15)])
    ax.set_xlabel("时间")
    ax.grid(axis="x", **GRID)
    legend = [mpatches.Patch(color=C_BLUE, alpha=0.85, label="保持开放"),
              mpatches.Patch(color=C_GREEN, alpha=0.95, label="建议新增开放"),
              mpatches.Patch(color=C_RED, alpha=0.75, label="建议关闭")]
    ax.set_ylim(0.3, max(c.max(), base.max()) + 0.8)
    ax.legend(handles=legend, loc="upper center", bbox_to_anchor=(0.5, -0.32),
              ncol=3, fontsize=8.5)
    ax.set_title("建议排班卡：每个窗口开/关的具体时段")
    _save(fig, path)


# ---------------------------------------------------------------------------
# 统一入口
# ---------------------------------------------------------------------------
def make_all(outdir: str, data: Dict):
    os.makedirs(outdir, exist_ok=True)
    setup_style()
    p = lambda n: os.path.join(outdir, n)
    fig_capacity_gap(data["by_slot"], data["mean_service_min"], p("fig1_capacity.png"))
    fig_congestion_heatmap(data["arrivals"], data["by_slot"], p("fig2_congestion.png"))
    fig_slot_profile(data["tracking"], data["tau"], p("fig3_slot.png"))
    fig_service(data["svc"], data["mu_ln"], data["sigma_ln"], data["service_df"],
                p("fig4_service.png"))
    fig_wait_cdf(data["obs_wait"], data["sim_wait"], data["tau"], p("fig5_cdf.png"))
    fig_slope(data["comp"], data["name_map"], p("fig6_slope.png"))
    fig_gantt(data["sched"], p("fig7_gantt.png"))
    fig_frontier(data["front"], data["baseline_wm"], data["rec_wm"],
                 data["base_over"], data["rec_over"], p("fig8_frontier.png"))
    fig_marginal(data["marginal"], data["peak_slot"], p("fig9_marginal.png"))
    fig_tornado(data["robust"], p("fig10_tornado.png"))
    fig_stability(data["seeds"], data["boot"], p("fig11_stability.png"))
    fig_poisson_check(data["arrivals"], p("fig12_poisson.png"))
    fig_forest(data["paired"], p("fig13_forest.png"))
    fig_schedule_card(data["sched"], p("fig14_card.png"))
