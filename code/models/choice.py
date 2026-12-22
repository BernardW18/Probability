"""给定窗口、推迟上限和取餐期限，枚举格首到访。格序从 0 起，时刻按午夜后的秒数。"""
from math import isfinite
from statistics import mean, median

from observations import data as field
from models import window as model

OUTPUT = field.RESULTS / "choice"
SOURCES = range(4, 9)
SIZE = (field.END - field.START) // field.STEP
DEADLINE = 12 * 3600 + 40 * 60


def targets(origin, max_minutes=35):
    """个人与群体共用的目标格，含原时刻，最晚可到访格为 12:55。"""
    if origin not in range(SIZE) or max_minutes < 0:
        raise ValueError("原时段或推迟上限越界")
    return range(origin, min(SIZE, origin + max_minutes * 60 // field.STEP + 1))


def clock(j):
    minutes = (field.START + j * field.STEP) // 60
    return f"{minutes // 60:02}:{minutes % 60:02}"


def options(counts, tracks, services, window, origin, train_days=field.DAYS,
            max_minutes=35, beta=.1, deadline_s=DEADLINE, slope_scale=1.):
    """训练日等权。取餐历时情景固定为独立分窗计时表的中位数，故 ΔS=0。"""
    if not train_days or not isfinite(beta) or beta < 0:
        raise ValueError("需要训练日及非负有限成本")
    if not isfinite(slope_scale) or slope_scale <= 0:
        raise ValueError("等待斜率倍率须为正且有限")
    fit = model.fit_window(tracks, window, train_days)
    h = fit["slope"] * slope_scale
    service = median(r["S"] for r in services if r["window"] == window)
    daily = [model.clock_queues(counts, window, (d,)) for d in train_days]
    sample = [(t["joined_s"] - field.START) // field.STEP for t in tracks
              if t["day"] in train_days and t["window"] == window]
    result = []
    for j in targets(origin, max_minutes):
        q = [day[j] for day in daily]
        delay = (j - origin) * field.STEP
        saving = h * mean(day[origin] - day[j] for day in daily)
        latest = field.START + j * field.STEP + h * max(q) + service
        outside = any(not fit["ahead_min"] <= day[k] <= fit["ahead_max"]
                      for day in daily for k in (origin, j))
        result.append(dict(window=window, origin=clock(origin), target=clock(j),
                           delay_min=delay // 60, slope=h, service_s=service, queue=mean(q),
                           wait_s=h * mean(q), risk=mean(h * n > model.LIMIT for n in q),
                           saving_s=saving, net_s=saving - beta * delay,
                           beta_star=saving / delay if delay else None, pickup_delta_s=delay - saving,
                           latest_s=latest, feasible=int(latest <= deadline_s),
                           source_n=sample.count(origin), target_n=sample.count(j), outside=int(outside)))
    return result


def choose(candidates):
    """按净收益选择，浮点舍入精度内平手取较早时刻。没有可行选项时返回 None。"""
    return max((r for r in candidates if r["feasible"]),
               key=lambda r: (round(r["net_s"], 9), -r["delay_min"]), default=None)


def holdout(counts, tracks, services, window, origin, day, max_minutes, **kwargs):
    """先锁定训练日选择，再查留出日同窗的实际队长与跟踪覆盖。"""
    train = [d for d in field.DAYS if d != day]
    pick = choose(options(counts, tracks, services, window, origin, train, max_minutes, **kwargs))
    row = dict(day=day, window=window, origin=clock(origin), max_min=max_minutes,
               status="无可行时段", target=None, net_s=None, outside=None, q_origin=None,
               q_target=None, queue_ok=None, tracked=None)
    if pick:
        j = origin + pick["delay_min"] * 60 // field.STEP
        q = model.clock_queues(counts, window, (day,))
        n = sum(t["day"] == day and t["window"] == window
                and (t["joined_s"] - field.START) // field.STEP == j for t in tracks)
        row.update(status="推迟" if j > origin else "维持", target=clock(j), net_s=pick["net_s"],
                   outside=pick["outside"], q_origin=q[origin], q_target=q[j],
                   queue_ok=int(q[j] * pick["slope"] <= model.LIMIT), tracked=n)
    return row


if __name__ == "__main__":
    tables = field.load_field90()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    field._csv(OUTPUT / "options.csv", [r for w in field.WINDOWS for i in SOURCES
                                        for r in options(*tables, w, i)])
    field._csv(OUTPUT / "holdout.csv", [holdout(*tables, w, i, d, cap) for w in field.WINDOWS
                                        for i in SOURCES for cap in (10, 35) for d in field.DAYS])
