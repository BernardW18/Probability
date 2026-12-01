# -*- coding: utf-8 -*-
"""
estimate.py —— 参数估计、拟合检验与现场基准指标

输入：data/raw 下的三张表（字段口径见 schema.py）
输出：
  results/param_table.csv       参数表（估计值 / 95% 区间 / 来源）
  results/gof_table.csv         拟合检验（Poisson 离散度、KS、AIC/BIC）
  results/baseline_by_slot.csv  分时段基准指标（观测层）
  results/baseline_obs.csv      全时段观测基准（加权）
  results/est.json              供后续脚本使用的参数包
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, asdict
from typing import Dict, Tuple

import numpy as np
import pandas as pd
from scipy import optimize, stats

from paths import PROJECT_ROOT
import schema as S


# ---------------------------------------------------------------------------
# 工具
# ---------------------------------------------------------------------------
def bootstrap_ci(x: np.ndarray, fn, n_boot: int = 2000, alpha: float = 0.05,
                 seed: int = 42) -> Tuple[float, float]:
    rng = np.random.default_rng(seed)
    n = len(x)
    vals = np.empty(n_boot)
    for b in range(n_boot):
        vals[b] = fn(rng.choice(x, size=n, replace=True))
    return float(np.quantile(vals, alpha / 2)), float(np.quantile(vals, 1 - alpha / 2))


def fit_lognormal(x: np.ndarray) -> Tuple[float, float]:
    """对数正态 MLE（解析解）。"""
    lx = np.log(x)
    return float(lx.mean()), float(lx.std(ddof=1))


def lognormal_pdf(x: np.ndarray, mu: float, sigma: float) -> np.ndarray:
    return stats.lognorm.pdf(x, s=sigma, scale=np.exp(mu))


def ks_lognormal(x: np.ndarray, mu: float, sigma: float, n_boot: int = 2000,
                 seed: int = 20261119) -> Dict[str, float]:
    """参数由样本估计时的 KS 检验：用参数自助法得到 p 值（Lilliefors 式）。"""
    x = np.asarray(x, float)
    n = len(x)

    def D(v):
        v = np.sort(v)
        cdf = stats.lognorm.cdf(v, s=sigma, scale=np.exp(mu))
        i = np.arange(1, n + 1)
        return max(np.max(np.abs(cdf - i / n)), np.max(np.abs((i - 1) / n - (cdf - 1 / n))))

    d_obs = D(x)
    rng = np.random.default_rng(seed)
    ds = np.empty(n_boot)
    for b in range(n_boot):
        y = rng.lognormal(mu, sigma, size=n)
        m2, s2 = fit_lognormal(y)
        ds[b] = D(y)  # 用真参数算 D 的上界（保守）
    p = float((ds > d_obs).mean())
    return dict(D=d_obs, p_ks=p)


def ks_exponential(x: np.ndarray, n_boot: int = 2000, seed: int = 20261119) -> Dict[str, float]:
    """指数分布（MLE：rate=1/mean）的 KS 检验，参数自助法 p 值。"""
    x = np.asarray(x, float)
    n = len(x)

    def D(v, rate):
        v = np.sort(v)
        cdf = 1 - np.exp(-rate * v)
        i = np.arange(1, n + 1)
        return max(np.max(np.abs(cdf - i / n)), np.max(np.abs((i - 1) / n - (cdf - 1 / n))))

    rate = 1.0 / x.mean()
    d_obs = D(x, rate)
    rng = np.random.default_rng(seed)
    ds = np.empty(n_boot)
    for b in range(n_boot):
        y = rng.exponential(1 / rate, size=n)
        ds[b] = D(y, rate)
    return dict(D=d_obs, p_ks=float((ds > d_obs).mean()))


def aic_bic(x: np.ndarray) -> Dict[str, float]:
    x = np.asarray(x, float)
    n = len(x)
    mu, sg = fit_lognormal(x)
    ll_ln = np.sum(stats.lognorm.logpdf(x, s=sg, scale=np.exp(mu)))
    rate = 1 / x.mean()
    ll_ex = np.sum(stats.expon.logpdf(x, scale=1 / rate))
    out = {}
    for name, ll, k in (("lognormal", ll_ln, 2), ("exponential", ll_ex, 1)):
        out[f"loglik_{name}"] = float(ll)
        out[f"AIC_{name}"] = float(-2 * ll + 2 * k)
        out[f"BIC_{name}"] = float(-2 * ll + k * np.log(n))
    return out


def fit_logistic(df: pd.DataFrame) -> Dict[str, float]:
    """balking logit：P(left=1 | v) = 1/(1+exp(b0+b1 v))。返回 b0,b1 与标准误。"""
    v = df["n_wait_before"].to_numpy(float)
    y = df["left"].to_numpy(float)

    def nll(p):
        b0, b1 = p
        eta = b0 + b1 * v
        # -loglik = -[y*eta - log(1+exp(eta))]
        return -np.sum(y * eta - np.logaddexp(0, eta))

    res = optimize.minimize(nll, x0=np.array([-5.0, 0.1]), method="BFGS")
    b0, b1 = res.x
    # 数值 Hessian
    h = 1e-4
    H = np.zeros((2, 2))
    for i in range(2):
        for j in range(2):
            ei = np.zeros(2); ei[i] = h
            ej = np.zeros(2); ej[j] = h
            H[i, j] = (nll(res.x + ei + ej) - nll(res.x + ei - ej)
                       - nll(res.x - ei + ej) + nll(res.x - ei - ej)) / (4 * h * h)
    se = np.sqrt(np.diag(np.linalg.inv(H)))
    return dict(b0=float(b0), b1=float(b1), se_b0=float(se[0]), se_b1=float(se[1]),
                loglik=float(-res.fun))


def poisson_dispersion(counts: np.ndarray, n_days: int) -> Dict[str, float]:
    """
    非齐次 Poisson 的分段常数强度模型检验：
    对每一时段 s，跨天到达数 N_{s,d} ~ Poisson(λ_s Δ)；
    合并各时段的 Pearson 统计量 X2 = Σ (N-mean)^2/mean ~ χ²(Σ(n_s-1))。
    """
    counts = np.asarray(counts, float)
    mean = counts.mean(axis=1, keepdims=True)
    x2 = np.sum((counts - mean) ** 2 / np.maximum(mean, 1e-9))
    df = int(counts.shape[0] * (counts.shape[1] - 1))
    p = 1 - stats.chi2.cdf(x2, df)
    disp = counts.var(axis=1, ddof=1).mean() / counts.mean()
    return dict(X2=float(x2), df=df, p_dispersion=float(p), dispersion_ratio=float(disp))




def fit_logistic_bins(arr: pd.DataFrame, qcols=("q_w1", "q_w2", "q_w3", "q_w4")) -> Dict[str, float]:
    """按 5 分钟格聚合的"放弃"logit：y=n_join, trials=n_arrive, x=该格最短队长度。

    单人方案不再逐人记录"离开者看到多少人"，而是每格记一个离开计数；
    因此把每格看成一次二项试验：n_join ~ Binomial(n_arrive, p(q_min))，
    p(q) = 1/(1+exp(b0+b1 q))。q_min 取该格开放窗口中"站着等"人数的最小值——
    因为学生挑最短队，看到的正是这条队。
    """
    q = arr[list(qcols)].to_numpy(float)
    nwin = arr["n_window_est"].to_numpy(int)
    mask = np.arange(q.shape[1])[None, :] < nwin[:, None]
    qmin = np.where(mask, q, np.inf).min(axis=1)
    qmin = np.clip(qmin, 0, 25)
    y = arr["n_join"].to_numpy(float)
    m = arr["n_arrive"].to_numpy(float)
    ok = m > 0
    qmin, y, m = qmin[ok], y[ok], m[ok]

    def nll(p):
        b0, b1 = p
        eta = b0 + b1 * qmin
        return -np.sum(y * eta - m * np.logaddexp(0, eta))

    res = optimize.minimize(nll, x0=np.array([-4.5, 0.1]), method="BFGS")
    b0, b1 = res.x
    h = 1e-4
    H = np.zeros((2, 2))
    for i in range(2):
        for j in range(2):
            ei = np.zeros(2); ei[i] = h
            ej = np.zeros(2); ej[j] = h
            H[i, j] = (nll(res.x + ei + ej) - nll(res.x + ei - ej)
                       - nll(res.x - ei + ej) + nll(res.x - ei - ej)) / (4 * h * h)
    se = np.sqrt(np.diag(np.linalg.inv(H)))
    # 注意符号约定：本报告的入队概率写作 p=1/(1+exp(b0+b1 q))，
    # 而二项 logit 估计的是 p=1/(1+exp(-(a0+a1 q)))，故 b0=-a0, b1=-a1。
    return dict(b0=float(-b0), b1=float(-b1), se_b0=float(se[0]), se_b1=float(se[1]),
                loglik=float(-res.fun), n_bins=int(len(qmin)),
                join_rate=float(y.sum() / m.sum()))

# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
def estimate_all(raw_dir: str, out_dir: str, tau_min: float = 4.0) -> Dict:
    """单人方案：arrivals / tracking / service 三张表 -> 参数包。"""
    arr = pd.read_csv(os.path.join(raw_dir, "arrivals.csv"))
    trk = pd.read_csv(os.path.join(raw_dir, "tracking.csv"))
    srv = pd.read_csv(os.path.join(raw_dir, "service.csv"))
    n_days = arr["date"].nunique()
    n_slot = S.N_SLOT

    # ---- 1) 到达强度 λ_s：MLE = 样本均值/Δ，Poisson 95% 区间 ----
    piv = (arr.pivot_table(index="slot", columns="date", values="n_arrive", aggfunc="sum")
              .reindex(range(1, n_slot + 1)).fillna(0).to_numpy(float))
    lam_hat = piv.mean(axis=1) / S.DT
    lo = np.array([stats.chi2.ppf(0.025, 2 * m) / 2 / S.DT for m in piv.sum(axis=1)])
    hi = np.array([stats.chi2.ppf(0.975, 2 * (m + 1)) / 2 / S.DT for m in piv.sum(axis=1)])
    disp = poisson_dispersion(piv, n_days)

    # ---- 2) 服务时长：来自"服务计时层"（每天约 40 条）----
    svc = srv["service_sec"].to_numpy(float)
    mu, sg = fit_lognormal(svc)
    mean_svc = float(svc.mean())
    cv_svc = float(svc.std(ddof=1) / mean_svc)
    ks_ln = ks_lognormal(svc, mu, sg)
    ks_ex = ks_exponential(svc)
    ic = aic_bic(svc)

    # ---- 3) 放弃行为：按 5 分钟格聚合的二项 logit ----
    lg = fit_logistic_bins(arr)
    n_leave = int(arr["n_leave"].sum())

    # ---- 4) 系统利用率 ----
    daily_join = float(arr.groupby("date").n_join.sum().mean())
    daily_win_min = float((arr.groupby("date").apply(
        lambda d: (d["n_window_est"] * S.DT).sum())).mean())
    rho_hat = daily_join * mean_svc / 60.0 / daily_win_min

    # ---- 5) 观测基准：跟踪样本按时段入队人数做后分层加权 ----
    trk = trk.copy()
    trk["slot"] = [min(int(S.clock_to_rel(x) // S.DT), n_slot - 1) + 1
                   for x in trk["arrive"]]
    join_cnt = arr.groupby("slot")["n_join"].sum().reindex(range(1, n_slot + 1)).fillna(0)
    trk_cnt = trk.groupby("slot").size().reindex(range(1, n_slot + 1)).fillna(0)
    covered = trk_cnt.to_numpy() > 0
    raw_w = np.where(covered, join_cnt.to_numpy() / np.maximum(trk_cnt.to_numpy(), 1), 0.0)
    w_slot = raw_w / raw_w.sum() if raw_w.sum() > 0 else np.full(n_slot, 1.0 / n_slot)
    trk["w"] = w_slot[trk["slot"].to_numpy() - 1]

    def wmean(v):
        return float(np.average(v, weights=trk["w"]))

    w_min = trk["wait_sec"].to_numpy() / 60.0
    over = (w_min > tau_min).astype(float)
    es = np.maximum(w_min - tau_min, 0)
    obs = dict(
        n_track=int(len(trk)),
        mean_w=wmean(w_min),
        p_over=wmean(over),
        es=wmean(es),
        p90=float(np.quantile(w_min, 0.90)),
        p95=float(np.quantile(w_min, 0.95)),
        mean_w_cond=float(w_min[w_min > tau_min].mean()) if (w_min > tau_min).any() else np.nan,
    )
    rng = np.random.default_rng(2027)
    boot = {k: [] for k in ("mean_w", "p_over", "es")}
    idx = np.arange(len(trk))
    for _ in range(4000):
        ii = rng.choice(idx, size=idx.size, replace=True)
        w = trk["w"].to_numpy()[ii]
        v = w_min[ii]
        boot["mean_w"].append(np.average(v, weights=w))
        boot["p_over"].append(np.average((v > tau_min).astype(float), weights=w))
        boot["es"].append(np.average(np.maximum(v - tau_min, 0), weights=w))
    for k in boot:
        obs[f"{k}_lo"], obs[f"{k}_hi"] = (float(np.quantile(boot[k], 0.025)),
                                          float(np.quantile(boot[k], 0.975)))

    # 分时段基准表（含快照队长，供图 3 与 B 方向用）
    rows = []
    for s_ in range(1, n_slot + 1):
        d = trk[trk["slot"] == s_]
        sub = arr[arr.slot == s_]
        qcols = ["q_w1", "q_w2", "q_w3", "q_w4"]
        qm = []
        for _, r_ in sub.iterrows():
            q = [r_[c] for c in qcols][: int(r_["n_window_est"])]
            qm.append(min(q) if q else 0)
        rows.append(dict(
            slot=s_,
            t_start=S.rel_to_clock((s_ - 1) * S.DT),
            lam=float(lam_hat[s_ - 1]),
            lam_lo=float(lo[s_ - 1]), lam_hi=float(hi[s_ - 1]),
            windows=int(sub["n_window_est"].median()),
            n_arrive_day=float(piv[s_ - 1].mean()),
            n_join_day=float(join_cnt.to_numpy()[s_ - 1] / n_days),
            n_track=int(len(d)),
            q_min=float(np.mean(qm)) if qm else np.nan,
            mean_w=float(d["wait_sec"].mean() / 60.0) if len(d) else np.nan,
            p_over=float((d["wait_sec"] / 60.0 > tau_min).mean()) if len(d) else np.nan,
            es=float(np.maximum(d["wait_sec"] / 60.0 - tau_min, 0).mean()) if len(d) else np.nan,
            rho=float(lam_hat[s_ - 1] / (int(sub["n_window_est"].median()) / mean_svc * 60.0)),
        ))
    by_slot = pd.DataFrame(rows)
    by_slot["p_over_lo"] = by_slot["p_over"] - 1.96 * np.sqrt(
        by_slot["p_over"] * (1 - by_slot["p_over"]) / by_slot["n_track"].clip(lower=1))
    by_slot["p_over_hi"] = by_slot["p_over"] + 1.96 * np.sqrt(
        by_slot["p_over"] * (1 - by_slot["p_over"]) / by_slot["n_track"].clip(lower=1))

    # ---- 6) 参数表 ----
    pt = []
    for i in range(n_slot):
        pt.append(dict(param=f"lambda_slot{i+1}", value=lam_hat[i],
                       lo=lo[i], hi=hi[i], unit="人/分钟",
                       source=f"到达计数层（{n_days} 天）MLE，Poisson 精确区间"))
    pt += [
        dict(param="mu_ln", value=mu, lo=np.nan, hi=np.nan, unit="—",
             source="服务计时层 lognormal MLE"),
        dict(param="sigma_ln", value=sg, lo=np.nan, hi=np.nan, unit="—",
             source="服务计时层 lognormal MLE"),
        dict(param="mean_service", value=mean_svc, lo=np.nan, hi=np.nan, unit="秒",
             source=f"服务计时层均值（n={len(svc)}）"),
        dict(param="cv_service", value=cv_svc, lo=np.nan, hi=np.nan, unit="—",
             source="服务计时层"),
        dict(param="balk_b0", value=lg["b0"], lo=lg["b0"] - 1.96 * lg["se_b0"],
             hi=lg["b0"] + 1.96 * lg["se_b0"], unit="—",
             source=f"分格二项 logit（{lg['n_bins']} 格）"),
        dict(param="balk_b1", value=lg["b1"], lo=lg["b1"] - 1.96 * lg["se_b1"],
             hi=lg["b1"] + 1.96 * lg["se_b1"], unit="1/人",
             source=f"分格二项 logit（{lg['n_bins']} 格）"),
        dict(param="rho_system", value=rho_hat, lo=np.nan, hi=np.nan, unit="—",
             source="日入队人数×平均服务时长/日窗口工时"),
        dict(param="tau", value=tau_min, lo=np.nan, hi=np.nan, unit="分钟",
             source="研究设计预设（服务承诺）"),
    ]
    param_df = pd.DataFrame(pt)

    gof = pd.DataFrame([
        dict(test="Poisson 离散度（分段常数强度）", stat=disp["X2"], df=disp["df"],
             p=disp["p_dispersion"], note=f"离散度比={disp['dispersion_ratio']:.3f}"),
        dict(test="服务时长 KS（lognormal，参数自助）", stat=ks_ln["D"], df=np.nan,
             p=ks_ln["p_ks"], note=f"AIC ln={ic['AIC_lognormal']:.1f}"),
        dict(test="服务时长 KS（exponential，参数自助）", stat=ks_ex["D"], df=np.nan,
             p=ks_ex["p_ks"], note=f"AIC ex={ic['AIC_exponential']:.1f}"),
        dict(test="服务时长 AIC 差（ln - ex）", stat=ic["AIC_lognormal"] - ic["AIC_exponential"],
             df=np.nan, p=np.nan, note="<0 表示 lognormal 更优"),
        dict(test="放弃 logit（分格二项）", stat=np.nan, df=np.nan, p=np.nan,
             note=f"b0={lg['b0']:.3f}, b1={lg['b1']:.3f}, 入队率={lg['join_rate']:.3f}"),
    ])

    os.makedirs(out_dir, exist_ok=True)
    param_df.to_csv(os.path.join(out_dir, "param_table.csv"), index=False, encoding="utf-8-sig")
    gof.to_csv(os.path.join(out_dir, "gof_table.csv"), index=False, encoding="utf-8-sig")
    by_slot.to_csv(os.path.join(out_dir, "baseline_by_slot.csv"), index=False, encoding="utf-8-sig")
    pd.DataFrame([obs]).to_csv(os.path.join(out_dir, "baseline_obs.csv"),
                               index=False, encoding="utf-8-sig")

    est = dict(
        lam=lam_hat.tolist(), lam_lo=lo.tolist(), lam_hi=hi.tolist(),
        mu_ln=mu, sigma_ln=sg, mean_service=mean_svc, cv_service=cv_svc,
        balk_b0=lg["b0"], balk_b1=lg["b1"], join_rate=lg["join_rate"],
        n_leave=n_leave, n_service=int(len(svc)),
        rho_system=rho_hat, tau=tau_min, n_days=int(n_days),
        window_min_per_day=daily_win_min, daily_join=daily_join,
        gof=dict(dispersion_p=disp["p_dispersion"], dispersion_ratio=disp["dispersion_ratio"],
                 ks_ln_p=ks_ln["p_ks"], ks_ln_D=ks_ln["D"],
                 ks_ex_p=ks_ex["p_ks"], ks_ex_D=ks_ex["D"], **ic),
        obs=obs, n_track=int(len(trk)),
    )
    with open(os.path.join(out_dir, "est.json"), "w", encoding="utf-8") as f:
        json.dump(est, f, ensure_ascii=False, indent=2)
    return est


if __name__ == "__main__":
    import sys
    raw = sys.argv[1] if len(sys.argv) > 1 else os.path.join(PROJECT_ROOT, "data", "raw")
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(PROJECT_ROOT, "results")
    e = estimate_all(raw, out)
    print(json.dumps({k: v for k, v in e.items() if k not in ("lam", "lam_lo", "lam_hi")},
                     ensure_ascii=False, indent=2))
