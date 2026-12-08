# -*- coding: utf-8 -*-
"""问答用量账本：只记元数据，不记回答原文，也不记 API Key。"""
from __future__ import annotations

import datetime
import sqlite3
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS qa_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'ask',
    question_preview TEXT NOT NULL DEFAULT '',
    model TEXT NOT NULL DEFAULT '',
    prompt_tokens INTEGER NOT NULL DEFAULT 0,
    completion_tokens INTEGER NOT NULL DEFAULT 0,
    total_tokens INTEGER NOT NULL DEFAULT 0,
    cache_hit_tokens INTEGER NOT NULL DEFAULT 0,
    cache_miss_tokens INTEGER NOT NULL DEFAULT 0,
    cost_cny REAL NOT NULL DEFAULT 0,
    latency_ms INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'ok',
    error_kind TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS ix_qa_runs_created ON qa_runs(created_at);
"""


def db_path(data_dir: str) -> Path:
    return Path(data_dir) / "qa" / "usage.db"


def _connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript(SCHEMA)
    except Exception:
        conn.close()
        raise
    return conn


def record(data_dir: str, *, kind: str, question: str, model: str,
           usage: dict[str, Any], cost_cny: float, latency_ms: int,
           status: str = "ok", error_kind: str = "") -> int:
    """写入一条用量记录；失败时返回 0，不影响问答本身。"""
    preview = " ".join((question or "").split())[:100]
    try:
        conn = _connect(db_path(data_dir))
        try:
            with conn:
                cursor = conn.execute(
                    "INSERT INTO qa_runs(created_at, kind, question_preview, "
                    "model, prompt_tokens, completion_tokens, total_tokens, "
                    "cache_hit_tokens, cache_miss_tokens, cost_cny, latency_ms, "
                    "status, error_kind) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                     kind, preview, model,
                     int(usage.get("prompt_tokens") or 0),
                     int(usage.get("completion_tokens") or 0),
                     int(usage.get("total_tokens") or 0),
                     int(usage.get("prompt_cache_hit_tokens") or 0),
                     int(usage.get("prompt_cache_miss_tokens") or 0),
                     round(float(cost_cny), 6), int(latency_ms),
                     status, error_kind))
            return int(cursor.lastrowid or 0)
        finally:
            conn.close()
    except (OSError, sqlite3.Error):
        return 0


def _scalar(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> float:
    row = conn.execute(sql, params).fetchone()
    return float(row[0] or 0) if row else 0.0


def summary(data_dir: str, recent_limit: int = 8) -> dict[str, Any]:
    path = db_path(data_dir)
    empty = {
        "today_cost": 0.0, "month_cost": 0.0, "total_cost": 0.0,
        "today_runs": 0, "month_runs": 0, "total_runs": 0,
        "today_tokens": 0, "month_tokens": 0, "total_tokens": 0,
        "recent": [],
    }
    if not path.is_file():
        return empty
    try:
        conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        try:
            today = "date(created_at)=date('now','localtime')"
            month = ("strftime('%Y-%m', created_at)="
                     "strftime('%Y-%m','now','localtime')")
            values = {
                # 费用与 token 按全部记录累计：失败但已被计费的回答也要算进去。
                "today_cost": _scalar(conn,
                    f"SELECT COALESCE(SUM(cost_cny),0) FROM qa_runs WHERE {today}"),
                "month_cost": _scalar(conn,
                    f"SELECT COALESCE(SUM(cost_cny),0) FROM qa_runs WHERE {month}"),
                "total_cost": _scalar(conn,
                    "SELECT COALESCE(SUM(cost_cny),0) FROM qa_runs"),
                # 问答次数只计成功提问；连接测试与失败重试不占每日次数。
                "today_runs": int(_scalar(conn,
                    f"SELECT COUNT(*) FROM qa_runs WHERE {today} "
                    "AND status='ok' AND kind='ask'")),
                "month_runs": int(_scalar(conn,
                    f"SELECT COUNT(*) FROM qa_runs WHERE {month} "
                    "AND status='ok' AND kind='ask'")),
                "total_runs": int(_scalar(conn,
                    "SELECT COUNT(*) FROM qa_runs "
                    "WHERE status='ok' AND kind='ask'")),
                "today_tokens": int(_scalar(conn,
                    f"SELECT COALESCE(SUM(total_tokens),0) FROM qa_runs WHERE {today}")),
                "month_tokens": int(_scalar(conn,
                    f"SELECT COALESCE(SUM(total_tokens),0) FROM qa_runs WHERE {month}")),
                "total_tokens": int(_scalar(conn,
                    "SELECT COALESCE(SUM(total_tokens),0) FROM qa_runs")),
            }
            rows = conn.execute(
                "SELECT created_at, kind, question_preview, total_tokens, "
                "cost_cny, latency_ms, status, error_kind FROM qa_runs "
                "ORDER BY id DESC LIMIT ?", (int(recent_limit),)).fetchall()
            values["recent"] = [dict(row) for row in rows]
            return values
        finally:
            conn.close()
    except (OSError, sqlite3.Error):
        return empty
