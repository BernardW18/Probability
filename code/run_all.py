# -*- coding: utf-8 -*-
"""run_all.py —— 一键复现：数据 → 估计 → 模拟 → 优化 → 检验 → 图表 → 论文。"""
from __future__ import annotations

import os

from paths import PROJECT_ROOT


def main():
    import pipeline
    import schema as S

    raw = os.path.join(PROJECT_ROOT, "data", "raw")
    if not os.path.exists(os.path.join(raw, "arrivals.csv")):
        print("[1/5] 生成演示数据 -> data/raw")
        S.generate_raw_data(raw)
    else:
        print("[1/5] 使用 data/raw 中的已有记录")

    print("[2/5] 模拟器核对 + 数据校验 + 主流程（估计/模拟/优化/检验）")
    import check_sim
    check_sim.run_all(os.path.join(PROJECT_ROOT, "results", "check_sim.json"))
    pkg = pipeline.run(raw_dir=raw,
                       clean_dir=os.path.join(PROJECT_ROOT, "data", "clean"),
                       out_dir=os.path.join(PROJECT_ROOT, "results"))

    print("[3/5] 导出结果表")
    from make_paper import export_tables, make_figures
    export_tables(pkg)

    print("[4/5] 出图 -> figures/")
    make_figures(pkg)

    print("[5/5] 生成 LaTeX 并编译 -> paper/main.pdf")
    import paper_build
    paper_build.main()
    from make_paper import compile_pdf
    compile_pdf()
    print("完成。")


if __name__ == "__main__":
    main()
