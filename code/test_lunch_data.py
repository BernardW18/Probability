"""仅用临时目录的手工算例，原始表与现场目录保持不变。"""
import csv
import tempfile
import unittest
from pathlib import Path

from lunch_config import END, TARGETS, clock, slot
from lunch_data import COUNT, EVENT, SERVICE, STATE, TRACK, _write, load_field, templates


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def example(index=1):
    day = f"2026-01-0{index}"
    tables = {name: [r for r in rows if r["计划日"] == str(index)]
              for name, rows in templates(("W1", "W2")).items()}
    for rows in tables.values():
        for row in rows:
            row.update(来源="field", 日期=day)
    for i, row in enumerate(tables[COUNT]):
        row.update(新入队="12", 格首开放窗="W1" if i < 2 else "W1|W2",
                   W1等待="1", W1在服="1", W2等待="0", W2在服="0")
    tables[COUNT][1]["变动事件编号"] = f"E{index}-01"
    tables[COUNT][-1]["变动事件编号"] = f"E{index}-02"
    for i, row in enumerate(tables[STATE]):
        val = str(1-i)
        row.update(开场开放=val, 开场等待=val, 开场在服=val, 开关记录完整="是",
                   收尾处理="原队清队", **{"13时等待": "0"})
    tables[STATE][0].update(在服开始="11:39:48", 在服结束="11:40:33")
    events = tables[EVENT]
    events[0].update(时刻="11:45:20", 动作="开", 窗口="W2")
    events[1].update(时刻="12:58:00", 动作="停", 窗口="W2", 员工="A",
                     最后交付="13:00:10", 实际离岗="13:00:30")
    events[2].update(时刻="13:00:00", 动作="停", 窗口="W1", 员工="B",
                     最后交付="13:00:00", 实际离岗="13:00:10")
    for row in tables[TRACK]:
        row.update(结束状态="无人")
    tables[SERVICE][0].update(窗口="W2", 开始="12:02:00", 结束="12:03:10",
                              计时来源="空档补记", 并行="否")
    return tables


class TestLunchData(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        base = Path(folder.name)
        self.raw, self.clean, self.quality = base / "raw", base / "clean", base / "quality.csv"
        self.tables = example()

    def save(self, tables):
        for name, rows in tables.items():
            _write(self.raw / tables[STATE][0]["日期"] / name, rows)

    def load(self):
        self.save(self.tables)
        with self.assertWarns(UserWarning):
            days = load_field(self.raw, self.clean, self.quality)
        return days[0]

    def test_templates(self):
        root = Path(__file__).resolve().parents[1] / "data/templates/field"
        for name, data in templates().items():
            self.assertEqual(read(root / name), data)
        self.assertEqual([len(TARGETS[i]) for i in TARGETS], [6, 5, 5])
        self.assertEqual(sorted(slot(t) for targets in TARGETS.values() for t in targets),
                         list(range(1, 17)))

    def test_three_days_and_changes_inside_slot(self):
        for i in TARGETS:
            self.save(example(i))
        days = load_field(self.raw, self.clean, self.quality)
        self.assertEqual([d.index for d in days], [1, 2, 3])
        self.assertEqual(days[0].initial, {"W1": (1, 33, 12), "W2": (0, 0, None)})
        self.assertEqual(days[0].schedule, {"W1": [(0, END)], "W2": [(320, 4680)]})
        self.assertEqual(days[0].staff_extra, 160)  # 12:58 到 13:00:30 只计一次
        self.assertEqual(len(days[1].queues), 17)
        self.assertEqual(days[0].services, [("W2", 1320, 70)])
        coverage = [r for r in read(self.quality) if r["level"] == "覆盖"]
        self.assertEqual(len(coverage), 12)
        self.assertEqual(sum(int(r["planned"]) for r in coverage), 16)

    def test_censoring_cross_end_and_linked_service(self):
        rows = self.tables[TRACK]
        for row in rows:
            row.update(窗口="W1", 入队=row["目标"])
        rows[0].update(开始="11:45:31", 结束="11:46:31", 结束状态="完成")
        rows[1].update(最后观察="12:02:46", 结束状态="失访")
        rows[2].update(最后观察="12:15:39", 结束状态="仍在等待")
        rows[3].update(最后观察="12:32:10", 结束状态="中途离队")
        rows[4].update(开始=rows[4]["目标"], 结束状态="仅见开始")
        rows[5].update(开始="13:01:03", 结束="13:02:03", 结束状态="完成")
        self.tables[SERVICE][1].update(窗口="W1", 开始="11:45:31", 结束="11:46:31",
                                       并行="否", 关联跟踪编号="T1-01", 计时来源="跟踪")
        day = self.load()
        self.assertEqual([r["timeout"] for r in day.tracks], [False, True, None, None, False, True])
        self.assertEqual([r["wait"] for r in day.tracks], [240, None, None, None, 0, 300])
        self.assertEqual(day.services.count(("W1", 331, 60)), 1)
        self.assertTrue(all(start < END for _, start, _ in day.services))
        self.assertTrue(any(r["level"] == "去重" for r in read(self.quality)))

    def test_overlap_and_missingness(self):
        rows = self.tables[SERVICE]
        rows[1].update(窗口="W2", 开始="12:03:00", 结束="12:04:00", 计时来源="补记", 并行="否")
        rows[2].update(窗口="W2", 开始="12:04:00", 结束="12:05:00", 计时来源="补记", 并行="否")
        self.tables[COUNT][3].update(W2等待="NA", 缺失原因="遮挡")
        self.tables[STATE][0]["在服结束"] = ""
        self.tables[EVENT][2]["实际离岗"] = ""
        self.tables[TRACK].pop(0)
        day = self.load()
        self.assertEqual(day.services, [("W2", 1440, 60)])
        self.assertIsNone(day.queues[3]["W2"])
        self.assertEqual(day.initial["W1"], (1, None, 12))
        self.assertIsNone(day.staff_extra)
        self.assertEqual(day.tracks[0]["status"], "漏行")
        self.assertTrue(any("同窗重叠" in r["detail"] and "#2" in r["row"] for r in read(self.quality)))

    def test_exclude_missing_counts_but_accept_other_date(self):
        self.tables[COUNT][4].update(新入队="", 缺失原因="记录中断")
        self.save(example(2))
        self.assertEqual(self.load().index, 2)
        self.assertTrue(any(r["detail"] == "记录中断" and r["usable"] == "0"
                            for r in read(self.quality)))

    def test_invalid_raw_refused(self):
        with self.assertRaises(ValueError):
            load_field(self.raw, self.clean, self.quality)
        for table, i, values in (
            (COUNT, 0, dict(来源="pilot")),
            (COUNT, 0, dict(来源="synthetic")),
            (COUNT, 1, dict(格号="1")),
            (TRACK, 0, dict(窗口="W1", 入队=clock(TARGETS[1][0]+120), 结束状态="失访", 最后观察="11:44")),
            (EVENT, 2, dict(时刻="11:42")),
            (STATE, 0, dict(开场等待="")),
            (STATE, 0, dict(开关记录完整="否")),
            (SERVICE, 0, dict(并行="是", 工位="甲")),
        ):
            with self.subTest(table=table, values=values):
                data = example()
                data[table][i].update(values)
                self.save(data)
                with self.assertRaises(ValueError):
                    load_field(self.raw, self.clean, self.quality)
                self.assertTrue(any(r["level"] == "停用" and r["date"] for r in read(self.quality)))
