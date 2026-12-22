import unittest

import numpy as np

from observations import data as field
from models import reference as ref


class TestReference(unittest.TestCase):
    def test_positive_net_at_break_even(self):
        # 2000.3 入队等 60 秒，晚到 600 秒恰好立即点单。理论净收益为零。
        a = np.array([2000.3])
        opp = np.array([2060.3, 2600.3])
        w0, _, _ = ref.fifo(a, 0, opp)
        w1, times, used = ref.fifo(a + ref.DELAY, 0, opp)
        for before in (w0, ref.stayed_wait(a, times, used, opp)):
            net = before - w1 - ref.BETA * ref.DELAY
            self.assertGreater(net[0], 0)  # 直接与零比较会误判。
            self.assertFalse(ref.positive_net(net[0]))
        eps = ref.GAIN_EPS_S
        np.testing.assert_array_equal(
            ref.positive_net(np.array([-eps, 0., eps/2, eps, np.nextafter(eps, np.inf), 1.])),
            [False, False, False, False, True, True])

    def test_fifo_order_initial_idle_and_exhaustion(self):
        a = np.array([15., 3., 4.])
        w, _, _ = ref.fifo(a, 1, np.array([1., 2., 6., 7., 16.]))
        np.testing.assert_array_equal(w, [1, 3, 3])
        with self.assertRaises(ValueError):
            ref.fifo(a, 1, np.array([3., 5., 6.]))

    def test_private_gain_holds_all_other_arrivals_fixed(self):
        a = np.array([2., 4., 8., 11., 18., 31.])
        opp = np.arange(1., 100., 3.)
        movers = [0, 2, 3, 5]
        adjusted = a.copy()
        adjusted[movers] += 10
        for initial in (0, 2):
            _, times, used = ref.fifo(adjusted, initial, opp)
            result = ref.stayed_wait(a[movers], times, used, opp)
            for i, actual in zip(movers, result):
                only_one = adjusted.copy()
                only_one[i] = a[i]
                self.assertEqual(actual, ref.fifo(only_one, initial, opp)[0][i])

    def test_reference_and_snapshot_counterexample(self):
        (base, alt), checks = ref.compare(*field.load_field90()[:2])
        self.assertAlmostEqual(base["mean_wait_s"], 267.585125, places=6)
        self.assertAlmostEqual(alt["mean_wait_s"], 225.011954, places=6)
        self.assertAlmostEqual(base["risk_pct"] - alt["risk_pct"], 10.947563, places=6)
        self.assertAlmostEqual(alt["group_saving_s"], 105.059408, places=6)
        self.assertAlmostEqual(alt["private_saving_s"], 17.474137, places=6)
        self.assertAlmostEqual(alt["moved_per_day"] * len(field.DAYS) * ref.REPS, 82204)
        self.assertAlmostEqual(alt["group_positive_pct"], 100 * 62982/82204)
        self.assertAlmostEqual(alt["private_positive_pct"], 100 * 23414/82204)
        self.assertAlmostEqual(alt["tail_delta_s"], 24.667730, places=6)
        self.assertAlmostEqual(checks["queue_mae"], 8.413235, places=6)
        self.assertAlmostEqual(checks["tagged_mae_s"], 198.849814, places=6)
        self.assertEqual(len(checks["contradictions"]), 4)
        self.assertIn(dict(day="第1天", track_row=4, snapshot_row=10, clock="12:10",
                           later_joins=35, minimum=36, observed=30), checks["contradictions"])
