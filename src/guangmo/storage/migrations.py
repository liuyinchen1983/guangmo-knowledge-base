# -*- coding: utf-8 -*-
"""内容库结构与版本迁移。每个迁移只追加，不修改已发布版本。"""

CONTENT_V1 = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    description TEXT NOT NULL,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE IF NOT EXISTS articles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    article_key TEXT NOT NULL UNIQUE,
    biz TEXT,
    mid TEXT,
    idx TEXT,
    sn TEXT,
    title TEXT NOT NULL DEFAULT '',
    account TEXT NOT NULL DEFAULT '',
    author TEXT,
    digest TEXT,
    pubdate INTEGER,
    source_url TEXT,
    cover_url TEXT,
    text_content TEXT,
    text_hash TEXT,
    char_count INTEGER NOT NULL DEFAULT 0,
    paragraph_count INTEGER NOT NULL DEFAULT 0,
    image_count INTEGER NOT NULL DEFAULT 0,
    raw_html_path TEXT,
    markdown_path TEXT,
    first_collected_at TEXT,
    last_checked_at TEXT,
    last_error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_articles_pubdate ON articles(pubdate);
CREATE INDEX IF NOT EXISTS ix_articles_hash ON articles(text_hash);

CREATE TABLE IF NOT EXISTS article_blocks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    article_id INTEGER NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
    seq_no INTEGER NOT NULL,
    kind TEXT NOT NULL DEFAULT 'text',
    text TEXT,
    image_url TEXT,
    image_file TEXT,
    UNIQUE(article_id, seq_no)
);
CREATE INDEX IF NOT EXISTS ix_blocks_article ON article_blocks(article_id, seq_no);

CREATE TABLE IF NOT EXISTS article_revisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    article_id INTEGER NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
    text_hash TEXT NOT NULL,
    content_text TEXT,
    change_reason TEXT,
    captured_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_revisions_article ON article_revisions(article_id, id);

CREATE TABLE IF NOT EXISTS sync_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mode TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'running',
    started_at TEXT NOT NULL,
    finished_at TEXT,
    found_count INTEGER NOT NULL DEFAULT 0,
    new_count INTEGER NOT NULL DEFAULT 0,
    updated_count INTEGER NOT NULL DEFAULT 0,
    skipped_count INTEGER NOT NULL DEFAULT 0,
    failed_count INTEGER NOT NULL DEFAULT 0,
    message TEXT
);
CREATE INDEX IF NOT EXISTS ix_runs_started ON sync_runs(started_at);

CREATE TABLE IF NOT EXISTS album_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    article_key TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL DEFAULT '',
    create_time INTEGER,
    url TEXT NOT NULL,
    msgid TEXT,
    itemidx TEXT,
    in_scope INTEGER NOT NULL DEFAULT 0,
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_album_create ON album_entries(create_time);

CREATE TABLE IF NOT EXISTS manual_links (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    url TEXT NOT NULL UNIQUE,
    state TEXT NOT NULL DEFAULT 'pending',
    title TEXT,
    last_checked_at TEXT,
    last_error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_manual_state ON manual_links(state);

CREATE VIRTUAL TABLE IF NOT EXISTS articles_fts USING fts5(
    title,
    text_content,
    content='articles',
    content_rowid='id',
    tokenize='trigram'
);

CREATE TRIGGER IF NOT EXISTS trg_articles_ai AFTER INSERT ON articles BEGIN
    INSERT INTO articles_fts(rowid, title, text_content)
    VALUES (new.id, ifnull(new.title, ''), ifnull(new.text_content, ''));
END;

CREATE TRIGGER IF NOT EXISTS trg_articles_ad AFTER DELETE ON articles BEGIN
    INSERT INTO articles_fts(articles_fts, rowid, title, text_content)
    VALUES ('delete', old.id, ifnull(old.title, ''), ifnull(old.text_content, ''));
END;

CREATE TRIGGER IF NOT EXISTS trg_articles_au AFTER UPDATE OF title, text_content ON articles BEGIN
    INSERT INTO articles_fts(articles_fts, rowid, title, text_content)
    VALUES ('delete', old.id, ifnull(old.title, ''), ifnull(old.text_content, ''));
    INSERT INTO articles_fts(rowid, title, text_content)
    VALUES (new.id, ifnull(new.title, ''), ifnull(new.text_content, ''));
END;

CREATE VIRTUAL TABLE IF NOT EXISTS blocks_fts USING fts5(
    text,
    content='article_blocks',
    content_rowid='id',
    tokenize='trigram'
);

CREATE TRIGGER IF NOT EXISTS trg_blocks_ai AFTER INSERT ON article_blocks BEGIN
    INSERT INTO blocks_fts(rowid, text) VALUES (new.id, ifnull(new.text, ''));
END;

CREATE TRIGGER IF NOT EXISTS trg_blocks_ad AFTER DELETE ON article_blocks BEGIN
    INSERT INTO blocks_fts(blocks_fts, rowid, text)
    VALUES ('delete', old.id, ifnull(old.text, ''));
END;

CREATE TRIGGER IF NOT EXISTS trg_blocks_au AFTER UPDATE OF text ON article_blocks BEGIN
    INSERT INTO blocks_fts(blocks_fts, rowid, text)
    VALUES ('delete', old.id, ifnull(old.text, ''));
    INSERT INTO blocks_fts(rowid, text) VALUES (new.id, ifnull(new.text, ''));
END;
"""

CONTENT_V2 = """
CREATE TABLE IF NOT EXISTS collections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    color TEXT NOT NULL DEFAULT '#8A8178',
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

INSERT OR IGNORE INTO collections
(code, name, description, color, sort_order, created_at, updated_at) VALUES
('civilization', '文明与哲学', '有用与无用、文明底色、历史比较与现代化', '#A8402F', 0, datetime('now','localtime'), datetime('now','localtime')),
('work-life', '工作与生活', '工作边界、日常定价、金钱、体制与生活秩序', '#B8852E', 1, datetime('now','localtime'), datetime('now','localtime')),
('labor-hobby', '劳动与爱好', '生产力、劳动、共产主义与输入型爱好', '#2E6E63', 2, datetime('now','localtime'), datetime('now','localtime')),
('practice', '修行与工夫', '修行、写作、抄写、书法、审美与无人凝视的练习', '#4C5F8A', 3, datetime('now','localtime'), datetime('now','localtime')),
('misc', '其他文稿', '暂时没有足够主题证据归入以上四类的文章', '#8A8178', 4, datetime('now','localtime'), datetime('now','localtime'));

CREATE TABLE IF NOT EXISTS article_collections (
    article_id INTEGER NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
    collection_id INTEGER NOT NULL REFERENCES collections(id) ON DELETE CASCADE,
    is_primary INTEGER NOT NULL DEFAULT 0,
    confidence REAL NOT NULL DEFAULT 0,
    source TEXT NOT NULL DEFAULT 'auto',
    assigned_at TEXT NOT NULL,
    PRIMARY KEY(article_id, collection_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS ix_article_primary_collection
    ON article_collections(article_id) WHERE is_primary=1;
CREATE INDEX IF NOT EXISTS ix_collection_articles
    ON article_collections(collection_id, is_primary);
"""

CONTENT_V3 = """
INSERT OR IGNORE INTO collections
(code, name, description, color, sort_order, created_at, updated_at) VALUES
('daodejing', '道德经', '《道德经》原文、老子思想、注疏与道家经典研读', '#5F7A3D', 4, datetime('now','localtime'), datetime('now','localtime'));

UPDATE collections SET sort_order=4, updated_at=datetime('now','localtime')
WHERE code='daodejing';

UPDATE collections SET sort_order=5, updated_at=datetime('now','localtime')
WHERE code='misc';
"""

CONTENT_MIGRATIONS = [
    (1, "初始内容库（文章/段落/修订/采集记录/合集/手动链接/FTS）", CONTENT_V1),
    (2, "主题文集与文章归类", CONTENT_V2),
    (3, "新增「道德经」文集", CONTENT_V3),
]
