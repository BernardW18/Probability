"""按观察日筛选错峰方案，用独立随机流复核。只把机会数当作条件回放参数。"""
from dataclasses import replace

from observations import data as field
from models import group

OUTPUT = field.RESULTS / "screen"
TRAIN_SEED, CHECK_SEED, SENS_SEED = 42831, 62831, 82831
TRAIN_REPS, CHECK_REPS, SENS_REPS = 60, 120, 60
BETA, TOLERANCE = .1, 12
GRID = (group.BASE, *(replace(p, p=rate) for rate in (.1, .2) for p in group.POLICIES[1:]))
METRICS = ("mode", "origins", "minutes", "p", "demand", "moved_day", "wait_s", "risk_pct",
           "risk_diff_pp", "mcse_pp", "delay_s", "private_saving_s", "private_net_s",
           "positive_pct", "worst_start", "worst_s", "tail_delta_s", "backlog_day")


def passes(row, tolerance=TOLERANCE):
    """只对实际移动的方案判断约束。未移动者按原时段分组。"""
    return bool(row["moved_day"] > 0 and row["risk_diff_pp"] < 0
                and row["private_net_s"] > 0 and row["worst_s"] <= tolerance)


def select(rows, tolerance=TOLERANCE):
    """行首为现行方案。候选超时率持平时优先移动较少者。"""
    feasible = (r for r in rows if passes(r, tolerance))
    return min(feasible, default=rows[0], key=lambda r: (r["risk_pct"], r["moved_day"]))


def record(row, tolerance=TOLERANCE, **context):
    minutes = len(field.WINDOWS) * (field.END - field.START) // 60
    return dict(**context, **{key: row[key] for key in METRICS},
                window_minutes_day=minutes, passes=int(passes(row, tolerance)))


def fold(counts, tracks, held, train_reps=TRAIN_REPS, check_reps=CHECK_REPS):
    """先确定方案再回放留出日。两步都只用训练日计算限额。"""
    index = field.DAYS.index(held)
    train = tuple(day for day in field.DAYS if day != held)
    train_rows, _, _ = group.evaluate(counts, tracks, GRID, days=train, train_days=train,
                                      reps=train_reps, seed=TRAIN_SEED + index, beta=BETA)
    winner = select(train_rows)["policy"]
    screening = [record(r, held=held, selected=int(r["policy"] == winner)) for r in train_rows]
    policies = (group.BASE, GRID[winner]) if winner else (group.BASE,)
    test_rows, _, _ = group.evaluate(counts, tracks, policies, days=(held,), train_days=train,
                                     reps=check_reps, seed=CHECK_SEED + index, beta=BETA)
    testing = [record(r, held=held, selected=int(r is test_rows[-1])) for r in test_rows]
    return screening, testing


def sensitivity(counts, tracks, reps=SENS_REPS):
    """三日配对比较，每次仅改变一个假设，限额逐日用另两天计算。"""
    policies = [p for p in group.POLICIES
                if p.mode == "capped" or (p.mode == "fixed" and p.minutes <= 10)]
    params = dict(split="equal", scale=1., slope_scale=1., beta=BETA)

    def replay(candidates, settings):
        return group.evaluate(counts, tracks, candidates, reps=reps, seed=SENS_SEED, **settings)[0]

    nominal = replay(policies, params)
    for tol in (TOLERANCE, 0, 60):
        for row in nominal:
            yield record(row, tol, **params, tolerance_s=tol)
    for factor, values in (("p", (.1, .3)), ("beta", (.05, .2)), ("split", ("queue",)),
                           ("scale", (.9, 1.1)), ("slope_scale", (.8, 1.2))):
        for value in values:
            settings = params.copy()
            candidates = policies
            if factor == "p":
                candidates = [replace(p, p=value) for p in policies]
            else:
                settings[factor] = value
                if factor == "slope_scale":
                    candidates = [p for p in policies if p.mode == "capped"]
            for row in replay(candidates, settings):
                yield record(row, **settings, tolerance_s=TOLERANCE)


def run(counts, tracks):
    training, holdout = [], []
    for held in field.DAYS:
        a, b = fold(counts, tracks, held)
        training.extend(a)
        holdout.extend(b)
    return training, holdout, list(sensitivity(counts, tracks))


if __name__ == "__main__":
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for name, rows in zip(("training", "holdout", "sensitivity"), run(*field.load_field90()[:2]), strict=True):
        field._csv(OUTPUT / (name + ".csv"), rows)
