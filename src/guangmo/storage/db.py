# -*- coding: utf-8 -*-
"""数据库连接与迁移。"""
from __future__ import annotations

import datetime
import os
import sqlite3
from pathlib import Path

from guangmo.storage.migrations import CONTENT_MIGRATIONS


def now() -> str:
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def today() -> str:
    return datetime.date.today().strftime("%Y-%m-%d")


def connect(path: str, read_only: bool = False) -> sqlite3.Connection:
    if read_only:
        if not os.path.isfile(path):
            raise FileNotFoundError(path)
        uri = Path(path).resolve().as_uri() + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=15)
    else:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        conn = sqlite3.connect(path, timeout=30)
        conn.execute("PRAGMA journal_mode=WAL")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=8000")
    return conn


def _applied(conn: sqlite3.Connection) -> set[int]:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        "version INTEGER PRIMARY KEY, description TEXT NOT NULL, "
        "applied_at TEXT NOT NULL)")
    return {int(r[0]) for r in conn.execute("SELECT version FROM schema_migrations")}


def migrate(conn: sqlite3.Connection, migrations) -> list[int]:
    applied = _applied(conn)
    done: list[int] = []
    for version, desc, sql in migrations:
        if version in applied:
            continue
        with conn:
            conn.executescript(sql)
            conn.execute(
                "INSERT INTO schema_migrations(version, description, applied_at) "
                "VALUES (?, ?, ?)", (version, desc, now()))
        done.append(version)
    return done


def open_content(path: str) -> sqlite3.Connection:
    conn = connect(path)
    migrate(conn, CONTENT_MIGRATIONS)
    return conn
