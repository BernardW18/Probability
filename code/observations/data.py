"""读取山明食堂 11:30–13:00 的三张现场表。独立运行只更新清洗表和导入核对文件。

load_field90() 返回 counts, tracks, services，均为按源行排序的字典列表。
时钟 *_s 为自午夜起的秒数。W、S、T 分别为点单前等待、点单至取餐、
入队至取餐秒数。None 输出为空格位，原表实测的 0 仍为 0。
"""
import argparse
import csv
import json
from collections import Counter
from datetime import time
from hashlib import sha256
from itertools import groupby, pairwise
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data/raw"
CLEAN = ROOT / "data/clean"
RESULTS = ROOT / "results"
COUNT, BOOK = "食堂人数数据.csv", "服务时间数据.xlsx"
TRACK, SERVICE = "跟踪观察数据", "服务时间数据"
INPUTS = (COUNT, f"{TRACK}.csv", f"{SERVICE}.csv")
WINDOWS = {"W1": "快餐", "W2": "面食", "W3": "套餐", "W4": "麻辣烫"}
DAYS = ("第1天", "第2天", "第3天")
START, END, STEP = 11 * 3600 + 1800, 13 * 3600, 300

# 与初始提交 10103de 比对后的实际来表结构。列顺序改变时停止，避免串列。
SCHEMAS = {
    COUNT: (
        "观察日（填写日期） 时段序号 区间开始 区间结束 本区间到达食堂人数 本区间进入任一窗口队伍人数 "
        "本区间离开队伍人数 开放窗口数 W1排队人数快照 W2排队人数快照 W3排队人数快照 W4排队人数快照 异常/备注",
        "day slot start end arrivals joins leaves open_windows q_W1 q_W2 q_W3 q_W4 notes",
    ),
    TRACK: (
        "观察日 跟踪序号 抽样时刻（目标） 实际入队时刻 窗口编号 入队时队前等待人数 开始服务时刻 结束服务时刻 "
        "等待时长（秒） 服务时长（秒） 菜品/窗口类型 是否中途离队",
        "day seq target joined window ahead ordered picked_up reported_W reported_S dish left_early",
    ),
    SERVICE: ("序号 开始服务 结束服务 服务秒 窗口 菜品", "seq ordered picked_up reported_S window dish"),
}
INTEGERS = set("slot seq arrivals joins leaves open_windows q_W1 q_W2 q_W3 q_W4 ahead reported_W reported_S".split())
CLOCKS = {"start", "end", "target", "joined", "ordered", "picked_up"}


def _worksheets(path):
    """仅解析来表实际使用的共享字符串列。拒绝公式、漏格、额外列和其他存储类型。"""
    with ZipFile(path) as book:
        strings = ["".join(s.itertext()) for s in ET.fromstring(book.read("xl/sharedStrings.xml"))]
        rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(book.read("xl/_rels/workbook.xml.rels"))}
        sheets = ET.fromstring(book.read("xl/workbook.xml")).findall(".//{*}sheet")
        if sorted(s.get("name") for s in sheets) != sorted([TRACK, SERVICE]):
            raise ValueError(f"{BOOK} 工作表名称或数量变化")
        for sheet in sheets:
            name = sheet.get("name")
            rid = sheet.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
            xml = ET.fromstring(book.read("xl/" + rels[rid]))
            rows = []
            for i, row in enumerate(xml.findall(".//{*}sheetData/{*}row"), 1):
                if row.get("r") != str(i):
                    raise ValueError(f"{name} 第 {i} 行不连续")
                values = []
                for j, cell in enumerate(row.findall("{*}c")):
                    ref = f"{chr(ord('A') + j)}{i}"
                    index = cell.findtext("{*}v", "")
                    if (cell.get("r") != ref or cell.get("t") != "s" or cell.find("{*}f") is not None
                            or not index.isdigit() or int(index) >= len(strings)):
                        raise ValueError(f"{name} {ref} 缺格或非原格式文本")
                    values.append(strings[int(index)])
                rows.append(values)
            yield name, rows


def _parse(name, rows):
    headers, fields = (v.split() for v in SCHEMAS[name])
    if not rows or rows[0] != headers:
        raise ValueError(f"{name} 表头与来表不符")
    for n, values in enumerate(rows[1:], 2):
        row = dict(source_file=COUNT if name == COUNT else BOOK,
                   source_sheet=None if name == COUNT else name, source_row=n, date=None)
        try:
            for key, value in zip(fields, values, strict=True):
                if not value and key != "notes":
                    raise ValueError(f"{key} 未填")
                if key in INTEGERS:
                    if not value.isdecimal():
                        raise ValueError(f"{key} 应为非负整数")
                    value = int(value)
                row[key] = value
                if key in CLOCKS:
                    clock = time.fromisoformat(value)
                    if value not in (clock.strftime("%H:%M"), clock.strftime("%H:%M:%S")):
                        raise ValueError(f"时钟格式异常 {value}")
                    row[key + "_s"] = clock.hour * 3600 + clock.minute * 60 + clock.second
        except ValueError as exc:
            raise ValueError(f"{name} 第 {n} 行 {exc}") from exc
        yield row


def _check_schedule(rows, key, clock, interval):
    expected = [(d, i, t) for d in DAYS for i, t in enumerate(range(START, END, interval), 1)]
    actual = [(r["day"], r[key], r[clock]) for r in rows]
    if actual != expected:
        raise ValueError(f"{clock} 日期标签、序号或时刻偏离旧版模板")


def _read_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.reader(stream))


def check_originals(originals=ROOT / "archive/originals", raw=RAW):
    """本地保留原件时可额外逐格校对。常规复算不需要原工作簿。"""
    if (originals / COUNT).read_bytes() != (raw / COUNT).read_bytes():
        raise ValueError("原始计数 CSV 与复算输入不符")
    cells = 0
    for name, rows in _worksheets(originals / BOOK):
        if rows != _read_rows(raw / f"{name}.csv"):
            raise ValueError(f"{name} 与工作簿原表不符")
        cells += sum(map(len, rows))
    return cells


def load_field90(raw=RAW):
    """读取三张输入表。两份工作表的来源字段沿用原工作簿名和原行号。"""
    counts, tracks, services = (
        list(_parse(name, _read_rows(raw / filename)))
        for name, filename in zip((COUNT, TRACK, SERVICE), INPUTS, strict=True)
    )
    _check_schedule(counts, "slot", "start_s", STEP)
    _check_schedule(tracks, "seq", "target_s", 900)
    if [r["seq"] for r in services] != list(range(1, 31)) * 3:
        raise ValueError("服务表序号偏离旧版三批结构")
    for r in counts:
        if r["end_s"] - r["start_s"] != STEP:
            raise ValueError(f"{COUNT} 第 {r['source_row']} 行区间长度异常")
        r.update(q_total=sum(r["q_" + w] for w in WINDOWS),
                 gap=r["arrivals"] - r["joins"] - r["leaves"], pickup_queue=None,
                 missing_reason="未给公历日期，未记录取餐队长")
    batch = 0
    for r in services:
        batch += r["seq"] == 1
        r.update(batch=batch, day=None, missing_reason="未提供观察日和公历日期，批次仅按序号重启划分")
    for r in tracks + services:
        if r["window"] not in WINDOWS or r["ordered_s"] > r["picked_up_s"]:
            raise ValueError(f"{r['source_sheet']} 第 {r['source_row']} 行窗口或时序异常")
        r["S"] = r["picked_up_s"] - r["ordered_s"]
    for r in tracks:
        if r["joined_s"] > r["ordered_s"] or r["left_early"] != "否":
            raise ValueError(f"{TRACK} 第 {r['source_row']} 行需核对时序或离队信息")
        r.update(W=r["ordered_s"] - r["joined_s"], T=r["picked_up_s"] - r["joined_s"],
                 observer_role=None, pickup_wait=None,
                 missing_reason="未给公历日期，跟踪本人或他人未知，取餐排队时长未分记")
    return counts, tracks, services


LOCATION = ("source_file", "source_sheet", "source_row")


def audit(counts, tracks, services):
    """疑点只提示回查。未对齐的计数、规律性和计时差异均不触发数据修订。"""
    issues = []

    def flag(row, check, detail):
        issues.append({k: row[k] for k in LOCATION} | dict(check=check, detail=detail))

    for r in counts:
        if r["gap"]:
            flag(r, "count_gap", f"到达减入队减离开为 {r['gap']:+d} 人，保留原计数")
        if r["open_windows"] != len(WINDOWS):
            flag(r, "open_windows", f"开放窗数为 {r['open_windows']}，核实快照覆盖范围")
    for r in tracks + services:
        if r["dish"] != WINDOWS[r["window"]]:
            flag(r, "dish", f"{r['window']} 原填 {r['dish']}，与现场对应关系不一致")
        for k in (("W", "S") if "W" in r else ("S",)):
            if r[k] != r["reported_" + k]:
                flag(r, f"reported_{k}", f"原填 {r['reported_' + k]} 秒，时钟差 {r[k]} 秒")
    for r in tracks:
        if r["W"] == r["ahead"] * r["S"]:
            flag(r, "exact_product", f"{r['W']} 秒恰等于队前 {r['ahead']} 人乘本人 {r['S']} 秒，核实计时方法")
        if not r["target_s"] <= r["joined_s"] < END:
            flag(r, "join_time", f"入队时刻 {r['joined']} 早于目标或超出观察期")
    for _, batch in groupby(services, key=lambda r: r["batch"]):
        gaps = [(b, b["ordered_s"] - a["ordered_s"]) for a, b in pairwise(batch)]
        regular = len(gaps) > 1 and len({dt for _, dt in gaps}) == 1
        for row, dt in gaps:
            if dt <= 0:
                flag(row, "service_order", f"与上行开始时刻相差 {dt} 秒，核对记录顺序")
            elif regular:
                flag(row, "regular_spacing", f"本批开始点单时刻等间隔，距上行 {dt} 秒，核实是否按提醒采样")
    summary = {
        "rows": dict(counts=len(counts), tracks=len(tracks), services=len(services)),
        "counts": {k: sum(r[k] for r in counts) for k in ("arrivals", "joins", "leaves", "gap")},
        "joins_by_day": {d: sum(r["joins"] for r in counts if r["day"] == d) for d in DAYS},
        "gap_frequencies": Counter(r["gap"] for r in counts),
        "open_windows": Counter(r["open_windows"] for r in counts),
        "track_targets": sorted({r["target"] for r in tracks}),
        "joins_1250_to_1300_tracked": sum(END - 600 <= r["joined_s"] < END for r in tracks),
        "service_by_window": Counter(r["window"] for r in services),
        "service_by_batch": Counter(r["batch"] for r in services),
        "tracked_seconds": {k: sum(r[k] for r in tracks) for k in ("W", "S", "T")},
        "timing_mismatches": {
            f"{name}_{k}": sum(r[k] != r["reported_" + k] for r in rows)
            for name, rows, keys in (("track", tracks, "WS"), ("service", services, "S")) for k in keys
        },
        "checks": Counter(r["check"] for r in issues),
        "interpretation": [
            "每项是原行回查线索，可重复命中，不代表已证实错误。无人工修订。",
            "到达、入队和离开按原列统计，差额未归因。四窗快照仅计尚未开始点单的人。",
            "时钟秒数以午夜为零点。W 为点单前等待，S 为点单至拿餐，T 为全程，单位均为秒。",
            "S 包含制作与等餐，不能当作员工独占时间。服务批次不与跟踪日配对。",
            "空白表示未记或不适用，详见 missing_reason。计数表为 CSV，无工作表名。",
        ],
    }
    return summary, issues


def _csv(path, rows, fields=None):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fields or list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def export_field90():
    tables = load_field90(RAW)
    summary, issues = audit(*tables)
    CLEAN.mkdir(parents=True, exist_ok=True)
    RESULTS.mkdir(parents=True, exist_ok=True)
    files = {RAW / COUNT: "原件，计数和点单队快照",
             RAW / f"{TRACK}.csv": f"{BOOK} 的《{TRACK}》原表值",
             RAW / f"{SERVICE}.csv": f"{BOOK} 的《{SERVICE}》原表值"}
    for name, rows, purpose in zip(("counts", "tracks", "services"), tables,
                                   ("计数、快照与差额", "同人 W、S、T", "按批次记录 S"), strict=True):
        path = CLEAN / f"{name}.csv"
        _csv(path, rows)
        files[path] = purpose
    _csv(RESULTS / "issues.csv", issues, (*LOCATION, "check", "detail"))
    _json(RESULTS / "quality.json", summary)
    files[RESULTS / "issues.csv"] = "按源行列出的核对线索"
    files[RESULTS / "quality.json"] = "导入核对汇总"
    _json(RESULTS / "import_manifest.json", {
        "version": "field90-v2",
        "source": "人数表保留原始字节，工作簿按原行、原列导出两张 CSV，未带文档元数据。模板参照 10103de。",
        "entrypoint": "code/observations/data.py",
        "revisions": [],
        "files": [{"path": p.relative_to(ROOT).as_posix(), "purpose": purpose,
                   "bytes": p.stat().st_size, "sha256": sha256(p.read_bytes()).hexdigest()}
                  for p, purpose in files.items()],
    })
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-originals", action="store_true", help="只读核对本地归档原件")
    if parser.parse_args().check_originals:
        print(f"计数文件字节一致，两个工作表共 {check_originals()} 个单元格一致（含表头）")
    else:
        print(json.dumps(export_field90(), ensure_ascii=False, indent=2))
