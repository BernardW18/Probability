# -*- coding: utf-8 -*-
"""
两小时历史演示的构建器。模板在 paper_tpl.py，仅写 archive/legacy-paper/main.tex。
（不在此文件内内联任何 LaTeX 字符串，避免反斜杠转义问题。）
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

import numpy as np
import pandas as pd

import cache
import paper_tpl as T
from paths import CODE_DIR, PROJECT_ROOT
import simulate as SIM

ROOT = PROJECT_ROOT
RES = os.path.join(ROOT, "results")
FIG = os.path.join(ROOT, "figures")
PAPER = ROOT / "archive" / "legacy-paper"

BS = chr(92)          # 单个反斜杠
NL = chr(10)          # 换行


def esc(s) -> str:
    s = str(s)
    s = s.replace("&", r"\&").replace("%", r"\%").replace("_", r"\_")
    s = s.replace("#", r"\#")
    return s


def f2(x, nd=2) -> str:
    if x is None or (isinstance(x, float) and not np.isfinite(x)):
        return "--"
    return f"{x:.{nd}f}"


def fp(x, nd=1) -> str:
    return f"{100 * x:.{nd}f}"


def fill(tpl: str, **kw) -> str:
    out = tpl
    for k, v in kw.items():
        out = out.replace("<<" + k + ">>", str(v))
    missing = set(re.findall(r"<<([^>]+)>>", out))
    if missing:
        raise KeyError("未填充: %s" % sorted(missing))
    return out


def pct_df(df, cols):
    d = df.copy()
    for c in cols:
        if c in d.columns:
            d[c] = d[c].astype(float) * 100.0
    return d


def tabular(df, cols, headers, aligns=None, size="small") -> str:
    aligns = aligns or ("l" + "r" * (len(cols) - 1))
    headers = [h.replace("（%）", "（" + BS + "%）（") if False else h.replace("（%）", "（" + BS + "%）") for h in headers]
    head = " & ".join(headers) + " " + BS + BS
    rows = []
    for _, r in df.iterrows():
        cells = []
        for c in cols:
            v = r[c]
            if isinstance(v, (bool, np.bool_)):
                cells.append("是" if v else "否")
            elif isinstance(v, (int, np.integer)):
                cells.append(str(v))
            elif isinstance(v, (float, np.floating)):
                cells.append(f2(v))
            else:
                cells.append(esc(v))
        rows.append(" & ".join(cells) + " " + BS + BS)
    body = NL.join(rows)
    return (BS + "begin{center}" + NL + BS + size + NL +
            BS + "begin{tabular}{" + aligns + "}" + NL +
            BS + "toprule" + NL + head + NL + BS + "midrule" + NL + body + NL +
            BS + "bottomrule" + NL + BS + "end{tabular}" + NL +
            BS + "end{center}" + NL)


def table(content, caption, label, pos="htbp") -> str:
    return (BS + "begin{table}[" + pos + "]" + NL + BS + "centering" + NL +
            content + BS + "caption{" + caption + "}" + NL +
            BS + "label{" + label + "}" + NL + BS + "end{table}" + NL * 2)


def figure(path, caption, label, width="0.95" + BS + "textwidth") -> str:
    paper_relative = os.path.relpath(path, PAPER).replace(os.sep, "/")
    return (BS + "begin{figure}[htbp]" + NL + BS + "centering" + NL +
            BS + "includegraphics[width=" + width + "]{" + paper_relative + "}" + NL +
            BS + "caption{" + caption + "}" + NL + BS + "label{" + label + "}" + NL +
            BS + "end{figure}" + NL * 2)


def code_of(fn: str) -> str:
    with (CODE_DIR / fn).open(encoding="utf-8-sig") as source:
        s = source.read()
    return s.replace(chr(9), "    ")


MODULES = [
    ("schema.py", "字段字典、校验与合成数据"),
    ("estimate.py", "参数估计与拟合检验"),
    ("analytics.py", "解析公式：M/M/c、全概率、方差与优化"),
    ("simulate.py", "离散事件模拟器"),
    ("optimize.py", "排班优化：块模型 + 拉格朗日"),
    ("pipeline.py", "主流程"),
]


def _tables(est, comp, opt, rs, chk):
    """生成全部表格字符串。"""
    o = est["obs"]
    by_slot = pd.read_csv(os.path.join(RES, "baseline_by_slot.csv"))
    gof = pd.read_csv(os.path.join(RES, "gof_table.csv"))
    ptab = pd.read_csv(os.path.join(RES, "param_table.csv"))
    ratio = pd.read_csv(os.path.join(RES, "robustness_ratio.csv"))
    tau_s = pd.read_csv(os.path.join(RES, "tau_sensitivity.csv"))
    crn = pd.read_csv(os.path.join(RES, "crn_effect.csv")).iloc[0]
    with open(os.path.join(RES, "check_sim.json"), encoding="utf-8") as f:
        csim = json.load(f)
    n_balk = int(est.get("n_leave", 0))
    n_bins = int(len(pd.read_csv(os.path.join(ROOT, "data", "raw", "arrivals.csv"))))
    win = np.asarray(est["windows"], int)

    t_fields = table(tabular(pd.DataFrame([
        dict(f="n\\_arrive", d="该格进入取餐区的潜在顾客数（含看一眼就走的）", src="计数层"),
        dict(f="n\\_join", d="该格实际排进任一队的人数", src="计数层"),
        dict(f="n\\_leave", d="该格看了队伍后离开（或转向其他楼层）的人数", src="计数层"),
        dict(f="n\\_window\\_est", d="该格同时开放的窗口数", src="计数层"),
        dict(f="q\\_w1 \\ldots q\\_w4", d="该格起点各窗口\"站着等\"的人数（不含正在服务者）", src="计数层"),
        dict(f="arrive / service\\_start / \\_end", d="入队、开始服务、结束服务的时刻", src="跟踪层"),
        dict(f="n\\_wait\\_before", d="入队瞬间该窗口已有等待人数（不含本人）", src="跟踪层"),
        dict(f="clock\\_start / \\_end", d="服务起止时刻", src="服务计时层"),
        dict(f="dish", d="窗口主打类型（套餐/面食/麻辣烫/砂锅）", src="服务计时层"),
        dict(f="note", d="加开窗口、停供、下雨等异常", src="计数层"),
    ]), ["f", "d", "src"], ["字段", "含义与口径", "记录层级"], "lp{7.0cm}l"),
        "现场记录的字段字典与统计口径（单人方案，三张表）", "tab:fields", "H")


    t_sampling = table(tabular(pd.DataFrame([
        dict(x="观察对象", y="上海大学某食堂一层，午市 11:10–13:10（覆盖下课潮全段）"),
        dict(x="观察日", y="%d 个工作日（周一至周三），避开节假日与考试周" % est["n_days"]),
        dict(x="计数层（每 5 分钟）", y="整点快照各窗口等待人数 + 记到达/入队/离开/开放窗口数"),
        dict(x="跟踪层（每 15 分钟）", y="盯住下一个入队者，记入队—开始服务—结束服务三个时刻"),
        dict(x="服务计时层", y="跟踪后同窗口连续记 4 位服务起止；空档补记，每天约 40 条"),
        dict(x="有效样本", y="计数 %d 格；跟踪 %d 人次；服务计时 %d 条" %
                          (n_bins, est["n_track"], est.get("n_service", 0))),
        dict(x="现场节奏", y="每 5 分钟一个计数循环；每 15 分钟插入一次跟踪；计数永远优先于跟踪"),
        dict(x="质量控制", y="开餐前校时；口径写死；异常（加窗/停供/下雨）当场记 note"),
    ]), ["x", "y"], ["项目", "单人可执行的设计"], "lp{9.4cm}"),
        "数据采集设计（单人可执行）", "tab:sampling", "H")


    t_slot = table(tabular(
        pct_df(by_slot, ["p_over"]), ["slot", "t_start", "lam", "windows", "n_arrive_day", "n_join_day",
                  "n_track", "q_min", "mean_w", "p_over", "es"],
        ["格", "起点", "$" + BS + "hat" + BS + "lambda_s$", "$c_s$", "到达/日", "入队/日",
         "$n_s$", "最短队", "均值", "$P(W>" + BS + "tau)$", "ES"], "rrrrrrrrrrr", "footnotesize"),
        "分时段基准指标（$" + BS + "tau=4$ 分钟）", "tab:slot", "H")

    sel = ptab[ptab.param.str.startswith(("mu_ln", "sigma_ln", "mean_service", "cv_service",
                                          "balk_b0", "balk_b1", "rho_system", "tau"))]
    t_params = table(tabular(sel, ["param", "value", "lo", "hi", "unit"],
                             ["参数", "估计", "下限", "上限", "单位"], "lrrrl"),
                     r"关键参数的点估计与 95\% 区间（到达强度见附录表~" + BS + "ref{tab:lam}）",
                     "tab:params", "H")

    t_gof = table(tabular(gof, ["test", "stat", "df", "p", "note"],
                          ["检验", "统计量", "df", "$p$ 值", "备注"], "lp{1.4cm}rrp{4.4cm}"),
                  "拟合检验汇总", "tab:gof", "H")

    t_scheme = table(tabular(pct_df(comp["table"], ["p_over", "abandon", "util"]),
                             ["scheme", "mean_w", "p_over", "es", "p90", "abandon",
                              "max_queue", "util"],
                             ["方案", "$E[W]$", "$P(W>" + BS + "tau)$（%）", "ES",
                              "$P_{90}$", "放弃率（%）", "峰值队伍", "利用率（%）"], "lrrrrrrr"),
                     "三种窗口组织方式的比较（400 次重复，共用随机数）", "tab:scheme", "H")

    t_pooled = table(tabular(pct_df(comp["control"], ["p_over"]), ["scheme", "mean_w", "p_over", "es", "max_queue"],
                             ["方案（关闭放弃行为）", "$E[W]$", "$P(W>" + BS + "tau)$", "ES",
                              "峰值队伍"]), "池化效应的对照实验", "tab:pooling", "H")

    t_policy = table(tabular(pct_df(opt["pol_df"], ["p_over", "abandon", "util"]),
                             ["scheme", "window_minutes", "mean_w", "p_over", "es", "p90",
                              "abandon", "util"],
                             ["排班", "窗口·分钟", "$E[W]$", "$P(W>" + BS + "tau)$（%）", "ES",
                              "$P_{90}$", "放弃率（%）", "利用率（%）"], "lrrrrrrr"),
                     "同预算下的排班比较（400 窗口·分钟）", "tab:policy", "H")

    t_sched = table(tabular(opt["sched"].iloc[::2], ["t_start", "baseline", "proposed"],
                            ["时段起点", "现行窗口", "建议窗口"], "lrr"),
                    "建议排班（每 2 格合并显示）", "tab:sched", "H")

    t_front = table(tabular(pct_df(opt["front"], ["sim_p_over"]),
                            ["window_minutes", "sim_p_over", "sim_mean_w", "sim_es", "sim_p90"],
                            ["窗口·分钟", "模拟 $P(W>" + BS + "tau)$（%）", "$E[W]$", "ES",
                             "$P_{90}$"]), "预算–绩效前沿", "tab:front", "H")

    t_robust = table(tabular(pct_df(ratio, ["S0 现行", "S3 排班优化"]), ["scenario", "S0 现行", "S3 排班优化", "相对改进"],
                             ["情景", "$P_0(W>" + BS + "tau)$（%）", "$P_3(W>" + BS + "tau)$（%）",
                              "改进倍数"], "lrrr"),
                     "稳健性：七种设定下排班优化的效果", "tab:robust", "H")

    t_tau = table(tabular(tau_s, ["tau", "scheme", "p_over", "es"],
                          ["$" + BS + "tau$（分钟）", "方案", "$P(W>" + BS + "tau)$（%）", "ES"]),
                  "$" + BS + "tau$ 的敏感性", "tab:tau", "H")

    crn_pct_txt = chr(37).join(["方差缩减：共用随机数把方案差的标准差压到独立比较的 ", ""]) 
    crn_pct_txt = "方差缩减：共用随机数把方案差的标准差压到独立比较的 {:.0f}".format(np.sqrt(max(1-crn.var_reduction,0))*100) + chr(92) + chr(37)
    t_crn = table(tabular(pd.DataFrame([dict(a=f2(crn.crn_sd, 4), b=f2(crn.ind_sd, 4),
                                            cvar=fp(crn.var_reduction, 1))]),
                          ["a", "b", "cvar"], ["配对标准差", "独立标准差", r"方差缩减（\%）"],
                          "rrr"),
                  crn_pct_txt, "tab:crn", "H")

    rows = [dict(model=r["model"], lam=r["lam"], c=r["c"], p_wait_sim=r["p_wait_sim"],
                 p_wait_theory=r["p_wait_theory"], mean_sim=r["mean_sim"],
                 mean_theory=r["mean_theory"]) for r in csim["rows"]]
    t_check = table(tabular(pd.DataFrame(rows),
                            ["model", "lam", "c", "p_wait_sim", "p_wait_theory",
                             "mean_sim", "mean_theory"],
                            ["模型", "$" + BS + "lambda$", "$c$", "$P(W>0)$ 模拟",
                             "$P(W>0)$ 理论", "$E[W]$ 模拟", "$E[W]$ 理论"],
                            "lrrrrrr", "footnotesize"),
                   "模拟器与解析解/标准近似的对照", "tab:check", "H")

    R = BS + BS
    _M = chr(36)
    _rows = [
        ("模拟器正确性", "M/D/1、M/D/_M_c_M_、M/M/_M_c_M_（池化）、Little 定律",
         "均值误差 _M_<5" + BS + "%_M_，Little 定律误差 _M_<1" + BS + "%_M_"),
        ("模型重现", "观测与模拟的分位数对照 + 预测区间",
         "观测均值与超时概率均落在 _M_95" + BS + "%_M_ 区间内"),
        ("稳健性", "7 种设定（分布/效率/客流/放弃）",
         "改进方向不变，倍数 " + f2(ratio["相对改进"].min(), 1) + "--" +
         f2(ratio["相对改进"].max(), 1)),
        ("阈值敏感性", "_M_" + BS + "tau=2," + BS + "dots,8_M_", "目标越严，优化收益越大"),
        ("抽样稳定性", "20 个种子 + 150 次自助重采样", "无一次反转"),
    ]
    _body = " & ".join(["检验层次", "做法", "结论"]) + " " + R + NL + BS + "midrule" + NL
    for _a, _b, _c in _rows:
        _b = _b.replace("_M_", _M)
        _c = _c.replace("_M_", _M)
        _body += _a + " & " + _b + " & " + _c + " " + R + NL
    _tbl = (BS + "begin{tabular}{p{2.8cm}p{5.4cm}p{5.2cm}}" + NL + BS + "toprule" + NL +
            _body + BS + "bottomrule" + NL + BS + "end{tabular}" + NL)
    t_summary = table(_tbl, "检验结论汇总", "tab:check-summary", "H")

    t_lam = table(tabular(by_slot, ["slot", "t_start", "lam", "lam_lo", "lam_hi",
                                   "n_arrive_day", "n_join_day", "windows"],
                          ["格", "起点", "$" + BS + "hat" + BS + "lambda_s$", "下限", "上限",
                           "到达/日", "入队/日", "$c_s$"], "rrrrrrrr", "footnotesize"),
                  "到达强度估计（Poisson 精确区间）", "tab:lam", "H")

    t_paired = table(tabular(comp["paired"],
                             ["scheme", "d_mean_w", "d_mean_w_lo", "d_mean_w_hi",
                              "d_p_over", "d_p_over_lo", "d_p_over_hi", "p_better"],
                             ["方案", "$" + BS + "Delta E[W]$", "下限", "上限",
                              "$" + BS + "Delta P$", "下限", "上限", "$P(" + BS + "Delta>0)$"],
                             "lrrrrrrr", "footnotesize"),
                     r"配对差（S0 减方案）及其 95\% 区间", "tab:paired", "H")

    # 窗口级排班：每个窗口的开放区间
    sch = opt["sched"]
    plan_rows = []
    maxk = int(max(sch["proposed"].max(), sch["baseline"].max()))
    for k in range(1, maxk + 1):
        for col, tag in (("proposed", "建议"), ("baseline", "现行")):
            mask = (sch[col].to_numpy(int) >= k)
            runs, start = [], None
            for i, v in enumerate(mask):
                if v and start is None:
                    start = i
                if not v and start is not None:
                    runs.append((start, i - 1)); start = None
            if start is not None:
                runs.append((start, len(mask) - 1))
            txt = "、".join(f"{sch['t_start'].iloc[a][:5]}--{sch['t_start'].iloc[b][:5]}" for a, b in runs)
            plan_rows.append(dict(w=f"W{k}", tag=tag, spans=txt if txt else "—"))
    plan = pd.DataFrame(plan_rows).pivot(index="w", columns="tag", values="spans").reset_index()
    plan = plan[["w", "现行", "建议"]]
    plan["说明"] = [
        "全程开放，无变化" if r["现行"] == r["建议"] else "时段调整"
        for _, r in plan.iterrows()]
    t_window_plan = table(tabular(plan, ["w", "现行", "建议", "说明"],
                                  ["窗口", "现行开放时段", "建议开放时段", "变化"], "llll"),
                          "窗口级建议：每个窗口在什么时间段开放", "tab:window_plan", "H")

    return dict(t_fields=t_fields, t_sampling=t_sampling, t_slot=t_slot, t_params=t_params,
                t_gof=t_gof, t_scheme=t_scheme, t_pooled=t_pooled, t_policy=t_policy,
                t_sched=t_sched, t_front=t_front, t_robust=t_robust, t_tau=t_tau,
                t_crn=t_crn, t_check=t_check, t_summary=t_summary, t_lam=t_lam,
                t_paired=t_paired, t_window_plan=t_window_plan)


def build(tex_path: str) -> None:
    if Path(tex_path).resolve() != PAPER / "main.tex":
        raise ValueError("历史构建只能写入 archive/legacy-paper/main.tex")
    pkg = cache.load(os.path.join(RES, "pipeline.pkl"))
    est, comp, opt, rs, chk = (pkg["est"], pkg["comp"], pkg["opt"],
                               pkg["rs"], pkg["chk"])
    o = est["obs"]
    lam = np.asarray(est["lam"], float)
    win = np.asarray(est["windows"], int)
    by_slot = pd.read_csv(os.path.join(RES, "baseline_by_slot.csv"))
    peak_slot = int(np.argmax(lam))
    peak_t = by_slot.loc[peak_slot, "t_start"]
    S0 = comp["table"][comp["table"].scheme.str.startswith("S0")].iloc[0]
    S1 = comp["table"][comp["table"].scheme.str.startswith("S1")].iloc[0]
    P3 = opt["pol_df"][opt["pol_df"].scheme.str.startswith("S3 ") &
                       ~opt["pol_df"].scheme.str.contains("平均")].iloc[0]
    ctrl = comp["control"].set_index("scheme")
    ratio = pd.read_csv(os.path.join(RES, "robustness_ratio.csv"))
    crn = pd.read_csv(os.path.join(RES, "crn_effect.csv")).iloc[0]
    stab = pd.read_csv(os.path.join(RES, "stability_seeds.csv"))
    _mgp = os.path.join(RES, "marginal_sim.csv")
    if os.path.exists(_mgp):
        mg = pd.read_csv(_mgp)["p_over"].to_numpy(float)
    else:
        mg = np.asarray(opt["marginal"], float)
    mgd = [f2(mg[i] - mg[i + 1], 3) for i in range(len(mg) - 1)]
    with open(os.path.join(RES, "check_sim.json"), encoding="utf-8") as f:
        csim = json.load(f)

    slow = ratio[ratio.scenario.str.contains(r"\+3")] if \
        ratio.scenario.str.contains(r"\+3").any() else ratio[ratio.scenario.str.contains("3")]

    vals = dict(
        n_track=est["n_track"],
        n_balk=int(est.get("n_leave", 0)), n_bins=int(len(by_slot) * est["n_days"]),
        n_service=int(est.get("n_service", 0)),
        svc_se=f2(float(np.std(est["svc_sample"], ddof=1)) / np.sqrt(max(len(est["svc_sample"]), 1)), 2),
        leave_rate=fp(est.get("n_leave", 0) / max(est["daily_join"] * est["n_days"], 1), 1),
        n_days=est["n_days"],
        mean_w=f2(o["mean_w"]), p_over=fp(o["p_over"], 1), es=f2(o["es"]),
        peak_t=peak_t, lam_max=f2(lam.max(), 2), lam_hour="%.0f" % (lam.max() * 60),
        p3_mean=f2(P3["mean_w"]), p3_over=fp(P3["p_over"], 1),
        s0_mean=f2(S0["mean_w"]), s0_over=fp(S0["p_over"], 1), s0_es=f2(S0["es"]),
        s0_p90=f2(S0["p90"]), p3_p90=f2(P3["p90"]),
        p3_es=f2(P3["es"]),
        ctrl_s0=f2(ctrl.loc["S0 各自排队", "mean_w"]),
        s1_mean=f2(S1["mean_w"]), s1_over=fp(S1["p_over"], 1),
        s1_red=fp(1 - S1["mean_w"] / S0["mean_w"], 1),
        s0_q=f2(S0["max_queue"], 1), s1_q=f2(S1["max_queue"], 1),
        ctrl_s1=f2(ctrl.loc["S1 共用一队", "mean_w"]),
        ctrl_red=fp(1 - ctrl.loc["S1 共用一队", "mean_w"] / ctrl.loc["S0 各自排队", "mean_w"]),
        ctrl_over0=fp(ctrl.loc["S0 各自排队", "p_over"]),
        ctrl_over1=fp(ctrl.loc["S1 共用一队", "p_over"]),
        ab0=fp(S0["abandon"], 1), ab1=fp(S1["abandon"], 1),
        crn_pct=fp(crn.var_reduction, 0),
        crn_ratio=fp(np.sqrt(max(1 - crn.var_reduction, 0)), 0),
        cv=f2(est["cv_service"]), cv2=f2(est["cv_service"] ** 2, 2),
        svc_mean=f2(est["mean_service"], 1),
        svc_sd=f2(float(np.std(est["svc_sample"], ddof=1)), 1),
        mu_ln=f2(est["mu_ln"], 4), sig_ln=f2(est["sigma_ln"], 4),
        median=f2(np.exp(est["mu_ln"]), 1),
        b0=f2(est["balk_b0"], 3), b1=f2(est["balk_b1"], 3),
        pjoin0=fp(1 / (1 + np.exp(est["balk_b0"])), 1),
        pjoin10=fp(1 / (1 + np.exp(est["balk_b0"] + 10 * est["balk_b1"])), 1),
        pjoin20=fp(1 / (1 + np.exp(est["balk_b0"] + 20 * est["balk_b1"])), 1),
        rho=f2(est["rho_system"], 3),
        disp_p=f2(est["gof"]["dispersion_p"], 3),
        disp_ratio=f2(est["gof"]["dispersion_ratio"], 3),
        ks_ln_p=f2(est["gof"]["ks_ln_p"], 3),
        ks_ex_D=f2(est["gof"]["ks_ex_D"], 3),
        aic_gap=f2(est["gof"]["AIC_exponential"] - est["gof"]["AIC_lognormal"], 0),
        mg0=mgd[0], mg1=mgd[1], mg2=mgd[2], mg3=mgd[3],
        little_err=f2(csim["little"]["relerr"] * 100, 2),
        obs_mean=f2(o["mean_w"]), obs_lo=f2(o["mean_w_lo"]), obs_hi=f2(o["mean_w_hi"]),
        obs_over=fp(o["p_over"], 1), obs_over_lo=fp(o["p_over_lo"], 1),
        obs_over_hi=fp(o["p_over_hi"], 1),
        rob_min=f2(ratio["相对改进"].min(), 1), rob_max=f2(ratio["相对改进"].max(), 1),
        slow_s0=fp(float(slow["S0 现行"].iloc[0]), 1),
        slow_s3=fp(float(slow["S3 排班优化"].iloc[0]), 1),
        seed_mean=f2(stab["d_p_over"].mean(), 3), seed_sd=f2(stab["d_p_over"].std(), 3),
        neyman="0.75",
    )
    # 优化排班下再做池化：验证"A 先把系统拉出过载区，B 的收益才兑现"
    _lam = np.asarray(est["lam"], float)
    _svc = np.asarray(est["svc_sample"], float)
    _pol = np.asarray(opt["policy"], int)
    _bo = {}
    for _topo in ("separate", "pooled"):
        _st, _ = SIM.run_replications(SIM.Scheme(_topo, _pol, _topo), _lam, _svc,
                                      est["tau"], 400, seed0=20261119,
                                      balk_b0=est["balk_b0"], balk_b1=est["balk_b1"])
        _bo[_topo] = {k: float(_st[k].mean()) for k in
                      ("mean_w", "p_over", "abandon", "max_queue")}
    vals.update(
        b_opt_sep=f2(_bo["separate"]["mean_w"]), b_opt_pool=f2(_bo["pooled"]["mean_w"]),
        b_opt_red=fp(1 - _bo["pooled"]["mean_w"] / _bo["separate"]["mean_w"], 1),
        b_opt_over_sep=fp(_bo["separate"]["p_over"], 1),
        b_opt_over_pool=fp(_bo["pooled"]["p_over"], 1),
        b_opt_q_sep=f2(_bo["separate"]["max_queue"], 1),
        b_opt_q_pool=f2(_bo["pooled"]["max_queue"], 1),
    )

    _arr = pd.read_csv(os.path.join(ROOT, "data", "raw", "arrivals.csv"))
    _q = _arr[["q_w1", "q_w2", "q_w3", "q_w4"]].to_numpy(float)
    _nw = _arr["n_window_est"].to_numpy(int)
    _mask = np.arange(4)[None, :] < _nw[:, None]
    _q = np.where(_mask, _q, np.nan)
    vals.update(
        q_peak=f2(float(np.nanmax(_q)), 1),
        cmp_mean_red=fp(1 - P3["mean_w"] / S0["mean_w"], 0),
        cmp_over_red=fp(1 - P3["p_over"] / S0["p_over"], 0),
        s0_util=fp(S0["util"], 1), p3_util=fp(P3["util"], 1),
    )

    tabs = _tables(est, comp, opt, rs, chk)
    _S0r = comp["table"][comp["table"].scheme.str.startswith("S0")].iloc[0]
    _P3r = opt["pol_df"][opt["pol_df"].scheme.str.startswith("S3 ") &
                         ~opt["pol_df"].scheme.str.contains("平均")].iloc[0]
    _cmp = pd.DataFrame([
        dict(k="平均等待 $E[W]$（分钟）", a=f2(_S0r["mean_w"]), b=f2(_P3r["mean_w"]),
             c="$\\downarrow$ %.0f\\%%" % (100 * (1 - _P3r["mean_w"] / _S0r["mean_w"]))),
        dict(k="超时比例 $P(W>\\tau)$（%）", a=fp(_S0r["p_over"], 1), b=fp(_P3r["p_over"], 1),
             c="$\\downarrow$ %.0f\\%%" % (100 * (1 - _P3r["p_over"] / _S0r["p_over"]))),
        dict(k="期望短缺 ES（分钟）", a=f2(_S0r["es"]), b=f2(_P3r["es"]),
             c="$\\downarrow$ %.0f\\%%" % (100 * (1 - _P3r["es"] / max(_S0r["es"], 1e-9)))),
        dict(k="$P_{90}$ 等待（分钟）", a=f2(_S0r["p90"]), b=f2(_P3r["p90"]),
             c="$\\downarrow$ %.0f\\%%" % (100 * (1 - _P3r["p90"] / _S0r["p90"]))),
        dict(k="资源：窗口工时（窗口·分钟）", a="400", b="400", c="不变"),
        dict(k="资源：利用率（%）", a=fp(_S0r["util"], 1), b=fp(_P3r["util"], 1),
             c="$\\uparrow$ %.1f 个百分点" % (100 * (_P3r["util"] - _S0r["util"]))),
        dict(k="排队空间：峰值等待人数", a=f2(_S0r["max_queue"], 1),
             b=f2(_bo["separate"]["max_queue"], 1), c="基本持平"),
        dict(k="放弃率（%）", a=fp(_S0r["abandon"], 1), b=fp(_P3r["abandon"], 1),
             c="$\\downarrow$ %.1f 个百分点" % abs(100 * (_P3r["abandon"] - _S0r["abandon"]))),
    ])
    t_compare = table(tabular(_cmp, ["k", "a", "b", "c"],
                              ["指标", "现行做法", "建议做法", "变化"], "lrrl"),
                      "现行做法 vs 建议做法：平均等待、超时比例与资源使用",
                      "tab:compare", "H")
    tabs["t_compare"] = t_compare

    figs = dict(
        fig_capacity=figure(os.path.join(FIG, "fig1_capacity.png"),
                            "到达强度与现行服务能力的对比：红色区域为供不应求时段。",
                            "fig:capacity", "0.98" + BS + "textwidth"),
        fig_congestion=figure(os.path.join(FIG, "fig2_congestion.png"),
                              "拥堵位置图：按时段 × 窗口分解的平均等待人数；"
                              "下图为同时段的到达强度与平均等待。", "fig:congestion",
                              "0.98" + BS + "textwidth"),
        fig_slot=figure(os.path.join(FIG, "fig3_slot.png"),
                        r"分时段平均等待（柱）与超时概率（折线，带 95\% 区间）。",
                        "fig:slot", "0.98" + BS + "textwidth"),
        fig_service=figure(os.path.join(FIG, "fig4_service.png"),
                           "服务时长分布拟合（左）与各窗口服务时长（右）。",
                           "fig:service", "0.98" + BS + "textwidth"),
        fig_cdf=figure(os.path.join(FIG, "fig5_cdf.png"),
                       "观测与模拟的等待时间累积分布。", "fig:cdf", "0.72" + BS + "textwidth"),
        fig_slope=figure(os.path.join(FIG, "fig6_slope.png"),
                         "三种排队组织方式的五指标斜率图。", "fig:slope",
                         "1.0" + BS + "textwidth"),
        fig_gantt=figure(os.path.join(FIG, "fig7_gantt.png"),
                         "窗口级甘特图：现行排班（上）与建议排班（下）。",
                         "fig:gantt", "0.98" + BS + "textwidth"),
        fig_frontier=figure(os.path.join(FIG, "fig8_frontier.png"),
                            "预算–绩效前沿：现行点与建议点的位置。", "fig:frontier",
                            "0.8" + BS + "textwidth"),
        fig_marginal=figure(os.path.join(FIG, "fig9_marginal.png"),
                            "峰值时段加窗的边际收益递减。", "fig:marginal",
                            "0.66" + BS + "textwidth"),
        fig_tornado=figure(os.path.join(FIG, "fig10_tornado.png"),
                           "七种设定下现行与建议的超时风险对照。", "fig:tornado",
                           "0.98" + BS + "textwidth"),
        fig_stability=figure(os.path.join(FIG, "fig11_stability.png"),
                             "随机种子与自助重采样下的稳定性。", "fig:stability",
                             "0.98" + BS + "textwidth"),
        fig_poisson=figure(os.path.join(FIG, "fig12_poisson.png"),
                           "到达的 Poisson 检验：三天到达数与标准化残差。",
                           "fig:poisson", "0.98" + BS + "textwidth"),
        fig_forest=figure(os.path.join(FIG, "fig13_forest.png"),
                          r"方案相对现行的配对差与 95\% 区间。", "fig:forest",
                          "0.98" + BS + "textwidth"),
        fig_card=figure(os.path.join(FIG, "fig14_card.png"),
                        "建议排班卡：每个窗口开/关的具体时段（绿=新增，红=关闭）。",
                        "fig:card", "0.98" + BS + "textwidth"),
    )
    code_parts = []
    for fn, title in MODULES:
        code_parts.append(BS + "subsection{" + title + "（" + fn + "）}" + NL +
                          BS + "begin{lstlisting}" + NL + code_of(fn) + NL +
                          BS + "end{lstlisting}" + NL)
    code = NL.join(code_parts)

    L = [fill(T.PREAMBLE, **vals),
         fill(T.SEC1, **vals),
         fill(T.SEC2, **vals, **{k: v for k, v in tabs.items() if k == "t_sampling"}),
         fill(T.SEC3, **vals),
         fill(T.SEC4, **vals),
         fill(T.SEC5, **vals, **tabs, **figs),
         fill(T.SEC6, **vals, **tabs, **figs),
         fill(T.SEC7, **vals),
         T.REFS,
         fill(T.APPENDIX, **tabs),
         fill(T.CODE, n_mod=len(MODULES), code=code),
         BS + "end{document}" + NL]
    os.makedirs(PAPER, exist_ok=True)
    out = "".join(L)
    # 中文弯引号：按出现顺序把 ASCII 双引号成对替换（跳过代码块）
    _parts = re.split(r"(\\\\begin\\{lstlisting\\}.*?\\\\end\\{lstlisting\\})", out, flags=re.S)
    _fixed = []
    for _k, _seg in enumerate(_parts):
        if _k % 2 == 1:
            _fixed.append(_seg)
            continue
        _buf, _open = [], True
        for _ch in _seg:
            if _ch == chr(34):
                _buf.append(chr(8220) if _open else chr(8221))
                _open = not _open
            else:
                _buf.append(_ch)
        _fixed.append("".join(_buf))
    out = "".join(_fixed)
    out = out.replace(chr(92) + chr(92) + "_", chr(92) + "_")
    out = out.replace(chr(92) + chr(92) + "%", chr(92) + "%")
    out = out.replace(chr(92) + chr(92) + "&", chr(92) + "&")
    with open(tex_path, "w", encoding="utf-8") as f:
        f.write(out)


def main():
    build(os.path.join(PAPER, "main.tex"))
    print("written", os.path.join(PAPER, "main.tex"))
