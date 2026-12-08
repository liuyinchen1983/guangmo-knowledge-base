# -*- coding: utf-8 -*-
"""命令行采集：适合首次建库或排查采集问题。"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from guangmo.collector.sync import run_sync  # noqa: E402
from guangmo.core.config import load_config  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="广莫知识库 · 采集")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--quick", action="store_true",
                       help="只检查合集第一页，适合日常增量")
    group.add_argument("--full", action="store_true",
                       help="完整读取合集（首次建库）")
    parser.add_argument("--since", default="",
                        help="覆盖起始日期，格式 YYYY-MM-DD")
    parser.add_argument("--limit", type=int, default=0,
                        help="本次最多抓取几篇")
    parser.add_argument("--refresh-days", type=int, default=-1,
                        help="复查最近几天的文章；0 表示不复查")
    parser.add_argument("--force", action="store_true",
                        help="正文未变化也重新保存")
    parser.add_argument("--dry-run", action="store_true",
                        help="只列出待抓取文章，不写入")
    args = parser.parse_args(argv)

    cfg = load_config()
    since_ts = None
    if args.since:
        from guangmo.core.config import parse_date_ts
        since_ts = parse_date_ts(args.since)
        if not since_ts:
            print(f"日期格式不正确：{args.since}", file=sys.stderr)
            return 2
    result = run_sync(
        cfg,
        log=lambda message: print(message, flush=True),
        since_ts=since_ts,
        refresh_days=None if args.refresh_days < 0 else args.refresh_days,
        force=args.force,
        limit=args.limit or None,
        quick=args.quick,
        dry_run=args.dry_run,
    )
    print()
    print(f"结果：{result}")
    return 0 if not result.get("message", "").startswith("采集失败") else 1


if __name__ == "__main__":
    raise SystemExit(main())
