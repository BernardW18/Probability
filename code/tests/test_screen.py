import unittest

from observations import data as field
from models import group, screen
from models.reference import GAIN_EPS_S


class ScreeningChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.counts, cls.tracks, _ = field.load_field90()

    def test_constraints_and_fallback(self):
        base = dict(moved_day=0, private_net_s=None)
        good = dict(moved_day=3, private_net_s=1, worst_s=12, risk_diff_pp=-1, risk_pct=40)
        for changed in (dict(worst_s=12.01), dict(private_net_s=0), dict(risk_diff_pp=0),
                        dict(private_net_s=2e-13), dict(private_net_s=GAIN_EPS_S)):
            self.assertIs(screen.select([base, good | changed]), base)
        self.assertTrue(screen.passes(good | dict(private_net_s=2*GAIN_EPS_S)))
        self.assertIs(screen.select([base, good, good | dict(risk_pct=41)]), good)
        fewer = good | dict(moved_day=2)
        self.assertIs(screen.select([base, good, fewer]), fewer)
        self.assertIs(screen.select([base, good], tolerance=0), base)

    def test_fixed_response_grids(self):
        self.assertEqual(screen.RATES, (.1, .2))
        for rate in screen.RATES:
            base, *candidates = screen.grid(rate)
            self.assertEqual(base, group.BASE)
            expected = [group.Policy("fixed", m, rate, src)
                        for src in [tuple(range(4, 9)), *((j,) for j in range(4, 9))]
                        for m in (5, 10, 15, 20)]
            expected.extend(group.Policy(mode, 35, rate)
                            for mode in ("capped", "spread", "concentrated"))
            self.assertCountEqual(candidates, expected)

    def test_held_day_cannot_change_training_or_selected_policy(self):
        day = field.DAYS[2]
        a, b, checks = screen.fold(self.counts, self.tracks, day, 3, 4)
        tracks = [dict(t, W=1, ahead=1) if t["day"] == day else t for t in self.tracks]
        counts = [dict(t, joins=t["joins"]+3) if t["day"] == day else t for t in self.counts]
        other, held, _ = screen.fold(counts, tracks, day, 3, 4)
        self.assertEqual(a, other)
        self.assertNotEqual(b[0]["demand"], held[0]["demand"])
        self.assertEqual(len(a), 56)
        self.assertEqual((a[0]["demand"], b[0]["demand"]), (753, 365))
        self.assertTrue(all(r["window_minutes_day"] == 360 for r in a + checks))

        def winners(rows):
            return [(r["scenario_p"], r["mode"], r["origins"], r["minutes"], r["p"])
                    for r in rows if r["selected"]]

        for rate in screen.RATES:
            training = [r for r in a if r["scenario_p"] == rate]
            self.assertEqual(len(training), 28)
            self.assertEqual(training[0]["mode"], "baseline")
            self.assertEqual({r["p"] for r in training[1:]}, {rate})
            self.assertEqual(winners(training), winners([screen.select(training)]))
            self.assertEqual(len(winners(training)), 1)
        self.assertEqual(winners(a), winners(b))
        self.assertEqual(winners(a), winners(held))
        for (p, q), threshold in screen.SCENARIOS:
            rows = [r for r in checks if (r["first_1200"], r["first_1205"], r["threshold_s"])
                    == (p, q, threshold)]
            self.assertEqual(winners(a), winners(rows))
            self.assertEqual([(r["p"], r["origins"], r["minutes"]) for r in rows if r["original"]],
                             [(.1, "12:00", 5), (.2, "12:00", 5)])
            self.assertEqual({r["track_n"] for r in rows}, {6})
            self.assertEqual(len({r["track_mae_s"] for r in rows}), 1)

    def test_one_factor_changes(self):
        rows = list(screen.sensitivity(self.counts, self.tracks, 3))
        short = [r for r in rows if r["origins"] == "12:00" and r["p"] == .2
                 and r["split"] == "equal" and r["scale"] == 1 and r["tolerance_s"] == 12]
        self.assertEqual({r["track_n"] for r in short}, {18})
        self.assertEqual({r["noon_n"] for r in short}, {3})
        self.assertEqual(len({r["moved_day"] for r in short}), 1)
        profiles = [r for r in short if r["beta"] == .1 and r["threshold_s"] == 240]
        self.assertEqual([(r["first_1200"], r["first_1205"]) for r in profiles], list(screen.PROFILES))
        self.assertEqual(len({r["private_net_s"] for r in profiles}), 3)
        cost = [r for r in short if r["first_1200"] == r["first_1205"] == .5 and r["threshold_s"] == 240]
        self.assertEqual({r["beta"] for r in cost}, {.05, .1, .2})
        self.assertEqual(len({r["risk_diff_pp"] for r in cost}), 1)
        self.assertTrue(all(abs(r["private_saving_s"] - 300*r["beta"] - r["private_net_s"])
                            < 1e-8 for r in short))
        self.assertTrue(all(r["mode"] == "capped" for r in rows if r["slope_scale"] != 1))
