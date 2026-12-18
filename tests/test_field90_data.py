"""本批原件的回归检查。改值试验仅修改内存或临时副本。"""
import csv
import json
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

import field90_data as field


class TestField90(unittest.TestCase):
    def setUp(self):
        self.counts, self.tracks, self.services = field.load_field90()

    def test_sources(self):
        for name, digest in (
            (field.COUNT, "138a4d8cc8d2323a3b3cf3782b04f824e4ee71c7956ab0dcb2ed5c891cdf5f15"),
            ("跟踪观察数据.csv", "3a5d01fd6e8e8186b94080a6f878b3de5275d8b5e36594c8b8be6b37f68640fd"),
            ("服务时间数据.csv", "b2ebb44b98add47eec911623fb70a0eb55056cbd2c98eebf0f84607021d93100"),
        ):
            self.assertEqual(sha256((field.RAW / name).read_bytes()).hexdigest(), digest)
        for rows, size, sheet in ((self.counts, 54, None), (self.tracks, 18, field.TRACK),
                                  (self.services, 90, field.SERVICE)):
            self.assertEqual([r["source_row"] for r in rows], list(range(2, size + 2)))
            self.assertTrue(all(r["date"] is None and r["source_sheet"] == sheet for r in rows))

    def test_count_grid(self):
        for i, r in enumerate(self.counts):
            self.assertEqual((r["day"], r["slot"]), (f"第{i // 18 + 1}天", i % 18 + 1))
            self.assertEqual(r["start_s"], 41400 + 300 * (i % 18))
            self.assertEqual(r["end_s"], r["start_s"] + 300)
            self.assertIsNone(r["pickup_queue"])
            self.assertEqual(r["q_total"], sum(r[f"q_W{k}"] for k in range(1, 5)))
        summary, _ = field.audit(self.counts, self.tracks, self.services)
        self.assertEqual(summary["counts"], dict(arrivals=1179, joins=1118, leaves=48, gap=13))
        self.assertEqual(summary["joins_by_day"], {"第1天": 369, "第2天": 384, "第3天": 365})
        self.assertEqual(summary["gap_frequencies"], {-1: 1, 0: 39, 1: 14})
        self.assertEqual(summary["open_windows"], {4: 54})

    def test_tracks(self):
        self.assertEqual([r["target"] for r in self.tracks],
                         ["11:30", "11:45", "12:00", "12:15", "12:30", "12:45"] * 3)
        for r in self.tracks:
            self.assertTrue(r["target_s"] <= r["joined_s"] < 46200)
            self.assertEqual(r["T"], r["W"] + r["S"])
            self.assertEqual(r["W"], r["reported_W"])
            self.assertEqual(r["S"], r["reported_S"])
            self.assertIsNone(r["pickup_wait"])
        self.assertEqual([sum(r[k] for r in self.tracks) for k in "WST"], [5995, 1580, 7575])
        self.assertEqual(self.tracks[-1]["T"], 240)

    def test_service_batches(self):
        for i, r in enumerate(self.services):
            self.assertEqual((r["batch"], r["seq"]), (i // 30 + 1, i % 30 + 1))
            self.assertIsNone(r["day"])
            self.assertEqual(r["S"], r["reported_S"])
        summary, _ = field.audit(self.counts, self.tracks, self.services)
        self.assertEqual(summary["service_by_window"], dict(W1=23, W2=23, W3=22, W4=22))
        self.assertEqual([sum(r["S"] for r in self.services if r["window"] == w)
                          for w in field.WINDOWS], [1212, 1907, 1418, 4382])

    def test_checks_respond_to_changed_values(self):
        self.tracks[0].update(ahead=0, reported_W=0)
        self.services[0]["ordered_s"] += 1
        self.services[1]["reported_S"] += 1
        summary, issues = field.audit(self.counts, self.tracks, self.services)
        self.assertEqual(summary["checks"], dict(count_gap=15, exact_product=17, regular_spacing=58,
                                                 reported_W=1, reported_S=1))
        self.assertEqual([(r["source_sheet"], r["source_row"]) for r in issues if r["check"] == "reported_S"],
                         [(field.SERVICE, 3)])
        self.assertEqual(self.tracks[0]["W"], 55)

    def test_missing_is_never_zero(self):
        with (field.RAW / field.COUNT).open(encoding="utf-8-sig") as stream:
            rows = list(csv.reader(stream))
        self.assertEqual(rows[1][6], "0")
        rows[1][6] = ""
        with self.assertRaisesRegex(ValueError, "第 2 行 leaves 未填"):
            list(field._parse(field.COUNT, rows))

    def test_export_reproducible(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            with patch.multiple(field, ROOT=base, CLEAN=base/"clean", RESULTS=base/"results", RAW=base/"raw"):
                field.RAW.symlink_to(Path(field.__file__).resolve().parents[1] / "data/raw")
                field.export_field90()
                manifest = field.RESULTS / "import_manifest.json"
                before = manifest.read_bytes()
                field.export_field90()
                self.assertEqual(before, manifest.read_bytes())
                for entry in json.loads(before)["files"]:
                    self.assertEqual(sha256((base / entry["path"]).read_bytes()).hexdigest(), entry["sha256"])


if __name__ == "__main__":
    unittest.main()
