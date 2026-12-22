import unittest

from observations import data as field
from models import window as model


class WindowChecks(unittest.TestCase):
    def setUp(self):
        self.counts, self.tracks, _ = field.load_field90()
        self.q, self.t = model.leave_one_out(self.counts, self.tracks)

    def test_coverage_and_fit(self):
        self.assertEqual((len(self.q), len(self.t)), (216, 18))
        self.assertEqual(sum(r["tracked"] == 0 for r in self.q), 198)
        self.assertEqual(sum(r["ahead"] == r["q"] for r in self.t), 17)
        self.assertEqual(sum(r["product_match"] for r in self.t), 18)
        for r in self.t:
            self.assertEqual(r["slope"], {"W1": 55, "W2": 80, "W3": 65, "W4": 200}[r["window"]])
        with self.assertRaises(ValueError):
            model.fit_window([dict(r, ahead=0) for r in self.tracks], "W2", field.DAYS)

    def test_holdout_inputs(self):
        day = field.DAYS[0]
        tracks = [dict(r, ahead=0, S=20, W=111) if r["day"] == day else r for r in self.tracks]
        counts = [dict(r, q_W1=77, joins=90) if r["day"] == day else r for r in self.counts]
        _, changed = model.leave_one_out(counts, tracks)
        for a, b in zip(self.t, changed, strict=True):
            if a["day"] == day:
                for key in ("slope", "mean_s", "advance_s", "q_advance"):
                    self.assertEqual(a[key], b[key])
                self.assertEqual(a["onsite_s"] != b["onsite_s"], a["window"] == "W1")

    def test_scores_and_strict_threshold(self):
        results = {r["group"]: r for r in model.scores(self.q, self.t)}
        total = results["all"]
        self.assertEqual(total["late"], 10)
        self.assertAlmostEqual(total["q_mae"], 118 / 216)
        self.assertAlmostEqual(total["onsite_mae_s"], 60 / 18)
        self.assertAlmostEqual(total["advance_mae_s"], 1017.5 / 18)
        self.assertEqual((total["mean_fp"], total["mean_fn"]), (5, 3))
        self.assertEqual((results["W2"]["advance_fn"], total["advance_fn"]), (1, 1))
        miss = next(r for r in self.t if r["track_row"] == 9)
        self.assertEqual((miss["advance_s"], miss["wait_s"]), (240, 320))
