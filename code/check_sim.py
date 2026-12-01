# -*- coding: utf-8 -*-
"""check_sim.py —— 模拟器核对：M/D/1、M/D/c、M/M/c(池化) 与 Little 定律。"""
from __future__ import annotations

import numpy as np

import analytics as A
from paths import PROJECT_ROOT
import simulate as SIM


def md1_mean_wait(lam: float, mu: float = 1.0) -> float:
    """M/D/1 平均等待：ρ/(2μ(1-ρ))。"""
    rho = lam / mu
    return rho / (2 * mu * (1 - rho))


def mdc_mean_wait(lam: float, c: int, mu: float = 1.0) -> float:
    """M/D/c 等待概率与平均等待（Erlang C 的确定性服务版本，Allen 近似精确到 cv²=0）。

    P(W>0) = Erlang-C，但均值用 (1+cv²)/2 修正不合适；
    这里直接用 Allen–Cunneen 公式 cv²=0：C_MD = C_MM·(1+0)/2 = C_MM/2。
    M/D/c 的精确 P(W>0) 没有简单闭式，但 cv²=0 时 Allen 近似 C≈C_MM/2 有文献支持。
    """
    m = A.mmc(lam, mu, c)
    return m["mean_w"] * 0.5


def little_law_check(lam: float, c: int, n_rep: int = 40) -> dict:
    """Little 定律：L = λW（用到达率 × 平均逗留时间 vs 平均队长的时间平均）。

    这里用"平均队长"近似为 平均等待人数 + 服务台占用数 = λW_wait + λ/μ。
    """
    sc = SIM.Scheme("L", np.full(480, c), "pooled")
    st, det = SIM.run_replications(sc, np.full(480, lam), np.full(50000, 60.0), 4.0,
                                    n_rep, seed0=3, enable_balking=False, dt=0.5)
    w = np.concatenate([d.wait_sec / 60.0 for d in det])
    # L_q 的解析：λ E[W]
    lq_analytic = lam * w.mean()
    # 模拟的排队队长时间平均（用等待人数近似：每个客户在系统中等待的"人·分钟"）
    lq_sim = np.mean([(d.wait_sec / 60.0).sum() for d in det]) / (480 * 0.5)
    rho = lam / (c * 1.0)
    return dict(lam=lam, c=c, E_W=float(w.mean()), Lq_analytic=float(lq_analytic),
                Lq_sim=float(lq_sim),
                relerr=float(abs(lq_sim - lq_analytic) / max(lq_analytic, 1e-9)),
                rho=float(rho))


def run_all(out_json: str = str(PROJECT_ROOT / "results" / "check_sim.json")) -> dict:
    import json, os
    rows = []
    for lam in (0.5, 0.8):
        st, det = SIM.run_replications(
            SIM.Scheme("x", np.full(1920, 1), "separate"), np.full(1920, lam),
            np.full(50000, 60.0), 4.0, 100, seed0=5, enable_balking=False, dt=0.25)
        w = np.concatenate([d.wait_sec / 60.0 for d in det])
        rows.append(dict(model="M/D/1", lam=lam, c=1, p_wait_sim=float((w>1e-9).mean()),
                         p_wait_theory=lam, mean_sim=float(w.mean()),
                         mean_theory=md1_mean_wait(lam)))
    for lam, c in ((1.6, 2), (2.2, 3)):
        st, det = SIM.run_replications(
            SIM.Scheme("x", np.full(1920, c), "separate"), np.full(1920, lam),
            np.full(50000, 60.0), 4.0, 100, seed0=5, enable_balking=False, dt=0.25)
        w = np.concatenate([d.wait_sec / 60.0 for d in det])
        rows.append(dict(model="M/D/c(Allen)", lam=lam, c=c, p_wait_sim=float((w>1e-9).mean()),
                         p_wait_theory=float("nan"), mean_sim=float(w.mean()),
                         mean_theory=mdc_mean_wait(lam, c)))
    rng = np.random.default_rng(11)
    svc = rng.exponential(60.0, size=50000)
    for lam, c in ((2.2, 3), (3.2, 4)):
        st, det = SIM.run_replications(
            SIM.Scheme("p", np.full(960, c), "pooled"), np.full(960, lam), svc, 4.0,
            200, seed0=5, enable_balking=False, dt=0.25)
        w = np.concatenate([d.wait_sec / 60.0 for d in det])
        an = A.mmc(lam, 1.0, c)
        rows.append(dict(model="M/M/c(pooled)", lam=lam, c=c,
                         p_wait_sim=float((w>1e-9).mean()), p_wait_theory=float(an["p_wait"]),
                         mean_sim=float(w.mean()), mean_theory=float(an["mean_w"])))
    little = little_law_check(2.2, 3)
    os.makedirs(os.path.dirname(out_json) or ".", exist_ok=True)
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(dict(rows=rows, little=little), f, ensure_ascii=False, indent=2)
    return dict(rows=rows, little=little)


if __name__ == "__main__":
    run_all()
    print("== M/D/1 (c=1, 确定性服务) ==")
    for lam in (0.5, 0.8):
        st, det = SIM.run_replications(
            SIM.Scheme("x", np.full(1920, 1), "separate"), np.full(1920, lam),
            np.full(50000, 60.0), 4.0, 100, seed0=5, enable_balking=False, dt=0.25)
        w = np.concatenate([d.wait_sec / 60.0 for d in det])
        print(f"lam={lam}  p_wait sim {(w>1e-9).mean():.3f} (理论 {lam:.3f})  "
              f"E[W] sim {w.mean():.3f} (理论 {md1_mean_wait(lam):.3f})")

    print("\n== M/D/c (确定性服务, c>=2, Allen 近似) ==")
    for lam, c in ((1.6, 2), (2.2, 3)):
        st, det = SIM.run_replications(
            SIM.Scheme("x", np.full(1920, c), "separate"), np.full(1920, lam),
            np.full(50000, 60.0), 4.0, 100, seed0=5, enable_balking=False, dt=0.25)
        w = np.concatenate([d.wait_sec / 60.0 for d in det])
        print(f"lam={lam},c={c}  E[W] sim {w.mean():.3f}  "
              f"(Allen-cv0 近似 {mdc_mean_wait(lam, c):.3f})")

    print("\n== M/M/c (指数服务, 共用一队) ==")
    rng = np.random.default_rng(11)
    svc = rng.exponential(60.0, size=50000)
    for lam, c in ((2.2, 3), (3.2, 4)):
        st, det = SIM.run_replications(
            SIM.Scheme("p", np.full(960, c), "pooled"), np.full(960, lam), svc, 4.0,
            200, seed0=5, enable_balking=False, dt=0.25)
        w = np.concatenate([d.wait_sec / 60.0 for d in det])
        an = A.mmc(lam, 1.0, c)
        print(f"lam={lam},c={c}  p_wait sim {(w>1e-9).mean():.3f} "
              f"(理论 {an['p_wait']:.3f})  E[W] sim {w.mean():.3f} "
              f"(理论 {an['mean_w']:.3f})")

    print("\n== Little 定律 ==")
    for lam, c in ((2.2, 3),):
        print(little_law_check(lam, c))
