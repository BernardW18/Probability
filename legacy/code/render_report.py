"""保留旧 paper 子命令，转交仓库根目录的程序检查当前现场稿。"""
import runpy
from pathlib import Path


def check_paper():
    checker = Path(__file__).resolve().parents[2] / "code" / "render_report.py"
    print("正在检查当前 90 分钟现场稿。第一轮合成稿请查阅 Git 历史。")
    runpy.run_path(str(checker), run_name="__main__")


if __name__ == "__main__":
    check_paper()
