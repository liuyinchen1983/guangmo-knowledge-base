# -*- coding: utf-8 -*-
"""删除单篇文章：先把正文与原始页移入数据目录的回收站，再清理数据库。

删除是不可逆的界面操作，因此这里不直接抹掉文件：文章 Markdown、配图、
原始页面和一份 record.json 都会留存到 data_dir/trash/articles/ 下。
数据库中的文章、段落、修订、文集归类和专题提及会被清理，并刷新研判报告。
"""
from __future__ import annotations

import datetime
import json
import os
import re
import shutil
import sqlite3
from typing import Any, Callable

from guangmo.collector.weixin import article_dir
from guangmo.core.config import Config
from guangmo.storage.db import now
from guangmo.storage.repositories import ContentRepo
from guangmo.topics.insights import refresh_insights


class DeleteError(ValueError):
    """文章不存在或删除条件不满足。"""


def _within(path: str, root: str) -> bool:
    """确认待移动的文件位于数据目录内，避免误移其他文件。"""
    try:
        real_path = os.path.normcase(os.path.realpath(path))
        real_root = os.path.normcase(os.path.realpath(root))
        return os.path.commonpath([real_path, real_root]) == real_root
    except (ValueError, OSError):
        return False


def _safe_segment(value: str, fallback: str) -> str:
    cleaned = re.sub(r"[^0-9A-Za-z_-]+", "_", value or "").strip("_")
    return cleaned[:60] or fallback


def _trash_dir(cfg: Config, article_id: int, key: str) -> str:
    root = os.path.join(cfg.data_dir, "trash", "articles")
    os.makedirs(root, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    base = f"{stamp}_{int(article_id)}_{_safe_segment(key, 'article')}"
    target = os.path.join(root, base)
    suffix = 1
    while os.path.exists(target):
        suffix += 1
        target = os.path.join(root, f"{base}_{suffix}")
    os.makedirs(target)
    return target


def _write_notes(trash: str, article: dict[str, Any], files_moved: list[str]) -> None:
    lines = [
        "广莫知识库 · 已删除文稿",
        "",
        f"删除时间：{now()}",
        f"文章 ID：{article.get('id')}",
        f"标题：{article.get('title') or ''}",
        f"文章 key：{article.get('article_key') or ''}",
        f"原文链接：{article.get('source_url') or '—'}",
        f"发布日期：{article.get('pubdate') or '—'}",
        "",
        "已保留的文件：" + ("、".join(files_moved) if files_moved else "无"),
        "",
        "数据库中的文章、段落、修订、归类与专题提及已经删除；",
        "本目录保留正文、配图和原始页面，供必要时人工恢复。",
        "若文章仍在公众号合集中，下一次完整同步可能把它重新收录。",
        "",
    ]
    with open(os.path.join(trash, "说明.txt"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))


def delete_article(conn: sqlite3.Connection, cfg: Config, article_id: int, *,
                   topics_conn: sqlite3.Connection | None = None,
                   log: Callable[[str], None] = lambda _m: None) -> dict[str, Any]:
    """删除一篇文章并返回结果；找不到文章时抛 DeleteError。"""
    row = conn.execute("SELECT * FROM articles WHERE id=?",
                       (int(article_id),)).fetchone()
    if row is None:
        raise DeleteError("文章不存在，可能已经被删除")
    article = dict(row)
    key = str(article.get("article_key") or "")
    title = str(article.get("title") or "未命名文稿")

    blocks = [dict(r) for r in conn.execute(
        "SELECT * FROM article_blocks WHERE article_id=? ORDER BY seq_no",
        (int(article_id),)).fetchall()]
    revisions = [dict(r) for r in conn.execute(
        "SELECT * FROM article_revisions WHERE article_id=? ORDER BY id",
        (int(article_id),)).fetchall()]
    collections = [dict(r) for r in conn.execute(
        "SELECT * FROM article_collections WHERE article_id=?",
        (int(article_id),)).fetchall()]
    mentions: list[dict[str, Any]] = []
    if topics_conn is not None:
        try:
            mentions = [dict(r) for r in topics_conn.execute(
                "SELECT * FROM topic_mentions WHERE article_id=?",
                (int(article_id),)).fetchall()]
        except sqlite3.Error:
            mentions = []

    folder = article_dir(cfg, key)
    markdown_path = str(article.get("markdown_path") or "")
    raw_html_path = str(article.get("raw_html_path") or "")
    candidates: list[str] = []
    if os.path.isdir(folder):
        candidates.append(folder)
    elif markdown_path and os.path.isfile(markdown_path):
        candidates.append(markdown_path)
    if raw_html_path and os.path.isfile(raw_html_path) \
            and os.path.realpath(raw_html_path) not in {
                os.path.realpath(path) for path in candidates}:
        candidates.append(raw_html_path)
    for path in candidates:
        if not _within(path, cfg.weixin_raw_dir):
            raise DeleteError("文章文件不在数据目录内，已停止删除")

    trash = _trash_dir(cfg, int(article_id), key)
    record = {
        "deleted_at": now(),
        "article": article,
        "blocks": blocks,
        "revisions": revisions,
        "collections": collections,
        "topic_mentions": mentions,
        "note": ("数据库记录已删除；正文、配图与原始页面保存在本目录，"
                 "恢复时需要恢复数据库记录或重新导入正文。"),
    }
    with open(os.path.join(trash, "record.json"), "w", encoding="utf-8") as fh:
        json.dump(record, fh, ensure_ascii=False, indent=2)

    moved: list[tuple[str, str]] = []
    moved_names: list[str] = []
    try:
        for path in candidates:
            target = os.path.join(trash, os.path.basename(path))
            shutil.move(path, target)
            moved.append((path, target))
            moved_names.append(os.path.basename(path))
        _write_notes(trash, article, moved_names)

        repo = ContentRepo(conn)
        with conn:
            run_id = repo.start_run("delete")
            conn.execute("DELETE FROM article_collections WHERE article_id=?",
                         (int(article_id),))
            conn.execute("DELETE FROM article_revisions WHERE article_id=?",
                         (int(article_id),))
            conn.execute("DELETE FROM article_blocks WHERE article_id=?",
                         (int(article_id),))
            deleted = conn.execute("DELETE FROM articles WHERE id=?",
                                   (int(article_id),)).rowcount
            if deleted != 1:
                raise DeleteError("文章记录在删除时已不存在")
            repo.finish_run(run_id, found=1,
                            message=f"删除文章《{title}》")
    except Exception:
        for original, target in reversed(moved):
            if os.path.exists(target) and not os.path.exists(original):
                try:
                    shutil.move(target, original)
                except OSError:
                    pass
        raise

    mentions_removed = 0
    warning = ""
    if topics_conn is not None:
        try:
            with topics_conn:
                mentions_removed = topics_conn.execute(
                    "DELETE FROM topic_mentions WHERE article_id=?",
                    (int(article_id),)).rowcount
                try:
                    topics_conn.execute(
                        "DELETE FROM topic_scan_state WHERE article_id=?",
                        (int(article_id),))
                    topics_conn.execute(
                        "DELETE FROM insight_article_state WHERE article_id=?",
                        (int(article_id),))
                except sqlite3.Error:
                    pass
        except sqlite3.Error as exc:
            warning = f"文章已删除，但专题提及清理失败：{exc}"
            log(warning)

        try:
            refresh_insights(cfg, conn, topics_conn, log=log)
        except Exception as exc:  # noqa: BLE001 - 删除已完成，研判可稍后重建
            warning = (warning + "；" if warning else "") + \
                f"文章已删除，但研判报告更新失败：{exc}"
            log(warning)

    log(f"删除文章：《{title}》（回收目录 {trash}）")
    result = {
        "article_id": int(article_id),
        "title": title,
        "article_key": key,
        "trash_dir": trash,
        "files_moved": moved_names,
        "mentions_removed": mentions_removed,
        "paragraphs": len(blocks),
        "revisions": len(revisions),
    }
    if warning:
        result["warning"] = warning
    return result
