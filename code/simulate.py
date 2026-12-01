# -*- coding: utf-8 -*-
"""
simulate.py —— 离散事件排队模拟器

支持三种组织方式：
  separate  各窗口各自排队（学生挑最短队，队长相同则等概率）
  pooled    共用一条队，空闲窗口叫号（单队列 c 服务台）
  hybrid    混合道：1 个窗口专收"快速取餐"，其余窗口 service 排队

共用随机数（CRN）：
  每个 replication 的到达时刻、服务时长、放弃判定 U 都由固定 seed 生成，
  不同方案在同一 replication 下看同一批"顾客"，因此可以配对比较、消掉大部分方差。
"""
from __future__ import annotations

import heapq
import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np


# ---------------------------------------------------------------------------
# 数据结构
# ---------------------------------------------------------------------------
@dataclass
class Scheme:
    """一个候选方案。windows_per_slot 为长度 24 的整数数组。"""

    name: str
    windows_per_slot: np.ndarray
    topology: str = "separate"          # separate | pooled | hybrid
    express_share: float = 0.0          # hybrid 专用：快速窗口承接的比例
    desc: str = ""


@dataclass
class DayResult:
    """一天（一次 replication）的微观结果。"""

    wait_sec: np.ndarray = field(default_factory=lambda: np.empty(0))
    arrive_rel: np.ndarray = field(default_factory=lambda: np.empty(0))
    joined: np.ndarray = field(default_factory=lambda: np.empty(0, dtype=bool))
    svc_sec: np.ndarray = field(default_factory=lambda: np.empty(0))
    n_potential: int = 0
    busy_min: float = 0.0          # 实际服务台占用分钟
    avail_min: float = 0.0         # 开放窗口分钟
    max_queue: float = 0.0         # 观察期内"同时等待人数"的峰值（排队空间需求）
    queue_len_curve: np.ndarray = field(default_factory=lambda: np.empty((0, 2)))


# ---------------------------------------------------------------------------
# 单次模拟
# ---------------------------------------------------------------------------
def generate_arrivals(rng: np.random.Generator, lam_per_min: Sequence[float],
                      dt: float = 5.0, t0: float = 0.0) -> np.ndarray:
    """非齐次 Poisson：分段常数强度，返回相对时刻（分钟，升序）。"""
    lam = np.asarray(lam_per_min, dtype=float)
    out = []
    for k, lk in enumerate(lam):
        n = rng.poisson(lk * dt)
        if n:
            out.append(t0 + k * dt + rng.uniform(0, dt, size=n))
    if not out:
        return np.empty(0)
    return np.sort(np.concatenate(out))


def simulate_day(
    scheme: Scheme,
    lam_per_min: Sequence[float],
    service_sec: np.ndarray,
    seed: int,
    *,
    balk_b0: float = -4.6,
    balk_b1: float = 0.20,
    enable_balking: bool = True,
    dt: float = 5.0,
    t_end_extra: float = 90.0,
    queue_sample_dt: float = 1.0,
) -> DayResult:
    """
    模拟一个营业日。

    参数
    ----
    service_sec : 经验服务时长样本（秒）。每位顾客按顺序从中抽样（可重复）。
    seed        : 该 replication 的随机种子；三个方案共用同一 seed 即构成 CRN。

    说明
    ----
    * 到达为"潜在到达"（含看了队伍就离开的人），是否入队由 balking logit 决定；
    * 顾客进入系统后不会中途放弃（reneging），这是本模型的简化假设；
    * 服务时间与到达过程、窗口编号无关，均从同一经验分布抽取（仅作独立同分布假设的检验）。
    """
    rng = np.random.default_rng(seed)
    windows = np.asarray(scheme.windows_per_slot, dtype=int)
    n_slot = len(windows)
    lam = np.asarray(lam_per_min, dtype=float)

    # 潜在到达时刻（相对 0 = 11:10）
    arrivals = generate_arrivals(rng, lam, dt=dt)
    n = arrivals.size
    if n == 0:
        return DayResult()
    # CRN：服务时长与放弃判定 U 只依赖 seed，不依赖方案
    svc = rng.choice(service_sec, size=n, replace=True) / 60.0   # 分钟
    ubalk = rng.uniform(size=n)

    horizon = n_slot * dt + t_end_extra

    # 各窗口的"释放时刻"（堆）与队列
    if scheme.topology == "pooled":
        # 单队列 + 最多 c 个服务台；队伍长度 = 已入队且尚未开始服务的人数
        server_free: List[float] = []
        pending: List[float] = []            # 已入队者"开始服务"时刻的堆
        wait = np.full(n, np.nan)
        joined = np.zeros(n, dtype=bool)
        q_at_arrival: List[int] = []
        max_srv = int(np.max(windows))
        for i, a in enumerate(arrivals):
            c = int(windows[min(int(a // dt), n_slot - 1)])
            # 清理已开始服务的人
            while pending and pending[0] <= a + 1e-12:
                heapq.heappop(pending)
            n_waiting = len(pending)
            if enable_balking:
                p = 1.0 / (1.0 + np.exp(balk_b0 + balk_b1 * min(n_waiting, 25)))
                if ubalk[i] > p:
                    continue
            joined[i] = True
            while server_free and server_free[0] <= a + 1e-12:
                heapq.heappop(server_free)
            if len(server_free) < c:
                st = a
                heapq.heappush(server_free, a + svc[i])
            else:
                free = heapq.heappop(server_free)
                st = max(a, free)
                heapq.heappush(server_free, st + svc[i])
            wait[i] = (st - a) * 60.0
            if st > a + 1e-12:
                heapq.heappush(pending, st)
            q_at_arrival.append(len(pending))
        avail = float(np.sum(windows) * dt)
        return DayResult(wait_sec=wait[joined], arrive_rel=arrivals[joined],
                         joined=joined, svc_sec=svc[joined] * 60.0, n_potential=n,
                         busy_min=float(svc[joined].sum()), avail_min=avail,
                         max_queue=float(np.max(q_at_arrival)) if q_at_arrival else 0.0)

    # separate / hybrid 都按"每个窗口一条 FCFS 队"处理
    c_max = int(windows.max())
    if scheme.topology == "hybrid":
        c_max = max(c_max, 1)
    win_free = np.zeros(c_max)                 # 每个窗口当前可服务时刻
    win_queue: List[List[Tuple[float, float]]] = [[] for _ in range(c_max)]
    wait = np.full(n, np.nan)
    joined = np.zeros(n, dtype=bool)
    express_svc = np.full(n, np.nan)
    q_at_arrival = []

    def qlen(j: int, t: float) -> int:
        """t 时刻窗口 j 的"可视队伍"：已到达、且服务尚未结束的人数（含正在服务者）。

        顾客看到的是整条队伍（含窗口前那位），所以用这个口径更接近现场。
        逐条扫描即可：每条记录的到达时刻单调递增，一旦服务结束就跳出。
        """
        q = win_queue[j]
        cnt = 0
        for (aa, st, sl) in q:
            if aa <= t + 1e-12 and st + sl > t + 1e-12:
                cnt += 1
        return cnt

    for i, a in enumerate(arrivals):
        k = min(int(a // dt), n_slot - 1)
        c = int(windows[k])
        # hybrid：第 1 个窗口为快取窗口，只收 express_share 比例的顾客
        if scheme.topology == "hybrid" and c >= 2:
            is_express = (i % 100) / 100.0 < scheme.express_share
            pool = [0] if is_express else list(range(1, c))
        else:
            pool = list(range(c))
        lens = np.array([qlen(j, a) for j in pool])
        m = int(lens.min())
        cand = [pool[idx] for idx in np.flatnonzero(lens == m)]
        j = cand[0] if len(cand) == 1 else cand[rng.integers(len(cand))]
        v = min(m, 25)
        q_at_arrival.append(m)
        if enable_balking:
            p = 1.0 / (1.0 + np.exp(balk_b0 + balk_b1 * v))
            if ubalk[i] > p:
                continue
        joined[i] = True
        s = svc[i] / (1.0 + 0.25 * (j == 0 and scheme.topology == "hybrid"))  # 快取窗口略快
        st = max(a, win_free[j])
        win_free[j] = st + s
        win_queue[j].append((a, st, s))
        wait[i] = (st - a) * 60.0
        express_svc[i] = s * 60.0

    avail = float(np.sum(windows) * dt)
    return DayResult(wait_sec=wait[joined], arrive_rel=arrivals[joined],
                     joined=joined, svc_sec=svc[joined] * 60.0, n_potential=n,
                     busy_min=float((svc[joined]).sum()), avail_min=avail,
                     max_queue=float(np.max(q_at_arrival)) if q_at_arrival else 0.0)


# ---------------------------------------------------------------------------
# 汇总指标
# ---------------------------------------------------------------------------
def summarize(res: DayResult, tau_min: float) -> Dict[str, float]:
    w = res.wait_sec / 60.0
    if w.size == 0:
        return dict(n_pot=res.n_potential, n_join=0, util=np.nan, abandon=1.0,
                    mean_w=np.nan, p_over=np.nan, es=np.nan, p90=np.nan, p95=np.nan,
                    max_w=np.nan, max_queue=np.nan, cv_w=np.nan)
    over = w > tau_min
    return dict(
        n_pot=int(res.n_potential),
        n_join=int(w.size),
        util=float(res.busy_min / res.avail_min) if res.avail_min > 0 else np.nan,
        abandon=1.0 - w.size / max(res.n_potential, 1),
        mean_w=float(w.mean()),
        p_over=float(over.mean()),
        es=float(np.maximum(w - tau_min, 0).mean()),
        p90=float(np.quantile(w, 0.90)),
        p95=float(np.quantile(w, 0.95)),
        max_w=float(w.max()),
        max_queue=float(getattr(res, "max_queue", np.nan)),
        cv_w=float(w.std(ddof=1) / w.mean()) if w.size > 1 and w.mean() > 0 else np.nan,
    )


def run_replications(
    scheme: Scheme,
    lam_per_min: Sequence[float],
    service_sec: np.ndarray,
    tau_min: float,
    n_rep: int,
    seed0: int = 12345,
    **kwargs,
) -> Tuple[Dict[str, np.ndarray], List[DayResult]]:
    """对同一方案跑 n_rep 次（每次 seed0+r），返回逐 replication 的指标字典。"""
    keys: Optional[List[str]] = None
    rows: Dict[str, List[float]] = {}
    details: List[DayResult] = []
    for r in range(n_rep):
        res = simulate_day(scheme, lam_per_min, service_sec, seed0 + r, **kwargs)
        s = summarize(res, tau_min)
        details.append(res)
        if keys is None:
            keys = list(s.keys())
            rows = {k: [] for k in keys}
        for k in keys:
            rows[k].append(s[k])
    return {k: np.asarray(v, dtype=float) for k, v in rows.items()}, details


def compare_schemes(
    schemes: List[Scheme],
    lam_per_min: Sequence[float],
    service_sec: np.ndarray,
    tau_min: float,
    n_rep: int,
    seed0: int = 12345,
    **kwargs,
) -> Dict[str, Dict[str, np.ndarray]]:
    """在 CRN 下比较多个方案（逐 replication 配对）。"""
    out = {}
    for sc in schemes:
        stats, _ = run_replications(sc, lam_per_min, service_sec, tau_min,
                                    n_rep, seed0=seed0, **kwargs)
        out[sc.name] = stats
    return out


# ---------------------------------------------------------------------------
# 自检：与解析公式核对
# ---------------------------------------------------------------------------
def mmc_analytic(lam_per_min: float, mu_per_min: float, c: int) -> Dict[str, float]:
    """M/M/c 稳态公式：返回 P(wait)、E[W]、E[W|W>0]。ρ>=1 时无稳态。"""
    rho = lam_per_min / (c * mu_per_min)
    if rho >= 1:
        return dict(rho=rho, p_wait=np.nan, mean_w=np.nan, mean_w_given_wait=np.nan)
    a = lam_per_min / mu_per_min
    s = sum(a ** k / math.factorial(k) for k in range(c))
    last = a ** c / (math.factorial(c) * (1 - rho))
    p0 = 1.0 / (s + last)
    p_wait = last * p0
    mean_w_given_wait = 1.0 / (c * mu_per_min - lam_per_min)
    return dict(rho=rho, p0=p0, p_wait=p_wait, mean_w=p_wait * mean_w_given_wait,
                mean_w_given_wait=mean_w_given_wait)


if __name__ == "__main__":
    # 快速核对：常数到达、指数服务 -> M/M/c
    import sys
    sys.path.insert(0, ".")
    import schema as S

    rng = np.random.default_rng(7)
    svc = rng.exponential(60.0, size=20000)     # 均值 60 s
    lam = 2.4                                    # 人/分钟
    c = 4
    sc = Scheme("MMc", np.full(24, c))
    stats, _ = run_replications(sc, np.full(24, lam), svc, tau_min=4.0,
                                n_rep=300, seed0=1, enable_balking=False,
                                t_end_extra=120.0)
    ana = mmc_analytic(lam, 1.0, c)
    print("sim  mean_w=%.3f  p_over=%.3f" % (stats["mean_w"].mean(),
                                              stats["p_over"].mean()))
    print("analytic rho=%.3f E[W]=%.3f" % (ana["rho"], ana["mean_w"]))

