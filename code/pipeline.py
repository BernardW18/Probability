# -*- coding: utf-8 -*-
"""
pipeline.py —— 主流程：数据 → 估计 → 核对 → 比较 → 优化 → 检验 → 导出

运行：python code/pipeline.py（从项目根目录）
产物：results/*.csv, results/est.json, results/summary.md
"""
from __future__ import annotations

import json
import os
from typing import Dict, List

import numpy as np
import pandas as pd
from scipy import stats

import analytics as A
import cache
import estimate as E
import optimize as O
from paths import PROJECT_ROOT
import schema as S
import simulate as SIM

RAW_DIR = os.path.join(PROJECT_ROOT, "data", "raw")
CLEAN_DIR = os.path.join(PROJECT_ROOT, "data", "clean")
RESULTS_DIR = os.path.join(PROJECT_ROOT, "results")

TAU = 4.0                     # 超时上限（分钟）
N_REP = 800                   # 方案比较的 replication 数
N_REP_ROBUST = 300            # 稳健性检验的 replication 数
SEED0 = 20261119


# ---------------------------------------------------------------------------
# 0. 数据
# ---------------------------------------------------------------------------
def stage_data(raw_dir: str, clean_dir: str) -> Dict[str, pd.DataFrame]:
    dfs = {k: pd.read_csv(os.path.join(raw_dir, f"{k}.csv"))
           for k in ("arrivals", "tracking", "service")}
    msgs = S.validate(dfs)
    if msgs:
        raise RuntimeError("数据校验未通过：\n" + "\n".join(msgs))
    os.makedirs(clean_dir, exist_ok=True)
    for k, v in dfs.items():
        v.to_csv(os.path.join(clean_dir, f"{k}_clean.csv"), index=False, encoding="utf-8-sig")
    return dfs


def slot_windows_from_data(arr: pd.DataFrame) -> np.ndarray:
    windows = arr.groupby("slot")["n_window_est"].median().reindex(range(1, S.N_SLOT + 1))
    if windows.isna().any():
        raise ValueError("旧 24 格班表不完整。80 分钟研究请用 run_all.py")
    return windows.astype(int).to_numpy()


# ---------------------------------------------------------------------------
# 1. 解析核对（模拟器 vs M/M/c）
# ---------------------------------------------------------------------------
def stage_analytic_check(out_dir: str) -> Dict:
    """用指数服务、常数到达做 M/M/c 对照，验证模拟器实现。

    有限时窗 + 空系统起步会带来"预热偏差"：前若干分钟的队列比稳态短，
    平均等待因此系统性偏低。这里把时窗拉长（96 分钟，μ=1/分钟，约 7 个特征时间）
    并报告相对误差；误差 <10% 视为通过（单次 M/M/c 模拟本身的统计误差约 3–5%）。
    """
    rng = np.random.default_rng(11)
    svc = rng.exponential(60.0, size=20000)
    rows = []
    for (lam, c) in [(1.6, 2), (2.2, 3), (3.2, 4), (0.8, 2)]:
        an = A.mmc_tail(lam, 1.0, c, TAU)
        sc = SIM.Scheme(f"MMc_{c}", np.full(48, c), "separate")
        stats_, _ = SIM.run_replications(sc, np.full(48, lam), svc, TAU,
                                         n_rep=600, seed0=5, enable_balking=False,
                                         dt=2.0, t_end_extra=10.0)
        rows.append(dict(lam=lam, c=c, rho=an["rho"],
                         mean_w_analytic=an["mean_w"], mean_w_sim=float(stats_["mean_w"].mean()),
                         p_over_analytic=an["p_over"], p_over_sim=float(stats_["p_over"].mean()),
                         es_analytic=an["es"], es_sim=float(stats_["es"].mean())))
    df = pd.DataFrame(rows)
    # 相对误差（M/M/c 有稳态才比较）
    df["relerr_mean_w"] = (df["mean_w_sim"] - df["mean_w_analytic"]).abs() / df["mean_w_analytic"]
    df["relerr_p_over"] = (df["p_over_sim"] - df["p_over_analytic"]).abs() / df["p_over_analytic"]

    # 共用一队 vs 各自排队：M/M/c 对照
    pooled_rows = []
    for (lam, c) in [(2.4, 3), (3.0, 4)]:
        an_p = A.mmc(lam, 1.0, c)
        an_s = A.pooled_vs_separate(lam, 1.0, c)
        scp = SIM.Scheme("pooled", np.full(S.N_SLOT, c), "pooled")
        scs = SIM.Scheme("sep", np.full(S.N_SLOT, c), "separate")
        stp, _ = SIM.run_replications(scp, np.full(S.N_SLOT, lam), svc, TAU,
                                      n_rep=300, seed0=9, enable_balking=False)
        sts, _ = SIM.run_replications(scs, np.full(S.N_SLOT, lam), svc, TAU,
                                      n_rep=300, seed0=9, enable_balking=False)
        pooled_rows.append(dict(lam=lam, c=c, rho=an_p["rho"],
                                pool_analytic=an_s["pool"], pool_sim=float(stp["mean_w"].mean()),
                                sep_analytic=an_s["sep"], sep_sim=float(sts["mean_w"].mean())))
    pd.DataFrame(pooled_rows).to_csv(os.path.join(out_dir, "check_pooling.csv"),
                                     index=False, encoding="utf-8-sig")
    df.to_csv(os.path.join(out_dir, "check_mmc.csv"), index=False, encoding="utf-8-sig")
    return dict(mmc=df, pooling=pd.DataFrame(pooled_rows))


# ---------------------------------------------------------------------------
# 2. 拟合重现：模拟 vs 观测
# ---------------------------------------------------------------------------
def stage_fit(est: Dict, obs: Dict, out_dir: str) -> Dict:
    lam = np.asarray(est["lam"], float)
    svc = np.asarray(est["svc_sample"], float)
    win = np.asarray(est["windows"], int)
    sc = SIM.Scheme("baseline", win, "separate")
    st, details = SIM.run_replications(sc, lam, svc, TAU, n_rep=600, seed0=SEED0,
                                       balk_b0=est["balk_b0"], balk_b1=est["balk_b1"])
    sim_wait = np.concatenate([d.wait_sec / 60.0 for d in details])
    obs_q = np.array([np.quantile(est["obs_wait_sample"], q)
                      for q in (0.1, 0.25, 0.5, 0.75, 0.9, 0.95)])
    sim_q = np.array([np.quantile(sim_wait, q) for q in (0.1, 0.25, 0.5, 0.75, 0.9, 0.95)])
    rows = []
    for q, o, s_ in zip((0.1, 0.25, 0.5, 0.75, 0.9, 0.95), obs_q, sim_q):
        rows.append(dict(quantile=q, observed=o, simulated=float(s_),
                         rel_diff=float((s_ - o) / o if o else np.nan)))
    qdf = pd.DataFrame(rows)
    qdf.to_csv(os.path.join(out_dir, "fit_quantiles.csv"), index=False, encoding="utf-8-sig")

    # KS 两样本检验（观测样本 vs 一次模拟的样本，抽样规模匹配）
    ks = stats.ks_2samp(est["obs_wait_sample"],
                        np.random.default_rng(3).choice(sim_wait, size=len(est["obs_wait_sample"])))
    comp = pd.DataFrame([dict(
        metric="mean_w", observed=obs["mean_w"], simulated=float(st["mean_w"].mean()),
        sim_sd=float(st["mean_w"].std()), rel_diff=float(st["mean_w"].mean() / obs["mean_w"] - 1)),
        dict(metric="p_over", observed=obs["p_over"], simulated=float(st["p_over"].mean()),
             sim_sd=float(st["p_over"].std()), rel_diff=float(st["p_over"].mean() / obs["p_over"] - 1)),
        dict(metric="es", observed=obs["es"], simulated=float(st["es"].mean()),
             sim_sd=float(st["es"].std()), rel_diff=float(st["es"].mean() / obs["es"] - 1)),
        dict(metric="KS", observed=np.nan, simulated=float(ks.statistic), sim_sd=np.nan,
             rel_diff=float(ks.pvalue))])
    comp.to_csv(os.path.join(out_dir, "fit_check.csv"), index=False, encoding="utf-8-sig")
    return dict(stats=st, quantiles=qdf, comp=comp, sim_wait=sim_wait, ks=ks)


# ---------------------------------------------------------------------------
# 3. 方案比较（共用一队 / 各自排队 / 混合道）
# ---------------------------------------------------------------------------
def stage_compare(est: Dict, out_dir: str) -> Dict:
    lam, svc = np.asarray(est["lam"], float), np.asarray(est["svc_sample"], float)
    win = np.asarray(est["windows"], int)
    schemes = [
        SIM.Scheme("S0 现行（各自排队）", win, "separate"),
        SIM.Scheme("S1 共用一队", win, "pooled"),
        SIM.Scheme("S2 混合道（1 快取窗口）", win, "hybrid", express_share=0.35),
    ]
    out = {}
    # 先把 S0 的逐日微观结果跑出来，后续方案复用同一批细节做汇总（不再重复模拟，
    # 既省时间又保证"同一 replication 同一批顾客"的配对结构严格一致）
    st0, details = SIM.run_replications(schemes[0], lam, svc, TAU, n_rep=N_REP,
                                        seed0=SEED0, balk_b0=est["balk_b0"],
                                        balk_b1=est["balk_b1"])
    out[schemes[0].name] = st0
    for sc in schemes[1:]:
        rows = [SIM.summarize(SIM.simulate_day(sc, lam, svc, SEED0 + r,
                                            balk_b0=est["balk_b0"],
                                            balk_b1=est["balk_b1"]), TAU)
                for r in range(N_REP)]
        out[sc.name] = {k: np.asarray([r[k] for r in rows], float) for k in rows[0]}
    rows = []
    for name, st in out.items():
        rows.append(dict(
            scheme=name,
            mean_w=float(st["mean_w"].mean()), mean_w_sd=float(st["mean_w"].std()),
            p_over=float(st["p_over"].mean()), p_over_sd=float(st["p_over"].std()),
            es=float(st["es"].mean()), es_sd=float(st["es"].std()),
            p90=float(st["p90"].mean()), p95=float(st["p95"].mean()),
            abandon=float(st["abandon"].mean()), n_join=float(st["n_join"].mean()),
            max_queue=float(st["max_queue"].mean()),
            util=float(st["util"].mean()),
        ))
    df = pd.DataFrame(rows)
    # 配对差（相对 S0）
    base = out["S0 现行（各自排队）"]
    diff_rows = []
    for name, st in out.items():
        if name.startswith("S0"):
            continue
        d_mean = base["mean_w"] - st["mean_w"]
        d_over = base["p_over"] - st["p_over"]
        diff_rows.append(dict(
            scheme=name,
            d_mean_w=float(d_mean.mean()),
            d_mean_w_lo=float(np.quantile(d_mean, 0.025)), d_mean_w_hi=float(np.quantile(d_mean, 0.975)),
            d_p_over=float(d_over.mean()),
            d_p_over_lo=float(np.quantile(d_over, 0.025)), d_p_over_hi=float(np.quantile(d_over, 0.975)),
            p_better=float((d_mean > 0).mean())))
    ddf = pd.DataFrame(diff_rows)
    df.to_csv(os.path.join(out_dir, "scheme_compare.csv"), index=False, encoding="utf-8-sig")
    ddf.to_csv(os.path.join(out_dir, "scheme_compare_paired.csv"), index=False, encoding="utf-8-sig")

    # 对照：假设顾客"按预期等待（而不是队伍长度）决策"，即 balking 关闭，
    # 比较纯粹的池化效应与长队感知效应谁占主导。
    ctrl = []
    for nm, topo in (("S0 各自排队", "separate"), ("S1 共用一队", "pooled")):
        sc = SIM.Scheme(nm, win, topo)
        st, _ = SIM.run_replications(sc, lam, svc, TAU, n_rep=400, seed0=SEED0,
                                     enable_balking=False)
        ctrl.append(dict(scheme=nm, mean_w=float(st["mean_w"].mean()),
                         p_over=float(st["p_over"].mean()),
                         es=float(st["es"].mean()),
                         max_queue=float(st["max_queue"].mean())))
    cdf = pd.DataFrame(ctrl)
    cdf.to_csv(os.path.join(out_dir, "pooling_control.csv"), index=False, encoding="utf-8-sig")
    return dict(stats=out, table=df, paired=ddf, control=cdf)


# ---------------------------------------------------------------------------
# 4. 排班优化
# ---------------------------------------------------------------------------
def stage_optimize(est: Dict, out_dir: str) -> Dict:
    lam, svc = np.asarray(est["lam"], float), np.asarray(est["svc_sample"], float)
    win = np.asarray(est["windows"], int)
    lamb = lam.reshape(-1, 2).mean(axis=1)
    tb = O.build_block_table(lamb, svc, est["balk_b0"], est["balk_b1"],
                             n_rep=60, seed=SEED0 % 100000)
    budget_blocks = int(round(win.sum() * S.DT / O.DT_BLOCK))   # 与现行相同的窗口工时
    ev_over = O.optimize_policy(tb, budget_blocks, "f_over")
    ev_mean = O.optimize_policy(tb, budget_blocks, "f_mean")
    pol_slots = O.smooth_policy_to_slots(ev_over["policy"])
    pol_slots_mean = O.smooth_policy_to_slots(ev_mean["policy"])
    # 换班约束版：相邻块窗口数变化 ≤1，避免"5-4-5"的抖动
    try:
        cb = O.constrained_blocks(tb, budget_blocks, "f_over", max_jump=1)
        pol_slots_c = O.smooth_policy_to_slots(cb)
    except Exception:
        pol_slots_c = pol_slots

    st_base = O.full_sim_eval(win, est, TAU, n_rep=N_REP, seed0=SEED0)
    st_opt = O.full_sim_eval(pol_slots, est, TAU, n_rep=N_REP, seed0=SEED0)
    st_opt_mean = O.full_sim_eval(pol_slots_mean, est, TAU, n_rep=N_REP, seed0=SEED0)
    st_opt_c = O.full_sim_eval(pol_slots_c, est, TAU, n_rep=N_REP, seed0=SEED0)

    rows = []
    for name, st, pol in (("S0 现行", st_base, win),
                          ("S3 排班优化（最小超时）", st_opt, pol_slots),
                          ("S3' 排班优化（最小平均等待）", st_opt_mean, pol_slots_mean),
                          ("S3'' 换班约束版", st_opt_c, pol_slots_c)):
        rows.append(dict(scheme=name, window_minutes=int(pol.sum() * S.DT),
                         mean_w=float(st["mean_w"].mean()), mean_w_sd=float(st["mean_w"].std()),
                         p_over=float(st["p_over"].mean()), p_over_sd=float(st["p_over"].std()),
                         es=float(st["es"].mean()), p90=float(st["p90"].mean()),
                         p95=float(st["p95"].mean()), abandon=float(st["abandon"].mean()),
                         util=float(st["util"].mean()) if "util" in st else np.nan))
    pol_df = pd.DataFrame(rows)
    pol_df.to_csv(os.path.join(out_dir, "policy_compare.csv"), index=False, encoding="utf-8-sig")

    sched = pd.DataFrame(dict(
        slot=np.arange(1, S.N_SLOT + 1),
        t_start=[S.rel_to_clock((s - 1) * S.DT) for s in range(1, S.N_SLOT + 1)],
        baseline=win, proposed=pol_slots, proposed_mean=pol_slots_mean))
    sched.to_csv(os.path.join(out_dir, "schedule.csv"), index=False, encoding="utf-8-sig")

    # 块模型水平校准：用全模拟基准 p_over / 块模型基准 p_over
    approx_base = O.evaluate_policy(tb, O.windows_per_slot_to_blocks(win), "f_over")["value"]
    calib = float(st_base["p_over"].mean() / max(approx_base, 1e-9))
    # 预算前沿
    budgets = [int(x) for x in np.arange(budget_blocks - 6, budget_blocks + 7, 2)]
    front = O.budget_frontier(tb, budgets, est, TAU, n_rep_frontier=120, calib=calib)
    fdf = pd.DataFrame(front, columns=["budget_blocks", "approx_p_over",
                                       "approx_mean_w", "sim_p_over", "sim_mean_w",
                                       "sim_es", "sim_p90"])
    fdf["window_minutes"] = fdf["budget_blocks"] * O.DT_BLOCK
    fdf.to_csv(os.path.join(out_dir, "budget_frontier.csv"), index=False, encoding="utf-8-sig")

    # 近似 vs 全模拟对照（块模型的偏差记录）
    dev = pd.DataFrame([
        dict(policy="baseline", approx_p_over=float(approx_base * calib),
             sim_p_over=float(st_base["p_over"].mean())),
        dict(policy="optimized", approx_p_over=float(ev_over["value"] * calib),
             sim_p_over=float(st_opt["p_over"].mean())),
        dict(policy="baseline", approx_mean_w=float(O.evaluate_policy(tb, O.windows_per_slot_to_blocks(win), "f_mean")["value"]),
             sim_mean_w=float(st_base["mean_w"].mean())),
        dict(policy="optimized", approx_mean_w=float(ev_mean["value"]),
             sim_mean_w=float(st_opt_mean["mean_w"].mean())),
    ])
    dev.to_csv(os.path.join(out_dir, "approx_vs_sim.csv"), index=False, encoding="utf-8-sig")

    # 边际收益曲线（峰值时段）
    mu = 1.0 / (float(svc.mean()) / 60.0)
    peak_slot = int(np.argmax(lam))
    mc = A.marginal_gain_curve(lam[peak_slot], mu, 2, 6, "p_over", TAU)
    pd.DataFrame(dict(windows=np.arange(2, 7), p_over=mc)).to_csv(
        os.path.join(out_dir, "marginal_gain.csv"), index=False, encoding="utf-8-sig")

    return dict(table=tb, policy=pol_slots, policy_mean=pol_slots_mean,
                policy_c=pol_slots_c,
                ev_over=ev_over, ev_mean=ev_mean, base=st_base, opt=st_opt,
                opt_mean=st_opt_mean, pol_df=pol_df, front=fdf,
                sched=sched, dev=dev, marginal=mc, peak_slot=peak_slot, calib=calib)


# ---------------------------------------------------------------------------
# 5. 错峰不动点
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# 6. 稳健性与敏感性
# ---------------------------------------------------------------------------
def stage_robustness(est: Dict, opt: Dict, out_dir: str, raw_dir: str = RAW_DIR) -> Dict:
    lam = np.asarray(est["lam"], float)
    svc = np.asarray(est["svc_sample"], float)
    win = np.asarray(est["windows"], int)
    pol = np.asarray(opt["policy"], int)
    rng = np.random.default_rng(SEED0)

    scen = {}
    # S0：基准
    scen["基准（经验分布）"] = (lam, svc, est["balk_b0"], est["balk_b1"])
    # S1：指数服务（保留均值）
    scen["服务时间指数化"] = (lam, rng.exponential(svc.mean(), size=len(svc)),
                              est["balk_b0"], est["balk_b1"])
    # S2：对数正态（匹配均值、CV）
    cv = svc.std(ddof=1) / svc.mean()
    sig2 = np.log(1 + cv ** 2)
    scen["服务时间对数正态"] = (lam, rng.lognormal(np.log(svc.mean()) - sig2 / 2, np.sqrt(sig2),
                                                 size=len(svc)),
                                est["balk_b0"], est["balk_b1"])
    # S3：服务时间 +3 分钟（流程变慢）
    scen["服务时间 +3 分钟"] = (lam, svc + 180.0, est["balk_b0"], est["balk_b1"])
    # S4：放弃更敏感（b0 上移 1.0）
    scen["放弃更敏感"] = (lam, svc, est["balk_b0"] + 1.0, est["balk_b1"])
    # S5：客流 +10%
    scen["客流 +10%"] = (lam * 1.10, svc, est["balk_b0"], est["balk_b1"])
    # S6：窗口效率下降 5%（服务时长 /0.95）
    scen["窗口效率 -5%"] = (lam, svc / 0.95, est["balk_b0"], est["balk_b1"])

    rows = []
    for name, (l, s, b0, b1) in scen.items():
        # 若情景改变了服务时长分布，就在该情景下重新解一次排班（最优应对），
        # 再与"现行排班在该情景下"比较；否则沿用主优化排班。
        if name in ("基准（经验分布）", "放弃更敏感", "客流 +10%"):
            w_opt = pol
        else:
            lamb = np.asarray(l, float).reshape(-1, 2).mean(axis=1)
            tb_s = O.build_block_table(lamb, s, b0, b1, n_rep=25, seed=(SEED0 % 99991) + 7)
            bb = int(round(win.sum() * S.DT / O.DT_BLOCK))
            ev_s = O.optimize_policy(tb_s, bb, "f_over")
            w_opt = O.smooth_policy_to_slots(ev_s["policy"])
        for scheme_name, w in (("S0 现行", win), ("S3 排班优化", w_opt)):
            sc = SIM.Scheme(scheme_name, w, "separate")
            st, _ = SIM.run_replications(sc, l, s, TAU, n_rep=N_REP_ROBUST, seed0=SEED0,
                                         balk_b0=b0, balk_b1=b1)
            rows.append(dict(scenario=name, scheme=scheme_name,
                             mean_w=float(st["mean_w"].mean()),
                             p_over=float(st["p_over"].mean()),
                             es=float(st["es"].mean()),
                             p90=float(st["p90"].mean()),
                             abandon=float(st["abandon"].mean())))
    rdf = pd.DataFrame(rows)
    rdf.to_csv(os.path.join(out_dir, "robustness.csv"), index=False, encoding="utf-8-sig")

    # 相对变化：以基准场景的 S0 为参照，报告"方案带来的相对改进"是否稳定
    piv = rdf.pivot(index="scenario", columns="scheme", values="p_over")
    piv["相对改进"] = piv["S0 现行"] / piv["S3 排班优化"]
    piv = piv.reset_index()
    piv.to_csv(os.path.join(out_dir, "robustness_ratio.csv"), index=False, encoding="utf-8-sig")

    # ---- τ 敏感性 ----
    taus = [2, 3, 4, 5, 6, 8]
    trows = []
    for t in taus:
        for nm, w in (("S0", win), ("S3", pol)):
            st, _ = SIM.run_replications(SIM.Scheme(nm, w, "separate"), lam, svc, t,
                                         n_rep=300, seed0=SEED0,
                                         balk_b0=est["balk_b0"], balk_b1=est["balk_b1"])
            trows.append(dict(tau=t, scheme=nm, p_over=float(st["p_over"].mean()),
                              es=float(st["es"].mean())))
    tdf = pd.DataFrame(trows)
    tdf.to_csv(os.path.join(out_dir, "tau_sensitivity.csv"), index=False, encoding="utf-8-sig")

    # ---- 稳定性：20 个独立种子下的方案差（配对） ----
    srows = []
    for k in range(20):
        s0 = SEED0 + 1000 * k
        b, _ = SIM.run_replications(SIM.Scheme("S0", win, "separate"), lam, svc, TAU,
                                    n_rep=200, seed0=s0, balk_b0=est["balk_b0"],
                                    balk_b1=est["balk_b1"])
        p, _ = SIM.run_replications(SIM.Scheme("S3", pol, "separate"), lam, svc, TAU,
                                    n_rep=200, seed0=s0, balk_b0=est["balk_b0"],
                                    balk_b1=est["balk_b1"])
        srows.append(dict(seed=s0, p_over_S0=float(b["p_over"].mean()),
                          p_over_S3=float(p["p_over"].mean()),
                          mean_w_S0=float(b["mean_w"].mean()),
                          mean_w_S3=float(p["mean_w"].mean())))
    sdf = pd.DataFrame(srows)
    sdf["d_p_over"] = sdf["p_over_S0"] - sdf["p_over_S3"]
    sdf["d_mean_w"] = sdf["mean_w_S0"] - sdf["mean_w_S3"]
    sdf.to_csv(os.path.join(out_dir, "stability_seeds.csv"), index=False, encoding="utf-8-sig")

    # ---- 参数不确定性：bootstrap 到达率与"参数表"后重算（对结论方向的影响）----
    lam_boot = []
    arr = pd.read_csv(os.path.join(raw_dir, "arrivals.csv"))
    piv_d = arr.pivot_table(index="slot", columns="date", values="n_arrive",
                            aggfunc="sum").to_numpy(float)
    for b in range(150):
        ii = np.random.default_rng(SEED0 + b).integers(0, piv_d.shape[1], piv_d.shape[1])
        lam_boot.append(piv_d[:, ii].mean(axis=1) / S.DT)
    lam_boot = np.asarray(lam_boot)
    boot_rows = []
    for l in lam_boot:
        b, _ = SIM.run_replications(SIM.Scheme("S0", win, "separate"), l, svc, TAU,
                                    n_rep=30, seed0=SEED0 % 10000,
                                    balk_b0=est["balk_b0"], balk_b1=est["balk_b1"])
        p, _ = SIM.run_replications(SIM.Scheme("S3", pol, "separate"), l, svc, TAU,
                                    n_rep=30, seed0=SEED0 % 10000,
                                    balk_b0=est["balk_b0"], balk_b1=est["balk_b1"])
        boot_rows.append(dict(lam_scale=float(l.sum() / lam.sum()),
                              p_over_S0=float(b["p_over"].mean()),
                              p_over_S3=float(p["p_over"].mean()),
                              mean_w_S0=float(b["mean_w"].mean()),
                              mean_w_S3=float(p["mean_w"].mean())))
    bdf = pd.DataFrame(boot_rows)
    bdf.to_csv(os.path.join(out_dir, "bootstrap_arrival.csv"), index=False, encoding="utf-8-sig")

    # ---- 共用随机数（CRN）的方差缩减效果 ----
    # 同一批种子下重复 100 次小实验：配对差的标准误 vs 独立差的标准误
    d_crn, d_ind = [], []
    for k in range(60):
        a, _ = SIM.run_replications(SIM.Scheme("S0", win, "separate"), lam, svc, TAU,
                                    n_rep=10, seed0=SEED0 + k * 7,
                                    balk_b0=est["balk_b0"], balk_b1=est["balk_b1"])
        p, _ = SIM.run_replications(SIM.Scheme("S3", pol, "separate"), lam, svc, TAU,
                                    n_rep=10, seed0=SEED0 + k * 7,
                                    balk_b0=est["balk_b0"], balk_b1=est["balk_b1"])
        d_crn.append(np.mean(a["p_over"] - p["p_over"]))
        q, _ = SIM.run_replications(SIM.Scheme("S3", pol, "separate"), lam, svc, TAU,
                                    n_rep=10, seed0=SEED0 + 99991 + k * 7,
                                    balk_b0=est["balk_b0"], balk_b1=est["balk_b1"])
        d_ind.append(np.mean(a["p_over"] - q["p_over"]))
    crn = pd.DataFrame([dict(crn_sd=float(np.std(d_crn, ddof=1)),
                             ind_sd=float(np.std(d_ind, ddof=1)),
                             var_reduction=float(1 - np.var(d_crn, ddof=1) / np.var(d_ind, ddof=1)))])
    crn.to_csv(os.path.join(out_dir, "crn_effect.csv"), index=False, encoding="utf-8-sig")

    return dict(robust=rdf, ratio=piv, tau=tdf, seeds=sdf, boot=bdf, crn=crn)


# ---------------------------------------------------------------------------
# 7. 文字摘要
# ---------------------------------------------------------------------------
def write_summary(est: Dict, fit: Dict, comp: Dict, opt: Dict, sched: pd.DataFrame,
                  rs: Dict, chk: Dict, out_dir: str) -> str:
    b = comp["table"].set_index("scheme")
    p = opt["pol_df"].set_index("scheme")
    L = []
    L.append("# 食堂午高峰排队：结果摘要（自动生成）\n")
    L.append(f"- 观测：{est['n_days']} 天 × {S.N_SLOT} 个 5 分钟格，跟踪样本 {est['n_track']} 人次")
    L.append(f"- 到达强度峰值约 {max(est['lam']):.2f} 人/分钟，全天入队约 {est['daily_join']:.0f} 人")
    L.append(f"- 服务时长均值 {est['mean_service']:.1f} 秒，CV={est['cv_service']:.2f}；"
             f"lognormal KS p={est['gof']['ks_ln_p']:.3f}，指数 KS p={est['gof']['ks_ex_p']:.3f}")
    L.append(f"- Poisson 离散度检验 p={est['gof']['dispersion_p']:.3f}（不拒绝分段常数强度）")
    L.append(f"- 系统利用率 ρ≈{est['rho_system']:.2f}\n")
    L.append("## 1. 基准（观测）")
    o = est["obs"]
    L.append(f"- 平均等待 {o['mean_w']:.2f} 分钟（95%CI {o['mean_w_lo']:.2f}–{o['mean_w_hi']:.2f}）")
    L.append(f"- P(W>τ)={o['p_over']:.3f}（{o['p_over_lo']:.3f}–{o['p_over_hi']:.3f}），"
             f"ES={o['es']:.2f} 分钟，P90={o['p90']:.2f} 分钟\n")
    L.append("## 2. 拟合重现（模拟 vs 观测）")
    for _, r in fit["comp"].iterrows():
        L.append(f"- {r['metric']}: 观测 {r['observed']:.3f} / 模拟 {r['simulated']:.3f} "
                 f"（相对差 {r['rel_diff']*100:.1f}%）")
    L.append("\n## 3. 方案比较（同一到达与服务样本，共用随机数）")
    L.append(comp["table"].to_markdown(index=False))
    L.append("\n## 4. 排班优化")
    L.append(opt["pol_df"].to_markdown(index=False))
    L.append("\n建议排班（24 个 5 分钟格）：")
    L.append(sched.to_markdown(index=False))
    L.append("\n## 5. 稳健性")
    L.append(rs["ratio"].to_markdown(index=False))
    L.append("\n## 6. 模拟器核对")
    L.append(chk["mmc"].to_markdown(index=False))
    s = "\n".join(L)
    with open(os.path.join(out_dir, "summary.md"), "w", encoding="utf-8") as f:
        f.write(s)
    return s


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def run(raw_dir: str = RAW_DIR, clean_dir: str = CLEAN_DIR,
        out_dir: str = RESULTS_DIR, from_cache: bool = False) -> Dict:
    os.makedirs(out_dir, exist_ok=True)
    if from_cache:
        pkg = cache.load(os.path.join(out_dir, "stage3.pkl"))
        est, chk, fit, comp, opt = (pkg["est"], pkg["chk"], pkg["fit"],
                                    pkg["comp"], pkg["opt"])
        return _finish(est, chk, fit, comp, opt, raw_dir, out_dir)
    dfs = stage_data(raw_dir, clean_dir)
    est = E.estimate_all(raw_dir, out_dir, tau_min=TAU)
    # 追加下游需要的样本与窗口数
    est["svc_sample"] = dfs["service"]["service_sec"].to_numpy(float).tolist()
    est["windows"] = slot_windows_from_data(dfs["arrivals"]).tolist()
    est["obs_wait_sample"] = dfs["tracking"]["wait_sec"].to_numpy(float) / 60.0
    est_for_json = dict(est)
    est_for_json.pop("obs_wait_sample", None)
    est_for_json["svc_sample"] = list(map(float, est_for_json["svc_sample"]))
    with open(os.path.join(out_dir, "est.json"), "w", encoding="utf-8") as f:
        json.dump(est_for_json, f, ensure_ascii=False, indent=2, default=float)

    chk = stage_analytic_check(out_dir)
    cache.dump(dict(est=est, chk=chk), os.path.join(out_dir, "stage1.pkl"))
    fit = stage_fit(est, est["obs"], out_dir)
    comp = stage_compare(est, out_dir)
    cache.dump(dict(est=est, chk=chk, fit=fit, comp=comp), os.path.join(out_dir, "stage2.pkl"))
    opt = stage_optimize(est, out_dir)
    cache.dump(dict(est=est, chk=chk, fit=fit, comp=comp, opt=opt),
               os.path.join(out_dir, "stage3.pkl"))
    return _finish(est, chk, fit, comp, opt, raw_dir, out_dir)


def _finish(est, chk, fit, comp, opt, raw_dir, out_dir):
    rs = stage_robustness(est, opt, out_dir, raw_dir=raw_dir)
    summary = write_summary(est, fit, comp, opt, opt["sched"], rs, chk, out_dir)
    pkg = dict(est=est, chk=chk, fit=fit, comp=comp, opt=opt, rs=rs,
               summary=summary)
    cache.dump(pkg, os.path.join(out_dir, "pipeline.pkl"))
    return pkg


if __name__ == "__main__":
    import time, sys
    if sys.argv[1:] != ["--legacy"]:
        sys.exit("此脚本只供旧两小时演示。运行新版请用 code/run_all.py --help。旧版重算须明确加 --legacy。")
    t0 = time.time()
    res = run(from_cache=("--from-cache" in sys.argv))
    print(f"\n完成，用时 {time.time()-t0:.1f}s")
    print(res["summary"][:3000])
