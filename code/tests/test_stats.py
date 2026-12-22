"""现场统计的手算值、分母、时间边界与复现检查。只在临时目录内写测试输出。"""
import csv
import tempfile
import unittest
from pathlib import Path

from observations import data as field
from observations import stats


class TestField90Stats(unittest.TestCase):
    def setUp(self):
        self.counts, self.tracks, self.services = field.load_field90()
        self.tables, self.summary = stats.analyze(self.counts, self.tracks, self.services)

    def test_daily_and_combined_peaks(self):
        daily = self.tables["daily"]
        self.assertEqual([(r["joins"], r["join_peak"], r["peak_starts"]) for r in daily],
                         [(369, 39, "11:55"), (384, 40, "11:55"), (365, 36, "12:05"), (1118, 113, "11:55")])
        slots = self.tables["slots"]
        self.assertEqual([r["slot"] for r in slots], list(range(1, 19)))
        self.assertEqual((slots[5]["joins"], slots[5]["count_rows"]), (39+40+34, "7 25 43"))
        self.assertEqual((slots[7]["q_total"], slots[7]["count_rows"]), ((37+42+35)/3, "9 27 45"))
        self.assertEqual(len(self.tables["daily_slots"]), 54)
        for table in (slots, self.tables["daily_slots"]):
            self.assertAlmostEqual(sum(r["join_weight"] for r in table), 1)
            for r in table:
                self.assertAlmostEqual(sum(r["q_"+w] for w in field.WINDOWS), r["q_total"])
                self.assertAlmostEqual(r["join_weight"], r["joins"]/1118)
                self.assertEqual(sum(r["track_"+w] for w in field.WINDOWS), r["track_n"])

    def test_queue_level_ties_and_recovery(self):
        rows = self.tables["queues"]
        self.assertEqual(len(rows), 20)
        self.assertEqual([r["q_peak"] for r in rows if r["window"] == "total"], [37, 42, 35, 38])
        pooled = [r for r in rows if r["day"] == stats.ALL]
        self.assertEqual([r["q_peak"] for r in pooled], [11, 31/3, 9, 23/3, 38])
        self.assertEqual([r["peak_slots"] for r in pooled], ["8", "8", "7 8", "7 8", "8"])
        self.assertEqual([r["half_lag_min"] for r in pooled], [15, 20, 20, 20, 20])
        for r in pooled:
            key = "q_"+r["window"]
            self.assertAlmostEqual(r["q_mean"], sum(c[key] for c in self.counts)/54)
        # 观察窗内未降至半峰时保留缺测，不能默认最后一格为退峰。
        slots = self.tables["slots"]
        slots[-1]["q_W1"] = 11
        last = next(stats.queue_stats(stats.ALL, slots))
        self.assertEqual(last["peak_slots"], "8 18")
        self.assertIsNone(last["half_lag_min"])

    def test_tracking_coverage_and_strict_threshold(self):
        missing = [2, 3, 5, 6, 8, 9, 11, 12, 14, 15, 17, 18]
        self.assertEqual(self.summary["slots_without_tracks"], missing)
        self.assertEqual(self.summary["joins_in_untracked_slots"], 754)
        for r in self.tables["slots"]:
            self.assertEqual(r["track_n"], 0 if r["slot"] in missing else 3)
            self.assertEqual(r["W_gt240"] is None, r["slot"] in missing)
            self.assertEqual(r["T_mean_s"] is None, r["slot"] in missing)
        groups = self.tables["tracking"]
        self.assertEqual([r["track_n"] for r in groups if r["group"] == "window"], [5, 4, 6, 3])
        self.assertEqual([(r["value"], r["track_W4"]) for r in groups if r["group"] == "target"
                          and r["track_W4"]], [("12:30", 3)])
        self.assertEqual((groups[0]["W_gt240"], groups[0]["T_gt240"], groups[0]["crossings"]), (10, 11, 1))
        for r in groups:
            self.assertAlmostEqual(r["T_mean_s"], r["W_mean_s"]+r["S_mean_s"])
            self.assertEqual(r["T_gt240"], r["W_gt240"]+r["crossings"])
        self.assertEqual(self.tables["slots"][15]["T_gt240"], 0)  # 跟踪表第 19 行恰好 240 秒

    def test_actual_join_uses_left_closed_intervals(self):
        self.assertEqual(stats.slot_of(field.START), 1)
        self.assertEqual(stats.slot_of(field.END-1), 18)
        for t in (field.START-1, field.END):
            with self.assertRaises(ValueError):
                stats.slot_of(t)
        self.tracks[0]["joined_s"] = field.START+field.STEP
        slots = list(stats.slot_stats(self.counts, self.tracks, 1118))
        self.assertEqual((slots[0]["track_rows"], slots[1]["track_rows"]), ("8 14", "2"))

    def test_distribution_and_population_variance(self):
        rows = self.tables["service"]
        self.assertEqual([r["n"] for r in rows], [23, 23, 22, 22])
        self.assertEqual([round(r["mean_s"], 2) for r in rows], [52.70, 82.91, 64.45, 199.18])
        self.assertEqual([rows[0][k] for k in ("p25_s", "p50_s", "p75_s")], [48, 52, 57.5])
        self.assertAlmostEqual(rows[0]["var_s2"], 64554/23-(1212/23)**2)
        for r in rows:
            freq = [f for f in self.tables["service_distribution"] if f["window"] == r["window"]]
            self.assertEqual(freq[-1]["cdf"], 1)
            self.assertEqual(sum(f["count"] for f in freq), r["n"])
            self.assertEqual(sum(f["count"]*f["S_s"] for f in freq), r["sum_s"])
        var = self.summary["service"]
        self.assertAlmostEqual(var["variance_s2"], sum((r["S"]-99.1)**2 for r in self.services)/90)
        self.assertAlmostEqual(var["variance_s2"], var["within_s2"]+var["between_s2"])
        self.assertAlmostEqual(var["within_s2"], 110.99358805445762)

    def test_reproducible_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            out, figs = Path(tmp)/"stats", Path(tmp)/"figures"
            stats.export_stats(out, figs)
            before = {p: p.read_bytes() for p in (*out.iterdir(), *figs.iterdir())}
            stats.export_stats(out, figs)
            self.assertEqual(before, {p: p.read_bytes() for p in (*out.iterdir(), *figs.iterdir())})
            self.assertEqual({p.stem for p in figs.iterdir()}, {"congestion", "queues", "service", "tracking"})
            with (out/"slots.csv").open(encoding="utf-8-sig", newline="") as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(rows[0]["W_gt240"], "0")
            self.assertEqual(rows[1]["W_gt240"], "")


if __name__ == "__main__":
    unittest.main()
