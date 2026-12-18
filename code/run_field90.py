"""从项目根目录验证现场结果。--reproduce 在独立空目录重算，--write-manifest 复算一致后更新清单。"""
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

import field90_data as field

ROOT = Path(__file__).resolve().parents[1]
RAW = tuple((field.RAW / name).relative_to(ROOT).as_posix() for name in field.INPUTS)
STAGES = tuple(f"code/field90_{name}.py" for name in ("data", "audit", "stats", "sim", "policy", "validation"))
CODE = STAGES + ("code/run_field90.py", "code/render_report.py")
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
    baseline = load(root, OUT / "baseline/assumptions.json")
    policy = load(root, OUT / "policy/metadata.json")
    return {
        "format": "field90-3",
        "command": "code/run_field90.py --reproduce",
        "python": platform.python_version(),
        "versions": {k: version(k) for k in ("numpy", "matplotlib", "pillow")},
        "font": "WenQuanYi Zen Hei",
        "inputs": hashes(root, RAW), "code": hashes(root, CODE),
        "parameters": {
            "period": ["11:30", "13:00"], "step_s": 300, "threshold_s": 240,
            "baseline": {k: baseline[k] for k in ("model", "seed", "groups", "random_stream",
                                                  "scenario", "calibration", "assumptions")},
            "policy": {k: policy[k] for k in ("model", "S0", "S1", "timing_s", "thresholds_s",
                                              "stream", "cases", "paired_unit", "estimand", "mcse")},
            "validation": {"train_days": 2, "scored_slots_per_day": 17,
                           "seed": baseline["seed"], "groups": baseline["groups"]},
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
    """空目录仅放六个计算模块和三张输入表。不给子进程项目的 PYTHONPATH 或绘图缓存。"""
    with tempfile.TemporaryDirectory(prefix="field90-") as tmp:
        root = Path(tmp)
        for rel in (*STAGES, *RAW):
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / rel, root / rel)
        env = dict(os.environ, MPLCONFIGDIR=str(root / ".mpl"), MPLBACKEND="Agg")
        env.pop("PYTHONPATH", None)
        for rel in STAGES:
            subprocess.run([sys.executable, "-B", rel], cwd=root, env=env, check=True)
        fresh = products(root)
        if not fresh:
            raise ValueError("空目录未产生结果")
        compare(expected, fresh, "空目录重算文件")
        print(f"空目录无缓存重算通过，{len(fresh)} 个产物的路径和 SHA-256 一致")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--reproduce", action="store_true")
    group.add_argument("--write-manifest", action="store_true", help="仅在复算及文稿核验通过后重建清单")
    args = parser.parse_args()
    current = record(ROOT)
    if args.reproduce or args.write_manifest:
        reproduce(current["outputs"])
    from render_report import check_paper
    check_paper()
    if args.write_manifest:
        (ROOT / MANIFEST).write_text(json.dumps(current, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    expected = load(ROOT, MANIFEST)
    compare(expected, record(ROOT), "现场清单")
    print(f"现场清单通过，{len(RAW)} 张输入表、{len(CODE)} 个程序、参数与版本、{len(current['outputs'])} 个产物")


if __name__ == "__main__":
    main()
