"""阶段 4。手算事件、逐人轨迹、守恒和重放检查。"""
import unittest
from collections import Counter
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

import field90_sim as sim
from field90_sim import START, END, DAYS, WINDOWS, STEP, Person, DayInput, Scenario


def new(i, offset=0, front=10, prep=0, handoff=5, window="W1", delay=0):
    return Person(i, "new", DAYS[0], window, START+offset, offset//STEP+1, front, prep, handoff, delay)


class TestEvents(unittest.TestCase):
    def test_ties_priority_no_preemption_and_next_join(self):
        # 1 号点单后需 5 秒制作，此时 2 号已接单。3 号与 2 号完成前段同秒到达。
        d = DayInput((new(3, 20), new(2), new(1, prep=5)))
        a, b, c = sim.simulate_day(d)
        self.assertEqual((a.B, b.B, a.R, a.C, b.C, c.B),
                         tuple(START+t for t in (0, 10, 15, 20, 25, 30)))
        self.assertTrue(a.handoff_conflict and b.handoff_conflict)
        self.assertFalse(c.order_conflict)
        self.assertEqual(sim.snapshots((a, b, c), [START+t for t in (0, 1, 10, 11, 20, 21, 30, 31)])["W1"],
                         [0, 1, 1, 0, 0, 1, 1, 0])
        self.assertEqual(sim.next_joiners((c, b, a), [START, START+1, START+20]), [a, c, c])
        decisions = []

        def record(w, t, previous):
            decisions.append((w, t-START, previous))
            return sim.prefer_ready(w, t, previous)

        self.assertEqual(sim.simulate_day(d, record), (a, b, c))
        self.assertEqual(decisions, [("W1", 20, "order"), ("W1", 25, "handoff")])
        with self.assertRaises(ValueError):
            sim.simulate_day(d, lambda *args: "idle")

    def test_presence_and_ready(self):
        a, b = sim.simulate_day(DayInput((new(1, delay=45), new(2, prep=12))))
        self.assertEqual((a.C, b.C), (a.P, b.R))
        self.assertLess(b.H, a.C)
        self.assertLess(a.R, a.P)
        self.assertLess(b.P, b.R)

    def test_overlapping_autonomous_work(self):
        d = DayInput((new(1, prep=40), new(2, prep=25)))
        a, b = sim.simulate_day(d)
        self.assertTrue(a.M <= b.B < b.M < b.R < a.R)
        self.assertEqual(b.H, a.C)
        a, b = sim.simulate_day(replace(d, prep_limit=1))
        self.assertEqual((b.M, b.C), (a.R, a.R+25))

    def test_strict_threshold(self):
        d = DayInput((new(1, front=235), new(2), new(3, window="W2", front=236), new(4, window="W2")))
        a, b, c, z = sim.simulate_day(d)
        self.assertEqual((a.T, b.W, c.T, z.W), (240, 240, 241, 241))
        r = dict(source_row=2, day=DAYS[0], target="11:30", target_s=START,
                 window="W1", joined="11:30", W=240, T=240)
        rows, summary = sim._targets([r], {2: [a, b, c, z]})
        self.assertEqual((rows[0]["T_sim_gt240"], rows[0]["W_sim_gt240"]), (.75, .25))
        self.assertEqual((summary["T"]["obs_gt240_rate"], summary["W"]["obs_gt240_rate"]), (0, 0))

    def test_opening_orders_and_tail(self):
        q = replace(new(-1), source="opening_q", A=None, slot=None)
        r = replace(q, id=-2, source="residual", front=0)
        d = DayInput((q, r, new(1, END-START-4, prep=30), new(2, END-START-2)))
        old, opening, a, b = sim.simulate_day(d)
        self.assertIsNone(old.B)
        self.assertIsNone(old.S)
        self.assertIsNone(opening.W)
        self.assertEqual((old.C, opening.B, b.B, a.H), (START, START+5, END+6, END+41))
        self.assertEqual(sim.snapshots((old, opening, a, b), [START, END])["total"], [1, 1])
        row = sim.labor((old, opening, a, b))["W1"]
        self.assertEqual((row["joins"], row["starts"], row["handed"]), (2, 3, 4))
        self.assertEqual((row["q_end"], row["pending_end"], row["handed_by_end"]), (1, 1, 2))
        self.assertEqual((row["busy_s"], row["after_busy_s"], row["after_span_s"]), (24, 26, 41))
        d = DayInput((new(1, END-START-15), new(2, END-START-1)))
        row = sim.labor(sim.simulate_day(d))["W1"]
        self.assertEqual((row["handed_by_end"], row["starts_before_end"], row["q_end"]), (1, 1, 1))


class TestField(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = sim.field.load_field90()
        cls.base = sim.calibrate(*cls.raw)

    def test_inputs_and_replay(self):
        self.assertEqual([v["manual_s"] for v in self.base.calibration.values()], [32, 36, 39, 54])
        self.assertAlmostEqual(self.base.calibration["W1"]["raw_manual_s"], 7200/(17+729*.30-12))
        day = DAYS[0]
        a = sim.generate_day(self.base, day, 10)
        self.assertEqual(a, sim.generate_day(self.base, day, 10))
        self.assertNotEqual(a, sim.generate_day(self.base, day, 11))
        self.assertEqual(sim.simulate_day(a), sim.simulate_day(a))
        self.assertEqual(a.end_alignment(), sim.generate_day(self.base, day, 10, alignment="end"))
        self.assertEqual(len(a.people)-len(a.end_alignment().people), 8)
        pool = {r["source_row"]: r for r in self.raw[2]}
        for p in a.people:
            self.assertEqual(pool[p.service_row]["window"], p.window)
            self.assertEqual(p.front + p.handoff + p.prep, pool[p.service_row]["S"])
        for arrival in ("early", "late", "even"):
            sc = Scenario(arrival=arrival, manual_scale=1.1, prep_scale=.5, opening_residual=(1, 1, 0, 0))
            b = sim.generate_day(self.base, day, 10, sc)
            self.assertEqual(len(b.people), len(a.people)+2)
            for p, q in zip(a.people, b.people):
                self.assertEqual((p.id, p.window, p.service_row, round(.5*p.prep)),
                                 (q.id, q.window, q.service_row, q.prep))
                self.assertGreater(q.front+q.handoff, p.front+p.handoff)
                if q.A is not None:
                    self.assertEqual((q.A-START)//STEP+1, p.slot)
        b = sim.generate_day(self.base, day, 10, Scenario(shares=(0, 0, 1, 0)))
        self.assertEqual({p.window for p in b.people if p.A is not None}, {"W3"})
        with self.assertRaises(ValueError):
            Scenario(shares=(.1, .1, .1, .1))

    def test_four_workers_and_population(self):
        for day in DAYS:
            for sc in (Scenario(), Scenario(prep_limit=2, opening_residual=(0, 1, 2, 1), pickup_delay=60)):
                d = sim.generate_day(self.base, day, 1234, sc)
                lines = sim.simulate_day(d)
                self.assertEqual(Counter(x.person for x in lines), Counter(d.people))
                self.assertEqual(len({x.person.id for x in lines}), len(lines))
                Q = sim.snapshots(lines, range(START, END+1, STEP))
                state = sim.labor(lines)
                self.assertEqual(sum(r["opening_pending"] for r in state.values()), sum(sc.opening_residual))
                for row in self.base.rows[day]:
                    self.assertEqual(sum(x.person.slot == row["slot"] for x in lines), row["joins"])
                for x in lines:
                    self.assertGreaterEqual(x.C, max(x.R, x.P))
                    self.assertEqual(x.R-x.M, x.person.prep)
                    self.assertEqual(x.H-x.C, x.person.handoff)
                    self.assertFalse(x.order_conflict)
                    if x.B is not None:
                        self.assertEqual(x.F-x.B, x.person.front)
                        self.assertGreaterEqual(x.M, x.F)
                    if x.person.A is not None:
                        self.assertEqual(x.T, x.W+x.S)
                        self.assertGreaterEqual(x.W, 0)
                for w, row in state.items():
                    self.assertEqual(Q[w][0], self.base.rows[day][0]["q_"+w])
                    self.assertEqual(Q[w][-1], row["q_end"])
                    group = [x for x in lines if x.person.window == w]
                    for j, a in enumerate(range(START, END, STEP)):
                        joined = sum(x.person.slot == j+1 for x in group)
                        starts = sum(x.B is not None and a <= x.B < a+STEP for x in group)
                        self.assertEqual(Q[w][j] + joined - starts, Q[w][j+1])
                    self.assertEqual(row["opening_pending"]+row["starts"], row["handed"])
                    self.assertEqual(row["handed"], row["joins"]+row["opening_q"]+row["opening_pending"])
                    self.assertEqual(row["busy_s"]+row["idle_s"], END-START)
                    self.assertEqual(row["busy_s"]+row["after_busy_s"],
                                     sum(x.person.front+x.person.handoff for x in group))
                # 同时刻先结束再开始。按窗口独立检查，再核对四人合计。
                events = []
                for x in lines:
                    for a, b in ((x.B, x.F), (x.C, x.H)):
                        if a is not None:
                            events.extend([(a, 1, x.person.window), (b, -1, x.person.window)])
                active = Counter()
                for _, change, w in sorted(events):
                    active[w] += change
                    self.assertIn(active[w], (0, 1))
                    self.assertLessEqual(sum(active.values()), 4)
                self.assertEqual(sum(active.values()), 0)

    def test_outputs(self):
        tables, meta = sim.diagnose(*self.raw, groups=3)
        self.assertEqual(len(tables["example"]), 1118+6)
        self.assertEqual(len(tables["targets"]), 18)
        self.assertEqual(sum(r["sim_n"] for r in tables["service"]), 1118*3)
        self.assertEqual(len(tables["balances"]), 3*3*4)
        self.assertEqual(len(tables["snapshots"]), 2*4*5*18)
        self.assertEqual(len(tables["queue_errors"]), 2*4*5)
        self.assertAlmostEqual(meta["target_summary"]["W"]["obs_mean_s"], 5995/18)
        for r in tables["snapshots"]:
            self.assertEqual(r["scored"], int(r["slot"] > 1))
            if not r["scored"]:
                self.assertAlmostEqual(r["bias"], 0)
        for row in tables["queue_errors"]:
            errors = [abs(r["bias"]) for r in tables["snapshots"] if r["scored"]
                      and all(row[k] == r[k] for k in ("day", "window", "alignment"))]
            self.assertAlmostEqual(row["mae"], sum(errors)/17)
            if row["day"] == sim.ALL and row["window"] == "total":
                self.assertEqual((row["obs_peak"], row["obs_last_peak_slot"], row["obs_half_slot"]), (38, 8, 12))
        with TemporaryDirectory() as tmp:
            folders = [Path(tmp)/name for name in ("a", "b")]
            for folder in folders:
                sim.export_baseline(folder, folder, groups=3)
            self.assertEqual(*[{p.name: p.read_bytes() for p in folder.iterdir()} for folder in folders])


if __name__ == "__main__":
    unittest.main()
