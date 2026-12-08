# -*- coding: utf-8 -*-
"""内容库读写：文章、段落、检索、合集条目、手动链接、采集记录。"""
from __future__ import annotations

import datetime
import sqlite3
from typing import Any

from guangmo.storage.db import now


def escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def fts_phrase(keyword: str) -> str:
    return '"' + keyword.replace('"', '""') + '"'


def make_excerpt(text: str, keyword: str, radius: int = 55) -> str:
    pos = text.find(keyword)
    if pos < 0:
        return text[: radius * 2] + ("…" if len(text) > radius * 2 else "")
    start = max(0, pos - radius)
    end = min(len(text), pos + len(keyword) + radius)
    return ("…" if start > 0 else "") + text[start:end] + (
        "…" if end < len(text) else "")


def _month_range(month: str) -> tuple[int, int]:
    try:
        start = datetime.datetime.strptime(month, "%Y-%m")
    except (TypeError, ValueError):
        return 0, 0
    if start.month == 12:
        end = start.replace(year=start.year + 1, month=1)
    else:
        end = start.replace(month=start.month + 1)
    return int(start.timestamp()), int(end.timestamp())


class ContentRepo:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    # ---------- 文章 ----------
    ARTICLE_FIELDS = (
        "article_key", "biz", "mid", "idx", "sn", "title", "account",
        "author", "digest", "pubdate", "source_url", "cover_url",
        "text_content", "text_hash", "char_count", "paragraph_count",
        "image_count", "raw_html_path", "markdown_path",
        "first_collected_at", "last_checked_at", "last_error",
    )

    def get_article_by_key(self, key: str) -> sqlite3.Row | None:
        return self.conn.execute(
            "SELECT * FROM articles WHERE article_key=?", (key,)).fetchone()

    def get_article_by_id(self, article_id: int) -> sqlite3.Row | None:
        return self.conn.execute(
            "SELECT * FROM articles WHERE id=?", (article_id,)).fetchone()

    def upsert_article(self, data: dict[str, Any]) -> tuple[int, bool, dict | None]:
        """返回 (article_id, 是否新建, 旧记录)。"""
        row = self.get_article_by_key(data["article_key"])
        values = [data.get(k) for k in self.ARTICLE_FIELDS]
        ts = now()
        if row is None:
            sql = ("INSERT INTO articles(%s, created_at, updated_at) "
                   "VALUES(%s, ?, ?)" % (
                       ", ".join(self.ARTICLE_FIELDS),
                       ", ".join("?" * len(self.ARTICLE_FIELDS))))
            cur = self.conn.execute(sql, values + [ts, ts])
            return int(cur.lastrowid), True, None
        assignments = ", ".join("%s=?" % f for f in self.ARTICLE_FIELDS)
        self.conn.execute(
            "UPDATE articles SET %s, updated_at=? WHERE id=?" % assignments,
            values + [ts, int(row["id"])])
        return int(row["id"]), False, dict(row)

    def replace_blocks(self, article_id: int,
                       blocks: list[dict[str, Any]]) -> None:
        self.conn.execute(
            "DELETE FROM article_blocks WHERE article_id=?", (article_id,))
        self.conn.executemany(
            "INSERT INTO article_blocks(article_id, seq_no, kind, text, "
            "image_url, image_file) VALUES(?,?,?,?,?,?)",
            [(article_id, b["seq_no"], b["kind"], b.get("text"),
              b.get("image_url"), b.get("image_file")) for b in blocks])

    def add_revision(self, article_id: int, text_hash: str,
                     content_text: str, reason: str) -> None:
        self.conn.execute(
            "INSERT INTO article_revisions(article_id, text_hash, content_text, "
            "change_reason, captured_at) VALUES(?,?,?,?,?)",
            (article_id, text_hash, content_text, reason, now()))

    def get_blocks(self, article_id: int) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT seq_no, kind, text, image_url, image_file "
            "FROM article_blocks WHERE article_id=? ORDER BY seq_no",
            (article_id,)).fetchall()

    def list_articles(self, month: str | None = None, page: int = 1,
                      page_size: int = 20, keyword: str = "",
                      collection: str | None = None
                      ) -> tuple[list[dict[str, Any]], int]:
        clauses: list[str] = []
        params: list[Any] = []
        if month:
            start, end = _month_range(month)
            if end:
                clauses.append("a.pubdate >= ? AND a.pubdate < ?")
                params.extend([start, end])
        keyword = (keyword or "").strip()
        if keyword:
            clauses.append("a.title LIKE ? ESCAPE '\\'")
            params.append("%" + escape_like(keyword) + "%")
        collection = (collection or "").strip()
        if collection and collection != "all":
            clauses.append("c.code = ?")
            params.append(collection)
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        joins = (
            "LEFT JOIN article_collections ac ON ac.article_id=a.id "
            "AND ac.is_primary=1 "
            "LEFT JOIN collections c ON c.id=ac.collection_id ")
        total = int(self.conn.execute(
            f"SELECT COUNT(*) FROM articles a {joins}{where}",
            params).fetchone()[0])
        pages = max(1, (total + page_size - 1) // page_size)
        page = min(max(1, int(page or 1)), pages)
        rows = self.conn.execute(
            "SELECT a.id, a.title, a.pubdate, a.char_count, a.paragraph_count, "
            "a.image_count, a.author, a.source_url, "
            "substr(a.text_content, 1, 180) AS snippet, "
            "c.code AS collection_code, c.name AS collection_name, "
            "c.color AS collection_color "
            f"FROM articles a {joins}{where} "
            "ORDER BY a.pubdate DESC, a.id DESC LIMIT ? OFFSET ?",
            params + [page_size, (page - 1) * page_size]).fetchall()
        return [dict(r) for r in rows], total

    def collection_stats(self) -> list[dict[str, Any]]:
        from guangmo.collections import collection_stats
        return collection_stats(self.conn)

    def collection_for_article(self, article_id: int) -> dict[str, Any] | None:
        from guangmo.collections import primary_for_article
        return primary_for_article(self.conn, article_id)

    def all_articles(self) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM articles ORDER BY pubdate ASC, id ASC").fetchall()
        return [dict(r) for r in rows]

    def months(self) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT strftime('%Y-%m', pubdate, 'unixepoch', 'localtime') AS month, "
            "COUNT(*) AS n FROM articles WHERE pubdate IS NOT NULL "
            "GROUP BY month ORDER BY month DESC").fetchall()
        return [dict(r) for r in rows]

    def prev_next(self, article_id: int) -> tuple[dict | None, dict | None]:
        row = self.get_article_by_id(article_id)
        if not row or row["pubdate"] is None:
            return None, None
        pubdate = int(row["pubdate"])
        older = self.conn.execute(
            "SELECT id, title, pubdate FROM articles WHERE pubdate < ? "
            "ORDER BY pubdate DESC, id DESC LIMIT 1", (pubdate,)).fetchone()
        newer = self.conn.execute(
            "SELECT id, title, pubdate FROM articles WHERE pubdate > ? "
            "ORDER BY pubdate ASC, id ASC LIMIT 1", (pubdate,)).fetchone()
        return (dict(older) if older else None, dict(newer) if newer else None)

    def recent_for_refresh(self, days: int,
                           checked_before: str) -> list[dict[str, Any]]:
        cutoff = int((datetime.datetime.now()
                      - datetime.timedelta(days=max(1, days))).timestamp())
        rows = self.conn.execute(
            "SELECT id, article_key, source_url, pubdate, last_checked_at "
            "FROM articles WHERE pubdate >= ? AND (last_checked_at IS NULL "
            "OR last_checked_at < ?) ORDER BY pubdate DESC",
            (cutoff, checked_before)).fetchall()
        return [dict(r) for r in rows]

    def full_text(self, article_id: int) -> str | None:
        row = self.conn.execute(
            "SELECT text_content FROM articles WHERE id=?", (article_id,)).fetchone()
        return str(row["text_content"] or "") if row else None

    # ---------- 检索 ----------
    def search(self, keyword: str, limit: int = 60) -> list[dict[str, Any]]:
        kw = (keyword or "").strip()
        if not kw:
            return []
        results: list[dict[str, Any]] = []
        seen_blocks: set[int] = set()
        per_article: dict[int, int] = {}

        title_rows = self.conn.execute(
            "SELECT id, title, pubdate, char_count FROM articles "
            "WHERE title LIKE ? ESCAPE '\\' ORDER BY pubdate DESC LIMIT ?",
            ("%" + escape_like(kw) + "%", max(5, limit // 3))).fetchall()
        for r in title_rows:
            per_article[int(r["id"])] = per_article.get(int(r["id"]), 0) + 1
            results.append({
                "kind": "title", "article_id": int(r["id"]),
                "title": r["title"], "pubdate": r["pubdate"],
                "char_count": r["char_count"], "seq_no": None,
                "excerpt": r["title"],
            })

        def add_rows(rows) -> None:
            for r in rows:
                block_id = int(r["block_id"])
                article_id = int(r["article_id"])
                if block_id in seen_blocks:
                    continue
                if per_article.get(article_id, 0) >= 3:
                    continue
                seen_blocks.add(block_id)
                per_article[article_id] = per_article.get(article_id, 0) + 1
                results.append({
                    "kind": "body", "article_id": article_id,
                    "title": r["title"], "pubdate": r["pubdate"],
                    "char_count": r["char_count"], "seq_no": int(r["seq_no"]),
                    "excerpt": make_excerpt(r["text"] or "", kw),
                })

        remaining = max(0, limit - len(results))
        if remaining and len(kw) >= 3:
            try:
                rows = self.conn.execute(
                    "SELECT b.id AS block_id, b.article_id, b.seq_no, b.text, "
                    "a.title, a.pubdate, a.char_count "
                    "FROM blocks_fts f JOIN article_blocks b ON b.id=f.rowid "
                    "JOIN articles a ON a.id=b.article_id "
                    "WHERE blocks_fts MATCH ? ORDER BY rank LIMIT ?",
                    (fts_phrase(kw), remaining)).fetchall()
                add_rows(rows)
            except sqlite3.OperationalError:
                pass

        remaining = max(0, limit - len(results))
        if remaining:
            rows = self.conn.execute(
                "SELECT b.id AS block_id, b.article_id, b.seq_no, b.text, "
                "a.title, a.pubdate, a.char_count "
                "FROM article_blocks b JOIN articles a ON a.id=b.article_id "
                "WHERE b.kind='text' AND b.text LIKE ? ESCAPE '\\' "
                "ORDER BY a.pubdate DESC, b.seq_no LIMIT ?",
                ("%" + escape_like(kw) + "%", remaining)).fetchall()
            add_rows(rows)
        return results

    # ---------- 合集条目 ----------
    def upsert_album_entries(self, entries: list[dict[str, Any]],
                             since_ts: int) -> dict[str, int]:
        ts = now()
        counts = {"new": 0, "updated": 0, "in_scope": 0}
        existing = {r[0] for r in self.conn.execute(
            "SELECT article_key FROM album_entries")}
        for item in entries:
            key = str(item["article_key"])
            in_scope = 1 if int(item.get("create_time") or 0) >= since_ts else 0
            if key in existing:
                counts["updated"] += 1
            else:
                counts["new"] += 1
            self.conn.execute(
                "INSERT INTO album_entries(article_key, title, create_time, url, "
                "msgid, itemidx, in_scope, first_seen_at, last_seen_at) "
                "VALUES(?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(article_key) DO UPDATE SET "
                "title=excluded.title, create_time=excluded.create_time, "
                "url=excluded.url, msgid=excluded.msgid, "
                "itemidx=excluded.itemidx, in_scope=excluded.in_scope, "
                "last_seen_at=excluded.last_seen_at",
                (key, item.get("title") or "", item.get("create_time"),
                 item.get("url") or "", item.get("msgid"), item.get("itemidx"),
                 in_scope, ts, ts))
            if in_scope:
                counts["in_scope"] += 1
        return counts

    def album_entries_in_scope(self) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT article_key, title, create_time, url FROM album_entries "
            "WHERE in_scope=1 ORDER BY create_time DESC").fetchall()
        return [dict(r) for r in rows]

    def album_missing(self) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT a.article_key, a.title, a.create_time, a.url "
            "FROM album_entries a LEFT JOIN articles v "
            "ON v.article_key=a.article_key "
            "WHERE a.in_scope=1 AND v.id IS NULL "
            "ORDER BY a.create_time ASC").fetchall()
        return [dict(r) for r in rows]

    def album_stats(self) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT COUNT(*) AS total, "
            "COALESCE(SUM(in_scope), 0) AS in_scope, "
            "MAX(create_time) AS newest FROM album_entries").fetchone()
        collected = self.conn.execute(
            "SELECT COUNT(*) FROM album_entries a JOIN articles v "
            "ON v.article_key=a.article_key WHERE a.in_scope=1").fetchone()[0]
        return {"total": int(row["total"]), "in_scope": int(row["in_scope"]),
                "collected": int(collected), "newest": row["newest"]}

    # ---------- 手动链接 ----------
    def register_manual_link(self, url: str) -> None:
        ts = now()
        self.conn.execute(
            "INSERT INTO manual_links(url, state, created_at, updated_at) "
            "VALUES(?, 'pending', ?, ?) "
            "ON CONFLICT(url) DO UPDATE SET "
            "state=CASE WHEN manual_links.state='failed' THEN 'pending' "
            "ELSE manual_links.state END, updated_at=excluded.updated_at",
            (url, ts, ts))

    def pending_manual_links(self, limit: int = 50) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT url FROM manual_links WHERE state='pending' "
            "ORDER BY id LIMIT ?", (limit,)).fetchall()

    def mark_manual_link(self, url: str, state: str,
                         title: str | None = None,
                         error: str | None = None) -> None:
        ts = now()
        self.conn.execute(
            "UPDATE manual_links SET state=?, title=COALESCE(?, title), "
            "last_checked_at=?, last_error=?, updated_at=? WHERE url=?",
            (state, title, ts, error, ts, url))

    def manual_link_stats(self) -> dict[str, int]:
        rows = self.conn.execute(
            "SELECT state, COUNT(*) AS n FROM manual_links GROUP BY state").fetchall()
        return {str(r["state"]): int(r["n"]) for r in rows}

    # ---------- 采集记录 ----------
    def start_run(self, mode: str) -> int:
        cur = self.conn.execute(
            "INSERT INTO sync_runs(mode, status, started_at) "
            "VALUES(?,'running',?)", (mode, now()))
        return int(cur.lastrowid)

    def finish_run(self, run_id: int, *, found: int = 0, new: int = 0,
                   updated: int = 0, skipped: int = 0, failed: int = 0,
                   message: str = "", status: str = "finished") -> None:
        self.conn.execute(
            "UPDATE sync_runs SET status=?, finished_at=?, found_count=?, "
            "new_count=?, updated_count=?, skipped_count=?, failed_count=?, "
            "message=? WHERE id=?",
            (status, now(), found, new, updated, skipped, failed, message, run_id))

    def last_run(self) -> dict[str, Any] | None:
        row = self.conn.execute(
            "SELECT * FROM sync_runs ORDER BY id DESC LIMIT 1").fetchone()
        return dict(row) if row else None

    def recent_runs(self, limit: int = 8) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM sync_runs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

    # ---------- meta ----------
    def meta_get(self, key: str) -> str | None:
        row = self.conn.execute(
            "SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return str(row["value"]) if row and row["value"] is not None else None

    def meta_set(self, key: str, value: str) -> None:
        self.conn.execute(
            "INSERT INTO meta(key, value) VALUES(?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))

    # ---------- 统计 ----------
    def stats(self) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT COUNT(*) AS articles, "
            "COALESCE(SUM(char_count), 0) AS chars, "
            "COALESCE(SUM(paragraph_count), 0) AS paragraphs, "
            "COALESCE(SUM(image_count), 0) AS images, "
            "MIN(pubdate) AS earliest, MAX(pubdate) AS latest "
            "FROM articles").fetchone()
        album = self.album_stats()
        manual = self.manual_link_stats()
        last_run = self.last_run()
        try:
            collections = int(self.conn.execute(
                "SELECT COUNT(*) FROM collections").fetchone()[0])
            categorized = int(self.conn.execute(
                "SELECT COUNT(DISTINCT article_id) FROM article_collections "
                "WHERE is_primary=1").fetchone()[0])
        except sqlite3.Error:
            collections, categorized = 0, 0
        return {
            "articles": int(row["articles"]), "chars": int(row["chars"]),
            "paragraphs": int(row["paragraphs"]), "images": int(row["images"]),
            "earliest": row["earliest"], "latest": row["latest"],
            "album_total": album["total"], "album_in_scope": album["in_scope"],
            "album_collected": album["collected"], "album_newest": album["newest"],
            "manual_pending": manual.get("pending", 0),
            "collections": collections,
            "uncategorized": max(0, int(row["articles"]) - categorized),
            "last_run": last_run,
        }
