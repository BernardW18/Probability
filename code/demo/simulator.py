"""本地演示。由 code/run_field90.py --demo 启动，仅读原始表，不保存试算。"""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from models import choice, group, screen
from models.reference import GAIN_EPS_S
from observations import data

PAGE = Path(__file__).with_name("index.html")
SOURCES = {"noon": (6,), "peak": tuple(choice.SOURCES)}
ORIGINS = {choice.clock(j): j for j in choice.SOURCES}
DEFAULTS = {
    "group": dict(window="all", source="noon", mode="fixed", minutes=5, p=.2,
                  beta=screen.BETA, scale=1., split="equal"),
    "choice": dict(window="W1", origin="12:00", minutes=35, beta=screen.BETA, deadline="12:40"),
}


def validate(payload):
    if not isinstance(payload, dict):
        raise ValueError("请提交一组参数")
    view = payload.get("view", "group")
    if not isinstance(view, str) or view not in DEFAULTS or payload.keys() - DEFAULTS[view].keys() - {"view"}:
        raise ValueError("未知视图或参数")
    p = DEFAULTS[view] | payload

    def check(name, values):
        if not isinstance(p[name], str) or p[name] not in values:
            raise ValueError(f"{name} 选项无效")

    def number(name, low, high):
        if type(p[name]) not in (int, float) or not low <= p[name] <= high:
            raise ValueError(f"{name} 应在 {low} 与 {high} 之间")

    number("beta", 0, 1)
    if type(p["minutes"]) is not int or p["minutes"] not in range(0, 36, 5):
        raise ValueError("推迟时间须为 0 至 35 分钟内的五分钟整数倍")
    if view == "group":
        number("p", 0, 1)
        number("scale", .8, 1.2)
        check("window", ("all", *data.WINDOWS))
        check("source", SOURCES)
        check("mode", ("fixed", "concentrated", "spread", "capped"))
        check("split", ("equal", "queue"))
    else:
        check("window", data.WINDOWS)
        check("origin", ORIGINS)
        check("deadline", (f"{m//60:02}:{m%60:02}" for m in range(11*60+30, 14*60+1)))
    return {**p, "view": view}


def simulate(payload):
    """返回原程序的完整统计行，界面只做单位换算和显示舍入。"""
    p = validate(payload)
    tables = data.load_field90()
    if p["view"] == "choice":
        h, m = map(int, p["deadline"].split(":"))
        rows = choice.options(*tables, p["window"], ORIGINS[p["origin"]],
                              max_minutes=p["minutes"], beta=p["beta"], deadline_s=(h*60 + m)*60)
        return dict(params=p, options=rows, best=choice.choose(rows))

    candidate = group.Policy(p["mode"], p["minutes"], p["p"], SOURCES[p["source"]], p["window"])
    (base, row), slots, _ = group.evaluate(*tables[:2], [group.BASE, candidate],
                                            beta=p["beta"], scale=p["scale"], split=p["split"])
    return dict(params=p, base=base, policy=row, passes=screen.passes(row),
                gain_epsilon_s=GAIN_EPS_S, window_minutes_day=screen.OBSERVATION_MINUTES_DAY,
                tolerance=screen.TOLERANCE, reps=group.REPS, seed=group.SEED,
                slots=[s for s in slots if s["policy"] == row["policy"]])


class Handler(BaseHTTPRequestHandler):
    timeout = 10

    def reply(self, status, value):
        page = isinstance(value, bytes)
        body = value if page else json.dumps(value, ensure_ascii=False, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", ("text/html" if page else "application/json") + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                         "connect-src 'self'; img-src data:; frame-ancestors 'none'")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass  # 调整参数时页面可能已经取消上一轮请求。

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self.reply(200, PAGE.read_bytes())
        else:
            self.reply(404, {"error": "无此页面"})

    def do_POST(self):
        if self.path != "/simulate":
            return self.reply(404, {"error": "无此接口"})
        if self.headers.get_content_type() != "application/json":
            return self.reply(415, {"error": "请提交 JSON 参数"})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 2048:
                return self.reply(413, {"error": "请求体大小不合要求"})
            payload = json.loads(self.rfile.read(size).decode("utf-8"))
            result = simulate(payload)
        except (ValueError, RecursionError, TimeoutError):
            return self.reply(400, {"error": "请检查参数的名称、类型和取值范围。"})
        self.reply(200, result)


def serve(port=8765):
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("端口须为 1 至 65535 的整数")
    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        print(f"打开 http://127.0.0.1:{port}/ 查看错峰模拟。按 Ctrl+C 结束。", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
