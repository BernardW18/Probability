"""80 分钟研究约定。内部所有时刻为相对 11:40 的秒数。"""
from datetime import time
import re

from paths import PROJECT_ROOT

START = 11 * 3600 + 40 * 60
END = 80 * 60
STEP = 300
GRID = tuple(range(0, END + 1, STEP))
SEED = 20261213
FIELD = PROJECT_ROOT / "data" / "field"
RAW = PROJECT_ROOT / "data" / "raw"
OLD_PLAN = PROJECT_ROOT / "results" / "schedule.csv"


def seconds(text: str) -> int:
    if not re.fullmatch(r"\d{2}:\d{2}(:\d{2})?", text.strip()):
        raise ValueError(f"须填 HH:MM 或 HH:MM:SS，收到 {text!r}")
    t = time.fromisoformat(text.strip())
    if t.tzinfo or t.microsecond:
        raise ValueError("需使用本地时钟，精确到秒")
    return t.hour * 3600 + t.minute * 60 + t.second - START


def clock(t: float) -> str:
    hours, rest = divmod(START + round(t), 3600)
    return f"{hours:02}:{rest // 60:02}:{rest % 60:02}"


def slot(t: float) -> int | None:
    return int(t // STEP) + 1 if 0 <= t < END else None


TARGETS = {day: tuple(map(seconds, times.split())) for day, times in enumerate((
    "11:41:31 11:58:45 12:11:39 12:26:20 12:43:49 12:56:03",
    "11:45:49 12:03:58 12:16:53 12:33:20 12:47:03",
    "11:50:58 12:08:53 12:21:32 12:35:40 12:53:46",
), 1)}
