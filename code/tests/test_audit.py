"""现场计时和人数守恒的回归与边界检查。原件只读，按需改动内存中的样本。"""
import csv
import tempfile
import unittest
from pathlib import Path

from observations import audit
from observations import data as field


class TestField90Audit(unittest.TestCase):
    def setUp(self):
        self.counts, self.tracks, _ = field.load_field90()
        self.tables, self.summary = audit.audit(self.counts, self.tracks)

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

    def test_snapshot_alignment(self):
        slots = self.tables["slot_balance"]
        self.assertEqual(len(slots), 108)
        self.assertEqual(self.summary["intervals_with_both_snapshots"], 102)
        self.assertEqual(self.summary["negative_balances"], 0)
        for label, missing, totals in (("格首", 18, [361, 377, 356]), ("格末", 1, [358, 373, 354])):
            for day, total in zip(field.DAYS, totals, strict=True):
                rows = [r for r in slots if r["alignment"] == label and r["day"] == day]
                self.assertEqual([r["slot"] for r in rows if r["N_plus_R"] is None], [missing])
                self.assertEqual(sum(r["N_plus_R"] for r in rows if r["slot"] != missing), total)
        for r in slots:
            flow = self.counts[r["flow_row"] - 2]
            self.assertEqual((r["day"], r["slot"], r["J"]), (flow["day"], flow["slot"], flow["joins"]))
            if r["N_plus_R"] is not None:
                n = r["flow_row"] - int(r["alignment"] == "格末")
                self.assertEqual((r["q_start_row"], r["q_end_row"]), (n, n + 1))
                self.assertEqual(r["N_plus_R"], r["Q_start"] + r["J"] - r["Q_end"])

    def test_export_preserves_empty_endpoints(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            audit.export_audit(out)
            self.assertEqual({p.name for p in out.iterdir()}, {"summary.json", "track_times.csv", "slot_balance.csv"})
            with (out / "slot_balance.csv").open(encoding="utf-8-sig", newline="") as stream:
                rows = list(csv.DictReader(stream))
            for r in rows:
                start = r["alignment"] == "格末" and r["slot"] == "1"
                end = r["alignment"] == "格首" and r["slot"] == "18"
                self.assertEqual([r[k] == "" for k in ("q_start_row", "Q_start", "q_end_row", "Q_end", "N_plus_R")],
                                 [start, start, end, end, start or end])


if __name__ == "__main__":
    unittest.main()
