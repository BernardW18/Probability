import unittest

from observations import data as field
from models import screen


class ScreeningChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.counts, cls.tracks, _ = field.load_field90()

    def test_constraints_and_fallback(self):
        base = dict(moved_day=0, private_net_s=None)
        good = dict(moved_day=3, private_net_s=1, worst_s=12, risk_diff_pp=-1, risk_pct=40)
        for changed in (dict(worst_s=12.01), dict(private_net_s=0), dict(risk_diff_pp=0)):
            self.assertIs(screen.select([base, good | changed]), base)
        self.assertIs(screen.select([base, good, good | dict(risk_pct=41)]), good)
        self.assertIs(screen.select([base, good], tolerance=0), base)

    def test_held_day_cannot_change_training_or_selected_policy(self):
        day = field.DAYS[2]
        a, b = screen.fold(self.counts, self.tracks, day, 3, 4)
        tracks = [dict(t, W=1, ahead=1) if t["day"] == day else t for t in self.tracks]
        other, _ = screen.fold(self.counts, tracks, day, 3, 4)
        self.assertEqual(a, other)
        self.assertEqual(len(a), 17)
        self.assertEqual((a[0]["demand"], b[0]["demand"]), (753, 365))
        self.assertTrue(all(r["window_minutes_day"] == 360 for r in a + b))
        for key in ("mode", "origins", "minutes", "p"):
            self.assertEqual([r[key] for r in a if r["selected"]],
                             [r[key] for r in b if r["selected"]])

    def test_one_factor_changes(self):
        rows = list(screen.sensitivity(self.counts, self.tracks, 3))
        short = [r for r in rows if r["origins"] == "12:00" and r["p"] == .2
                 and r["split"] == "equal" and r["scale"] == 1 and r["tolerance_s"] == 12]
        self.assertEqual({r["beta"] for r in short}, {.05, .1, .2})
        self.assertEqual(len({r["risk_diff_pp"] for r in short}), 1)
        self.assertTrue(all(abs(r["private_saving_s"] - 300*r["beta"] - r["private_net_s"])
                            < 1e-8 for r in short))
        self.assertTrue(all(r["mode"] == "capped" for r in rows if r["slope_scale"] != 1))
