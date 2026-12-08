# -*- coding: utf-8 -*-
"""粘贴正文补录：微信提示验证或不让下载时，绕过抓取直接存入正文。

微信有时会对单篇文章返回“环境异常”验证页，自动抓取拿不到正文。此时可以在
微信里打开文章、复制全文，粘贴到采集管理页。本模块只处理本地文本：
不访问网络、不下载图片；写完正文后由调用方补做专题扫描与文集归类。

有原文链接或能按标题对上合集条目时，沿用公众号文章的 key，后续自动采集
可以继续更新它；没有对应条目时按“标题 + 发布时间”生成稳定的 key，
重复粘贴同一篇只会更新，不会重复入库。
"""
from __future__ import annotations

import datetime
import hashlib
import html
import os
import re
import sqlite3
import unicodedata
from typing import Any, Callable

from guangmo.collector.weixin import (
    article_dir, article_key_for, normalize_url, parse_album_entry_url,
)
from guangmo.core.config import Config
from guangmo.core.textutil import fmt_datetime
from guangmo.storage.db import now
from guangmo.storage.repositories import ContentRepo

MAX_TITLE = 200
MAX_CONTENT = 200_000
MIN_CONTENT = 10

# 从微信页面复制时偶尔会带上的界面文字，不是正文。
NOISE_LINES = {
    "预览时标签不可点",
    "向上滑动看下一个",
    "继续滑动看下一个",
    "轻点两下取消赞",
    "轻点两下取消在看",
}


class PasteError(ValueError):
    """粘贴内容不满足入库条件。"""


def normalize_source_url(raw: str) -> str:
    """把粘贴的链接规范成公众号文章地址；不是公众号链接时返回空串。"""
    return normalize_url(html.unescape((raw or "").strip()))


def parse_pubdate(raw: str) -> int | None:
    """解析 YYYY-MM-DD、YYYY-MM-DD HH:MM 或 datetime-local 的值。"""
    text = (raw or "").strip().replace("T", " ")
    if not text:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return int(datetime.datetime.strptime(text, fmt).timestamp())
        except ValueError:
            continue
    return None


def _clean_lines(content: str) -> list[str]:
    text = (content.replace("\r\n", "\n").replace("\r", "\n")
            .replace("​", "").replace("﻿", "")
            .replace("\xa0", " "))
    lines: list[str] = []
    for raw in text.split("\n"):
        line = raw.strip()
        if not line or line in NOISE_LINES:
            continue
        lines.append(line)
    return lines


def prepare_paste(title: str, content: str) -> tuple[str, list[str]]:
    """返回最终标题和非空正文段落；标题留空时取正文第一行。"""
    lines = _clean_lines(content)
    if not lines:
        raise PasteError("正文为空，请先粘贴文章内容。")

    title = re.sub(r"\s+", " ", (title or "")).strip()
    if not title:
        first = lines[0]
        if len(first) <= 80:
            title = first
            lines = lines[1:]
        else:
            title = first[:40].rstrip() + "…"
    elif lines[0] == title:
        # 整篇复制时第一行通常就是标题，避免阅读器里重复显示。
        lines = lines[1:]

    if not lines:
        raise PasteError("只有标题，没有可入库的正文。")
    total = sum(len(line) for line in lines)
    if total < MIN_CONTENT:
        raise PasteError(f"正文太短，至少需要 {MIN_CONTENT} 个字。")
    if total > MAX_CONTENT:
        raise PasteError(f"正文过长（超过 {MAX_CONTENT} 字），请分段导入。")
    if len(title) > MAX_TITLE:
        title = title[:MAX_TITLE].rstrip()
    return title, lines


def _norm_title(value: str) -> str:
    """标题比对时去掉空白和首尾标点，避免“标题。”与“标题”被当成两篇。"""
    text = re.sub(r"\s+", "", (value or "")
                  .replace("​", "").replace("﻿", ""))
    start, end = 0, len(text)
    while start < end and unicodedata.category(text[start]).startswith("P"):
        start += 1
    while end > start and unicodedata.category(text[end - 1]).startswith("P"):
        end -= 1
    return text[start:end]


def _match_existing_article(conn: sqlite3.Connection, title: str
                            ) -> sqlite3.Row | None:
    """按标题找唯一已有文章，优先有原文链接的那条，避免重复入库。"""
    wanted = _norm_title(title)
    if not wanted:
        return None
    rows = conn.execute(
        "SELECT id, article_key, title, source_url FROM articles").fetchall()
    matches = [row for row in rows
               if _norm_title(str(row["title"] or "")) == wanted]
    if len(matches) == 1:
        return matches[0]
    sourced = [row for row in matches
               if str(row["source_url"] or "").strip()]
    return sourced[0] if len(sourced) == 1 else None


def _match_album_entry(conn: sqlite3.Connection, title: str
                       ) -> sqlite3.Row | None:
    """按标题匹配唯一的合集条目，让粘贴稿和「待补文章」对齐。"""
    rows = conn.execute(
        "SELECT article_key, title, url FROM album_entries "
        "WHERE in_scope=1").fetchall()
    wanted = _norm_title(title)
    matches = [row for row in rows
               if _norm_title(str(row["title"] or "")) == wanted]
    return matches[0] if len(matches) == 1 else None


def _safe_wx_part(value: str) -> bool:
    """公众号参数只允许常见字符，避免拼进 article_key 后影响文件路径。"""
    return bool(re.fullmatch(r"[0-9A-Za-z_=\-]+", value or ""))


def _identity(conn: sqlite3.Connection, title: str, url: str, pubdate: int
              ) -> tuple[str, str, dict[str, str], bool, bool]:
    """返回 (key, source_url, 公众号参数, 对齐合集, 对齐已有文章)。"""
    existing = _match_existing_article(conn, title)
    if existing is not None:
        entry_url = normalize_url(str(existing["source_url"] or "")) or url
        parts = parse_album_entry_url(entry_url) if entry_url else {}
        return str(existing["article_key"]), entry_url, parts, False, True

    if url:
        parts = parse_album_entry_url(url)
        if (parts["biz"] and parts["mid"] and parts["idx"]
                and all(_safe_wx_part(parts[key])
                        for key in ("biz", "mid", "idx"))):
            key = article_key_for(parts["biz"], parts["mid"], parts["idx"],
                                  parts["sn"] or url)
            return key, url, parts, False, False

    matched = _match_album_entry(conn, title)
    if matched is not None:
        entry_url = normalize_url(str(matched["url"] or "")) or url
        parts = parse_album_entry_url(entry_url) if entry_url else {}
        return str(matched["article_key"]), entry_url, parts, True, False

    if url:
        return article_key_for("", "", "", url), url, {}, False, False

    seed = f"{title}|{int(pubdate)}"
    digest = hashlib.sha256(seed.encode("utf-8")).hexdigest()[:16]
    return f"paste_{digest}", "", {}, False, False


def _write_markdown(cfg: Config, key: str, title: str, account: str,
                    author: str, pubdate: int, source_url: str,
                    paragraphs: list[str]) -> str:
    target_dir = article_dir(cfg, key)
    os.makedirs(target_dir, exist_ok=True)
    lines = [f"# {title}", "", f"- 公众号：{account}"]
    if author:
        lines.append(f"- 作者：{author}")
    lines.append("- 发布时间：" + fmt_datetime(pubdate))
    if source_url:
        lines.append(f"- 原文链接：{source_url}")
    lines.append("- 收录方式：粘贴正文补录")
    lines += ["", "---", ""]
    for paragraph in paragraphs:
        lines += [paragraph, ""]
    path = os.path.join(target_dir, "article.md")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))
    return path


def import_pasted_article(conn: sqlite3.Connection, cfg: Config, *,
                          title: str, content: str, pubdate: int,
                          author: str = "", source_url: str = "",
                          log: Callable[[str], None] = lambda _m: None
                          ) -> dict[str, Any]:
    """把粘贴的正文写入内容库与 data/weixin/。

    返回 status：new / updated / unchanged。正文未变化时只刷新检查时间。
    """
    title, paragraphs = prepare_paste(title, content)
    url = normalize_source_url(source_url)
    key, source_url, parts, album_matched, existing_matched = _identity(
        conn, title, url, pubdate)
    account = (cfg.account_name or "未知公众号").strip()
    author = (author or "").strip()[:100]
    text_content = "\n".join(paragraphs)
    text_hash = hashlib.sha256(text_content.encode("utf-8")).hexdigest()
    char_count = sum(len(line) for line in paragraphs)

    repo = ContentRepo(conn)
    existing = repo.get_article_by_key(key)
    if existing and existing["text_hash"] == text_hash:
        with conn:
            conn.execute(
                "UPDATE articles SET last_checked_at=?, updated_at=? WHERE id=?",
                (now(), now(), int(existing["id"])))
        log(f"  粘贴正文未变化：《{title}》")
        return {
            "article_id": int(existing["id"]), "article_key": key,
            "status": "unchanged", "title": title, "chars": char_count,
            "paragraphs": len(paragraphs), "pubdate": pubdate,
            "source_url": source_url, "album_matched": album_matched,
            "existing_matched": existing_matched,
        }

    markdown_path = _write_markdown(cfg, key, title, account, author,
                                    pubdate, source_url, paragraphs)
    blocks = [{"seq_no": index, "kind": "text", "text": line}
              for index, line in enumerate(paragraphs)]
    data = {
        "article_key": key,
        "biz": parts.get("biz") or "",
        "mid": parts.get("mid") or "",
        "idx": parts.get("idx") or "",
        "sn": parts.get("sn") or "",
        "title": title,
        "account": account,
        "author": author,
        "digest": paragraphs[0][:120],
        "pubdate": pubdate,
        "source_url": source_url,
        "cover_url": (existing["cover_url"] if existing else "") or "",
        "text_content": text_content,
        "text_hash": text_hash,
        "char_count": char_count,
        "paragraph_count": len(paragraphs),
        "image_count": 0,
        "raw_html_path": (existing["raw_html_path"] if existing else "") or "",
        "markdown_path": markdown_path,
        "first_collected_at": (existing["first_collected_at"]
                               if existing else now()),
        "last_checked_at": now(),
        "last_error": None,
    }
    with conn:
        article_id, created, old = repo.upsert_article(data)
        if old and old.get("text_hash") and old["text_hash"] != text_hash:
            repo.add_revision(article_id, old["text_hash"],
                              old.get("text_content") or "", "粘贴正文更新")
        repo.replace_blocks(article_id, blocks)

    status = "new" if created else "updated"
    detail = "新增" if created else "更新"
    extra = ""
    if existing_matched:
        extra = "，已对齐已有文章"
    elif album_matched:
        extra = "，已对齐合集条目"
    if existing and int(existing["image_count"] or 0) > 0:
        extra += "，原配图不再出现在正文中（文件仍保留）"
    log(f"  粘贴{detail}：《{title}》（{char_count} 字，"
        f"{len(paragraphs)} 段{extra}）")
    return {
        "article_id": article_id, "article_key": key, "status": status,
        "title": title, "chars": char_count, "paragraphs": len(paragraphs),
        "pubdate": pubdate, "source_url": source_url,
        "album_matched": album_matched,
        "existing_matched": existing_matched,
        "removed_images": int(existing["image_count"] or 0) if existing else 0,
    }
