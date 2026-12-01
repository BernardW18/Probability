# -*- coding: utf-8 -*-
"""cache.py —— 把主流程的计算结果落盘，供出图与论文生成复用。"""
from __future__ import annotations

import pickle
from typing import Any, Dict


def dump(obj: Dict[str, Any], path: str) -> None:
    with open(path, "wb") as f:
        pickle.dump(obj, f, protocol=4)


def load(path: str) -> Dict[str, Any]:
    with open(path, "rb") as f:
        return pickle.load(f)
