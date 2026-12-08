# -*- coding: utf-8 -*-
"""词表驱动的专题提及抽取：本地完成、零 Token、可增量重跑。"""
from __future__ import annotations

import re
import sqlite3
from typing import Any, Callable

from guangmo.storage.db import now

EXTRACTOR_VERSION = 2
BOILERPLATE_MARKERS = (
    "互联网政策波诡云谲",
    "设为星标",
    "个人微信",
    "广莫先生的汉语拼音",
)


def is_boilerplate(text: str) -> bool:
    """公众号文末的固定引导语，不参与专题提及统计。"""
    return any(marker in (text or "") for marker in BOILERPLATE_MARKERS)


def build_matcher(topics_conn: sqlite3.Connection):
    rows = topics_conn.execute(
        "SELECT a.alias, a.entity_id, e.name FROM topic_aliases a "
        "JOIN topic_entities e ON e.id=a.entity_id").fetchall()
    if not rows:
        return None, {}
    ordered = sorted(rows, key=lambda r: -len(r["alias"]))
    lookup = {r["alias"]: (int(r["entity_id"]), r["name"]) for r in ordered}
    pattern = re.compile("|".join(re.escape(r["alias"]) for r in ordered))
    return pattern, lookup


def _quote(text: str, start: int, end: int, radius: int = 120) -> str:
    if len(text) <= 260:
        return text
    left = max(0, start - radius)
    right = min(len(text), end + radius)
    prefix = "…" if left > 0 else ""
    suffix = "…" if right < len(text) else ""
    return prefix + text[left:right] + suffix


def scan_topics(content_conn: sqlite3.Connection, topics_conn: sqlite3.Connection,
                force: bool = False,
                log: Callable[[str], None] | None = None) -> dict[str, int]:
    log = log or (lambda _msg: None)
    run = topics_conn.execute(
        "INSERT INTO topic_scan_runs(started_at, status) VALUES(?, 'running')",
        (now(),))
    run_id = int(run.lastrowid)

    pattern, lookup = build_matcher(topics_conn)
    articles = content_conn.execute(
        "SELECT id, article_key, title, pubdate, text_hash FROM articles "
        "ORDER BY id").fetchall()
    valid_ids = [int(a["id"]) for a in articles]

    if pattern is None:
        topics_conn.execute(
            "UPDATE topic_scan_runs SET status='finished', finished_at=?, "
            "message='词表为空' WHERE id=?", (now(), run_id))
        topics_conn.commit()
        return {"scanned": 0, "mentions": 0, "skipped": 0}

    scanned = 0
    new_mentions = 0
    skipped = 0

    for article in articles:
        article_id = int(article["id"])
        state = topics_conn.execute(
            "SELECT text_hash, extractor_version FROM topic_scan_state "
            "WHERE article_id=?", (article_id,)).fetchone()
        if (not force and state
                and state["text_hash"] == article["text_hash"]
                and int(state["extractor_version"]) == EXTRACTOR_VERSION):
            skipped += 1
            continue

        blocks = content_conn.execute(
            "SELECT id, seq_no, text FROM article_blocks "
            "WHERE article_id=? AND kind='text' ORDER BY seq_no",
            (article_id,)).fetchall()
        topics_conn.execute(
            "DELETE FROM topic_mentions WHERE article_id=?", (article_id,))

        seen: set[tuple[int, int]] = set()
        rows: list[tuple[Any, ...]] = []
        for block in blocks:
            text = block["text"] or ""
            if is_boilerplate(text):
                continue
            for match in pattern.finditer(text):
                alias = match.group(0)
                entity_id, _name = lookup[alias]
                key = (entity_id, int(block["id"]))
                if key in seen:
                    continue
                seen.add(key)
                rows.append((
                    entity_id, article_id, int(block["id"]),
                    int(block["seq_no"]), article["pubdate"], alias,
                    _quote(text, match.start(), match.end()), now()))

        if rows:
            topics_conn.executemany(
                "INSERT OR IGNORE INTO topic_mentions"
                "(entity_id, article_id, block_id, seq_no, pubdate, alias, "
                "quote, created_at) VALUES(?,?,?,?,?,?,?,?)", rows)
        topics_conn.execute(
            "INSERT INTO topic_scan_state"
            "(article_id, text_hash, extractor_version, scanned_at, mention_count) "
            "VALUES(?,?,?,?,?) ON CONFLICT(article_id) DO UPDATE SET "
            "text_hash=excluded.text_hash, "
            "extractor_version=excluded.extractor_version, "
            "scanned_at=excluded.scanned_at, "
            "mention_count=excluded.mention_count",
            (article_id, article["text_hash"], EXTRACTOR_VERSION, now(), len(rows)))
        scanned += 1
        new_mentions += len(rows)
        log(f"  专题扫描《{article['title']}》：{len(rows)} 条提及")

    # 清理内容库中已不存在的文章留下的数据
    if valid_ids:
        placeholders = ",".join("?" * len(valid_ids))
        topics_conn.execute(
            f"DELETE FROM topic_mentions WHERE article_id NOT IN ({placeholders})",
            valid_ids)
        topics_conn.execute(
            f"DELETE FROM topic_scan_state WHERE article_id NOT IN ({placeholders})",
            valid_ids)
    else:
        topics_conn.execute("DELETE FROM topic_mentions")
        topics_conn.execute("DELETE FROM topic_scan_state")

    topics_conn.execute(
        "UPDATE topic_scan_runs SET status='finished', finished_at=?, "
        "scanned_articles=?, new_mentions=?, message=? WHERE id=?",
        (now(), scanned, new_mentions,
         f"跳过 {skipped} 篇未变化文稿", run_id))
    topics_conn.commit()
    return {"scanned": scanned, "mentions": new_mentions, "skipped": skipped}
