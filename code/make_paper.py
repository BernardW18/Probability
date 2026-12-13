# -*- coding: utf-8 -*-
"""
两小时历史演示的归档工具。仅生成 archive/legacy-paper/ 中的历史文稿。

用法：
  python code/make_paper.py --legacy          # 用 results/pipeline.pkl 生成旧图表和旧版 TeX
  python code/make_paper.py --legacy --run    # 先重算旧版数据。另加 --compile 可编译旧版 PDF
"""
from __future__ import annotations

import os
import subprocess
import sys

import numpy as np
import pandas as pd

import cache
import figures
import paper_build
from paths import PROJECT_ROOT

RAW = os.path.join(PROJECT_ROOT, "data", "raw")
RES = os.path.join(PROJECT_ROOT, "results")
FIG = os.path.join(PROJECT_ROOT, "figures")
PAPER = paper_build.PAPER


def export_tables(pkg) -> None:
    """把 pickle 中的关键结果再导出成 csv（便于人工核对）。"""
    comp = pkg["comp"]
    comp["table"].to_csv(os.path.join(RES, "scheme_compare.csv"), index=False, encoding="utf-8-sig")
    comp["paired"].to_csv(os.path.join(RES, "scheme_compare_paired.csv"), index=False,
                          encoding="utf-8-sig")
    comp["control"].to_csv(os.path.join(RES, "pooling_control.csv"), index=False,
                           encoding="utf-8-sig")
    pkg["opt"]["pol_df"].to_csv(os.path.join(RES, "policy_compare.csv"), index=False,
                                encoding="utf-8-sig")
    pkg["opt"]["sched"].to_csv(os.path.join(RES, "schedule.csv"), index=False,
                               encoding="utf-8-sig")
    pkg["opt"]["front"].to_csv(os.path.join(RES, "budget_frontier.csv"), index=False,
                               encoding="utf-8-sig")
    pkg["opt"]["dev"].to_csv(os.path.join(RES, "approx_vs_sim.csv"), index=False,
                             encoding="utf-8-sig")

def make_figures(pkg) -> None:
    est = pkg["est"]
    sched = pkg["opt"]["sched"]
    pol = pkg["opt"]["pol_df"]
    S0 = pol[pol.scheme.str.startswith("S0")].iloc[0]
    P3 = pol[pol.scheme.str.startswith("S3 ") &
             ~pol.scheme.str.contains("平均")].iloc[0]
    data = dict(
        by_slot=pd.read_csv(os.path.join(RES, "baseline_by_slot.csv")),
        arrivals=pd.read_csv(os.path.join(RAW, "arrivals.csv")),
        service_df=pd.read_csv(os.path.join(RAW, "service.csv")),
        tracking=pd.read_csv(os.path.join(RAW, "tracking.csv")),
        mean_service_min=est["mean_service"] / 60.0,
        tau=est["tau"],
        svc=np.asarray(est["svc_sample"], float),
        mu_ln=est["mu_ln"], sigma_ln=est["sigma_ln"],
        obs_wait=np.asarray(est["obs_wait_sample"], float),
        sim_wait=np.asarray(pkg["fit"]["sim_wait"], float),
        comp=pkg["comp"]["table"],
        paired=pkg["comp"]["paired"],
        name_map={"S0 现行（各自排队）": "现行\n各自排队",
                  "S1 共用一队": "共用一队\n（池化）",
                  "S2 混合道（1 快取窗口）": "混合道\n（1 快取窗口）"},
        sched=sched,
        front=pkg["opt"]["front"],
        baseline_wm=int(sched["baseline"].sum() * 5),
        rec_wm=int(sched["proposed"].sum() * 5),
        base_over=float(S0["p_over"]),
        rec_over=float(P3["p_over"]),
        robust=pd.read_csv(os.path.join(RES, "robustness.csv")),
        seeds=pd.read_csv(os.path.join(RES, "stability_seeds.csv")),
        boot=pd.read_csv(os.path.join(RES, "bootstrap_arrival.csv")),
        marginal=pkg["opt"]["marginal"], peak_slot=pkg["opt"]["peak_slot"],
    )
    # 峰值时段加窗的边际收益：用模拟算（解析式在 rho>1 时无定义）
    import numpy as _np
    import simulate as _SIM
    _lam = _np.asarray(est["lam"], float)
    _svc = _np.asarray(est["svc_sample"], float)
    _base = sched["baseline"].to_numpy(int)
    _peak = int(_np.argmax(_lam))
    _rows = []
    for _c in range(2, 7):
        _w = _base.copy()
        _w[[max(0, _peak - 1), _peak, min(len(_w) - 1, _peak + 1)]] = _c
        _st, _ = _SIM.run_replications(
            _SIM.Scheme("m%d" % _c, _w, "separate"), _lam, _svc, est["tau"], 150,
            seed0=20261119, balk_b0=est["balk_b0"], balk_b1=est["balk_b1"])
        _rows.append(dict(windows=_c, p_over=float(_st["p_over"].mean()),
                          mean_w=float(_st["mean_w"].mean())))
    _mg = pd.DataFrame(_rows)
    _mg.to_csv(os.path.join(RES, "marginal_sim.csv"), index=False, encoding="utf-8-sig")
    data["marginal"] = _mg["p_over"].to_numpy(float)

    figures.make_all(FIG, data)


def compile_pdf() -> bool:
    os.makedirs(PAPER, exist_ok=True)
    log = os.path.join(PAPER, "main.log")
    ok = True
    for i in range(2):
        r = subprocess.run(["xelatex", "-interaction=nonstopmode", "-halt-on-error",
                            "main.tex"], cwd=PAPER, capture_output=True,
                           text=True, encoding="utf-8", errors="ignore")
        if r.returncode != 0:
            ok = False
            print("xelatex failed, tail of log:")
            if os.path.exists(log):
                lines = open(log, encoding="utf-8", errors="ignore").read().splitlines()
                print("\n".join(lines[-60:]))
            break
    if os.path.exists(log):
        txt = open(log, encoding="utf-8", errors="ignore").read()
        n_err = sum(1 for ln in txt.splitlines() if ln.startswith("!"))
        print(f"xelatex: errors={n_err}")
    pdf = os.path.join(PAPER, "main.pdf")
    if os.path.exists(pdf):
        print(f"PDF: {pdf}  {os.path.getsize(pdf)/1024:.0f} KB")
    return os.path.exists(pdf)


def main(argv):
    if "--legacy" not in argv:
        raise SystemExit("此脚本只适用于历史演示，须指定 --legacy。检查当前主稿请用 code/run_all.py paper。")
    if "--run" in argv:
        import pipeline
        pkg = pipeline.run()
    else:
        pkg = cache.load(os.path.join(RES, "pipeline.pkl"))
    export_tables(pkg)
    make_figures(pkg)
    paper_build.main()
    if "--compile" in argv:
        compile_pdf()


if __name__ == "__main__":
    main(sys.argv[1:])
