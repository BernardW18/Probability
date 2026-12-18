"""从仓库根目录用 python -m unittest 运行现场研究测试。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "code"))
