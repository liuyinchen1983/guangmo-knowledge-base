# -*- coding: utf-8 -*-
"""专题库结构。与内容库分开存放，便于独立备份、重建和迁移。"""

TOPIC_V1 = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    description TEXT NOT NULL,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS topic_dimensions (
    code TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    glyph TEXT NOT NULL DEFAULT '',
    color TEXT NOT NULL DEFAULT '#AE8A45',
    sort_order INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS topic_entities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dimension_code TEXT NOT NULL REFERENCES topic_dimensions(code),
    name TEXT NOT NULL,
    summary TEXT,
    status TEXT NOT NULL DEFAULT 'confirmed',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(dimension_code, name)
);

CREATE TABLE IF NOT EXISTS topic_aliases (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    entity_id INTEGER NOT NULL REFERENCES topic_entities(id) ON DELETE CASCADE,
    alias TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(alias)
);
CREATE INDEX IF NOT EXISTS ix_aliases_entity ON topic_aliases(entity_id);

CREATE TABLE IF NOT EXISTS topic_mentions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    entity_id INTEGER NOT NULL REFERENCES topic_entities(id) ON DELETE CASCADE,
    article_id INTEGER NOT NULL,
    block_id INTEGER NOT NULL,
    seq_no INTEGER NOT NULL DEFAULT 0,
    pubdate INTEGER,
    alias TEXT,
    quote TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(entity_id, block_id)
);
CREATE INDEX IF NOT EXISTS ix_mentions_entity ON topic_mentions(entity_id);
CREATE INDEX IF NOT EXISTS ix_mentions_article ON topic_mentions(article_id);

CREATE TABLE IF NOT EXISTS topic_scan_state (
    article_id INTEGER PRIMARY KEY,
    text_hash TEXT,
    extractor_version INTEGER NOT NULL DEFAULT 0,
    scanned_at TEXT NOT NULL,
    mention_count INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS topic_scan_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    scanned_articles INTEGER NOT NULL DEFAULT 0,
    new_mentions INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'running',
    message TEXT
);
"""

TOPIC_V2 = """
CREATE TABLE IF NOT EXISTS insight_reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    generated_at TEXT NOT NULL,
    article_count INTEGER NOT NULL,
    new_article_ids TEXT NOT NULL DEFAULT '[]',
    changed_article_ids TEXT NOT NULL DEFAULT '[]',
    report_path TEXT,
    summary_json TEXT
);

CREATE TABLE IF NOT EXISTS insight_article_state (
    article_id INTEGER PRIMARY KEY,
    text_hash TEXT,
    first_included_at TEXT NOT NULL,
    last_included_at TEXT NOT NULL
);
"""

TOPIC_V3 = """
CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    period_key TEXT NOT NULL,
    period_start TEXT NOT NULL,
    period_end TEXT NOT NULL,
    title TEXT NOT NULL,
    article_count INTEGER NOT NULL DEFAULT 0,
    char_count INTEGER NOT NULL DEFAULT 0,
    fingerprint TEXT NOT NULL DEFAULT '',
    content_json TEXT NOT NULL,
    generated_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(kind, period_key)
);
CREATE INDEX IF NOT EXISTS ix_reports_period
    ON reports(period_start DESC, id DESC);
"""

TOPIC_MIGRATIONS = [
    (1, "初始专题库（维度/实体/别名/提及/扫描状态）", TOPIC_V1),
    (2, "研判报告与文章纳入状态", TOPIC_V2),
    (3, "周报 / 月报快照（按期归档，可下载 PDF）", TOPIC_V3),
]
