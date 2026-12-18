"""计划第 3 节的手算例、事件独立复核及固定共用队稳态对照。"""
from random import Random
import unittest

from lunch_config import END, slot
from lunch_sim import budget, enumerate_counts, make_a1, mmc_check, run, validate_a1


SINGLE = {"W1": [(0, END)]}
BASE = {**{f"W{i}": [(0, END)] for i in range(1, 4)}, "W4": [(600, 3000)]}


class QueueTests(unittest.TestCase):
    def test_boundaries_and_empty_line(self):
        self.assertEqual([slot(t) for t in (0, 4799, 4800)], [1, 16, None])
        arrivals = [(i, t, 120, 0) for i, t in enumerate((0, 60, 300))]
        result = run(SINGLE, {}, arrivals, [60, 61, 120])
        self.assertEqual([e.start for e in result.events], [0, 120, 300])
        self.assertEqual([e.start - e.join for e in result.events], [0, 60, 0])
        self.assertEqual([q["W1"] for q in result.queues], [0, 1, 0])

    def test_opening_backlog_and_strict_threshold(self):
        result = run(SINGLE, {"W1": (120, [180])}, [(1, 60, 30, 0)], [0, 90, 120])
        e, = result.events
        self.assertEqual(e.start, 300)
        self.assertEqual(e.start - e.join, 240)
        self.assertFalse(e.start - e.join > 240)
        self.assertEqual([q["W1"] for q in result.queues], [1, 2, 1])

    def test_stop_admission_then_drain(self):
        schedule = {"W1": [(0, 300)], "W2": [(300, END)]}
        customers = [(1, 180, 180, .1), (2, 240, 60, .3), (3, 300, 20, .2)]
        result = run(schedule, {}, customers, [300, 360])
        self.assertEqual([e.window for e in result.events], ["W1", "W1", "W2"])
        self.assertEqual(result.last["W1"], 420)
        self.assertEqual([q["W1"] for q in result.queues], [1, 0])
        self.assertEqual(result.extra, 120)

    def test_crossing_end_excludes_new_join(self):
        initial = {"W1": (END + 240, [])}
        e, = run(SINGLE, initial, [(1, END - 60, 120, 0), (2, END, 10, 0)]).events
        self.assertEqual((e.start, e.end), (END + 240, END + 360))
        self.assertEqual(e.start - e.join, 300)
        self.assertEqual(max(e.start - e.join - 240, 0), 60)

    def test_drain_overlaps_reopening_and_end(self):
        schedule = {"W1": [(0, 300), (400, 500), (700, 4700)]}
        result = run(schedule, {}, [(1, 200, 4700, 0)])
        self.assertEqual(result.overtime["W1"], [(300, 400), (500, 700),
                                                (4700, 4800), (4800, 4900)])
        self.assertEqual((result.drain, result.after_end, result.extra), (400, 100, 500))

    def test_identical_pair_and_busy_server(self):
        rng = Random(23)
        people = [(i, i * 15, rng.uniform(20, 90), rng.random()) for i in range(320)]
        initial = {"W1": (20, [65]), "W2": (40, []), "W3": (0, [])}
        result = run(BASE, initial, people)
        self.assertEqual(result.events[0].window, "W3")
        self.assertEqual(result, run(BASE, initial, people))
        self.assertEqual(len(result.events), len(people))
        for t, queues in zip(range(0, END + 1, 300), result.queues):
            for w, size in queues.items():
                old = int(w == "W1" and t < 20)
                self.assertEqual(size, old + sum(e.window == w and e.join < t < e.start
                                                  for e in result.events))

    def test_new_window_calls_existing_line_first(self):
        schedule = {**SINGLE, "W2": [(300, END)]}
        people = [("甲", 240, 180, .7), ("乙", 360, 30, .2)]
        result = run(schedule, {"W1": (600, [])}, people, [299, 300, 361], pooled=True)
        self.assertEqual([e.start for e in result.events], [300, 480])
        self.assertEqual(result.queues, [{"pool": 1}, {"pool": 0}, {"pool": 1}])

    def test_no_implicit_open_or_balking(self):
        with self.assertRaisesRegex(ValueError, "没有开放窗口"):
            run({"W1": [(1, END)]}, {}, [(0, 0, 1, 0)])
        with self.assertRaisesRegex(ValueError, "编号重复"):
            run(SINGLE, {}, [(0, 0, 1, 0), (0, 10, 1, 0)])

    def test_erlang_c_long_run_only(self):
        result = mmc_check()
        self.assertAlmostEqual(result["p_wait"], result["theory_p_wait"], delta=.015)
        self.assertAlmostEqual(result["mean_sec"], result["theory_mean_sec"], delta=2)


class ShiftTests(unittest.TestCase):
    def test_exact_budget_and_whole_shift(self):
        plan = make_a1(BASE, max_staff=4)
        self.assertEqual(plan["W4"], [(0, 3000)])
        self.assertEqual(plan["W3"], [(0, 4200)])
        self.assertEqual([budget(x) / 60 for x in (BASE, plan)], [280, 280])
        other = make_a1(BASE, remove=("W4", 2400, 3000), max_staff=4)
        self.assertEqual(other["W4"], [(0, 2400)])
        partial = make_a1(BASE, add=("W4", 133, 600), remove=("W3", 4333, END),
                          max_staff=4)
        self.assertEqual(budget(partial), budget(BASE))

    def test_reject_invalid_candidates(self):
        with self.assertRaisesRegex(ValueError, "不等工时"):
            validate_a1(BASE, {**BASE, "W4": [(0, 3600)]}, max_staff=4)
        for options, reason in [
            (dict(max_staff=3), "人手上限"),
            (dict(max_change=0), "幅度超限"),
            (dict(transferable=False), "交接"),
            (dict(available=BASE), "不可用"),
            (dict(min_open=3200), "最短"),
            (dict(add=("W2", 0, 600)), "已经开放"),
            (dict(remove=("W4", 4200, END)), "未全程开放"),
        ]:
            with self.subTest(options=options), self.assertRaisesRegex(ValueError, reason):
                make_a1(BASE, **{"max_staff": 4, **options})

    def test_count_only_enumeration(self):
        for args, count in [((), 248), ((3,), 81), ((3, 4), 37)]:
            plans = enumerate_counts(*args)
            self.assertEqual(len(set(plans)), count)
            for plan in plans:
                self.assertEqual(sum(plan), 28)
                self.assertTrue(all(abs(a - b) <= 1 for a, b in zip(plan, plan[1:])))


if __name__ == "__main__":
    unittest.main(verbosity=2)
