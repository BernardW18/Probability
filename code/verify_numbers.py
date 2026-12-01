# -*- coding: utf-8 -*-
"""交付前一致性检查：论文里的关键数字是否与结果文件一致。"""
import json

import pandas as pd

from paths import PROJECT_ROOT

R = PROJECT_ROOT / "results"
with (R / "est.json").open(encoding="utf-8") as f:
    est = json.load(f)
o = est["obs"]
print("观测 mean_w %.3f  p_over %.3f  es %.3f" % (o["mean_w"], o["p_over"], o["es"]))
print("[0.559, 0.698] 期望区间：", o["mean_w_lo"], o["mean_w_hi"])
sch = pd.read_csv(R / "scheme_compare.csv")
print(sch[["scheme", "mean_w", "p_over", "abandon", "max_queue"]].to_string(index=False))
pol = pd.read_csv(R / "policy_compare.csv")
print(pol[["scheme", "window_minutes", "mean_w", "p_over", "es"]].to_string(index=False))
rob = pd.read_csv(R / "robustness_ratio.csv")
print("robust 改进倍数 %.2f..%.2f" % (rob["相对改进"].min(), rob["相对改进"].max()))
with (R / "check_sim.json").open(encoding="utf-8") as f:
    ck = json.load(f)
print("little relerr %.4f" % ck["little"]["relerr"])
print("check rows:", [(r["model"], round(r["mean_sim"], 3), round(r["mean_theory"], 3))
                      for r in ck["rows"]])
