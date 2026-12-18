# -*- coding: utf-8 -*-
"""
analytics.py —— 解析推导的"可核对计算"部分（课内知识 + 一步）

包含：
  1. M/M/c 稳态公式与 Erlang C：P(等待)、E[W]、P(W>τ)、E[(W-τ)+]
  2. 非齐次到达下的全概率 / 全期望分解（分段常数）
  3. 分层（分时段）抽样估计量的方差与样本量公式
  4. Allen–Cunneen 的 M/G/c 近似（解释"指数假设"的偏差方向）
  5. 排队组织比较的 Kingman 型近似（共用一队 vs 各自排队）
  6. 排班优化的拉格朗日对偶与贪心最优性条件
"""
from __future__ import annotations

import math
from typing import Dict, Sequence, Tuple

import numpy as np


# ---------------------------------------------------------------------------
# 1. M/M/c
# ---------------------------------------------------------------------------
def mmc(lam: float, mu: float, c: int) -> Dict[str, float]:
    """M/M/c：λ,μ 同单位；ρ=λ/(cμ)。ρ>=1 返回 nan（无稳态）。"""
    rho = lam / (c * mu)
    a = lam / mu
    if rho >= 1:
        return dict(rho=rho, p_wait=np.nan, mean_w=np.nan, mean_w_given_wait=np.nan,
                    p0=np.nan)
    s = sum(a ** k / math.factorial(k) for k in range(c))
    last = a ** c / (math.factorial(c) * (1 - rho))
    p0 = 1.0 / (s + last)
    # Erlang C
    c_erlang = last * p0
    mw_cond = 1.0 / (c * mu - lam)
    return dict(rho=rho, p0=p0, p_wait=c_erlang,
                mean_w_given_wait=mw_cond, mean_w=c_erlang * mw_cond)


def mmc_tail(lam: float, mu: float, c: int, tau: float) -> Dict[str, float]:
    """M/M/c 的 P(W>τ) 与 E[(W-τ)+]。

    W | W>0 ~ Exp(cμ-λ)，所以
      P(W>τ) = C(c,ρ) · exp(-(cμ-λ)τ)
      E[(W-τ)+] = P(W>τ)/(cμ-λ)
      E[W-τ | W>τ] = 1/(cμ-λ)，E[W | W>τ] = τ + 1/(cμ-λ)（返回值 ect）
    """
    m = mmc(lam, mu, c)
    if not np.isfinite(m["p_wait"]):
        return dict(p_over=np.nan, es=np.nan, ect=np.nan, **m)
    rate = c * mu - lam
    p_over = m["p_wait"] * math.exp(-rate * tau)
    es = p_over / rate
    ect = tau + 1.0 / rate
    return dict(p_over=p_over, es=es, ect=ect, **m)


# ---------------------------------------------------------------------------
# 2. 非齐次到达：全概率 / 全期望
# ---------------------------------------------------------------------------
def law_of_total(lam: Sequence[float], metric_by_slot: Sequence[float]) -> float:
    """按到达比例加权：Σ p_s · m_s，p_s = λ_s / Σλ。

    连续时间形式为 ∫ f(t) m(t) dt / ∫ f(t) dt（f 为到达强度），
    分段常数时化为上式；这就是题目给的全概率/全期望公式。
    """
    lam = np.asarray(lam, float)
    m = np.asarray(metric_by_slot, float)
    return float(np.sum(lam * m) / lam.sum())


# ---------------------------------------------------------------------------
# 3. 分层抽样的方差与样本量
# ---------------------------------------------------------------------------
def stratified_var(p: Sequence[float], p_s: Sequence[float], n_s: Sequence[int],
                   N_s: Sequence[int]) -> float:
    """分时段（层）估计 P(W>τ) 的方差。

    参数
    ----
    p    : 各层到达占比 p_s（Σ=1）
    p_s  : 各层超时概率
    n_s  : 各层跟踪样本量
    N_s  : 各层入队总人数（有限总体校正用）

    公式：Var(Σ p_s p̂_s) = Σ p_s² · S_s²/n_s · (1 - n_s/N_s)，S_s²=p_s(1-p_s)
    """
    p = np.asarray(p, float)
    p_s = np.asarray(p_s, float)
    n_s = np.asarray(n_s, float)
    N_s = np.asarray(N_s, float)
    v = p ** 2 * p_s * (1 - p_s) / np.maximum(n_s, 1) * (1 - n_s / np.maximum(N_s, 1))
    return float(v.sum())


def sample_size_binomial(p0: float, margin: float = 0.05, alpha: float = 0.05) -> int:
    """单层比例估计：n = z²p(1-p)/d²（p=0.5 最保守）。"""
    from scipy import stats
    z = stats.norm.ppf(1 - alpha / 2)
    return int(math.ceil(z ** 2 * p0 * (1 - p0) / margin ** 2))


def sample_size_stratified(p: Sequence[float], p_s: Sequence[float],
                           margin: float = 0.04, alpha: float = 0.05,
                           max_iter: int = 500) -> Tuple[np.ndarray, int]:
    """按 Neyman 分配反解总样本量，使 Var ≤ (margin/z)²。返回各层 n_s 与总数。"""
    from scipy import stats
    z = stats.norm.ppf(1 - alpha / 2)
    p = np.asarray(p, float)
    p_s = np.asarray(p_s, float)
    target = (margin / z) ** 2
    # 先按 Neyman 比例给 n_s，再整体放大
    w = p * np.sqrt(p_s * (1 - p_s))
    w = w / w.sum()
    n_total = 400
    for _ in range(max_iter):
        n_s = np.maximum(np.round(w * n_total), 1)
        v = stratified_var(p, p_s, n_s, n_s / 0.1)  # 有限总体近似：N_s ≈ 10 n_s
        if v <= target:
            return n_s.astype(int), int(n_s.sum())
        n_total = int(n_total * 1.15)
    return n_s.astype(int), int(n_s.sum())


# ---------------------------------------------------------------------------
# 4. M/G/c 近似（Allen–Cunneen）
# ---------------------------------------------------------------------------
def mgc_allen_cunneen(lam: float, mu: float, c: int, cv2: float) -> Dict[str, float]:
    """M/G/c 等待概率近似：C_MG ≈ C_MM · (1+cv²)/2（重尾修正）。

    机理：服务时间变异越大，利用率相同的情况下排队越重；
    cv²=1（指数）退化为 Erlang C，cv²<1 时 C 更小。
    """
    m = mmc(lam, mu, c)
    if not np.isfinite(m["p_wait"]):
        return dict(rho=m["rho"], p_wait=np.nan, mean_w=np.nan)
    c_mg = m["p_wait"] * (1 + cv2) / 2
    c_mg = min(max(c_mg, 0.0), 1.0)
    mw = c_mg / (c * mu - lam)
    return dict(rho=m["rho"], p_wait=c_mg, mean_w=mw)


# ---------------------------------------------------------------------------
# 5. 共用一队 vs 各自排队
# ---------------------------------------------------------------------------
def pooled_vs_separate(lam: float, mu: float, c: int, p_sep_same: float = 0.5) -> Dict[str, float]:
    """把"各自排队"近似为 c 个独立 M/M/1（λ/c 到达）。

    这是"完全相同服务"的理想化比较：若顾客随机选队，平均等待是 M/M/1 的 1/(1-ρ)；
    共用一队是 M/M/c。二者的差就是"池化效应"（pooling effect）。
    p_sep_same 未使用，保留接口。
    """
    rho = lam / (c * mu)
    if rho >= 1:
        return dict(rho=rho, sep=np.nan, pool=np.nan, ratio=np.nan)
    sep = (1 / mu) * rho / (1 - rho)          # M/M/1 with λ/c
    pool = mmc(lam, mu, c)["mean_w"]
    return dict(rho=rho, sep=sep, pool=pool, ratio=pool / sep if sep > 0 else np.nan)


# ---------------------------------------------------------------------------
# 6. 排班：拉格朗日与贪心
# ---------------------------------------------------------------------------
def marginal_gain_curve(lam: float, mu: float, c_lo: int, c_hi: int,
                        metric: str = "p_over", tau: float = 4.0) -> np.ndarray:
    """给定时段，c = c_lo..c_hi 的指标；用于验证"凸性/边际递减"。"""
    out = []
    for c in range(c_lo, c_hi + 1):
        if metric == "p_over":
            out.append(mmc_tail(lam, mu, c, tau)["p_over"])
        else:
            out.append(mmc(lam, mu, c)["mean_w"])
    return np.asarray(out, float)


def lagrangian_allocate(gain: np.ndarray, budget: int, c_lo: int,
                        integer: bool = True) -> Tuple[np.ndarray, float]:
    """给定"时段 × 台数"的边际收益矩阵（已排序好），在总窗口数约束下分配。

    gain[s, c-c_lo] = 时段 s 用 c 个窗口时的指标值（越小越好）。
    问题：min Σ_s λ_s·gain[s, c_s]  s.t. Σ_s c_s ≤ budget, c_lo ≤ c_s ≤ c_hi。
    由于 Σ 可分离且约束是线性预算，乘子法：
      对 λ 网格求解 c_s(λ)=argmin_c {λ_s gain[s,c] + λ c}，再二分 λ 使预算恰好用满；
    因整数问题，最后做一次"单单位交换"局部搜索保证可行且不再有改进。
    """
    S, K = gain.shape
    lam = np.ones(S)
    # 拉格朗日：对每个时段选 argmin_c (gain[s,c] + λ_pen * c)
    def alloc(pen):
        idx = np.argmin(gain + pen * np.arange(K)[None, :], axis=1)
        return idx, idx.sum() + c_lo * S

    lo, hi = 0.0, 10.0
    for _ in range(60):
        mid = (lo + hi) / 2
        idx, used = alloc(mid)
        if used > budget:
            lo = mid
        else:
            hi = mid
    idx, used = alloc(hi)
    c = idx + c_lo
    # 局部搜索：每次把一个窗口从"边际收益最小"的时段挪到"边际收益最大"的时段
    for _ in range(200):
        cur = float(np.sum(lam * gain[np.arange(S), c - c_lo]))
        best_delta, best_move = -1e-12, None
        for s_from in range(S):
            if c[s_from] <= c_lo:
                continue
            for s_to in range(S):
                if s_to == s_from or c[s_to] >= c_lo + K - 1:
                    continue
                d = (lam[s_from] * (gain[s_from, c[s_from] - 1 - c_lo] - gain[s_from, c[s_from] - c_lo])
                     + lam[s_to] * (gain[s_to, c[s_to] + 1 - c_lo] - gain[s_to, c[s_to] - c_lo]))
                if d < best_delta:
                    best_delta, best_move = d, (s_from, s_to)
        if best_move is None:
            break
        a, b = best_move
        c[a] -= 1
        c[b] += 1
    return c, hi


# ---------------------------------------------------------------------------
# 自检
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    m = mmc_tail(2.4, 1.0, 3, 4.0)
    print("M/M/c:", {k: round(v, 4) for k, v in m.items()})
    print("pool vs sep:", {k: round(v, 4) for k, v in pooled_vs_separate(2.4, 1.0, 3).items()})
    print("sample size (p=0.4,d=0.05):", sample_size_binomial(0.4))
