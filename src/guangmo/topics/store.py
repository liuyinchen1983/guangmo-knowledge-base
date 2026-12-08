# -*- coding: utf-8 -*-
"""专题库连接、词表初始化与查询。"""
from __future__ import annotations

import sqlite3
from typing import Any

from guangmo.storage.db import connect, migrate, now
from guangmo.topics.catalog import DIMENSIONS, SEED_ENTITIES
from guangmo.topics.migrations import TOPIC_MIGRATIONS


def open_topics(path: str) -> sqlite3.Connection:
    conn = connect(path)
    migrate(conn, TOPIC_MIGRATIONS)
    seed_catalog(conn)
    return conn


def seed_catalog(conn: sqlite3.Connection) -> None:
    ts = now()
    with conn:
        for order, (code, name, glyph, color) in enumerate(DIMENSIONS):
            conn.execute(
                "INSERT OR IGNORE INTO topic_dimensions"
                "(code, name, glyph, color, sort_order) VALUES(?,?,?,?,?)",
                (code, name, glyph, color, order))
        for dimension, name, aliases, summary in SEED_ENTITIES:
            row = conn.execute(
                "SELECT id FROM topic_entities WHERE dimension_code=? AND name=?",
                (dimension, name)).fetchone()
            if row is None:
                cur = conn.execute(
                    "INSERT INTO topic_entities"
                    "(dimension_code, name, summary, status, created_at, updated_at) "
                    "VALUES(?,?,?,'confirmed',?,?)",
                    (dimension, name, summary, ts, ts))
                entity_id = int(cur.lastrowid)
            else:
                entity_id = int(row["id"])
            for alias in [name] + list(aliases):
                conn.execute(
                    "INSERT OR IGNORE INTO topic_aliases(entity_id, alias, created_at) "
                    "VALUES(?,?,?)", (entity_id, alias, ts))


def dimension_stats(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT d.code, d.name, d.glyph, d.color, d.sort_order, "
        "COUNT(DISTINCT e.id) AS entity_count, "
        "COUNT(m.id) AS mention_count, "
        "COUNT(DISTINCT m.article_id) AS article_count "
        "FROM topic_dimensions d "
        "LEFT JOIN topic_entities e ON e.dimension_code=d.code "
        "LEFT JOIN topic_mentions m ON m.entity_id=e.id "
        "GROUP BY d.code ORDER BY d.sort_order").fetchall()
    return [dict(r) for r in rows]


def entity_stats(conn: sqlite3.Connection,
                 dimension: str | None = None) -> list[dict[str, Any]]:
    sql = (
        "SELECT e.id, e.dimension_code, e.name, e.summary, "
        "d.name AS dimension_name, d.color AS dimension_color, "
        "COUNT(m.id) AS mention_count, "
        "COUNT(DISTINCT m.article_id) AS article_count, "
        "MAX(m.pubdate) AS last_pubdate "
        "FROM topic_entities e "
        "JOIN topic_dimensions d ON d.code=e.dimension_code "
        "LEFT JOIN topic_mentions m ON m.entity_id=e.id ")
    params: list[Any] = []
    if dimension:
        sql += "WHERE e.dimension_code=? "
        params.append(dimension)
    sql += "GROUP BY e.id ORDER BY mention_count DESC, e.name"
    return [dict(r) for r in conn.execute(sql, params).fetchall()]


def entity_by_id(conn: sqlite3.Connection, entity_id: int) -> dict | None:
    row = conn.execute(
        "SELECT e.*, d.name AS dimension_name, d.color AS dimension_color "
        "FROM topic_entities e JOIN topic_dimensions d ON d.code=e.dimension_code "
        "WHERE e.id=?", (entity_id,)).fetchone()
    return dict(row) if row else None


def mentions(conn: sqlite3.Connection, entity_id: int,
             limit: int = 500) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT m.id, m.article_id, m.block_id, m.seq_no, m.alias, m.quote, "
        "m.pubdate FROM topic_mentions m "
        "WHERE m.entity_id=? "
        "ORDER BY m.pubdate DESC, m.article_id DESC, m.seq_no LIMIT ?",
        (entity_id, limit)).fetchall()
    return [dict(r) for r in rows]


def topic_totals(conn: sqlite3.Connection) -> dict[str, int]:
    entities = conn.execute("SELECT COUNT(*) FROM topic_entities").fetchone()[0]
    aliases = conn.execute("SELECT COUNT(*) FROM topic_aliases").fetchone()[0]
    mention_count = conn.execute(
        "SELECT COUNT(*) FROM topic_mentions").fetchone()[0]
    scanned = conn.execute(
        "SELECT COUNT(*) FROM topic_scan_state").fetchone()[0]
    return {"entities": int(entities), "aliases": int(aliases),
            "mentions": int(mention_count), "scanned": int(scanned)}


def last_scan_run(conn: sqlite3.Connection) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT * FROM topic_scan_runs ORDER BY id DESC LIMIT 1").fetchone()
    return dict(row) if row else None
