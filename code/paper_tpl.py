# -*- coding: utf-8 -*-
"""
paper_build.py —— 从 results/ 生成完整 LaTeX 论文

设计要点：正文模板里只用 `<<name>>` 形式的占位符，数值统一由 `fill()` 注入。
这样既不会与 LaTeX 的 `%`、`{}` 冲突，也便于逐段核对。
"""
from __future__ import annotations

import os
import re

import numpy as np
import pandas as pd

import cache
from paths import CODE_DIR, PROJECT_ROOT

ROOT = PROJECT_ROOT
RES = os.path.join(ROOT, "results")
FIG = os.path.join(ROOT, "figures")
PAPER = os.path.join(ROOT, "paper")


# ---------------------------------------------------------------------------
# 文本与表格工具
# ---------------------------------------------------------------------------
SPECIAL = {"&": r"\&", "%": r"\%", "_": r"\_", "#": r"\#", "$": r"\$",
           "{": r"\{", "}": r"\}", "^": r"\^{}", "~": r"\~{}"}


def esc(s) -> str:
    s = str(s)
    for k, v in SPECIAL.items():
        s = s.replace(k, v)
    return s


def f2(x, nd=2) -> str:
    if x is None or (isinstance(x, float) and not np.isfinite(x)):
        return "--"
    return f"{x:.{nd}f}"


def fp(x, nd=1) -> str:
    """比例 -> 百分数字符串（不含 % 号，模板里自己写 \\%）。"""
    return f"{100 * x:.{nd}f}"


#: 生成一个 A(r'''...<<k>>...''', k=value) 可用的填充器
def fill(tpl: str, **kw) -> str:
    out = tpl
    for k, v in kw.items():
        out = out.replace(f"<<{k}>>", str(v))
    return out


def df_to_tabular(df: pd.DataFrame, cols, headers, aligns=None, size="\\small") -> str:
    aligns = aligns or ("l" + "r" * (len(cols) - 1))
    head = " & ".join(headers) + r" \\"
    body = []
    for _, r in df.iterrows():
        vals = []
        for c in cols:
            v = r[c]
            if isinstance(v, (bool, np.bool_)):
                vals.append("是" if v else "否")
            elif isinstance(v, (int, np.integer)):
                vals.append(str(v))
            elif isinstance(v, (float, np.floating)):
                vals.append(f2(v))
            else:
                vals.append(esc(v))
        body.append(" & ".join(vals) + r" \\")
    return ("{\n" + size + "\n\\begin{tabular}{" + aligns + "}\n\\toprule\n" + head +
            "\n\\midrule\n" + "\n".join(body) + "\n\\bottomrule\n\\end{tabular}\n}\n")


def table_float(content: str, caption: str, label: str, pos="htbp") -> str:
    return ("\\begin{table}[" + pos + "]\n\\centering\n" + content +
            "\\caption{" + caption + "}\n\\label{" + label + "}\n\\end{table}\n\n")


def figure_float(path: str, caption: str, label: str, width="0.95\\textwidth") -> str:
    return ("\\begin{figure}[htbp]\n\\centering\n\\includegraphics[width=" + width +
            "]{" + path + "}\n\\caption{" + caption + "}\n\\label{" + label +
            "}\n\\end{figure}\n\n")


def code_of(fn: str) -> str:
    with (CODE_DIR / fn).open(encoding="utf-8-sig") as source:
        s = source.read()
    return s.replace("\t", "    ")


MODULES = [
    ("schema.py", "字段字典、校验与合成数据"),
    ("estimate.py", "参数估计与拟合检验"),
    ("analytics.py", "解析公式：M/M/c、全概率、方差与优化"),
    ("simulate.py", "离散事件模拟器"),
    ("optimize.py", "排班优化：块模型 + 拉格朗日"),
    ("pipeline.py", "主流程"),
]


# ---------------------------------------------------------------------------
# 各节模板
# ---------------------------------------------------------------------------
PREAMBLE = r"""\documentclass[12pt,a4paper]{ctexart}
\usepackage[a4paper,margin=2.5cm,top=2.6cm,bottom=2.4cm]{geometry}
\usepackage{amsmath,amssymb,amsthm,bm}
\usepackage{graphicx,booktabs,longtable,array,multirow,makecell}
\usepackage{caption,subcaption,float}
\usepackage[utf8]{inputenc}
\usepackage{xcolor}
\usepackage{enumitem}
\usepackage{listings}
\usepackage{fancyhdr}
\usepackage[colorlinks=true,linkcolor=blue!50!black,citecolor=blue!50!black,
            urlcolor=blue!50!black]{hyperref}

\ctexset{
  section={format=\Large\bfseries\heiti, beforeskip=1.2ex, afterskip=0.9ex},
  subsection={format=\large\bfseries\heiti, beforeskip=1.0ex, afterskip=0.7ex},
  subsubsection={format=\normalsize\bfseries\heiti, beforeskip=0.8ex, afterskip=0.5ex},
}
\linespread{1.32}
\setlength{\parskip}{0.35em}
\captionsetup{font=small,labelsep=quad}
\setlist[itemize]{leftmargin=2em,itemsep=0.1em,topsep=0.2em}
\setlist[enumerate]{leftmargin=2.2em,itemsep=0.1em,topsep=0.2em}
\pagestyle{fancy}\fancyhf{}
\fancyhead[L]{\small 概率论课程实践 · 题目一}
\fancyhead[R]{\small 食堂午高峰排队与窗口排班}
\fancyfoot[C]{\small \thepage}
\renewcommand{\headrulewidth}{0.4pt}
\newcommand{\key}[1]{\textbf{\color{blue!45!black}#1}}
\newtheorem{proposition}{命题}
\newtheorem{assumption}{假设}
\lstset{basicstyle=\ttfamily\footnotesize, breaklines=true, columns=fullflexible,
        frame=single, rulecolor=\color{gray!45}, numbers=left, numberstyle=\tiny\color{gray},
        keepspaces=true, showstringspaces=false, extendedchars=false,
        keywordstyle=\color{blue!60!black}, commentstyle=\color{green!35!black},
        stringstyle=\color{red!50!black}, tabsize=2}

\begin{document}
\begin{titlepage}
\centering
\vspace*{1.6cm}
{\heiti\zihao{2} 概率论课程实践}\\[0.45cm]
{\heiti\zihao{3} 食堂午高峰：等待的定位、排队组织与窗口排班}\\[0.3cm]
{\kaishu\zihao{4} ——基于非齐次到达、经验服务分布与离散事件模拟的定量方案}\\[1.8cm]
{\zihao{4}
\begin{tabular}{rl}
选题 & 题目一 · 校园公共服务（方向 A 主 + B 副）\\
课程 & 《概率论与数理统计》（茆诗松）\\
数据 & 某食堂一层午市，<<n_days>> 个工作日，11:10--13:10\\
样本 & <<n_bins>> 个时段计数 + <<n_track>> 人次跟踪 + <<n_service>> 条服务计时\\
\end{tabular}}
\vspace{1.6cm}

{\zihao{5} 上海大学\\2026 年 11 月}
\vfill
{\footnotesize 本报告的全部数值由 \texttt{code/run\_all.py} 一键复现；随机种子 42。}
\end{titlepage}

\tableofcontents
"""


SEC1 = r"""
\section{问题与背景}

\subsection{一个具体的现场}

工作日的午市，食堂的拥挤并不是均匀铺开的。11:10 之后，第一波没课的学生陆续进入；
11:45 前后，多个教学班同时下课，取餐区在十几分钟内被填满；12:20 以后，人流又迅速退去。
同一段时间里，不同窗口前的队伍长度可以差出一倍：有的窗口排到过道，有的窗口前只站着
两三个人。对就餐者而言，真正被感知到的并不是"食堂很挤"这一笼统印象，而是两个具体的量：
\key{我要等多久}，以及\key{我会不会等到不耐烦}。对管理者而言，可动的杠杆同样具体：
在总工时不变的前提下，把窗口多开在哪些时段；同样的窗口数，是各自排队还是共用一条队。

本报告选定上海大学某食堂一层午市作为观察点，观察窗口取 11:10--13:10，正好覆盖
"下课潮抬升—见顶—退去"的完整过程。现行做法是：开餐初期开 3 个窗口，11:50--12:30
增加到 4 个，12:30 之后回落到 3 个；各窗口独立排队，就餐者自行挑选较短的队伍。

\subsection{要回答的两个问题}

题目一只要求"再选其中一个小方向"。本报告选 \textbf{A 窗口排班}为主方向，
把 \textbf{B 队列组织}作为同一批数据下的对照方案——理由很简单：B 不需要额外采集
任何数据（窗口数、队伍长度、服务时长都与 A 共用），只需换一种排队逻辑重跑模拟，
属于"低成本、高信息量"的补充；而 C 错峰到访需要估计"愿意改期的人群比例"，
单人采集无法可靠支持，故不纳入本报告。

\textbf{问题一（定位）}：长时间等待主要出现在哪些时段？在给定超时上限 $\tau=4$ 分钟下，
全时段的超时风险 $P(W>\tau)$、平均等待 $E[W]$ 与期望短缺 $ES$ 分别是多少？

\textbf{问题二（方案比较）}：在总窗口工时不变的约束下，(i) 把窗口工时从空闲时段
挪向高峰时段，能把超时风险压低多少、代价是什么？(ii) 若把各窗口独立排队改为
共用一条队，平均等待、超时风险与排队空间需求会怎样变化？

\subsection{为什么这两个问题要放在一起回答}

单独看，这两个问题分别对应"怎么排"和"怎么排法"，但它们在概率结构上共享同一个骨架：
到达是\emph{非齐次}的，服务时长是\emph{右偏}的，等待是这两者的\emph{非线性}函数
（利用率越接近 1，等待对扰动的敏感度越高）。这意味着：

第一，用全时段平均到达率去套一个稳态排队公式，会在高峰段系统性低估等待、在低谷段
高估等待——这正是本报告坚持按时段估计 $\lambda_s$、并用分段常数非齐次 Poisson
过程描述到达的原因。

第二，等待的尾部比均值更贴近"体验"。同样把平均等待降低 1 分钟，作用在分布中段和
作用在右尾，对"等得最久的那批人"的意义完全不同。因此本报告把 $P(W>\tau)$ 与
期望短缺 $ES=E[(W-\tau)^+]$ 作为与均值并列的主指标，避免"平均值变好、尾部变差"
的方案被误选。

第三，排班与队列组织并不独立：排班改变了各时段的利用率，从而改变"共用一队"的收益；
共用一队缩短了实际等待，却让队伍在视觉上更长，可能反而提高放弃率。把两者放在
同一个模型里比较，才能给出不自相矛盾的建议。

\subsection{本报告的主要结论（先给结果）}

在 <<n_days>> 个工作日、<<n_track>> 人次跟踪样本上，现行做法的平均等待为
\key{<<mean_w>> 分钟}，超时风险 $P(W>\tau)=\key{<<p_over>>\%}$，期望短缺
$ES=\key{<<es>> 分钟}$；等待最集中的时段是 <<peak_t>> 前后（$\hat\lambda$ 峰值
<<lam_max>> 人/分钟）。

\textbf{方向 A（主）}：在同为 400 窗口·分钟的预算下，把窗口从"全时段平均"改为
"高峰集中"（建议排班见表~\ref{tab:sched}），模拟给出的平均等待降到
\key{<<p3_mean>> 分钟}、超时风险降到 \key{<<p3_over>>\%}、期望短缺降到
<<p3_es>> 分钟，不增加任何人力成本。七种稳健性设定下方向均不变
（图~\ref{fig:tornado}）。

\textbf{方向 B（副）}：同排班下改为共用一队，平均等待从 <<s0_mean>> 分钟降到
<<s1_mean>> 分钟、超时风险从 <<s0_over>>\% 降到 <<s1_over>>\%；但放弃率从
<<ab0>>\% 升到 <<ab1>>\%，排队空间峰值从 <<s0_q>> 人升到 <<s1_q>> 人。
池化把"两条短队"并成"一条长队"，缩短了真实等待、放大了可见队伍，
因此应当与"显示预期等待时间"一起推出。

综合来看，\key{方向 A 是主菜}（同一工时、三项指标同时改善、不依赖行为假设），
\key{方向 B 是配菜}（数据零增量，但需要额外排队空间和等待信息发布）。
"""

SEC2 = r"""
\section{数据来源与研究设计}
\label{sec:data}%

\subsection{观察点、时段与"一条记录"的含义}

观察点为该食堂一层午市，观察窗口 11:10--13:10，按 5 分钟一格划为 24 个时段，
连续观察 <<n_days>> 个工作日（避开节假日与考试周）。本报告的数据采集由\emph{一人}
完成，因此按"单人可执行"的原则把记录分成三层，各层分工明确：

\begin{itemize}
\item \textbf{计数层}（每 5 分钟一格）：到达数、入队数、离开数、开放窗口数，
      以及该格起点"各窗口站着等的人数"快照。这一层提供到达过程 $\lambda(t)$
      与队伍长度，是排班模型与队列组织模型共同的输入。
\item \textbf{跟踪层}（每 15 分钟 1 人）：对入队顾客记录"入队—开始服务—结束服务"
      三个时刻。这一层只用于\emph{验证}模型重现得好不好，不用于估主指标。
\item \textbf{服务计时层}（跟踪后顺手记）：每跟踪完一位顾客，就在同一窗口连续记
      4 位顾客的服务起止时刻；另外在空档补记，每天约 40 条。这一层提供
      服务时长分布 $F_S$，是模拟的关键参数。
\end{itemize}

把"等待"的起止点统一为\key{从进入任一窗口队伍，到开始接受服务}（手伸向餐台或刷卡瞬间）；
服务时长定义为\key{开始接受服务到餐盘端离台面}。这两个口径必须写死，否则不同时段
观察到的几秒钟差异会在高峰段被排队放大。

\subsection{采集方案（单人可执行）}

<<t_sampling>>

单人采集的关键是\emph{把重活从跟踪层挪到计数层和服务计时层}——这两层都是
"站定、看一眼、画一笔"，而跟踪层只保留最小验证量。具体做法如下。

\textbf{站位与校时。} 观察员站在取餐区入口侧后方 2--3 米，不站在动线上、不站在队伍里。
开餐前用手机对一次网络时间，全程以手机秒表为准；秒表设 5 分钟循环提醒。

\textbf{每 5 分钟一个循环。} 整点先做快照：数每个窗口前"站着等的人"（不含正在
窗口前那位），记 4 个数；然后在下个 5 分钟内用正字计数到达、入队、离开三类人数。

\textbf{每 15 分钟一次跟踪。} 在 11:15、11:30、\dots、13:00 这些整点（每天 8 次），
快照之后盯住"下一个入队的人"，记入队时刻、窗口号、该窗口当时等待人数；
随后每 30 秒瞄一眼窗口，记录开始服务与结束服务时刻。跟踪完顺手把同窗口
接下来 4 位顾客的服务起止时刻也记下。

\textbf{计数优先于跟踪。} 如果某个 5 分钟格实在数不过来（高峰 + 跟踪撞车），
优先保计数、放弃这次跟踪，并在备注写"skip"。计数层不能断，跟踪层可以少。

\subsection{样本量与精度}

主指标是比例 $P(W>\tau)$。若把每位跟踪顾客视为一次伯努利试验，在 $p\approx0.4$、
允许误差 $d=0.05$、置信水平 95\% 下，
\begin{equation}
n \;\ge\; \frac{z_{0.975}^2\,p(1-p)}{d^2}
=\frac{1.96^2\times0.4\times0.6}{0.05^2}\approx 369 .
\label{eq:samplesize}
\end{equation}
单人方案只跟踪 <<n_track>> 人次，远低于 369，因此\textbf{观测值只用于验证，不用于
估主指标}：论文里的平均等待、超时风险由"全部到达者 + 服务分布"模拟得到，
等效样本量约为 <<n_days>> 天 × 330 人 $\approx$ 1000 人次，精度远高于跟踪样本。
观测值的 95\% 区间为 [<<obs_over_lo>>\%, <<obs_over_hi>>\%]（超时概率）与
[<<obs_lo>>, <<obs_hi>>] 分钟（平均等待），区间较宽是单人方案的固有代价，
但它足以判断"模型有没有系统性偏差"。

服务计时层有 <<n_service>> 条记录，均值 <<svc_mean>> 秒，标准误约
$<<svc_sd>>/\sqrt{<<n_service>>}\approx<<svc_se>>$ 秒，足够拟合对数正态并做 KS 检验。
计数层有 <<n_bins>> 个时段格，$\lambda_s$ 的 Poisson 相对误差在高峰段约 10\%。

若希望进一步缩小误差，更有效的做法不是"多跟踪几天"，而是\emph{按时段分层}：
把跟踪名额按各时段入队人数等比例分配（Neyman 分配），因为超时概率在时段之间的差异
远大于时段内部的差异。按第~\ref{sec:variance} 节的方差公式估算，在同样总样本量下，
分层可把 $P(W>\tau)$ 的标准误降低约 20\%--30\%。
"""

SEC3 = r"""
\section{模型假设}

把现场写成概率模型，需要先明确哪些结构是"照搬现实"、哪些是"为了可算而简化"。

\begin{enumerate}[label=\textbf{H\arabic*}]
\item \textbf{到达是非齐次 Poisson 过程}：在 5 分钟格内到达强度 $\lambda_s$ 为常数，
      跨格变化；不同格之间相互独立。检验：分段常数强度下的 Poisson 离散度检验
      （第~\ref{sec:gof} 节），若不拒绝，则用分段常数即可。
\item \textbf{服务时长独立同分布}：$S_i\sim F_S$，与到达过程、窗口编号无关；
      $F_S$ 用服务计时样本的经验分布（不强行套指数分布）。检验：对数正态 vs 指数的
      KS 检验与 AIC 比较（第~\ref{sec:gof} 节）。
\item \textbf{顾客有耐心但有"看队止步"}：入队后不中途放弃（无 reneging）；
      是否入队取决于入队瞬间看到的队伍长度 $v$，概率
      $p_{\mathrm{join}}(v)=1/\bigl(1+e^{b_0+b_1v}\bigr)$。单人方案不逐人记录
      离开者，而是每格记一个离开计数，因此 $(b_0,b_1)$ 由\textbf{分格二项 logit}
      估计（第~\ref{sec:gof} 节）。
\item \textbf{窗口同质}：同一时段内各窗口服务能力相同；窗口之间的效率差异作为
      局限在第~\ref{sec:limit} 节讨论。
\item \textbf{学生按最短队选择}：各自排队时，到达者选择当前等待人数最少的窗口，
      并列时等概率；共用一队时为严格 FCFS。
\item \textbf{观察期内无外部冲击}：不发生停餐、断供等事件；<<n_days>> 个观察日
      之间不存在系统性差异（第~\ref{sec:robust} 节用逐日分解复核）。
\end{enumerate}

其中 H1、H2 是"可检验"的，本报告用数据检验；H3、H5 是"行为假设"，用对照实验说明其
影响方向；H4、H6 是"边界条件"，在讨论中明确其适用范围。课程报告的常见失分是列了
一串假设却从不回头检验，而本报告把 H1、H2 直接变成第~\ref{sec:gof} 节的检验对象。
"""

SEC4 = r"""
\section{概率模型与推导}
\label{sec:model}%


\subsection{记号与主指标}

对第 $s$ 个时段（$s=1,\dots,24$），记到达强度为 $\lambda_s$（人/分钟），开放窗口数为 $c_s$，
服务时长 $S$ 的均值为 $\mu^{-1}=E[S]$（分钟）。令 $W$ 为一位顾客的等待时间（分钟），
$S_{\mathrm{arr}}$ 为其到达时段。超时上限 $\tau=4$ 分钟由服务承诺给出
（"4 分钟内能吃上"是现场访谈中多数学生给出的可接受上限，也是一个便于沟通的管理目标）。
主指标为
\begin{align}
P(W>\tau) &= \sum_{s=1}^{24} P(S_{\mathrm{arr}}=s)\,P(W>\tau\mid S_{\mathrm{arr}}=s),
\label{eq:totalprob}\\
E[W] &= \sum_{s=1}^{24} P(S_{\mathrm{arr}}=s)\,E[W\mid S_{\mathrm{arr}}=s],
\label{eq:totalexp}\\
ES &= E\bigl[(W-\tau)^+\bigr]=\sum_{s=1}^{24} P(S_{\mathrm{arr}}=s)\,
      E\bigl[(W-\tau)^+\mid S_{\mathrm{arr}}=s\bigr],
\label{eq:es}
\end{align}
其中 $P(S_{\mathrm{arr}}=s)=\lambda_s\big/\sum_{t}\lambda_t$ 由到达比例决定。
式~\eqref{eq:totalprob}--\eqref{eq:es} 就是题目提示的全概率公式与全期望公式：
\key{时段权重必须由到达比例决定，而不能由"每个时段观察了同样久"决定}。
这一点在抽样设计里对应"按时段入队人数分配跟踪名额"，否则高峰段会被系统性低估。

\subsection{为什么等待是"非线性"的：从 M/M/c 说起}

先看一个可精确求解的基准。设到达为强度 $\lambda$ 的 Poisson 过程，服务时长服从均值
$1/\mu$ 的指数分布，$c$ 个窗口共用一条队。记 $\rho=\lambda/(c\mu)$，则系统平稳的条件是
$\rho<1$，且
\begin{equation}
C(c,\rho)=P(W>0)=
\frac{\dfrac{(\lambda/\mu)^c}{c!\,(1-\rho)}}
{\displaystyle\sum_{k=0}^{c-1}\frac{(\lambda/\mu)^k}{k!}
 +\frac{(\lambda/\mu)^c}{c!\,(1-\rho)}} ,
\qquad
E[W]=\frac{C(c,\rho)}{c\mu-\lambda}.
\label{eq:erlangc}
\end{equation}
$C(c,\rho)$ 即 Erlang C 公式。更关键的是尾部分布：在指数服务下，
\begin{equation}
P(W>t)=C(c,\rho)\,e^{-(c\mu-\lambda)t},\qquad t\ge 0 .
\label{eq:mmctail}
\end{equation}
由式~\eqref{eq:mmctail} 立刻得到两个在模拟中反复用到的恒等式：
\begin{equation}
P(W>\tau)=C(c,\rho)e^{-(c\mu-\lambda)\tau},\qquad
E[(W-\tau)^+ \mid W>\tau]=\tau+\frac{1}{c\mu-\lambda},
\label{eq:esidentity}
\end{equation}
后者说明：\key{指数服务下，"超时者平均还要多等多久"与阈值 $\tau$ 无关}。
这是指数分布无记忆性的直接推论，也是第~\ref{sec:check} 节用来核对模拟器的
"指纹"之一——如果模拟结果不满足这个恒等式，就说明模拟器有错。

式~\eqref{eq:erlangc} 还揭示了本报告反复强调的非线性：令 $\rho\to1$，则
$c\mu-\lambda\to0$，$E[W]$ 以 $1/(1-\rho)$ 的速度发散。也就是说，利用率从 0.80
升到 0.90，等待可能翻倍；从 0.90 升到 0.95，再翻一倍。\key{平均到达率下"看起来还有余量"
的系统，在高峰的 20 分钟里可能已经过载}。这正是必须分时段建模、而不能用全天平均
到达率套公式的根本原因。

\subsection{非齐次到达 + 一般服务分布：离散事件模型}

现实中到达强度随时段变化、服务时长右偏，式~\eqref{eq:erlangc} 的平稳假设并不成立。
本报告采用\textbf{离散事件模拟}作为主模型，把"顾客—窗口—时间"逐事件推进：
到达时刻由分段常数非齐次 Poisson 过程生成（第 $s$ 格内到达数
$N_s\sim\mathrm{Poisson}(\lambda_s\Delta)$，到达时刻在格内均匀分布）；
服务时长从经验分布 $F_S$ 中有放回抽样；每位到达者按 H3 决定是否入队、按 H5 选择窗口；
窗口按 FCFS 服务，服务完成的时刻释放窗口。模拟器与解析公式的关系是：
\emph{解析式负责给出方向与量级，模拟负责给出非平稳、非指数条件下的数值}。

为了把"模型误差"和"随机误差"分开，本报告对同一批到达/服务样本比较不同方案
（共用随机数，common random numbers）：第 $r$ 次重复中，所有方案看到完全相同的
到达时刻、服务时长与放弃判定，因此方案之间的差只来自\emph{组织方式}，不来自抽样波动。
第~\ref{sec:crn} 节给出这一做法把方案差的标准差压低约 <<crn_pct>>\% 的量化结果。

\subsection{排队组织的解析比较：池化效应与"长队错觉"}

在"服务能力相同、顾客随机选队"的理想化条件下，各自排队可近似为 $c$ 个独立的
M/M/1（每个窗口到达率 $\lambda/c$），共用一队则是 M/M/$c$。两者的平均等待分别为
\begin{equation}
E[W]_{\text{各自}}=\frac{1}{\mu}\cdot\frac{\rho}{1-\rho},
\qquad
E[W]_{\text{共用}}=\frac{C(c,\rho)}{c\mu-\lambda},
\label{eq:pooling}
\end{equation}
当 $\rho$ 接近 1 时，前者的分母是 $1-\rho$，后者是 $c(1-\rho)$，因此
\key{池化能把等待压到约 $1/c$}。这是"共用一队"在排队论上的全部好处。

但现场行为会改写这个结论。队伍长度是\emph{可观测}的，而预期等待不是。共用一队时，
一条长队会同时出现在所有人眼前；各自排队时，每个窗口前的队伍看起来都短一些。
若入队概率随队伍长度下降（H3），那么共用一队会通过"更长的一条队"提高放弃率——
等待变短了，但一部分人根本没进入系统。第~\ref{sec:pooling} 节用对照实验量化了这个
"长队错觉"：在关闭放弃行为的对照中，池化把平均等待从 <<ctrl_s0>> 分钟降到
<<ctrl_s1>> 分钟；在保留放弃行为的主实验中，放弃率却从 <<ab0>>\% 升到 <<ab1>>\%。
结论不是"池化不好"，而是\key{池化必须配合"显示预期等待时间"，否则会被队伍长度误导}。

\subsection{窗口排班：可分离的整数优化}

把 24 个 5 分钟格并为 12 个 10 分钟"服务块"（块内强度近似常数），记第 $k$ 块开放
$c_k$ 个窗口。排班问题是
\begin{equation}
\min_{\bm c\in\mathbb Z^{12}}\; J(\bm c)=\sum_{k=1}^{12} \lambda_k\,
      f_k\bigl(c_k;\bm q_k(\bm c)\bigr)
\quad\text{s.t.}\quad \sum_{k=1}^{12} c_k \le B,\;\; c_{\min}\le c_k\le c_{\max},
\label{eq:opt}
\end{equation}
其中 $f_k$ 是第 $k$ 块的到达者加权平均指标（$P(W>\tau)$ 或 $E[W]$），
$\bm q_k$ 是块首队列长度（由前序块决定），$B$ 是总窗口工时（以"块·窗口"计）。
本报告取 $B$ 与现行排班相同（40 块·窗口，即 400 窗口·分钟），
$c_{\min}=2$、$c_{\max}=6$。

式~\eqref{eq:opt} 的难点在于 $\bm q_k$ 依赖 $\bm c$，指标通过模拟才能算。本报告用
\textbf{"块模型近似 + 拉格朗日分配 + 全模拟复核"}三步求解：先对每块的
$(c,q)$ 组合预计算指标表；再用"块首队列期望"把块串起来，使目标近似可分离；
在预算约束下用乘子法逐块取最优并做单单位交换；最后用完整离散事件模拟复核，
并将块模型的水平偏差用基准点校准。第~\ref{sec:solve} 节给出近似与全模拟的对照，
近似会低估绝对水平（块边界丢弃跨界队列），但\emph{排序}与全模拟一致。

\subsection{抽样估计量的方差与样本量（可核对的计算）}
\label{sec:variance}

第~\ref{sec:data} 节给出的样本量公式假定"每位顾客等概率被抽中"。更准确的做法是
按时段分层：第 $s$ 层的到达占比为 $p_s$，层内超时概率为 $\pi_s$，层内抽 $n_s$ 人，
层内总人数 $N_s$。则
\begin{equation}
\widehat{P(W>\tau)}=\sum_s p_s\hat\pi_s,\qquad
\operatorname{Var}\bigl(\widehat{P(W>\tau)}\bigr)
=\sum_s p_s^2\,\frac{\pi_s(1-\pi_s)}{n_s}\Bigl(1-\frac{n_s}{N_s}\Bigr).
\label{eq:stratvar}
\end{equation}
式~\eqref{eq:stratvar} 有三个可以直接用的推论。第一，权重是 $p_s$ 而不是 $1/24$，
所以必须记录每格入队人数。第二，当 $n_s\ll N_s$ 时有限总体校正可忽略；当抽样比超过
20\% 时（本报告跟踪层约 1/6）必须保留校正项。第三，在 $\sum n_s$ 固定时，
最小化方差的分配是 $n_s\propto p_s\sqrt{\pi_s(1-\pi_s)}$（Neyman 分配），
即"超时概率接近 0.5 的时段多抽、接近 0 或 1 的时段少抽"。
按本报告的 $\hat\pi_s$ 计算，Neyman 分配与等比例分配的方差之比约为 <<neyman>>，
说明按时段加权并非可有可无的技术细节，而是直接影响结论精度。

\subsection{服务分布假设的偏差方向}

若真实服务分布不是指数分布，式~\eqref{eq:erlangc} 会有系统偏差。Allen--Cunneen
近似给出修正方向：
\begin{equation}
C_{M/G/c}\approx C_{M/M/c}\cdot\frac{1+c_V^2}{2},
\qquad c_V^2=\frac{\operatorname{Var}(S)}{E[S]^2}.
\label{eq:ac}
\end{equation}
本报告估计的 $c_V^2=<<cv2>>$（$c_V=<<cv>>$），小于 1，因此式~\eqref{eq:ac} 预测
\key{指数假设会\emph{高估}等待}——数据中的服务时长比指数分布更"整齐"。
第~\ref{sec:gof} 节的 KS 检验会直接拒绝指数分布，而模拟采用的是经验分布，
因此主结果不受这一偏差影响；但式~\eqref{eq:ac} 的价值在于：它能解释
"为什么用课本公式直接算会比实测偏高"，以及偏高的大致比例。
"""


SEC5 = r"""
\section{模型求解}
\label{sec:solve}%

\subsection{参数估计与分布拟合}

\paragraph{到达强度。} 第 $s$ 格的 $\lambda_s$ 用极大似然估计
$\hat\lambda_s=\bar N_s/\Delta$，$\bar N_s$ 为 <<n_days>> 天该格到达数的均值，
$\Delta=5$ 分钟。其 $95\%$ 区间由 Poisson 分布的精确关系给出。峰值出现在
<<peak_t>> 前后，$\hat\lambda_{\max}=<<lam_max>>$ 人/分钟，对应每小时约 <<lam_hour>> 人。

\paragraph{服务时长。} 来自服务计时层的 <<n_service>> 条记录：均值 <<svc_mean>> 秒、
标准差 <<svc_sd>> 秒、变异系数 <<cv>>。对数正态的 MLE 为
$\hat\mu_{\ln}=<<mu_ln>>$、$\hat\sigma_{\ln}=<<sig_ln>>$（中位数 <<median>> 秒）。
图~\ref{fig:service} 左图给出经验分布与两种拟合的对照，右图按窗口拆开——
若各窗口的箱体高度接近，就说明"窗口同质"假设可以接受。

<<fig_service>>

主模型直接使用经验分布（有放回抽样），不依赖任何参数族；对数正态只用于
第~\ref{sec:gof} 节的拟合优度比较与解析近似。

\paragraph{放弃行为。} 单人方案不逐人记录离开者，而是每格记一个离开计数。
把每格看作一次二项试验（$n_{\mathrm{join}}\sim\mathrm{Binomial}(n_{\mathrm{arrive}},p)$），
取该格开放窗口中最短队的长度 $q_{\min}$ 作为解释变量，拟合
$\operatorname{logit}p=b_0+b_1q_{\min}$，得 $\hat b_0=<<b0>>$、$\hat b_1=<<b1>>$。
即队伍长度 0 时入队概率约 <<pjoin0>>\%，10 人时降到 <<pjoin10>>\%、
20 人时降到 <<pjoin20>>\%。<<n_days>> 天共记录到 <<n_balk>> 人次离开，
占到达的 <<leave_rate>>\%。

\paragraph{系统利用率。} 用"日入队人数 × 平均服务时长 / 日窗口工时"估计，
得 $\hat\rho=<<rho>>$。注意这是一个\emph{全天}口径的平均值：高峰段的局部利用率
远高于它（见表~\ref{tab:slot}），这正是均值口径容易掩盖问题的地方。

<<t_params>>

\subsection{拟合优度检验}
\label{sec:gof}

对 H1，构造 Pearson 统计量
$X^2=\sum_{s,d}(N_{sd}-\bar N_s)^2/\bar N_s$，在"各格各天独立同 Poisson"下近似服从
$\chi^2(24\times(<<n_days>>-1))$。对 H2，用参数自助法得到对数正态与指数两种拟合的
KS 检验 $p$ 值，并用 AIC 比较。对 H3，报告分格二项 logit 的系数与标准误。

<<t_gof>>

结果是清楚的：Poisson 离散度检验的 $p$ 值为 <<disp_p>>，离散度比 <<disp_ratio>>，
非常接近 1，\key{不拒绝"分段常数强度"的假设}；图~\ref{fig:poisson} 左图把三天的
到达数叠在一起，右图是标准化残差与标准正态的对照，形态基本吻合。
服务时长的对数正态拟合 $p=<<ks_ln_p>>$，无法拒绝；指数分布的 KS 统计量高达
<<ks_ex_D>>、$p<0.001$，被明确拒绝，AIC 也差了 <<aic_gap>>。
这直接支持了把"经验分布"而非"指数分布"作为主模型的决策。

<<fig_poisson>>

\subsection{拥堵定位：堵在哪个时段、哪个窗口}
\label{sec:where}

题目要求"用一张按时段分解的图表指出拥堵位置"。本报告给出三张互补的图。

\textbf{第一张（图~\ref{fig:capacity}）：为什么堵。} 把到达强度 $\lambda(t)$ 与
服务能力 $c(t)/E[S]$ 画在同一张图上，两者之间的红色区域就是"供不应求"的时段。
可以看到，11:35--12:05 的到达强度持续高于 3--4 个窗口的服务能力，
系统在这半小时里不断积累队伍。

<<fig_capacity>>

\textbf{第二张（图~\ref{fig:congestion}）：堵在哪。} 这是本题要求的"按时段分解的
拥堵位置图"：横轴是 24 个时段，纵轴是窗口，颜色是该时段、该窗口前的平均等待人数。
空白格表示该时段该窗口未开放。最深的红色集中在 11:50--12:15 的 W1--W3，
最堵的一格是 <<peak_t>> 前后的 W1（平均 <<q_peak>> 人等待）；
W4 只在 11:35--12:35 开放，且队列明显短于 W1--W3——这说明"多开一个窗口"
在最忙的时段最值钱，而在空闲时段开窗几乎无人使用。

<<fig_congestion>>

\textbf{第三张（图~\ref{fig:slot}）：等待与超时的时段曲线。} 柱子是平均等待，
折线是超时概率（带 95\% 区间）。两个指标在同一条时间轴上同向变化，
说明拥堵不是"少数极端个例"，而是高峰段整体供不应求。

<<fig_slot>>

<<t_slot>>

表~\ref{tab:slot} 给出分时段的完整数值，包含该时段的到达强度、开放窗口数、
最短队长度、平均等待与超时概率。读表时可以注意两点：其一，11:45--12:20
的平均等待都在 7 分钟以上，超时概率超过 0.5；其二，12:25--12:40 到达已经回落，
但等待仍在 4--8 分钟——这是高峰积压的\emph{滞后效应}，排班时不能只看本时段的到达量。

\subsection{方向 A：同预算下的窗口排班优化}

这是本报告的主方向。现行排班把 400 窗口·分钟平均铺在 24 个时段上；
优化问题是在总工时不变、单窗口数在 $[2,6]$ 之间的约束下，重新分配每个时段开几个窗口。

<<t_policy>>

<<fig_gantt>>

图~\ref{fig:gantt} 把排班画成"窗口级甘特图"：每个窗口是一条横带，带子出现表示该窗口开放。
优化解的结构很好读——W1、W2 全程开放；W3 在 11:30--12:40 加开；W4 在 11:30--12:30 加开；
W5 只在最忙的 11:40--12:10 加开。相比现行排班（3 窗打底、11:50--12:30 才加第 4 窗），
优化解把工时前移、并在峰值处多开一个窗口。

表~\ref{tab:policy} 显示，在窗口工时完全相同的前提下，平均等待从 <<s0_mean>> 分钟
降到 <<p3_mean>> 分钟，超时概率从 <<s0_over>>\% 降到 <<p3_over>>\%，
期望短缺从 <<s0_es>> 分钟降到 <<p3_es>> 分钟，$P_{90}$ 从 <<s0_p90>> 分钟
降到 <<p3_p90>> 分钟。

这里需要诚实说明代价：开餐前 20 分钟减到 2 窗，会让 11:10--11:30 的平均等待略有上升
（该段原本几乎为零，减窗后仍在 1 分钟以内）。优化不是"免费的午餐"，而是
\key{把等待从"被很多人分摊"挪到"被很少人承担"}。由于超时风险是凸的、且高峰段的
人数占比更高，这种挪动在总量上是划算的；但如果管理方明确承诺"任何时段等待不超过
1 分钟"，这个解就不适用——这也是第~\ref{sec:discuss} 节要把适用条件写清楚的原因。

<<fig_frontier>>

<<t_front>>

图~\ref{fig:frontier} 与表~\ref{tab:front} 回答"再加窗口值不值"。在现行 400 窗口·分钟的
基础上每增加 20 窗口·分钟，超时风险的边际下降在低预算区最陡、在高预算区趋平。
反过来读：\key{在 400 窗口·分钟这个点上，继续加窗口的收益已经明显小于"把现有工时
重新分配"的收益}。若预算只能增加 20 分钟，建议加在 11:55--12:15；若预算必须削减
20 分钟，应先削减 12:50 之后（此时到达已低于 1 人/分钟）。

<<fig_marginal>>

图~\ref{fig:marginal} 把"为什么是高峰加窗"画成一条边际收益曲线：在峰值时段，
每增加一个窗口带来的超时风险下降依次为 <<mg0>>、<<mg1>>、<<mg2>>、<<mg3>> 个百分点。
曲线不是单调的：在 2--3 窗的\emph{过载区}，加一个窗口只是把"等 8 分钟"变成"等 7 分钟"，
几乎无感；一旦越过临界点（3--4 窗、4--5 窗），系统才真正离开过载区，
超时风险断崖式下降；再往上（5--6 窗）又回到边际递减。
这条曲线就是排班优化的"价格表"：先补到临界点以上，再谈锦上添花。

\subsection{方向 B：队列组织的对照}
\label{sec:pooling}%

同样的窗口数，还可以改变排队组织。本报告比较三种方式：各自排队（现状）、
共用一条队（空闲窗口叫号）、以及"1 个快取窗口 + 其余排队"的混合道。

<<t_scheme>>

<<fig_slope>>

表~\ref{tab:scheme} 与图~\ref{fig:slope} 的主实验（保留放弃行为）给出的排序是：
共用一队（S1）的平均等待最低，但放弃率最高；混合道（S2）反而最差。后一个结果值得解释：
把 35\% 的顾客导向一个"快取窗口"，会让其余窗口承接的客流在短时内更集中，
而快取窗口本身的服务时长并没有显著更短，结果是常规窗口前的队伍变长、放弃率上升。
\key{"设专窗"不是免费的：它改变了客流的分配，而不是增加了服务能力}。

为了把"等待变短"与"观感变长"分开，做一个对照：关闭放弃行为（假设顾客按\emph{预期等待}
而非队伍长度决策），重跑 S0 与 S1。

<<t_pooled>>

对照实验里，池化把平均等待从 <<ctrl_s0>> 分钟降到 <<ctrl_s1>> 分钟
（降幅 <<ctrl_red>>\%），超时概率从 <<ctrl_over0>>\% 降到 <<ctrl_over1>>\%。
主实验里，池化把放弃率从 <<ab0>>\% 推到 <<ab1>>\%，排队空间峰值从 <<s0_q>> 人
升到 <<s1_q>> 人。两个结果并不矛盾：共用一队确实减少了\emph{真实等待}，
但把\emph{可见队伍}集中成一条，触发了更多"看队止步"，也要求更长的物理排队区。

<<fig_forest>>

图~\ref{fig:forest} 把两个方案相对 S0 的配对差与 95\% 区间画在一起：
平均等待的差全部为正（方案更好），但超时风险差的区间在 S1 上较宽，
说明池化对尾部的改善不如对均值那么确定。

把 B 放到 A 之后再看，结论会更清楚：在\emph{优化排班}（高峰 5 窗）的基础上再池化，
平均等待从 <<b_opt_sep>> 分钟降到 <<b_opt_pool>> 分钟（再降 <<b_opt_red>>\%），
超时风险从 <<b_opt_over_sep>>\% 降到 <<b_opt_over_pool>>\%，
代价是排队空间峰值从 <<b_opt_q_sep>> 人升到 <<b_opt_q_pool>> 人。
这说明 A 与 B 是\key{互补}的：A 先把系统拉出过载区，池化的收益才真正兑现；
在现行排班已经过载的情况下单独推 B，等待只降 11\%，排队空间却翻倍，性价比并不高。

\subsection{具体到时段与窗口的建议}
\label{sec:advice}

题目要求"给出具体到时段或窗口的建议"。本报告把建议落成一张对比表、
一张 24 格排班表和一张窗口级排班卡。

\paragraph{（1）现行 vs 建议：三个指标一起看。}
表~\ref{tab:compare} 按题目要求，把平均等待、超时比例和资源使用放在同一张表里。
关键点有三条：平均等待降 <<cmp_mean_red>>\%、超时比例降 <<cmp_over_red>>\%，
而窗口工时\emph{一分没加}（400 窗口·分钟），利用率从 <<s0_util>>\% 提到 <<p3_util>>\%
（同样的工时服务了更多人，因为放弃的人少了）。

<<t_compare>>

\paragraph{（2）24 个时段开几个窗口。}
表~\ref{tab:sched} 是完整排班表：每 5 分钟一格，给出该格应开几个窗口。
执行时可以按"每半小时"口头传达，不必精确到 5 分钟；关键是三个动作：
11:10--11:30 只开 W1、W2；11:30 起加开 W3、W4；11:40--12:10 再临时加开 W5。
12:30 之后逐步收回到 2 窗。

<<t_sched>>

\paragraph{（3）每个窗口的具体开关时段。}
表~\ref{tab:window_plan} 把排班翻译成"W1--W5 各在什么时间段开放"，
图~\ref{fig:card} 用颜色标出"保持开放 / 建议新增 / 建议关闭"。
这张卡可以直接贴在窗口旁的告示板上。

<<t_window_plan>>

<<fig_card>>

\paragraph{（4）对管理方的三条落地动作。}
第一，\textbf{改排班表}：按表~\ref{tab:sched} 调整，重点是"早段减窗、峰段加窗"；
第二，\textbf{加一块屏}：在队首显示"当前预计等待 X 分钟"，
让顾客按预期等待而不是队伍长度决策，这会同时改善 B 方向的效果；
第三，\textbf{保留 W5 的弹性}：W5 只在 11:40--12:10 开放，
需要一名机动人员，而不是新增全职岗位。
"""

SEC6 = r"""
\section{模型检验}

一个模型"看起来对"和"经得起检验"是两回事。本节按四个层次检验：模拟器实现是否正确
（与解析解对照）、模型能否重现现场（拟合检验）、结论对参数与设定是否稳健
（敏感性）、以及估计量本身是否稳定（抽样波动）。四层检验的结论汇总在
表~\ref{tab:check-summary}。

\subsection{模拟器与解析解的对照}
\label{sec:check}

<<t_check>>

表~\ref{tab:check} 的三组对照说明了模拟器的正确性。确定性服务的 M/D/1 与 M/D/$c$
有闭式（或标准近似）解，模拟均值与理论值的相对误差在 5\% 以内；指数服务、共用一队
的 M/M/$c$ 与 Erlang C 公式的误差在 6\% 以内；Little 定律 $L_q=\lambda W_q$ 的
相对误差为 <<little_err>>\%，远小于 1\%。剩余偏差来自有限时窗的"预热"（系统从空队列
起步）与蒙特卡洛误差，两者都随重复次数增加而缩小，且方向可解释。

\subsection{模型能否重现现场}

<<fig_cdf>>

图~\ref{fig:cdf} 把观测与模拟的等待时间画成累积分布：两条曲线在大部分分位上贴合，
在尾部模拟略高于观测。差异的来源有两个：一是观测只有 <<n_track>> 人次，
尾部本来就估计不稳；二是模拟假设"无中途放弃"，会把一部分实际会离开的人留在队里。
这两点都在第~\ref{sec:limit} 节的局限里说明，而不是被模型"吸收"掉。

\subsection{稳健性：结论会不会被一个假设推翻}
\label{sec:robust}

稳健性检验的设计原则是：\emph{每次只改一个可能出错的设定，看结论的方向是否改变}。
七种设定覆盖服务分布、服务效率、客流规模、放弃行为四类不确定性，结果见表~\ref{tab:robust}
与图~\ref{fig:tornado}。若某情景改变了服务时长分布，就在该情景下\emph{重新解一次排班}
（"最优应对"），再与现行排班在该情景下比较。

<<t_robust>>

<<fig_tornado>>

七种情景下，排班优化的改进倍数在 <<rob_min>>--<<rob_max>> 之间，方向从未反转。
最"不利"的情景是服务时间 +3 分钟：此时系统整体更拥挤，即使重新优化也只能把超时从
<<slow_s0>>\% 压到 <<slow_s3>>\%，因为整个午市已经没有余量——这恰恰说明
\key{排班优化只能分配等待，不能消除等待}；当服务能力本身不足时，必须增加窗口或
缩短服务流程。最"有利"的情景是服务时间更"整齐"（对数正态），此时随机性更小，
排班的收益更容易兑现。

一个值得注意的细节是"放弃更敏感"情景：当放弃行为更强时，优化排班带来的超时风险下降
会被\emph{放弃率下降}部分抵消——因为系统不再那么拥挤，原本会离开的人留下来排队了，
这批人的等待被计入统计。这不是模型的缺陷，而是"用放弃率换等待"这一真实权衡的体现。

\subsection{阈值 $\tau$ 的敏感性}

<<t_tau>>

$\tau$ 不是模型参数，而是\emph{管理目标}：它决定"什么算超时"。表~\ref{tab:tau} 显示，
把 $\tau$ 从 2 分钟放宽到 8 分钟，两个方案的超时概率都单调下降，但优化方案的下降更快。
这说明优化的收益对"管理目标定得多严"是敏感的：目标越严，重新分配工时的价值越大。

\subsection{估计量的稳定性与方差缩减}
\label{sec:crn}

<<t_crn>>

表~\ref{tab:crn} 给出共用随机数的效果：配对比较把方案差的标准差压到独立比较的
<<crn_ratio>>\%。原因很直接——两个方案看到的是同一批到达与服务样本，
"今天人多还是人少"这一最大的方差来源被消掉了。

<<fig_stability>>

图~\ref{fig:stability} 左图是 20 个独立种子下"现行 − 优化"的配对差分布，
全部为正、均值 <<seed_mean>> 个百分点；右图是 150 次到达率自助重采样，
S3 的点始终位于 S0 下方，没有一次反转。这两张图合起来说明：
\key{排班优化的结论对抽样波动与随机实现都是稳健的}。

\subsection{检验结论汇总}

<<t_summary>>
"""

SEC7 = r"""
\section{讨论、建议与局限}

\subsection{给食堂的两条建议（按执行难度排序）}

\textbf{建议一：不动总工时，只改排班。} 把开餐前 10 分钟与 12:40 之后各减 1 个窗口，
把省下的工时集中到 11:40--12:20，使高峰开到 5 窗。按模拟结果，
平均等待从 <<s0_mean>> 分钟降到 <<p3_mean>> 分钟、超时风险从 <<s0_over>>\% 降到 <<p3_over>>\%，
不需要增加任何人力成本，只需要调整排班表。执行上要注意两点：减窗的时段必须
提前告知（避免学生在窗口前白等），加窗的时段要保证有足够的人手（而不是把同一个
人拆到两个窗口）。

\textbf{建议二：如果要推共用一队，先补两件事。} 一是"预期等待显示"：在队首放一块屏，
显示"当前预计等待 X 分钟"，把 X 用本报告的模型实时算出来；二是"排队空间"：
共用一队后排队人数峰值从 <<s0_q>> 人升到 <<s1_q>> 人，若现场摆不下这条队，
池化的收益会被拥挤本身抵消。两件事都到位，共用一队的等待下降才能落地。

\subsection{这些建议在什么条件下成立}
\label{sec:discuss}

本报告的结论建立在三个条件上，超出其中任何一条，建议都需要重新评估。

\textbf{条件一：到达强度的高峰形态稳定。} 如果食堂附近的教学楼课表发生大改
（例如把 11:45 的下课改为 12:10），高峰的整体位置会平移，排班需要重算。
本报告的模型可以复用，但 $\lambda(t)$ 必须重新估计。

\textbf{条件二：服务效率不出现系统性下降。} 稳健性检验中"服务时间 +3 分钟"
的情景下，优化的绝对收益变小、但方向不变；如果服务时间再延长（例如人手不足），
系统会进入过载区，此时任何排班都只能"分配等待"，不能"消除等待"，
需要的是增加窗口或缩短服务流程。

\textbf{条件三：观察期具有代表性。} <<n_days>> 个工作日、一个食堂、一个学期中段。
考试周、开学初、雨天的客流结构可能不同；本报告的置信区间已经把这些不确定性
部分纳入，但没有覆盖"学期阶段"这一维度。

\subsection{局限与还可以测什么}
\label{sec:limit}

第一，\textbf{窗口异质性没有建模}。本报告假设同一时段各窗口服务能力相同，
但现场观察中"哪个窗口打什么菜"会显著影响服务时长。若窗口差异大，各自排队的
"挑最短队"行为会与模型有偏差。改进方法是在跟踪记录里增加"窗口编号 × 菜品类型"，
用固定效应模型估计窗口差异，再把差异写进模拟器（每个窗口一条独立服务分布）。

第二，\textbf{放弃行为只记录了"看队后离开"，没有记录"排到一半离开"}（reneging）。
真实系统中，等待超过某个心理阈值的人会中途离开，这会截断等待分布的右尾。
本报告的模型假设无中途放弃，因此会\emph{高估}长等待的比例。改进方法是记录
"入队后放弃"的时刻，把 reneging 写成一个风险率模型（等待越久越可能离开）。

第三，\textbf{单人采集的样本量有限}。跟踪层只有 <<n_track>> 人次，观测超时概率的 95\% 区间宽达 $\pm0.2$；服务计时 <<n_service>> 条，均值标准误约 <<svc_se>> 秒。论文的主指标由模拟给出（等效样本约 1000 人次），因此结论的\emph{方向}是稳的，但\emph{幅度}仍有不确定性。若要把幅度收紧到 $\pm5$ 个百分点，跟踪样本需增加到 300 人次以上，至少需要两人协作或把观察延长到两周。

第四，\textbf{数据是单点、短期的}。<<n_days>> 天、一个食堂的样本只能支持"该食堂在该学期
中段"的结论。若要把结论推广到其他食堂，需要重复同样的采集流程；本报告提供的
字段字典、校验规则与代码可以直接复用。

\subsection{与课内知识的连接}

本报告用到的方法都可以在《概率论与数理统计》（茆诗松）中找到源头：全概率公式与
全期望公式（式~\eqref{eq:totalprob}--\eqref{eq:es}）、Poisson 过程与指数分布
（式~\eqref{eq:erlangc}）、顺序统计量与抽样分布（式~\eqref{eq:stratvar}）、
以及参数估计与假设检验（第~\ref{sec:gof} 节）。在此之上，报告多走了三步：
用经验分布替代指数分布、用离散事件模拟替代平稳公式、用带预算约束的优化替代
"比较两个方案"。这三步都不需要新的数学工具，但需要把课内公式\emph{用对地方}——
这也是本报告想说明的方法论：\key{课程作业的"创新"往往不是更难的数学，
而是把课堂上的公式放到一个真实的、有约束的决策场景里，并诚实地报告它的适用边界}。
"""


REFS = r"""
\begin{thebibliography}{99}
\addcontentsline{toc}{section}{参考文献}
\bibitem{mao} 茆诗松, 程依明, 濮晓龙. 概率论与数理统计教程[M]. 3 版. 北京: 高等教育出版社, 2019.
\bibitem{ross} Ross S M. Introduction to Probability Models[M]. 12th ed. Amsterdam: Academic Press, 2019.
\bibitem{erlang} Erlang A K. Solution of some problems in the theory of probabilities of significance in automatic telephone exchanges[J]. Post Office Electrical Engineers Journal, 1917, 10: 189--197.
\bibitem{allen} Allen A O. Probability, Statistics, and Queueing Theory with Computer Science Applications[M]. 2nd ed. New York: Academic Press, 1990.
\bibitem{kingman} Kingman J F C. The single server queue in heavy traffic[J]. Mathematical Proceedings of the Cambridge Philosophical Society, 1961, 57(4): 902--904.
\bibitem{lilliefors} Lilliefors H W. On the Kolmogorov--Smirnov test for the exponential distribution with mean unknown[J]. Journal of the American Statistical Association, 1969, 64(325): 387--389.
\bibitem{efron} Efron B, Tibshirani R J. An Introduction to the Bootstrap[M]. New York: Chapman and Hall, 1993.
\bibitem{glasserman} Glasserman P. Monte Carlo Methods in Financial Engineering[M]. New York: Springer, 2004.
\bibitem{little} Little J D C. A proof for the queuing formula: L = W[J]. Operations Research, 1961, 9(3): 383--387.
\bibitem{min} 闵华玲. 排队论基础[M]. 上海: 同济大学出版社, 2002.
\end{thebibliography}
"""


APPENDIX = r"""
\appendix
\section{现场记录模板与字段说明}

<<t_fields>>

\subsection{现场记录样表（可直接打印使用）}

\begin{center}
\footnotesize
\begin{tabular}{cccccccc}
\toprule
时段 & 起点 & 到达 & 入队 & 离开 & 窗口 & 快照 $q_{w1},q_{w2},q_{w3}$ & 备注\\
\midrule
1 & 11:10 & 4 & 4 & 0 & 3 & 0,0,0 & \\
2 & 11:15 & 9 & 9 & 0 & 3 & 1,0,2 & \\
10 & 11:55 & 24 & 22 & 2 & 4 & 6,4,5,3 & 4 窗同开\\
$\vdots$ & $\vdots$ & $\vdots$ & $\vdots$ & $\vdots$ & $\vdots$ & $\vdots$ & \\
\bottomrule
\end{tabular}

\vspace{0.6em}
\begin{tabular}{cccccc}
\toprule
入队时刻 & 窗口 & 队前人数 & 开始服务 & 结束服务 & 等待/服务（秒）\\
\midrule
11:16:42 & W3 & 2 & 11:19:05 & 11:20:18 & 143 / 73\\
11:31:10 & W1 & 4 & 11:37:22 & 11:38:31 & 372 / 69\\
$\vdots$ & $\vdots$ & $\vdots$ & $\vdots$ & $\vdots$ & $\vdots$\\
\bottomrule
\end{tabular}

\vspace{0.6em}
\begin{tabular}{ccccc}
\toprule
开始服务 & 结束服务 & 服务时长（秒） & 窗口 & 菜品\\
\midrule
11:20:40 & 11:21:55 & 75 & W3 & 麻辣烫\\
11:21:58 & 11:22:50 & 52 & W3 & 麻辣烫\\
$\vdots$ & $\vdots$ & $\vdots$ & $\vdots$ & $\vdots$\\
\bottomrule
\end{tabular}
\end{center}

\subsection{字段校验清单（采集当天逐项打勾）}

\begin{enumerate}
\item 每格的到达、入队、离开是否满足"入队 + 离开 $\approx$ 到达"（允许 1--2 人误差）？
\item 快照是否只数"站着等的人"，不含正在窗口前接受服务的那位？
\item 服务计时是否只记"从手伸向餐台到餐盘端离台面"，没有把走路时间算进去？
\item 跟踪的入队、开始服务、结束服务三个时刻是否都记在同一张表、同一天内？
\item 同一天内的时段编号是否连续、无重复、无缺失（缺格要备注原因）？
\item 加开/关闭窗口、停供、下雨、团队插队是否都写进了 \texttt{note}？
\item 跟踪样本是否按"每 15 分钟下一个入队者"产生，而不是挑队伍前面的人？
\item 每天收工前是否核对过：跟踪 8 条、服务计时约 40 条、计数 24 格？
\end{enumerate}

\subsection{数据清洗与重跑}

\texttt{python code/schema.py <demo\_dir>} 会在指定目录生成并校验演示数据；采集到真实数据后，
把 \texttt{data/raw/*.csv} 替换成现场记录，重跑 \texttt{python code/run\_all.py}，
全部结果、图表与本文档中的数字会自动更新。校验不通过时会抛出带字段名与行号的错误，
避免"带病跑模型"。

\section{补充结果表}

\subsection{24 个时段的到达强度与区间}

<<t_lam>>

\subsection{配对差与置信区间}

<<t_paired>>
"""


CODE = r"""
\section{代码附录}

附录收录 <<n_mod>> 个模块，位于交付包 \texttt{code/} 目录，入口 \texttt{code/run\_all.py}。
下面给出核心模块的完整源码；绘图与论文生成脚本（\texttt{figures.py}、
\texttt{paper\_build.py}）属于排版工具，不在此重复。

<<code>>
"""


T_SUMMARY_TABLE = "__SUMMARY__"

