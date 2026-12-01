"""
schema.py —— 字段字典、字段校验与"合成现场记录"生成器

本版按【单人可执行】的采集方案设计（A 主 + B 副，不做 C）：

  第一层 arrivals.csv  每 5 分钟一格：到达数、入队数、离开数、开放窗口数，
                       以及该格起点的"各窗口等待人数快照"（q_w1..q_w4）。
  第二层 tracking.csv  每 15 分钟跟踪 1 位入队顾客（每天 8 人、3 天 24 人）：
                       入队 / 开始服务 / 结束服务三个时刻。
  第三层 service.csv   跟踪之后"顺手"连续记 4–5 位顾客的服务起止时刻，
                       每天约 40 条、3 天约 120 条，用来拟合服务时长分布。

为什么这样切分：主指标（平均等待、超时风险）由"全部到达者 + 服务分布"模拟得到，
计数层提供到达过程、服务计时层提供服务分布，跟踪层只用于验证模型；
所以跟踪量可以很小，单人也能完成。
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from dataclasses import dataclass, field
from typing import Dict, List, Tuple

# ----------------------------------------------------------------------------
# 0. 固定参数
# ----------------------------------------------------------------------------
SEED = 42

# 观察窗口 11:10-13:10，5 分钟一格，共 24 格
T0_MIN = 11 * 60 + 10
T1_MIN = 13 * 60 + 10
DT = 5
N_SLOT = (T1_MIN - T0_MIN) // DT      # 24

# 跟踪时刻：相对 11:10 的第 5,20,35,50,65,80,95,110 分钟（即 11:15、11:30…13:00）
TRACK_MARKS = tuple(range(5, 120, 15))
# 每天跟踪人数 = len(TRACK_MARKS)
N_TRACK_PER_DAY = len(TRACK_MARKS)


def slot_edges() -> np.ndarray:
    return np.arange(0, N_SLOT * DT + 1e-9, DT)


def rel_to_clock(m: float) -> str:
    tot = int(round(T0_MIN * 60 + m * 60))
    return f"{tot // 3600:02d}:{(tot % 3600) // 60:02d}:{tot % 60:02d}"


def clock_to_rel(clock: str) -> float:
    hh, mm, ss = (int(x) for x in clock.split(":"))
    return (hh * 60 + mm + ss / 60.0) - T0_MIN


abs_to_clock = rel_to_clock
clock_to_abs = clock_to_rel


# ----------------------------------------------------------------------------
# 1. 字段字典（现场采集口径，直接对应可打印的采集表）
# ----------------------------------------------------------------------------
FIELDS: Dict[str, Dict[str, object]] = {
    "arrivals.csv": {
        "date": ("str", "观察日，YYYY-MM-DD"),
        "slot": ("int", "时段编号 1..24，第 k 格 = 11:10 起算的第 k 个 5 分钟"),
        "slot_start": ("str", "该格起点时刻 HH:MM:SS"),
        "n_arrive": ("int", "该格进入取餐区视野的潜在顾客数（含看一眼就走的）"),
        "n_join": ("int", "该格实际排进任一队的人数"),
        "n_leave": ("int", "该格看了队伍后离开（或转向其他楼层）的人数"),
        "n_window_est": ("int", "该格同时开放的窗口数"),
        "q_w1": ("int", "该格起点 W1 前站着等待的人数（不含正在窗口前那位）"),
        "q_w2": ("int", "同上，W2"),
        "q_w3": ("int", "同上，W3"),
        "q_w4": ("int", "同上，W4；未开或不存在填 0"),
        "note": ("str", "加开窗口、停供、下雨、团队插队等异常"),
        "observer": ("str", "观察员编号"),
    },
    "tracking.csv": {
        "date": ("str", "观察日"),
        "seq": ("int", "当日跟踪序号 1..8"),
        "arrive": ("str", "入队时刻 HH:MM:SS"),
        "window": ("str", "窗口编号 W1..W4"),
        "n_wait_before": ("int", "入队瞬间该窗口已有等待人数（不含本人）"),
        "service_start": ("str", "开始接受服务时刻（手伸向餐台/刷卡瞬间）"),
        "service_end": ("str", "结束服务时刻（餐盘端离台面）"),
        "wait_sec": ("float", "等待时长，秒 = service_start - arrive"),
        "service_sec": ("float", "服务时长，秒 = service_end - service_start"),
    },
    "service.csv": {
        "date": ("str", "观察日"),
        "seq": ("int", "当日第几条（1..40）"),
        "clock_start": ("str", "开始服务时刻"),
        "clock_end": ("str", "结束服务时刻"),
        "service_sec": ("float", "服务时长，秒"),
        "window": ("str", "窗口编号"),
        "dish": ("str", "窗口主打类型：套餐/面食/麻辣烫/砂锅…"),
    },
}

RANGE_RULES: Dict[str, Tuple[float | None, float | None]] = {
    "n_arrive": (0, 200),
    "n_join": (0, 200),
    "n_leave": (0, 200),
    "n_window_est": (1, 8),
    "n_wait_before": (0, 60),
    "service_sec": (5.0, 600.0),
    "wait_sec": (0.0, 60 * 60.0),
    "q_w1": (0, 60), "q_w2": (0, 60), "q_w3": (0, 60), "q_w4": (0, 60),
}


# ----------------------------------------------------------------------------
# 2. 合成数据用的"真值"（仅用于生成演示数据；真实采集中不存在）
# ----------------------------------------------------------------------------
@dataclass
class GroundTruth:
    """一套自洽的现场真值。窗口编号 W1..W4。"""

    lam_per_min: List[float] = field(
        default_factory=lambda: [
            0.90, 1.30, 1.80, 2.40, 3.00, 3.60, 4.00, 4.30, 4.50,
            4.50, 4.40, 4.20, 4.00, 3.70, 3.40, 3.10,
            2.80, 2.50, 2.20, 1.90, 1.60, 1.30, 1.00, 0.70,
        ]
    )
    baseline_windows: List[int] = field(
        default_factory=lambda: [3] * 8 + [4] * 8 + [3] * 8
    )
    svc_mu: float = np.log(54.0)
    svc_sigma: float = 0.45
    window_speed: Tuple[float, ...] = (1.0, 1.0, 1.0, 1.0)
    balk_b0: float = -5.0
    balk_b1: float = 0.12
    # 单人方案：3 天
    n_days: int = 3
    days: Tuple[str, ...] = ("2026-11-23", "2026-11-24", "2026-11-25")
    dishes: Tuple[str, ...] = ("套餐", "面食", "麻辣烫", "砂锅")
    # 每天的服务计时条数（跟踪后顺手记 4 条 + 其他空档补记）
    n_service_per_day: int = 40

    def exp_arrivals_per_slot(self) -> np.ndarray:
        return np.asarray(self.lam_per_min, dtype=float) * DT


GT = GroundTruth()


def baseline_windows_for() -> np.ndarray:
    w = np.array(GT.baseline_windows, dtype=int)
    assert len(w) == N_SLOT
    return w


# ----------------------------------------------------------------------------
# 3. 合成数据生成
# ----------------------------------------------------------------------------
def _sample_service_seconds(rng: np.random.Generator, n: int) -> np.ndarray:
    x = rng.lognormal(GT.svc_mu, GT.svc_sigma, size=n)
    return np.clip(x, 8.0, 900.0)


def simulate_day_records(rng: np.random.Generator, day: str, offset_min: float = 0.0
                         ) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """模拟一天的现场，返回 (计数层, 跟踪层, 服务计时层)。"""
    windows = baseline_windows_for()
    edges = slot_edges()
    n = N_SLOT

    counts = rng.poisson(np.asarray(GT.lam_per_min, dtype=float) * DT)
    arrive_rel = []
    for k in range(n):
        if counts[k] == 0:
            continue
        arrive_rel.extend(edges[k] + rng.uniform(0, DT, size=counts[k]))
    arrive_rel = np.sort(np.asarray(arrive_rel))

    win_queue: List[List[Tuple[float, float, float]]] = [[] for _ in GT.window_speed]

    def waiting_count(j: int, t: float) -> int:
        """t 时刻窗口 j 前"站着等"的人数：已入队、但服务尚未开始的人（不含正在服务者）。"""
        return sum(1 for (ar, st, _) in win_queue[j] if ar <= t + 1e-12 and st > t + 1e-12)

    def snapshot(t: float) -> List[int]:
        """t 时刻各窗口的等待人数快照（不含正在服务者）。"""
        out = []
        for j in range(len(GT.window_speed)):
            out.append(waiting_count(j, t) if j < windows[min(int(t // DT), n - 1)] else 0)
        return out

    rec_track, rec_svc = [], []
    n_join_per_slot = np.zeros(n, int)
    n_leave_per_slot = np.zeros(n, int)
    q_snap = {}                       # slot -> [q_w1..q_w4]
    joined = 0
    next_mark = 0
    n_svc = 0

    for a in arrive_rel:
        k = min(int(a // DT), n - 1)
        c = int(windows[k])
        n_wait = np.array([waiting_count(j, a) for j in range(c)])
        j = int(np.argmin(n_wait))
        v = int(n_wait[j])
        p_join = 1.0 / (1.0 + np.exp(GT.balk_b0 + GT.balk_b1 * v))
        if rng.uniform() > p_join:
            n_leave_per_slot[k] += 1
            continue
        s = _sample_service_seconds(rng, 1)[0] / 60.0
        q = win_queue[j]
        start = max(a, q[-1][1] + q[-1][2]) if q else a
        q.append((a, start, s))
        n_join_per_slot[k] += 1
        joined += 1

        # 跟踪层：每到标记时刻，跟踪"该时刻之后第一个入队者"
        while next_mark < len(TRACK_MARKS) and a >= TRACK_MARKS[next_mark] + offset_min:
            rec_track.append((day, len(rec_track) % N_TRACK_PER_DAY + 1,
                              rel_to_clock(a), f"W{j+1}", v,
                              rel_to_clock(start), rel_to_clock(start + s),
                              round((start - a) * 60.0, 1), round(s * 60.0, 1)))
            # 跟踪后顺手记 4 条该窗口的服务时长
            for _ in range(4):
                ss = _sample_service_seconds(rng, 1)[0]
                st0 = a + rng.uniform(0, 6)
                rec_svc.append((day, n_svc + 1, rel_to_clock(st0), rel_to_clock(st0 + ss / 60.0),
                                round(ss, 1), f"W{j+1}", GT.dishes[j % len(GT.dishes)]))
                n_svc += 1
            next_mark += 1

    # 空档补足服务计时到每天约 40 条（非高峰时段，随机窗口）
    while n_svc < GT.n_service_per_day:
        ss = _sample_service_seconds(rng, 1)[0]
        st0 = rng.uniform(0, 115)
        j = int(rng.integers(0, 4))
        rec_svc.append((day, n_svc + 1, rel_to_clock(st0), rel_to_clock(st0 + ss / 60.0),
                        round(ss, 1), f"W{j+1}", GT.dishes[j]))
        n_svc += 1

    # 快照：每格起点取一次（取该格内 3 次快照的中位数，模拟"整点扫一眼"）
    for k in range(n):
        t = edges[k]
        snaps = np.array([snapshot(t + d) for d in (0.0, 1.5, 3.0)])
        q_snap[k] = list(np.median(snaps, axis=0).astype(int))

    rows = []
    for k in range(n):
        q = q_snap[k] + [0] * (4 - len(q_snap[k]))
        rows.append((day, k + 1, rel_to_clock(edges[k]),
                     int(counts[k]), int(n_join_per_slot[k]), int(n_leave_per_slot[k]),
                     int(windows[k]), int(q[0]), int(q[1]), int(q[2]), int(q[3]), "", "O1"))
    df_arr = pd.DataFrame(rows, columns=["date", "slot", "slot_start", "n_arrive", "n_join",
                                         "n_leave", "n_window_est", "q_w1", "q_w2", "q_w3",
                                         "q_w4", "note", "observer"])
    df_trk = pd.DataFrame(rec_track, columns=["date", "seq", "arrive", "window",
                                              "n_wait_before", "service_start", "service_end",
                                              "wait_sec", "service_sec"])
    df_svc = pd.DataFrame(rec_svc, columns=["date", "seq", "clock_start", "clock_end",
                                            "service_sec", "window", "dish"])
    return df_arr, df_trk, df_svc


def generate_raw_data(outdir: str, seed: int = SEED) -> Dict[str, pd.DataFrame]:
    """生成 3 天现场记录并写盘。"""
    import os
    rng = np.random.default_rng(seed)
    arr, trk, svc = [], [], []
    for di, d in enumerate(GT.days):
        a, t, s = simulate_day_records(rng, d, offset_min=di * 5.0)
        arr.append(a); trk.append(t); svc.append(s)
    df_arr = pd.concat(arr, ignore_index=True)
    df_trk = pd.concat(trk, ignore_index=True)
    df_svc = pd.concat(svc, ignore_index=True)
    os.makedirs(outdir, exist_ok=True)
    df_arr.to_csv(os.path.join(outdir, "arrivals.csv"), index=False, encoding="utf-8-sig")
    df_trk.to_csv(os.path.join(outdir, "tracking.csv"), index=False, encoding="utf-8-sig")
    df_svc.to_csv(os.path.join(outdir, "service.csv"), index=False, encoding="utf-8-sig")
    return {"arrivals": df_arr, "tracking": df_trk, "service": df_svc}


# ----------------------------------------------------------------------------
# 4. 校验
# ----------------------------------------------------------------------------
def validate(dfs: Dict[str, pd.DataFrame]) -> List[str]:
    """返回问题清单（空 = 通过）。真实采集后先跑这一关。"""
    msgs: List[str] = []
    req = {
        "arrivals": ["date", "slot", "n_arrive", "n_join", "n_leave", "n_window_est",
                     "q_w1", "q_w2"],
        "tracking": ["date", "arrive", "n_wait_before", "window",
                     "service_start", "service_end", "service_sec", "wait_sec"],
        "service": ["date", "clock_start", "clock_end", "service_sec"],
    }
    for k, cols in req.items():
        df = dfs[k]
        miss = [c for c in cols if c not in df.columns]
        if miss:
            msgs.append(f"[{k}] 缺列: {miss}")
        for c in cols:
            if c in df.columns:
                n_null = int(df[c].isna().sum())
                if n_null:
                    msgs.append(f"[{k}] 列 {c} 有 {n_null} 个空值")
    for c, (lo, hi) in RANGE_RULES.items():
        for k in ("arrivals", "tracking", "service"):
            df = dfs[k]
            if c in df.columns:
                s = pd.to_numeric(df[c], errors="coerce")
                bad = ((s < lo) | (s > hi)).sum()
                if bad:
                    msgs.append(f"[{k}] 列 {c} 有 {int(bad)} 个越界值 ({lo},{hi})")
    a = dfs["arrivals"]
    bad = (a["n_join"] + a["n_leave"] > a["n_arrive"] + 1).sum()
    if bad:
        msgs.append(f"[arrivals] {int(bad)} 个时段 入队+离开 > 到达（可能漏计离开）")
    bad = (a["q_w1"] + a["q_w2"] + a["q_w3"] + a["q_w4"] > 200).sum()
    if bad:
        msgs.append(f"[arrivals] {int(bad)} 个时段 快照人数异常")
    t = dfs["tracking"]
    if len(t):
        ae = np.array([clock_to_abs(x) for x in t["arrive"]])
        ss = np.array([clock_to_abs(x) for x in t["service_start"]])
        se = np.array([clock_to_abs(x) for x in t["service_end"]])
        if (ss < ae - 1e-9).any():
            msgs.append("[tracking] 存在 service_start < arrive")
        if (se < ss - 1e-9).any():
            msgs.append("[tracking] 存在 service_end < service_start")
    s = dfs["service"]
    if len(s):
        cs = np.array([clock_to_abs(x) for x in s["clock_start"]])
        ce = np.array([clock_to_abs(x) for x in s["clock_end"]])
        if (ce < cs - 1e-9).any():
            msgs.append("[service] 存在 clock_end < clock_start")
    return msgs


if __name__ == "__main__":
    import sys

    from paths import PROJECT_ROOT

    out = sys.argv[1] if len(sys.argv) > 1 else str(PROJECT_ROOT / "data" / "raw")
    d = generate_raw_data(out)
    print("rows:", {k: len(v) for k, v in d.items()})
    print("validate:", validate(d) or "OK")
