"""分窗按日留出。提前估计只用训练日，现场估计再给定该窗本格快照。"""
from statistics import mean, median

from observations import data as field

OUTPUT = field.RESULTS / "window"
METHODS = ("mean", "onsite", "advance")
LIMIT = 240


def fit_window(tracks, window, train_days):
    """只从指定观察日的同窗跟踪中估计经验斜率（秒/人）及均值基准。"""
    sample = [r for r in tracks if r["window"] == window and r["day"] in train_days]
    positive = [r for r in sample if r["ahead"] > 0]
    if not positive:
        raise ValueError(f"{window} 训练日缺少队前人数为正的跟踪")
    ahead = [r["ahead"] for r in positive]
    return dict(slope=median(r["W"] / r["ahead"] for r in positive),
                mean_wait=mean(r["W"] for r in sample), n=len(sample),
                ahead_min=min(ahead), ahead_max=max(ahead))


def clock_queues(counts, window, train_days):
    """按格序返回指定训练日同窗快照的算术均值，位置 0 对应 11:30。"""
    table = {(r["day"], r["slot"]): r["q_" + window] for r in counts if r["day"] in train_days}
    return tuple(mean(table[d, j] for d in train_days)
                 for j in range(1, 1 + (field.END - field.START) // field.STEP))


def leave_one_out(counts, tracks):
    queues, points = [], []
    for day in field.DAYS:
        train = [d for d in field.DAYS if d != day]
        for window in field.WINDOWS:
            fit = fit_window(tracks, window, train)
            forecast = clock_queues(counts, window, train)
            for row in counts:
                if row["day"] != day:
                    continue
                q, pred = row["q_" + window], forecast[row["slot"] - 1]
                key = dict(day=day, window=window, slot=row["slot"], start=row["start"],
                           count_row=row["source_row"], q=q, q_advance=pred)
                here = [t for t in tracks if t["day"] == day and t["window"] == window
                        and row["start_s"] <= t["joined_s"] < row["end_s"]]
                queues.append(dict(**key, abs_error=abs(q - pred), tracked=len(here)))
                for t in here:
                    points.append(dict(**key, track_row=t["source_row"], ahead=t["ahead"], wait_s=t["W"],
                                       product_match=int(t["W"] == t["ahead"] * t["S"]),
                                       train_n=fit["n"], train_min=fit["ahead_min"], train_max=fit["ahead_max"],
                                       slope=fit["slope"], mean_s=fit["mean_wait"],
                                       onsite_s=q * fit["slope"], advance_s=pred * fit["slope"]))
    if len(points) != len(tracks):
        raise ValueError("跟踪时刻未匹配到唯一快照区间")
    return queues, sorted(points, key=lambda t: t["track_row"])


def scores(queues, points):
    """按原始快照或跟踪人数分别汇总，避免给各窗相同权重。"""
    groups = [("all", "all"), *(("day", d) for d in field.DAYS), *(("window", w) for w in field.WINDOWS)]
    for key, label in groups:
        q = [r for r in queues if key == "all" or r[key] == label]
        t = [r for r in points if key == "all" or r[key] == label]
        result = dict(group=label, snapshots=len(q), q_mae=mean(r["abs_error"] for r in q),
                      with_track=sum(r["tracked"] > 0 for r in q), n=len(t),
                      late=sum(r["wait_s"] > LIMIT for r in t))
        for method in METHODS:
            col = method + "_s"
            result[method + "_mae_s"] = mean(abs(r[col] - r["wait_s"]) for r in t)
            result[method + "_fp"] = sum(r[col] > LIMIT >= r["wait_s"] for r in t)
            result[method + "_fn"] = sum(r[col] <= LIMIT < r["wait_s"] for r in t)
        yield result


if __name__ == "__main__":
    q_rows, t_rows = leave_one_out(*field.load_field90()[:2])
    OUTPUT.mkdir(parents=True, exist_ok=True)
    field._csv(OUTPUT / "queues.csv", q_rows)
    field._csv(OUTPUT / "tracks.csv", t_rows)
    field._csv(OUTPUT / "scores.csv", list(scores(q_rows, t_rows)))
