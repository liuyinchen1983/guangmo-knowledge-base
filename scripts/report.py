# -*- coding: utf-8 -*-
"""生成、查看或导出周报 / 月报。

示例：
    python scripts/report.py --kind week
    python scripts/report.py --kind month --key 2026-11 --pdf
    python scripts/report.py --list --kind week
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from guangmo.core.config import load_config  # noqa: E402
from guangmo.storage.db import open_content  # noqa: E402
from guangmo.topics import reports as report_lib  # noqa: E402
from guangmo.topics.store import open_topics  # noqa: E402
from guangmo.web.views import WebData  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成 / 查看广莫知识库周报月报")
    parser.add_argument("--kind", choices=("week", "month"), default="week",
                        help="week=周报，month=月报")
    parser.add_argument("--key", default="",
                        help="周期键，如 2026-W49 / 2026-11；省略则取最近一期")
    parser.add_argument("--list", action="store_true", help="只列出已归档报告")
    parser.add_argument("--pdf", action="store_true", help="生成并导出 PDF")
    parser.add_argument("--markdown", action="store_true", help="输出 Markdown")
    parser.add_argument("--data-dir", default="",
                        help="覆盖数据目录（用于测试或另存一份库）")
    args = parser.parse_args(argv)

    cfg = load_config()
    if args.data_dir:
        from dataclasses import replace
        cfg = replace(cfg, data_dir=args.data_dir)
        Path(cfg.data_dir).mkdir(parents=True, exist_ok=True)
    if args.list:
        topics = open_topics(cfg.topics_db)
        try:
            items = report_lib.list_reports(topics, args.kind)
        finally:
            topics.close()
        if not items:
            print("还没有归档报告。")
            return 0
        for item in items:
            print(f"{item['id']:>4}  {item['period_label']}  "
                  f"{item['article_count']} 篇  "
                  f"{item['char_count']:,} 字  {item['updated_at']}")
        return 0

    content = open_content(cfg.content_db)
    topics = open_topics(cfg.topics_db)
    try:
        key = args.key.strip()
        if not key:
            periods = report_lib.available_periods(content, topics, args.kind)
            key = next((item["key"] for item in periods
                        if item["article_count"]), "")
            if not key:
                print("库里还没有可统计的文稿。")
                return 1
        report = report_lib.build_report(content, topics, args.kind, key)
        if not report.get("article_count"):
            print(f"{report['period_label']} 没有已入库的文稿。")
            return 1
        report_id = report_lib.save_report(topics, report)
    except report_lib.ReportError as exc:
        print(f"报告生成失败：{exc}")
        return 2
    finally:
        topics.close()
        content.close()

    print(f"已生成：{report['title']}（#{report_id}）")
    print(f"周期：{report['period_label']}")
    print(f"统计：{report['article_count']} 篇 · {report['char_count']:,} 字")
    if args.markdown:
        print()
        print(report_lib.render_markdown(report))
    if args.pdf:
        data = WebData(cfg)
        try:
            path = data.report_pdf(report_id)
        except Exception as exc:  # noqa: BLE001 - 命令行需要可读错误
            print(f"PDF 生成失败：{type(exc).__name__}: {exc}")
            return 3
        if path is None:
            print("PDF 生成失败：没有生成文件。")
            return 3
        print(f"PDF：{path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
