# -*- coding: utf-8 -*-
"""命令行重建专题库（不重新采集文章）。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from guangmo.core.config import load_config  # noqa: E402
from guangmo.storage.db import connect  # noqa: E402
from guangmo.topics.extractor import scan_topics  # noqa: E402
from guangmo.topics.store import open_topics  # noqa: E402


def main() -> int:
    cfg = load_config()
    if not Path(cfg.content_db).is_file():
        print(f"内容库不存在：{cfg.content_db}", file=sys.stderr)
        return 1
    content = connect(cfg.content_db, read_only=True)
    topics = open_topics(cfg.topics_db)
    try:
        counts = scan_topics(content, topics, force=True,
                             log=lambda message: print(message, flush=True))
    finally:
        topics.close()
        content.close()
    print(f"完成：扫描 {counts['scanned']} 篇，"
          f"生成 {counts['mentions']} 条提及。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
