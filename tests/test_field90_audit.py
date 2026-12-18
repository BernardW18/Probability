"""阶段 2 回归与边界检查。原件只读，按需改动内存中的样本。"""
import csv
import tempfile
import unittest
from pathlib import Path

import field90_audit as audit
import field90_data as field


class TestField90Audit(unittest.TestCase):
    def setUp(self):
        self.counts, self.tracks, self.services = field.load_field90()
        self.tables, self.summary = audit.audit(self.counts, self.tracks, self.services)

    def test_same_person_and_strict_threshold(self):
        for k, total, middle, above in (("W", 5995, 355, 10), ("S", 1580, 65, 0), ("T", 7575, 427.5, 11)):
            self.assertEqual(self.summary["tracks"][k], dict(n=18, sum_s=total, mean_s=total/18,
                                                             median_s=middle, gt240=above))
        times = {r["track_row"]: r for r in self.tables["track_times"]}
        self.assertEqual(self.summary["crossing_track_rows"], [3])
        self.assertEqual([times[3][k] for k in "WST"], [195, 65, 260])
        self.assertEqual([times[19][k] for k in "WST"], [160, 80, 240])
        self.assertFalse(times[19]["T_gt240"])
        self.assertEqual(set(self.summary["zero_residuals"].values()), {18})
        self.tracks[2]["ahead"] -= 1
        self.assertEqual(list(audit.track_times(self.tracks))[2]["W_minus_product"], 55)

    def test_adjacent_is_within_window_and_day_or_batch(self):
        stats = self.summary["adjacent_observations"]
        self.assertEqual([stats[s]["n"] for s in (field.TRACK, field.SERVICE)], [6, 78])
        self.assertTrue(all(r["B2_minus_H1"] >= 0 for r in self.tables["adjacent_observations"]))
        self.assertEqual(stats[field.SERVICE]["distinct_B_gaps_s"], [720])
        self.assertEqual([(r["first_B"], r["distinct_gaps_s"], r["n_gaps"])
                          for r in self.summary["service_spacing"]], [("11:31:00", [180], 29)]*3)
        self.services[0]["picked_up_s"] = self.services[4]["ordered_s"] + 1
        changed = list(audit.adjacent(self.services[::-1], "batch"))
        self.assertEqual([(r["row_1"], r["row_2"]) for r in changed if r["B2_minus_H1"] < 0], [(2, 6)])

    def test_conditional_overlap(self):
        matrix = [[r[f"batch_{i}"] for i in (1, 2, 3)] for r in self.tables["overlap_matrix"]]
        self.assertEqual(matrix, [[4, 1, 2], [2, 0, 0], [2, 0, 1]])
        self.assertEqual(self.summary["conditional_overlap_counts"], [5, 4, 4, 3, 4, 4])
        pairs = self.tables["overlap_pairs"]
        for order in self.tables["conditional_matches"]:
            self.assertEqual(order["overlap_pairs"], sum(order[p["day"]] == p["batch"] for p in pairs))
        self.assertEqual([(p["track_row"], p["service_row"], p["overlap_s"]) for p in pairs[:1]], [(2, 2, 37)])
        self.tracks[0]["ordered_s"] = self.services[0]["picked_up_s"]
        _, changed, _ = audit.cross_tables(self.tracks, self.services)
        self.assertEqual(changed, pairs[1:])  # 端点相接不计交叠

    def test_snapshot_alignment(self):
        slots = self.tables["slot_balance"]
        self.assertEqual(len(slots), 108)
        for label, missing, totals in (("格首", 18, [361, 377, 356]), ("格末", 1, [358, 373, 354])):
            for day, total in zip(field.DAYS, totals, strict=True):
                rows = [r for r in slots if r["alignment"] == label and r["day"] == day]
                self.assertEqual([r["slot"] for r in rows if r["N_plus_R"] is None], [missing])
                self.assertEqual(sum(r["N_plus_R"] for r in rows if r["slot"] != missing), total)
        rows = self.tables["aligned_balance"]
        self.assertEqual([r["N_plus_R"] for r in rows if r["from_slot"] == 4], [267, 255, 279, 268, 257, 250])
        self.assertEqual([r["N_min_if_day_cap"] for r in rows[:4]], [348, 254, 345, 242])
        self.assertEqual([r["N_min_if_interval_cap"] for r in rows[:4]], [348, 256, 345, 244])
        invalid = audit.balance(self.counts[0], self.counts[4], self.counts[:1], 13)
        self.assertLess(invalid["N_plus_R"], 0)
        self.assertIsNone(invalid["N_max"])

    def test_bounds_depend_on_counts_and_empirical_support(self):
        bounds = self.tables["bounds"]
        self.assertEqual([(r["J5_12"], r["L"], r["serial_U"]) for r in bounds],
                         [(240, 226, 187), (252, 231, 187), (237, 217, 187)])
        self.assertEqual([(r["min_S"], r["serial_N_max"]) for r in self.tables["serial_capacity"][:4]],
                         [(44, 69), (68, 45), (55, 55), (168, 18)])
        self.counts[3]["joins"] += 3  # 第 4 格未必完整覆盖
        self.counts[4]["joins"] += 1
        self.services[0]["S"] = 30
        _, _, changed, _ = audit.queue_tables(self.counts, self.services)
        self.assertEqual([r["L"] for r in changed], [227, 231, 217])
        self.assertEqual([r["serial_U"] for r in changed], [219]*3)

    def test_export_reproduces_and_preserves_empty_endpoints(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            audit.export_audit(out)
            before = {p.name: p.read_bytes() for p in out.iterdir()}
            audit.export_audit(out)
            self.assertEqual(before, {p.name: p.read_bytes() for p in out.iterdir()})
            with (out / "slot_balance.csv").open(encoding="utf-8-sig", newline="") as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(sum(r["N_plus_R"] == "" for r in rows), 6)
            self.assertEqual(rows[0]["D_interval"], "0")


if __name__ == "__main__":
    unittest.main()
