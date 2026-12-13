"""午市研究入口。历史演示、现场分析、合成切片与手稿核验相互独立。"""
import argparse
import json
import platform
import re
import shutil
import sys
import tempfile
import unittest
from importlib.metadata import version
from pathlib import Path

from cache import file_hashes, matched
from lunch_config import FIELD, OLD_PLAN, RAW, SEED, seconds
from paths import CODE_DIR, PROJECT_ROOT as ROOT


def identity(args, synthetic):
    inputs = ([RAW / name for name in ("arrivals.csv", "tracking.csv", "service.csv")] + [OLD_PLAN]
              if synthetic else [FIELD / "rule.json"] + sorted((FIELD / "raw").glob("*/*.csv")))
    code = sorted(CODE_DIR.glob("lunch_*.py")) + [CODE_DIR / name for name in
                    ("analytics.py", "paths.py", "run_all.py", "cache.py")]
    return dict(source="synthetic" if synthetic else "field", start="11:40", end="13:00",
                repetitions=args.reps, seed=args.seed, plot=not args.no_plot, inputs=file_hashes(ROOT, inputs),
                code=file_hashes(ROOT, code), python=platform.python_version(),
                versions={pkg: version(pkg) for pkg in ("numpy", "scipy", "matplotlib", "pandas")})


def analyze(args, work):
    from lunch_data import load_field
    from lunch_experiment import DEMO_RULE, compare, plans, validate
    from lunch_stats import describe, synthetic_days, write_csv
    from lunch_sim import mmc_check

    synthetic = args.mode == "synthetic"
    folder = Path("synthetic80" if synthetic else "field") / args.tag
    results, figures = ROOT / "results" / folder, ROOT / "figures" / folder
    out, fig = work / "results", work / "figures"
    clean = FIELD / "clean" / args.tag
    out.mkdir(parents=True, exist_ok=True)
    manifest = results / "manifest.json"
    quality = results / "quality.csv"
    if args.mode == "clean":
        days = load_field(FIELD / "raw", clean, quality)
        print("可用日期", [d.date for d in days])
        return
    if not synthetic and not (FIELD / "rule.json").is_file():
        raise ValueError("缺少现场锁定表 data/field/rule.json。可先用 clean 检查原始记录，禁止合成替代。")
    config = identity(args, synthetic)
    if args.cache and matched(ROOT, manifest, config):
        print("核对输入、版本与所有产物后复用", results)
        return
    if synthetic:
        days, audit = synthetic_days()
        write_csv(out / "slice_check.csv", [audit])
        rule = DEMO_RULE
    else:
        rule = json.loads((FIELD / "rule.json").read_text(encoding="utf-8-sig"))
        days = load_field(FIELD / "raw", clean, quality)
        if not rule.get("site") or not rule.get("locked_on"):
            raise ValueError("请确认观察点与试采后锁定日期")
    print("分析", config["source"], [d.date for d in days], flush=True)
    describe(days, out, seconds(rule["split"]))
    write_csv(out / "fixed_pool_check.csv", [mmc_check()])
    validate(days, args.reps, args.seed, out, synthetic)
    schedules, doable, cut = plans(days, rule, out)
    print(f"留日核对结束。可调班 {int(doable.sum())}/{len(days)} 日。开始 {args.reps} 次配对。", flush=True)
    compare(days, schedules, doable, cut, args.reps, args.seed, out)
    if not args.no_plot:
        from lunch_figures import plot
        fig.mkdir(parents=True, exist_ok=True)
        plot(days, out, fig, synthetic)
    if identity(args, synthetic) != config:
        raise ValueError("运行期间输入或程序改变，请重算")
    # 清单只列本轮确实生成的产物。单日或零样本时不引用之前的可选表和图。
    outputs = []
    for source, dest in ((out, results), (fig, figures)):
        if source.is_dir():
            dest.mkdir(parents=True, exist_ok=True)
            for item in source.iterdir():
                outputs.append(shutil.copyfile(item, dest / item.name))
    if not synthetic:
        outputs.extend([quality, *[clean / (name + ".csv") for name in
                        ("state", "events", "counts", "queues", "tracks", "services")]])
    record = dict(config=config, rule=rule, outputs=file_hashes(ROOT, outputs),
                  dates=[d.date for d in days], command=" ".join([sys.executable, "-B", *sys.argv]),
                  note="固定分格入队数。按人配对。除单独标明的现场输入外，方案效果均为模拟。")
    manifest.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("已写入", results)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    commands = p.add_subparsers(dest="mode", required=True)
    for mode, note in [("synthetic", "旧合成输入的 80 分钟切片"), ("field", "已锁定的现场分析"),
                       ("clean", "只清洗正式记录，不产生模拟结果")]:
        cmd = commands.add_parser(mode, help=note)
        cmd.add_argument("--tag", default="", help="可选的独立输出子目录名")
        if mode != "clean":
            cmd.add_argument("--reps", type=int, default=800)
            cmd.add_argument("--seed", type=int, default=SEED)
            cmd.add_argument("--cache", action="store_true", help="仅在输入、程序、参数和输出全部匹配时复用")
            cmd.add_argument("--no-plot", action="store_true")
    commands.add_parser("test", help="运行午市研究各项测试")
    commands.add_parser("verify", help="核对合成切片、第三分册与两份主稿的主表数字")
    commands.add_parser("paper", help="只读检查 paper/main.tex 与 paper/main.md 的结构、引用和插图，不生成或编译")
    commands.add_parser("legacy", help="单独重跑旧两小时演示，将更新旧结果，不构建论文")
    args = p.parse_args()
    if args.mode == "test":
        suite = unittest.defaultTestLoader.discover(str(CODE_DIR), pattern="test_lunch*.py")
        if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
            raise SystemExit(1)
    elif args.mode == "verify":
        from verify_numbers import verify
        verify()
    elif args.mode == "paper":
        from render_report import check_paper
        try:
            check_paper()
        except (OSError, ValueError) as exc:
            p.error(str(exc))
    elif args.mode == "legacy":
        import pipeline
        from make_paper import export_tables
        export_tables(pipeline.run())
    else:
        if args.tag and not re.fullmatch(r"[a-zA-Z0-9_-]+", args.tag):
            p.error("--tag 仅接受字母、数字、下划线或连字符")
        if getattr(args, "reps", 2) < 2 or getattr(args, "seed", 0) < 0:
            p.error("配对重复次数至少为 2，种子非负")
        try:
            with tempfile.TemporaryDirectory(prefix="lunch-") as tmp:
                analyze(args, Path(tmp))
        except (FileNotFoundError, KeyError, ValueError) as exc:
            p.error(str(exc))


if __name__ == "__main__":
    main()
