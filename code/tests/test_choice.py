import unittest

from models import choice
from observations import data as field


class ChoiceChecks(unittest.TestCase):
    def setUp(self):
        self.tables = field.load_field90()

    def test_candidates_and_ties(self):
        self.assertEqual(list(choice.targets(4, 10)), [4, 5, 6])
        self.assertEqual(list(choice.targets(17)), [17])
        self.assertEqual(list(choice.targets(6, 0)), [6])
        with self.assertRaises(ValueError):
            choice.targets(-1)
        candidates = choice.options(*self.tables, "W1", 6, max_minutes=10, beta=110 / 600)
        self.assertIsNone(candidates[0]["beta_star"])
        self.assertEqual(choice.choose(candidates[::-1])["delay_min"], 0)
        self.assertEqual(candidates[-1]["pickup_delta_s"], 490)

    def test_deadline_and_daywise_risk(self):
        candidates = choice.options(*self.tables, "W1", 6, deadline_s=45517)
        self.assertEqual(choice.choose(candidates)["target"], "12:35")
        self.assertEqual(candidates[5]["risk"], 1 / 3)
        self.assertLess(candidates[5]["wait_s"], 240)
        self.assertFalse(choice.options(*self.tables, "W1", 6, deadline_s=45516)[-1]["feasible"])
        empty = choice.holdout(*self.tables, "W1", 6, field.DAYS[0], 35, deadline_s=43200)
        self.assertEqual(empty["status"], "无可行时段")
        self.assertIsNone(empty["target"])

    def test_w1_pair_switch_and_deadline(self):
        def compare(h, beta=.1):
            rows = choice.options(*self.tables, "W1", 6, beta=beta, slope_scale=h / 55)
            early, late = rows[5], rows[7]
            self.assertAlmostEqual(late["net_s"] - early["net_s"], 4*h/3 - 600*beta)
            self.assertEqual(early["feasible"], 5*h + 52 <= 900)
            self.assertEqual(late["feasible"], 3*h + 52 <= 300)
            return rows

        early, late = compare(55)[5::2]
        self.assertEqual((early["latest_s"], late["latest_s"]), (45027, 45517))
        self.assertAlmostEqual(early["beta_star"], 330 / 1500)
        self.assertAlmostEqual(late["beta_star"], (22 / 3 * 55) / 2100)
        for h, beta, expected in ((44, .1, "12:25"), (45, .1, "12:25"), (55, .1, "12:35"),
                                  (55, 55/450, "12:25"), (248/3, .1, "12:35"), (83, .1, "12:25")):
            self.assertEqual(choice.choose(compare(h, beta))["target"], expected)
        with self.assertRaises(ValueError):
            compare(0)

    def test_holdout_no_leakage(self):
        counts, tracks, services = self.tables
        checks = [choice.holdout(*self.tables, "W1", 6, d, 35) for d in field.DAYS]
        self.assertEqual([c["target"] for c in checks], ["12:35", "12:25", "12:35"])
        self.assertEqual([c["queue_ok"] for c in checks], [1, 0, 1])
        self.assertTrue(all(c["tracked"] == 0 for c in checks))
        day = field.DAYS[0]
        altered = choice.holdout([dict(r, q_W1=50) if r["day"] == day else r for r in counts],
                                 [dict(r, W=1) if r["day"] == day else r for r in tracks],
                                 services, "W1", 6, day, 35)
        for key in ("target", "net_s", "outside"):
            self.assertEqual(altered[key], checks[0][key])
        self.assertEqual(altered["queue_ok"], 0)
