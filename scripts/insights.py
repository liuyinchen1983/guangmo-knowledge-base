# -*- coding: utf-8 -*-
"""命令行生成专题研判报告（不重新采集、不重扫专题）。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from guangmo.core.config import load_config  # noqa: E402
from guangmo.storage.db import connect  # noqa: E402
from guangmo.topics.insights import refresh_insights  # noqa: E402
from guangmo.topics.store import open_topics  # noqa: E402


def main() -> int:
    cfg = load_config()
    if not Path(cfg.content_db).is_file():
        print(f"内容库不存在：{cfg.content_db}", file=sys.stderr)
        return 1
    content = connect(cfg.content_db, read_only=True)
    topics = open_topics(cfg.topics_db)
    try:
        result = refresh_insights(
            cfg, content, topics,
            log=lambda message: print(message, flush=True))
    finally:
        topics.close()
        content.close()
    print(f"完成：覆盖 {result['articles']} 篇，{result['cards']} 张研判卡。")
    print(f"本轮新纳入 {len(result['new_article_ids'])} 篇，"
          f"有改动 {len(result['changed_article_ids'])} 篇。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
