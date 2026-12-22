"""按观察日筛选错峰方案，用独立随机流复核。只把机会数当作条件回放参数。"""
from dataclasses import replace

from observations import data as field
from models import choice, group, window
from models.reference import positive_net

OUTPUT = field.RESULTS / "screen"
TRAIN_SEED, CHECK_SEED, SENS_SEED = 42831, 62831, 82831
TRAIN_REPS, CHECK_REPS, SENS_REPS = 60, 120, 60
BETA, TOLERANCE = .1, 12
OBSERVATION_MINUTES_DAY = len(field.WINDOWS) * (field.END - field.START) // 60
RATES, DELAYS = (.1, .2), (5, 10, 15, 20)
PROFILES = ((.5, .5), (.4, .6), (.6, .4))
THRESHOLDS = (window.LIMIT, 180, 300)
# 一次只改一个因素。第一个情景与训练设定相同。
SCENARIOS = (tuple((pair, window.LIMIT) for pair in PROFILES)
             + tuple((PROFILES[0], limit) for limit in THRESHOLDS[1:]))
METRICS = ("mode", "origins", "minutes", "p", "demand", "moved_day", "wait_s", "risk_pct",
           "risk_diff_pp", "mcse_pp", "delay_s", "private_saving_s", "private_net_s",
           "positive_pct", "worst_start", "worst_s", "tail_delta_s", "backlog_day")


def grid(rate):
    """固定同一响应率，比较现状、五时段共同邀请的七种安排与二十种单时段安排。"""
    return (group.BASE, *(group.Policy("fixed", m, rate) for m in DELAYS),
            *(group.Policy(mode, 35, rate) for mode in ("concentrated", "spread", "capped")),
            *(group.Policy("fixed", m, rate, (j,)) for j in choice.SOURCES for m in DELAYS))


def passes(row, tolerance=TOLERANCE):
    """只对实际移动的方案判断约束。未移动者按原时段分组。"""
    return bool(row["moved_day"] > 0 and row["risk_diff_pp"] < 0
                and positive_net(row["private_net_s"]) and row["worst_s"] <= tolerance)


def select(rows, tolerance=TOLERANCE):
    """行首为现行方案。候选超时率持平时优先移动较少者。"""
    feasible = (r for r in rows if passes(r, tolerance))
    return min(feasible, default=rows[0], key=lambda r: (r["risk_pct"], r["moved_day"]))


def record(row, tolerance=TOLERANCE, **context):
    return dict(**context, **{key: row[key] for key in METRICS},
                window_minutes_day=OBSERVATION_MINUTES_DAY, passes=int(passes(row, tolerance)))


def replay(counts, tracks, policies, scenario, **params):
    """所有方案与同一情景的现状配对。另按同一批跟踪者核对现状等待。"""
    first, limit = scenario
    people = []
    rows, _, _ = group.evaluate(counts, tracks, policies, first_half=first, threshold_s=limit,
                                track_rows=people, **params)
    noon = [t for t in people if t["start"] == "12:00"]
    scores = dict(first_1200=first[0], first_1205=first[1], threshold_s=limit,
                  track_n=len(people), track_mae_s=group.track_scores(people)["mae_s"],
                  noon_n=len(noon), noon_mae_s=group.track_scores(noon)["mae_s"])
    return rows, scores


def fold(counts, tracks, held, train_reps=TRAIN_REPS, check_reps=CHECK_REPS):
    """每档先锁定选择。留出日只做复核及固定的正午推迟五分钟对照，限额始终来自训练日。"""
    index = field.DAYS.index(held)
    train = tuple(day for day in field.DAYS if day != held)
    screening, testing, checks = [], [], []
    for rate in RATES:
        candidates = grid(rate)
        rows, _, _ = group.evaluate(counts, tracks, candidates, days=train, train_days=train,
                                    reps=train_reps, seed=TRAIN_SEED + index, beta=BETA)
        winner = candidates[select(rows)["policy"]]
        screening.extend(record(r, held=held, scenario_p=rate, selected=int(policy == winner))
                         for policy, r in zip(candidates, rows, strict=True))
        original = group.Policy("fixed", 5, rate, (6,))
        policies = tuple(dict.fromkeys((group.BASE, winner, original)))
        for scenario in SCENARIOS:
            rows, scores = replay(counts, tracks, policies, scenario, days=(held,), train_days=train,
                                  reps=check_reps, seed=CHECK_SEED + index, beta=BETA)
            for policy, row in zip(policies, rows, strict=True):
                result = record(row, held=held, scenario_p=rate, selected=int(policy == winner),
                                original=int(policy == original), **scores)
                checks.append(result)
                if scenario == SCENARIOS[0] and policy in (group.BASE, winner):
                    testing.append(result)
    return screening, testing, checks


def sensitivity(counts, tracks, reps=SENS_REPS):
    """每个情景与本情景现状配对。改变分窗分配时仅沿用种子，无法逐人对应。"""
    policies = [p for p in group.POLICIES
                if p.mode == "capped" or (p.mode == "fixed" and p.minutes <= 10)]
    params = dict(split="equal", scale=1., slope_scale=1., beta=BETA)

    def pooled(candidates, settings, scenario=SCENARIOS[0]):
        return replay(counts, tracks, candidates, scenario, reps=reps, seed=SENS_SEED, **settings)

    nominal, scores = pooled(policies, params)
    for tol in (TOLERANCE, 0, 60):
        for row in nominal:
            yield record(row, tol, **params, tolerance_s=tol, **scores)
    noon = [p for p in policies if p.sources == (6,)]
    for scenario in SCENARIOS[1:]:
        rows, scores = pooled(noon, params, scenario)
        for row in rows:
            yield record(row, **params, tolerance_s=TOLERANCE, **scores)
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
            rows, scores = pooled(candidates, settings)
            for row in rows:
                yield record(row, **settings, tolerance_s=TOLERANCE, **scores)


def run(counts, tracks):
    training, holdout, checks = [], [], []
    for held in field.DAYS:
        a, b, c = fold(counts, tracks, held)
        training.extend(a)
        holdout.extend(b)
        checks.extend(c)
    return training, holdout, checks, list(sensitivity(counts, tracks))


if __name__ == "__main__":
    OUTPUT.mkdir(parents=True, exist_ok=True)
    names = ("training", "holdout", "robustness", "sensitivity")
    for name, rows in zip(names, run(*field.load_field90()[:2]), strict=True):
        field._csv(OUTPUT / (name + ".csv"), rows)
