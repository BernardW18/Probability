"""11:40–13:00 现场原表。只读 field，生成可回溯到日期、表名和行号的清洗记录。"""
from __future__ import annotations

import csv
import warnings
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from lunch_config import END, GRID, STEP, TARGETS, clock, seconds, slot


@dataclass
class Day:
    date: str
    counts: list[int]
    schedule: dict[str, list[tuple[int, int]]]
    queues: list[dict[str, int | None]]
    initial: dict[str, tuple[int, int | None, int | None]]
    services: list[tuple[str, int, float]]
    tracks: list[dict]
    index: int = 0
    exits: list[int | None] = field(default_factory=list)
    staff_extra: int | None = None


COUNT, TRACK, SERVICE, STATE, EVENT = (
    "01_计数.csv", "02_跟踪.csv", "03_服务.csv", "04_开场收尾.csv", "05_开关事件.csv"
)
HEADERS = {
    COUNT: "格号 格首 格末 进入所选取餐区 新入队 入队前止步 入队后中途离队 格首开放窗 变动事件编号 缺失原因",
    TRACK: "跟踪编号 目标 入队 窗口 队前等待 开始 结束 最后观察 结束状态 漏跟原因",
    SERVICE: "计时编号 窗口 开始 结束 计时来源 关联跟踪编号 并行 工位 菜品 异常原因",
    STATE: "窗口 菜品 开场开放 开场等待 开场在服 在服开始 在服结束 13时等待 收尾处理 开关记录完整 缺失原因",
    EVENT: "事件编号 窗口 时刻 动作 最后交付 实际离岗 员工 处理方式 缺失原因",
}
COMMON = ["来源", "计划日", "日期"]
NOTES = ["备注", "修订依据"]
MISSED = {"无人", "忙碌漏跟"}
SELECTED = {"完成", "仅见开始", "仍在等待", "失访", "中途离队"}


def templates(windows=("W1", "W2", "W3", "W4")):
    """返回三天试采空表。表内来源刻意预填 pilot，正式采集须另开副本。"""
    tables = {name: [] for name in HEADERS}

    def append(name, **values):
        keys = HEADERS[name].split()
        if name == COUNT:
            keys += [w + suffix for w in windows for suffix in ("等待", "在服")]
        row = dict.fromkeys(COMMON + keys + NOTES, "")
        row.update(来源="pilot", 计划日=str(i), **values)
        tables[name].append(row)

    for i, targets in TARGETS.items():
        for j, start in enumerate(GRID[:-1], 1):
            append(COUNT, 格号=str(j), 格首=clock(start), 格末=clock(start + STEP))
        for j, target in enumerate(targets, 1):
            append(TRACK, 跟踪编号=f"T{i}-{j:02}", 目标=clock(target))
        for j in range(1, 31):
            append(SERVICE, 计时编号=f"S{i}-{j:02}")
        for w in windows:
            append(STATE, 窗口=w)
        for j in range(1, 13):
            append(EVENT, 事件编号=f"E{i}-{j:02}")
    return tables


def _write(path, rows, keys=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        output = csv.DictWriter(stream, keys or list(rows[0]), lineterminator="\n")
        output.writeheader()
        output.writerows(rows)


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _integer(text):
    if not text:
        return None
    _require(text.isascii() and text.isdecimal(), f"人数或序号须为非负整数，收到 {text!r}")
    return int(text)


def _time(text):
    return seconds(text) if text else None


def _duration(intervals):
    """合并同一人或同一窗口的重叠区间后计秒。"""
    size, until = 0, 0
    for start, stop in sorted(intervals):
        size += max(0, stop - max(start, until))
        until = max(until, stop)
    return size


class _Reader:
    def __init__(self, folder, quality, tables):
        self.folder, self.date, self.index = folder, folder.name, None
        self.quality, self.tables = quality, tables
        self.bad, self.line = False, folder.name

    def log(self, message, level="核查", **metrics):
        self.bad |= level == "停用"
        self.quality.append(dict(source="field", date=self.date, plan_day=self.index, level=level,
                                 row=self.line, detail=message, **metrics))

    def emit(self, name, **values):
        self.tables[name].append(dict(date=self.date, plan_day=self.index,
                                      source="field", row=self.line, **values))

    def rows(self, name):
        with (self.folder / name).open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream, strict=True)
            keys = reader.fieldnames or []
            required = COMMON + HEADERS[name].split() + NOTES
            self.line = name
            _require(len(keys) == len(set(keys)) and set(required) <= set(keys),
                     f"表头重复或缺少列 {set(required) - set(keys)}")
            for row in reader:
                self.line = f"{name}#{reader.line_num}"
                _require(None not in row and None not in row.values(), "字段数与表头不一致")
                row = {k: "" if v.strip() in {"NA", "N/A", "缺失", "—"} else v.strip()
                       for k, v in row.items()}
                if name in (SERVICE, EVENT) and not any(row[k] for k in HEADERS[name].split()[1:]):
                    continue  # 计时和开关事件预留行
                _require(row["来源"] == "field" and row["日期"] == self.date,
                         "来源须为 field 且日期须与目录一致")
                day = _integer(row["计划日"])
                _require(day in TARGETS and self.index in (None, day), "计划日须为同一个 1、2 或 3")
                self.index = day
                if row["修订依据"]:
                    self.log(row["修订依据"], "修订")
                yield row

    def states(self):
        initial, close, opened, busy = {}, {}, set(), {}
        for r in self.rows(STATE):
            w = r["窗口"]
            _require(w and w not in initial and "|" not in w, "窗口为空、重复或含分隔符")
            _require(r["开关记录完整"] == "是", "开关历史不完整，无法确认预算")
            _require(r["开场开放"] in ("0", "1") and r["开场在服"] in ("0", "1"),
                     "开场开放、在服须分别填 0 或 1")
            if r["开场开放"] == "1":
                opened.add(w)
            q, close[w] = _integer(r["开场等待"]), _integer(r["13时等待"])
            _require(q is not None, "缺少开场等待人数")
            busy[w] = int(r["开场在服"])
            start, end = _time(r["在服开始"]), _time(r["在服结束"])
            if busy[w]:
                _require((start is None or start <= 0) and (end is None or end > 0),
                         "在服者服务必须跨过 11:40")
                if end is None:
                    self.log(f"{w} 开场余时未知，须抽条件余时或做情景分析")
            else:
                _require(start is None and end is None, "空闲窗口不可填在服者时刻")
                end = 0
            initial[w] = q, end, -start if start is not None else None
            if close[w] is None or not r["收尾处理"] or r["缺失原因"]:
                self.log(r["缺失原因"] or f"{w} 缺少收尾人数或处理方式")
            self.emit("state", window=w, opened=int(w in opened), waiting=q, busy=busy[w],
                      remaining=end, age=initial[w][2], waiting_end=close[w],
                      dish=r["菜品"], handling=r["收尾处理"])
        _require(initial, "未登记窗口组")
        return initial, close, opened, busy

    def events(self, initial, opened):
        schedule = {w: [] for w in initial}
        since = {w: 0 for w in opened}
        changes, seen, overtime = [], set(), defaultdict(list)
        complete = not any(w not in opened and (q or rem != 0)
                           for w, (q, rem, _) in initial.items())
        for r in self.rows(EVENT):
            w, t, action, key = r["窗口"], seconds(r["时刻"]), r["动作"], r["事件编号"]
            _require(w in initial and t > 0 and action in ("开", "停"), "开关事件窗口、时刻或动作非法")
            _require(key and key not in seen, "事件编号为空或重复")
            seen.add(key)
            changes.append((t, self.line, w, action, r))
        for t, self.line, w, action, r in sorted(changes):
            last, left, worker = _time(r["最后交付"]), _time(r["实际离岗"]), r["员工"]
            if action == "开":
                _require(w not in since and t < END and last is None and left is None, "开窗事件时序异常")
                since[w] = t
            else:
                _require(w in since and since[w] < min(t, END), "停接前必须有开放区间")
                schedule[w].append((since.pop(w), min(t, END)))
                _require(left is None or (left >= t and (last is None or left >= last)),
                         "离岗早于停接或最后交付")
                if left is None or not worker:
                    complete = False
                    self.log(r["缺失原因"] or "离岗或员工编号缺失，无法合计额外用工")
                else:
                    overtime[worker].append((min(t, END), left))
                if last is None:
                    self.log(r["缺失原因"] or "未记最后交付")
            self.emit("events", id=r["事件编号"], window=w, time=t, action=action, last=last,
                      left=left, employee=worker, handling=r["处理方式"])
        for w, start in since.items():
            schedule[w].append((start, END))
        if since:
            self.log("到 13:00 仍开放且离岗未知 " + "|".join(sorted(since)))
        extra = sum(map(_duration, overtime.values())) if complete and not since else None
        return schedule, changes, extra

    def counts(self, initial, close, busy, schedule, changes):
        n = len(GRID) - 1
        counts, exits, queues, seen = [None] * n, [None] * n, [{} for _ in GRID], set()
        queues[-1] = close
        for r in self.rows(COUNT):
            k = _integer(r["格号"])
            _require(k and k <= n and k not in seen, "格号越界或重复")
            seen.add(k)
            i, t = k - 1, GRID[k - 1]
            _require(seconds(r["格首"]) == t and seconds(r["格末"]) == t + STEP, "格号与时钟不一致")
            count, exits[i] = _integer(r["新入队"]), _integer(r["入队后中途离队"])
            counts[i] = count
            if count is None:
                self.log(r["缺失原因"] or "新入队缺失，须注明原因并补测", "停用")
            coverage = _duration((max(t, a), min(t + STEP, b)) for spans in schedule.values()
                                 for a, b in spans if a < t + STEP and b > t)
            if count and coverage < STEP:
                self.log("有入队但格内存在全组停接，均匀排时不适用", "停用")
            active = {w for w in schedule if any(a <= t < b for a, b in schedule[w])}
            if r["格首开放窗"]:
                recorded = set() if r["格首开放窗"] == "无" else set(r["格首开放窗"].split("|"))
                if recorded != active:
                    self.log("格首开放窗与开关事件冲突", "停用")
            else:
                self.log("格首开放窗漏记，按开关事件核对")
            ids = {v["事件编号"] for a, _, _, _, v in changes if t <= a < t + STEP}
            if ids != set(filter(None, r["变动事件编号"].split("|"))):
                self.log("变动编号与事件表不同，按事件表核对")
            for w, (q, _, _) in initial.items():
                number, on = _integer(r.get(w+"等待")), _integer(r.get(w+"在服"))
                _require(on in (0, 1, None), "在服状态只能为 0、1 或缺失")
                if i == 0:
                    _require(number in (q, None) and on in (busy[w], None), "开场与首格快照冲突")
                    number, on = q, busy[w]
                if number is None or on is None:
                    self.log(f"{w} 快照不全，" + (r["缺失原因"] or "请说明原因"))
                queues[i][w] = number
                self.emit("queues", slot=k, window=w, opened=int(w in active), waiting=number, busy=on)
            self.emit("counts", slot=k, start=t, joins=count, entries=_integer(r["进入所选取餐区"]),
                      balks=_integer(r["入队前止步"]), exits=exits[i], reason=r["缺失原因"])
        if len(seen) != n:
            self.log(f"漏格 {sorted(set(range(1, n+1)) - seen)}", "停用")
        return counts, exits, queues

    def tracks(self, schedule, counts):
        tracks, seen, ids = [], set(), set()
        for r in self.rows(TRACK):
            ident, target, status = r["跟踪编号"], seconds(r["目标"]), r["结束状态"]
            _require(ident and ident not in ids, "跟踪编号为空或重复")
            _require(target in TARGETS[self.index] and target not in seen, "跟踪时刻重复或偏离预定表")
            ids.add(ident)
            seen.add(target)
            join, start, end, last = map(_time, (r["入队"], r["开始"], r["结束"], r["最后观察"]))
            w, ahead, reason = r["窗口"], _integer(r["队前等待"]), r["漏跟原因"]
            timeout = wait = None
            if status in MISSED or not status:
                _require(join is start is end is None and not w and ahead is None, "未抽到者不可有入队或服务数据")
                self.log(f"{clock(target)} {status or '未记状态'} {reason}")
            else:
                _require(status in SELECTED and w in schedule, "跟踪结局或窗口未知")
                _require(join is not None and target <= join < target + 120 and slot(join) == slot(target),
                         "入队不在目标后的两分钟或已跨格")
                _require(any(a <= join < b for a, b in schedule[w]), "入队时该窗尚未开或已经停接")
                _require(counts[slot(join)-1] != 0, "已有跟踪入队者，但本格入队为 0")
                if status in ("完成", "仅见开始"):
                    _require(start is not None and start >= join, "服务开始缺失或早于入队")
                    _require((status == "完成" and end is not None and end > start) or
                             (status == "仅见开始" and end is None), "结束时刻与结局不符")
                    _require(last is None or last >= (end or start), "最后观察早于已见服务时刻")
                    wait = start - join
                    timeout = wait > 240
                else:
                    _require(start is end is None and last is not None and last >= join,
                             "仍在等待、失访或离队须填最后确认时刻，不能填服务时刻")
                    if status != "中途离队" and last - join > 240:
                        timeout = True
                if status != "完成":
                    self.log(f"{ident} {status} {reason}")
            record = dict(id=ident, target=target, join=join, start=start, end=end, last=last,
                          window=w or None, status=status or "未记", reason=reason, timeout=timeout,
                          wait=wait, duration=end-start if end is not None else None, ahead=ahead,
                          origin=self.line)
            tracks.append(record)
            self.emit("tracks", **record)
        for target in sorted(set(TARGETS[self.index]) - seen):
            self.log(f"漏跟整行 {clock(target)}")
            tracks.append(dict(id=None, target=target, join=None, start=None, end=None, last=None,
                               window=None, status="漏行", reason="缺原行", timeout=None,
                               wait=None, duration=None, ahead=None, origin=None))
        return sorted(tracks, key=lambda tr: tr["target"])

    def services(self, initial, tracks):
        candidates, seen = [], set()
        linked = {t["id"]: t for t in tracks}
        for t in tracks:
            if t["end"] is not None and slot(t["start"]) is not None:
                candidates.append((t["window"], t["start"], t["end"], t["origin"], t["id"], "跟踪"))
        for r in self.rows(SERVICE):
            ident, source, ref = r["计时编号"], r["计时来源"], r["关联跟踪编号"]
            w, start, end = r["窗口"], _time(r["开始"]), _time(r["结束"])
            _require(ident and ident not in seen and w in initial, "计时编号为空、重复或窗口未知")
            seen.add(ident)
            if r["并行"] == "是":
                self.log(f"存在同窗并行，须按工位重划服务单元 {r['工位']} {r['异常原因']}", "停用")
                continue
            if r["并行"] != "否" or not source or start is None or end is None:
                self.log("来源、并行标志或计时不全，计时剔除 " + r["异常原因"])
                continue
            _require(end > start, "服务结束须晚于开始")
            if ref:
                _require(ref in linked, "无对应跟踪编号")
                tr = linked[ref]
                _require(tr["window"] == w and tr["start"] == start and tr["end"] in (end, None),
                         "关联跟踪与计时时刻或窗口冲突")
                if tr["end"] is not None:
                    self.log("与跟踪同笔，仅保留 " + tr["origin"], "去重")
                    continue
            if slot(start) is None:
                self.log("计时开始于观察窗外，未入样")
                continue
            candidates.append((w, start, end, self.line, ident, source))

        # [开始,结束) 首尾相接合法。精确重复取第一条，非同笔重叠双方暂不入样。
        unique, excluded = {}, set()
        for w, start, end, self.line, key, source in candidates:
            if (w, start, end) in unique:
                self.log("同窗起止完全相同，仅保留 " + unique[w, start, end][0], "去重")
                continue
            unique[w, start, end] = self.line, key, source
            if initial[w][1] and start < initial[w][1]:
                self.log("与开场在服时段重叠，计时剔除待核")
                excluded.add(self.line)
        items = sorted(unique)
        for i, (w, a, b) in enumerate(items):
            self.line = unique[w, a, b][0]
            for other in items[i+1:]:
                if other[0] != w or other[1] >= b:
                    break
                origin = unique[other][0]
                self.log(f"与 {origin} 同窗重叠，两条计时均剔除待核")
                excluded.update((self.line, origin))

        services = []
        for w, start, end in items:
            self.line, key, source = unique[w, start, end]
            if self.line not in excluded:
                services.append((w, start, end-start))
                self.emit("services", window=w, start=start, end=end, duration=end-start,
                          id=key, timing_source=source)
        return services

    def read(self):
        _require(date.fromisoformat(self.date).isoformat() == self.date, "使用 YYYY-MM-DD 日期目录")
        initial, close, opened, busy = self.states()
        schedule, changes, extra = self.events(initial, opened)
        counts, exits, queues = self.counts(initial, close, busy, schedule, changes)
        tracks = self.tracks(schedule, counts)
        services = self.services(initial, tracks)
        self.line = self.date
        budget = sum(b-a for spans in schedule.values() for a, b in spans)
        self.log("表定工时与已知额外用工，单位秒", "工时", budget_sec=budget, staff_extra_sec=extra)
        for a in range(0, END, 4*STEP):
            b = a + 4*STEP
            planned = sum(a <= t < b for t in TARGETS[self.index])
            group = [t for t in tracks if a <= t["target"] < b and t["join"] is not None]
            timed = [w for w, t, _ in services if a <= t < b]
            self.log(f"{clock(a)}–{clock(b)}", "覆盖", planned=planned, selected=len(group),
                     known=sum(t["timeout"] is not None for t in group),
                     waited=sum(t["wait"] is not None for t in group),
                     lost=sum(t["status"] == "失访" for t in group),
                     missed=planned-len(group), departed=sum(t["status"] == "中途离队" for t in group),
                     timed=len(timed), windows="|".join(sorted(set(timed))))
        if not services:
            self.log("当日无合格计时，核对其余日期能否支撑服务估计")
        return Day(self.date, counts, schedule, queues, initial, services, tracks, self.index, exits, extra)


def load_field(raw: Path, clean: Path, quality: Path) -> list[Day]:
    """按日期读取。输出均带 usable 标志；损坏的原表不修补、不替换。"""
    raw, clean, quality = map(Path, (raw, clean, quality))
    _require(raw.is_dir(), f"未找到正式采集目录 {raw}")
    _require(not any(path.resolve().is_relative_to(raw.resolve()) for path in (clean, quality)),
             "禁止向原始目录写回结果")
    folders = sorted(path for path in raw.iterdir() if path.is_dir() and not path.name.startswith("."))
    _require(folders, f"{raw} 尚无按日期存放的 field 原表，不能运行正式分析")
    records, tables, accepted = [], defaultdict(list), defaultdict(list)
    for folder in folders:
        reader = _Reader(folder, records, tables)
        try:
            day = reader.read()
        except (OSError, csv.Error, ValueError) as exc:
            reader.log(str(exc), "停用")
            continue
        if not reader.bad:
            accepted[day.index].append(day)

    days = []
    for i in TARGETS:
        options = accepted[i]
        if len(options) == 1:
            days.extend(options)
        else:
            for d in options or [None]:
                records.append(dict(source="field", date=d.date if d else "", plan_day=i, level="停用", row="",
                                    detail="同一计划日有多个日期，请人工核对" if d else "缺少可用日期"))
    eligible = {day.date for day in days}
    for rows in [records, *tables.values()]:
        for row in rows:
            row["usable"] = int(row["date"] in eligible)
    _write(quality, records, list(dict.fromkeys(k for row in records for k in row)))
    for name in ("state", "events", "counts", "queues", "tracks", "services"):
        rows = tables[name]
        _write(clean / f"{name}.csv", rows, None if rows else ["date", "plan_day", "source", "row", "usable"])
    _require(days, f"没有可还原的正式日期，请检查 {quality}")
    if len(days) < len(TARGETS) or len(days) < len(folders):
        warnings.warn(f"只有 {len(days)} 个可用日期，停用及缺失原因见 {quality}", stacklevel=2)
    return days
