# -*- coding: utf-8 -*-
"""cache.py —— 把主流程的计算结果落盘，供出图与论文生成复用。"""
from __future__ import annotations

import hashlib
import json
import pickle
from typing import Any, Dict


def file_hashes(root, paths):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(paths)}


def matched(root, manifest, config):
    """80 分钟流程只校验透明的清单与文件，不反序列化历史对象。"""
    try:
        record = json.loads(manifest.read_text(encoding="utf-8"))
        files = record["outputs"]
        return bool(files) and record["config"] == config and files == file_hashes(
            root, [root / p for p in files])
    except (OSError, ValueError, TypeError, KeyError):
        return False


def dump(obj: Dict[str, Any], path: str) -> None:
    with open(path, "wb") as f:
        pickle.dump(obj, f, protocol=4)


def load(path: str) -> Dict[str, Any]:
    with open(path, "rb") as f:
        return pickle.load(f)
