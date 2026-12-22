"""本地演示与已复算的结果表对照。"""
import csv
import json
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from threading import Thread

from demo.simulator import Handler, simulate
from observations import data


class DemoChecks(unittest.TestCase):
    def test_paper_settings(self):
        with (data.RESULTS / "group/policies.csv").open(encoding="utf-8-sig") as stream:
            rows = list(csv.DictReader(stream))
        for args, index in [({}, 5), ({"source": "peak", "minutes": 10}, 2),
                            ({"source": "peak", "mode": "capped", "minutes": 35}, 8)]:
            with self.subTest(setting=args):
                result = simulate(args)
                self.assertEqual(result["passes"], index == 5)
                self.assertEqual(result["window_minutes_day"], 360)
                self.assertEqual(result["gain_epsilon_s"], 1e-9)
                if not args:
                    self.assertAlmostEqual(result["policy"]["moved"] * result["reps"], 1949)
                    self.assertAlmostEqual(result["policy"]["positive_pct"], 100 * 1176 / 1949)
                self.assertEqual(len(result["slots"]), 18)
                self.assertAlmostEqual(sum(r["adjusted"] for r in result["slots"]), 1118)
                for name, expected in [("base", rows[0]), ("policy", rows[index])]:
                    for key in ("wait_s", "risk_pct", "risk_diff_pp", "moved_day", "backlog_day",
                                "private_net_s", "positive_pct", "worst_s"):
                        if expected[key]:
                            self.assertAlmostEqual(result[name][key], float(expected[key]))
                        else:
                            self.assertIsNone(result[name][key])

    def test_cost_and_zero_responses(self):
        nominal, high = simulate({}), simulate({"beta": .2})
        self.assertTrue(nominal["passes"])
        self.assertFalse(high["passes"])
        a, b = nominal["policy"], high["policy"]
        self.assertAlmostEqual(a["private_net_s"] - b["private_net_s"], 30)
        self.assertLess(b["positive_pct"], a["positive_pct"])
        self.assertEqual(a["risk_pct"], b["risk_pct"])
        for args in [{"p": 0}, {"minutes": 0}, {"mode": "concentrated", "minutes": 10}]:
            result = simulate(args)
            row = result["policy"]
            self.assertFalse(result["passes"])
            self.assertEqual(row["moved"], 0)
            self.assertIsNone(row["positive_pct"])
            self.assertIsNone(row["private_net_s"])
            self.assertEqual(row["risk_pct"], result["base"]["risk_pct"])

    def test_window_and_personal_deadline(self):
        full, w1 = simulate({})["policy"], simulate({"window": "W1"})["policy"]
        self.assertGreater(full["invited"], w1["invited"])
        self.assertEqual(full["demand"], w1["demand"])
        self.assertFalse(simulate({"scale": .9})["passes"])
        day = {"view": "choice"}
        pick = simulate(day)["best"]
        self.assertEqual(pick["target"], "12:35")
        self.assertAlmostEqual(pick["net_s"], 193 + 1/3)
        self.assertAlmostEqual(pick["pickup_delta_s"], 1696 + 2/3)
        self.assertEqual(simulate({**day, "minutes": 10})["best"]["target"], "12:10")
        self.assertEqual(simulate({**day, "beta": .3})["best"]["target"], "12:00")
        self.assertIsNone(simulate({**day, "deadline": "12:00"})["best"])

    def test_invalid_parameters(self):
        for payload in ([], {"view": None}, {"extra": 1}, {"window": "W5"}, {"scale": -1},
                        {"minutes": 4}, {"minutes": 10.5}, {"mode": []}, {"beta": float("nan")},
                        {"beta": True}, {"p": 20}, {"p": "0"}, {"view": "choice", "origin": "11:33"},
                        {"view": "choice", "deadline": "12:68"}, {"view": "choice", "window": "all"}):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                simulate(payload)

    def test_local_routes(self):
        class Quiet(Handler):
            def log_message(self, *args):
                pass

        with ThreadingHTTPServer(("127.0.0.1", 0), Quiet) as server:
            worker = Thread(target=server.serve_forever, args=(.05,))
            worker.start()
            try:
                for path, body, status in [("/", None, 200), ("/index.html", None, 200),
                                           ("/../observations/data.py", None, 404),
                                           ("/simulate", None, 404), ("/", "{}", 404),
                                           ("/simulate", "!", 400), ("/simulate", "x"*2049, 413),
                                           ("/simulate", '{"view":"choice"}', 200)]:
                    with self.subTest(path=path, status=status):
                        conn = HTTPConnection(*server.server_address, timeout=5)
                        try:
                            conn.request("GET" if body is None else "POST", path, body,
                                         {"Content-Type": "application/json"})
                            response = conn.getresponse()
                            self.assertEqual(response.status, status)
                            content = response.read()
                            if status == 200 and body is not None:
                                self.assertEqual(json.loads(content)["best"]["target"], "12:35")
                        finally:
                            conn.close()
            finally:
                server.shutdown()
                worker.join()
