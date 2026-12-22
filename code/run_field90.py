"""山明食堂错峰研究。默认核验清单和文稿，使用 --help 查看演示、测试与复算选项。"""
import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from importlib.metadata import version
from pathlib import Path

from observations import data as field
from models import choice, screen
from models.reference import GAIN_EPS_S
from report.verify import check_paper

ROOT = Path(__file__).resolve().parents[1]
RAW = tuple((field.RAW / name).relative_to(ROOT).as_posix() for name in field.INPUTS)
STAGES = (
    "observations.data", "observations.audit", "observations.stats",
    "models.validation", "models.reference", "models.window",
    "models.choice", "models.group", "models.screen", "report.figures",
)
MODULES = tuple("code/" + name.replace(".", "/") + ".py" for name in STAGES)
CODE = MODULES + ("code/run_field90.py", "code/report/verify.py",
                  "code/demo/simulator.py", "code/demo/index.html")
OUT = Path("results")
MANIFEST = OUT / "manifest.json"


def hashes(root, names):
    return {name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in sorted(names)}


def products(root):
    paths = [p.relative_to(root).as_posix()
             for folder in (OUT, "data/clean", "figures")
             for p in (root / folder).rglob("*")
             if p.is_file() and p.relative_to(root) != MANIFEST and p.name != "README.md"]
    return hashes(root, paths)


def load(root, path):
    return json.loads((root / path).read_text(encoding="utf-8"))


def record(root):
    return {
        "format": "field90-8",
        "command": "code/run_field90.py --reproduce",
        "python": platform.python_version(),
        "versions": {k: version(k) for k in ("numpy", "matplotlib", "pillow")},
        "font": "WenQuanYi Zen Hei",
        "inputs": hashes(root, RAW), "code": hashes(root, CODE),
        "parameters": {
            "period": ["11:30", "13:00"], "step_s": field.STEP, "threshold_s": 240,
            "gain_epsilon_s": GAIN_EPS_S,
            "validation": {"train_days": 2, "scored_slots_per_day": 17,
                           "methods": ["clock_mean", "retention"]},
            "screen": {"participation": list(screen.RATES), "max_slot_loss_s": screen.TOLERANCE,
                       "delay_cost": screen.BETA, "split": "equal",
                       "training": {"repetitions": screen.TRAIN_REPS, "seed_base": screen.TRAIN_SEED,
                                    "candidates_per_rate": len(screen.grid(screen.RATES[0])) - 1,
                                    "single_origins": [choice.clock(j) for j in choice.SOURCES],
                                    "fixed_delays_min": list(screen.DELAYS)},
                       "holdout": {"repetitions": screen.CHECK_REPS, "seed_base": screen.CHECK_SEED,
                                   "reselect": False, "comparison": "12:00 +5 min"},
                       "robustness": {"first_half_1200_1205": [list(p) for p in screen.PROFILES],
                                      "thresholds_s": list(screen.THRESHOLDS), "quota_limit_s": 240,
                                      "one_factor_at_a_time": True},
                       "sensitivity": {"repetitions": screen.SENS_REPS, "seed": screen.SENS_SEED}},
            "group": {"seed": 314159, "repetitions": 100, "splits": ["equal", "queue"],
                      "participation": 0.2, "delay_cost": 0.1, "opportunity_scale": 1.0},
            "choice": {"origins": ["11:50", "12:15"], "max_delay_min": [10, 35],
                       "delay_cost": 0.1, "pickup_deadline": "12:40"},
            "reference": {"seed": 271828, "repetitions": 800, "delay_s": 600,
                          "participation": 0.2, "delay_cost": 0.1},
        },
        "outputs": products(root),
    }


def compare(a, b, label):
    if a != b:
        if isinstance(a, dict) and isinstance(b, dict):
            changed = sorted(k for k in a.keys() | b.keys() if k not in a or k not in b or a[k] != b[k])
            label += " " + ", ".join(changed)
        raise ValueError("不一致 " + label)


def reproduce(expected):
    """仅从三张输入表和计算模块复算，隔离项目的 PYTHONPATH 和绘图缓存。"""
    with tempfile.TemporaryDirectory(prefix="field90-") as tmp:
        root = Path(tmp)
        for rel in (*MODULES, *RAW):
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / rel, root / rel)
        env = dict(os.environ, MPLCONFIGDIR=str(root / ".mpl"), MPLBACKEND="Agg")
        env.pop("PYTHONPATH", None)
        for module in STAGES:
            subprocess.run([sys.executable, "-B", "-m", module], cwd=root / "code", env=env, check=True)
        fresh = products(root)
        if not fresh:
            raise ValueError("空目录未产生结果")
        compare(expected, fresh, "空目录重算文件")
        print(f"空目录无缓存重算通过，{len(fresh)} 个产物的路径和 SHA-256 一致")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--demo", type=int, nargs="?", const=8765, metavar="PORT",
                       help="启动本机演示，默认端口 8765")
    group.add_argument("--test", action="store_true", help="运行 code/tests 的全部测试")
    group.add_argument("--check-paper", action="store_true", help="只核对文稿、图表与代码摘录")
    group.add_argument("--check-originals", action="store_true", help="只读核对本地归档原件")
    group.add_argument("--reproduce", action="store_true", help="从三张输入表在空目录复算并比对结果")
    group.add_argument("--write-manifest", action="store_true", help="空目录复算及文稿核验通过后重建清单")
    args = parser.parse_args()
    if args.demo is not None:
        if not 1 <= args.demo <= 65535:
            parser.error("请指定 1 至 65535 之间的端口")
        from demo.simulator import serve
        serve(args.demo)
        return
    if args.test:
        import unittest
        suite = unittest.defaultTestLoader.discover(str(ROOT / "code/tests"), top_level_dir=str(ROOT / "code"))
        if not suite.countTestCases():
            parser.error("未找到测试用例")
        if not unittest.TextTestRunner().run(suite).wasSuccessful():
            raise SystemExit(1)
        return
    if args.check_paper:
        check_paper()
        return
    if args.check_originals:
        print(f"计数文件字节一致，两个工作表共 {field.check_originals()} 个单元格一致（含表头）")
        return
    current = record(ROOT)
    if args.reproduce or args.write_manifest:
        reproduce(current["outputs"])
    check_paper()
    if args.write_manifest:
        (ROOT / MANIFEST).write_text(json.dumps(current, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    expected = load(ROOT, MANIFEST)
    compare(expected, record(ROOT), "现场清单")
    print(f"现场清单通过，{len(RAW)} 张输入表、{len(CODE)} 个程序文件、参数与版本、{len(current['outputs'])} 个产物")


if __name__ == "__main__":
    main()
