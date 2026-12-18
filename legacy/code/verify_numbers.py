"""独立核对 80 分钟合成演示、逐人轨迹和历史主表。--reproduce 在空目录从头再算一次。"""
import argparse
import json
import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from statistics import mean, stdev

import numpy as np

from cache import matched
from lunch_config import GRID, seconds
from lunch_stats import read_csv, strata, synthetic_days
from paths import PROJECT_ROOT as ROOT

OUT = ROOT / "results/synthetic80"


def require(condition, label):
    if not condition:
        raise AssertionError(label)


def close(value, expected, key, tol=1e-8):
    require(math.isclose(float(value), expected, abs_tol=tol, rel_tol=1e-10),
            f"{key} 实际 {value}，应为 {expected}")


def check_slice():
    days, audit = synthetic_days()
    for key, expected in dict(slots=48, arrivals=813, joined=798, balked=15, tracked=16, samples=77,
                              overlaps=26, s0_min=280, old_s3_min=300).items():
        close(audit[key], expected, key)
    close(audit["service_s"], 55.27, "计时均值", .005)
    for width, targets in [(1, (5.35, .6617, 2.21)), (4, (5.18, .6335, 2.09))]:
        _, stats = strata(days, width)
        for name, expected in zip(("wait", "risk", "excess"), targets):
            close(stats[name], expected, f"每层 {width} 格 {name}", .00005 if name == "risk" else .005)
    return days


def check_trace(days):
    events = read_csv(OUT / "example_events.csv")
    queues = read_csv(OUT / "example_queues.csv")
    schedule = read_csv(OUT / "schedules.csv")
    require(len(events) == 2*798 and len(queues) == 2*3*17, "第一次重复人数或快照数量错误")
    for d in days:
        initial = read_csv(OUT / f"initial_{d.date}.csv")
        def rows(data, name):
            return [r for r in data if r["date"] == d.date and r["policy"] == name]
        for name in ("S0", "A1"):
            roster = rows(schedule, name)
            close(sum(seconds(r["end"])-seconds(r["start"]) for r in roster)/60, 280, d.date + name)
            day = rows(events, name)
            require(len(day) == sum(d.counts), d.date + name)
            for a, b in zip(day, rows(events, "S0")):
                require(all(a[k] == b[k] for k in ("join_s", "tie_u", "id")), "配对改变了入队或选队随机数")
                close(float(a["end_s"])-float(a["start_s"]), float(b["end_s"])-float(b["start_s"]), "配对服务")
                require(any(r["window"] == a["window"] and seconds(r["start"]) <= float(a["join_s"])
                            < seconds(r["end"]) for r in roster), "已停接窗口接新客")
            for init in initial:
                w = init["window"]
                ready = float(init["residual_s"])
                times = []
                for service in json.loads(init["waiting_s"]):
                    times.append((-1, ready))
                    ready += service
                for e in day:
                    if e["window"] == w:
                        join = float(e["join_s"])
                        close(e["start_s"], max(join, ready), "重新递推服务开始")
                        times.append((join, float(e["start_s"])))
                        ready = float(e["end_s"])
                for t, item in zip(GRID, rows(queues, name)):
                    close(item[w], sum(a < t < b for a, b in times), "从事件重构队长")


# 只读保留原合成主表的显示精度与数值，顺序为 S0、A1、S0-A1、2.5% 和 97.5% 分位。
HISTORICAL = {
    ("full", "wait_min"): "4.41 2.56 1.85 1.53 2.16",
    ("full", "risk_pct"): "53.56 26.17 27.39 17.17 38.35",
    ("full", "excess_min"): "1.47 0.42 1.05 0.69 1.44",
    ("cut", "wait_min"): "0.197 0.401 -0.204 -0.56 0.34",
    ("cut", "risk_pct"): "0.332 0.306 0.026 -2.63 2.63",
    ("cut", "excess_min"): "0.0043 0.0024 0.0019 -0.014 0.010",
    ("labor", "scheduled"): "840 840 0 0 0",
    ("labor", "drain"): "11.03 7.27 3.76 -0.84 8.88",
    ("labor", "after_end"): "1.21 1.40 -0.19 -1.24 0.00",
    ("labor", "extra"): "12.24 8.67 3.57 -1.14 8.79",
}


def check_main_table(table):
    rows = [r for r in table if (r["scenario"], r["date"], r["tau"]) == ("base", "all", "4")]
    require(len(rows) == len(HISTORICAL) == 10, "合成主表缺行或重复")
    require({(r["group"], r["metric"]) for r in rows} == set(HISTORICAL), "合成主表指标错误")
    for r in rows:
        key = r["group"], r["metric"]
        for k, expected in zip(("S0", "A1", "diff", "q025", "q975"), HISTORICAL[key].split(), strict=True):
            digits = len(expected.partition(".")[2])
            require(f"{float(r[k]):.{digits}f}" == expected, f"合成主表 {key} 的 {k} 应为 {expected}")


def check_results():
    table = read_csv(OUT / "comparison.csv")
    paired = read_csv(OUT / "paired_runs.csv")
    require(len(paired) == 1600, "主比较应有 800 对全段与末段")
    check_main_table(table)
    for group, n in [("full", 798), ("cut", 38)]:
        runs = [r for r in paired if r["group"] == group]
        require(len(runs) == 800 and all(int(r["n"]) == n for r in runs), "配对分母")
        for metric, key in zip(("wait_min", "risk_pct", "excess_min"),
                               ("wait_sum", "over", "excess_sum")):
            row = next(r for r in table if r["scenario"] == "base" and r["date"] == "all"
                       and r["group"] == group and r["tau"] == "4" and r["metric"] == metric)
            values = []
            for policy in ("S0", "A1"):
                v = [float(r[f"{key}_{policy}"])/n * (100 if key == "over" else 1) for r in runs]
                values.append(v)
                close(row[policy], mean(v), policy + metric)
            delta = [a-b for a, b in zip(*values)]
            close(row["diff"], mean(delta), metric)
            close(row["mcse"], stdev(delta)/math.sqrt(len(runs)), "模拟标准误")
            for name, q in (("q025", .025), ("q975", .975)):
                close(row[name], np.quantile(delta, q), "情景分位数")
    for row, mae in zip(read_csv(OUT / "validation_by_day.csv"), [2.07, 7.87, 15.10], strict=True):
        close(row["mae"], mae, "留日核验", .005)
    for row, work in zip(read_csv(OUT / "workload.csv"), [104.40, 140.64, 245.04], strict=True):
        close(row["daily_work_min"], work, "日均工作量", .005)
    require((paired[0]["over_S0"], paired[0]["over_A1"]) == ("469", "334"), "附录首组超时数")


def verify():
    from run_all import identity
    file = OUT / "manifest.json"
    config = identity(argparse.Namespace(seed=20261213, reps=800, no_plot=False), True)
    require(matched(ROOT, file, config), "清单与当前输入、程序或产物不符，请运行 run_all.py synthetic")
    check_trace(check_slice())
    check_results()
    print("合成切片、逐人等待与队长、预算、留日误差、工作量和 800 组配对主表通过")


def reproduce():
    """仅复制输入和计算程序。新目录不含历史缓存、已出图表或手稿。"""
    src = json.loads((OUT / "manifest.json").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory(prefix="lunch-check-") as tmp:
        fresh = Path(tmp)
        for group in ("inputs", "code"):
            for path in src["config"][group]:
                (fresh / path).parent.mkdir(exist_ok=True, parents=True)
                shutil.copyfile(ROOT / path, fresh / path)
        for flags in ([], ["--cache"]):
            result = subprocess.run([sys.executable, "-B", "code/run_all.py", "synthetic", *flags],
                                    cwd=fresh, text=True, check=True, stdout=subprocess.PIPE)
            if flags:
                require("复用" in result.stdout, "缓存未命中")
            require(matched(fresh, fresh / "results/synthetic80/manifest.json", src["config"]), "新清单核对失败")
            require(all((ROOT / p).read_bytes() == (fresh / p).read_bytes() for p in src["outputs"]),
                    "新目录与论文数表或图片不一致")
        print(f"空目录无缓存重算和缓存复用均通过，{len(src['outputs'])} 个数表及图文件逐字节相同")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reproduce", action="store_true")
    args = parser.parse_args()
    verify()
    if args.reproduce:
        reproduce()
