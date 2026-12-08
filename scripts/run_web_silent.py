# -*- coding: utf-8 -*-
"""无窗口启动广莫知识库网页版（供开机自启用）。

pythonw.exe 没有控制台，先在这里把标准输出/错误写入数据目录的日志，
再转交给 run_web 的 main()。默认使用 8772 端口。
"""
from __future__ import annotations

import datetime
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from guangmo.core.config import load_config  # noqa: E402


def _redirect_output() -> None:
    try:
        data_dir = Path(load_config().data_dir)
    except Exception:  # 配置损坏时也要留下日志，便于排查
        data_dir = ROOT / "知识库数据"
    log_dir = data_dir / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = open(log_dir / "web-autostart.log", "a", encoding="utf-8",
                    buffering=1)
    sys.stdout = log_file
    sys.stderr = log_file
    print(f"\n=== {datetime.datetime.now():%Y-%m-%d %H:%M:%S} 启动 ===")


def main() -> int:
    _redirect_output()
    from guangmo.web.server import main as web_main  # noqa: E402

    args = sys.argv[1:]
    if "--port" not in args:
        args += ["--port", "8772"]
    if "--no-browser" not in args:
        args.append("--no-browser")
    return web_main(args)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except BaseException:  # noqa: BLE001 - 无窗口环境下把异常写进日志
        import traceback
        traceback.print_exc()
        raise
