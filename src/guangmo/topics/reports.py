# -*- coding: utf-8 -*-
"""周报 / 月报：按 ISO 周与自然月汇总库内文稿。

报告只做统计与摘编，不改写原文：篇目、字数、词条、专题归属和引用句
全部来自既有简报与段落级提及；生成后按 ``(kind, period_key)`` 归档，
内容指纹变化时重新生成并保留同一期的最新版本。
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import sqlite3
from collections import Counter, defaultdict
from typing import Any

from guangmo.storage.db import now
from guangmo.topics import brief as brief_lib

KINDS = {"week": "周报", "month": "月报"}
_WEEK_RE = re.compile(r"^(\d{4})-W(\d{1,2})$")
_MONTH_RE = re.compile(r"^(\d{4})-(\d{1,2})$")


class ReportError(ValueError):
    """周期格式、范围或报告内容不合法。"""


def _clean_kind(kind: str) -> str:
    value = str(kind or "").strip().lower()
    if value not in KINDS:
        raise ReportError("报告类型只有周报（week）和月报（month）。")
    return value


def clean_kind(kind: str) -> str:
    """校验并返回 week / month。"""
    return _clean_kind(kind)


def period_key_for(kind: str, day: dt.date | None = None) -> str:
    """返回某天所属周期的稳定键：2026-W45 / 2026-11。"""
    kind = _clean_kind(kind)
    day = day or dt.date.today()
    if kind == "week":
        iso = day.isocalendar()
        return f"{iso.year:04d}-W{iso.week:02d}"
    return f"{day.year:04d}-{day.month:02d}"


def period_bounds(kind: str, key: str) -> tuple[dt.date, dt.date]:
    """解析周期键，返回 [开始, 结束) 两个本地日期。"""
    kind = _clean_kind(kind)
    key = str(key or "").strip()
    if kind == "week":
        match = _WEEK_RE.match(key)
        if not match:
            raise ReportError("周报周期格式应为 2026-W49。")
        year, week = int(match.group(1)), int(match.group(2))
        try:
            start = dt.date.fromisocalendar(year, week, 1)
        except ValueError as exc:
            raise ReportError(f"{year} 年没有第 {week} 周。") from exc
        return start, start + dt.timedelta(days=7)
    match = _MONTH_RE.match(key)
    if not match:
        raise ReportError("月报周期格式应为 2026-11。")
    year, month = int(match.group(1)), int(match.group(2))
    if not 1 <= month <= 12:
        raise ReportError(f"{year} 年没有第 {month} 月。")
    start = dt.date(year, month, 1)
    end = dt.date(year + 1, 1, 1) if month == 12 else dt.date(year, month + 1, 1)
    return start, end


def _ts_bounds(start: dt.date, end: dt.date) -> tuple[int, int]:
    begin = dt.datetime.combine(start, dt.time.min)
    finish = dt.datetime.combine(end, dt.time.min)
    return int(begin.timestamp()), int(finish.timestamp())


def _date_of(ts: Any) -> dt.date | None:
    try:
        return dt.date.fromtimestamp(int(ts))
    except (OverflowError, OSError, TypeError, ValueError):
        return None


def _date_text(day: dt.date) -> str:
    return day.strftime("%Y-%m-%d")


def _range_label(start: dt.date, end: dt.date) -> str:
    """end 为开区间，展示时换算成最后一天，如 11 月 1 日–11 月 30 日。"""
    last = end - dt.timedelta(days=1) if end > start else end
    if last.year != start.year:
        return (f"{start.year} 年 {start.month} 月 {start.day} 日–"
                f"{last.year} 年 {last.month} 月 {last.day} 日")
    return f"{start.month} 月 {start.day} 日–{last.month} 月 {last.day} 日"


def period_label(kind: str, start: dt.date, end: dt.date) -> str:
    kind = _clean_kind(kind)
    if kind == "week":
        iso = start.isocalendar()
        return f"{iso.year} 年第 {iso.week} 周（{_range_label(start, end)}）"
    return f"{start.year} 年 {start.month} 月（{_range_label(start, end)}）"


def report_title(kind: str, start: dt.date) -> str:
    kind = _clean_kind(kind)
    if kind == "week":
        iso = start.isocalendar()
        return f"广莫曰 · {iso.year} 年第 {iso.week} 周周报"
    return f"广莫曰 · {start.year} 年 {start.month} 月月报"


def _ready_docs(content_conn: sqlite3.Connection, start: dt.date,
                end: dt.date) -> list[dict[str, Any]]:
    begin, finish = _ts_bounds(start, end)
    rows = content_conn.execute(
        "SELECT id, title, pubdate, char_count, text_hash FROM articles "
        "WHERE pubdate >= ? AND pubdate < ? ORDER BY pubdate, id",
        (begin, finish)).fetchall()
    return [dict(row) for row in rows]


def available_periods(content_conn: sqlite3.Connection,
                      topics_conn: sqlite3.Connection,
                      kind: str, limit: int = 120) -> list[dict[str, Any]]:
    """列出有文稿或有归档的周期，供生成报告时选择。"""
    kind = _clean_kind(kind)
    buckets: dict[str, dict[str, Any]] = {}
    rows = content_conn.execute(
        "SELECT id, pubdate FROM articles WHERE pubdate IS NOT NULL "
        "ORDER BY pubdate").fetchall()
    for row in rows:
        day = _date_of(row["pubdate"])
        if day is None:
            continue
        key = period_key_for(kind, day)
        start, end = period_bounds(kind, key)
        bucket = buckets.setdefault(key, {
            "key": key, "start": start.isoformat(), "end": end.isoformat(),
            "label": period_label(kind, start, end),
            "article_count": 0, "report_id": None,
        })
        bucket["article_count"] += 1

    for row in topics_conn.execute(
            "SELECT id, period_key, period_start, period_end, article_count "
            "FROM reports WHERE kind=? ORDER BY period_start DESC", (kind,)):
        key = str(row["period_key"])
        bucket = buckets.setdefault(key, {
            "key": key, "start": str(row["period_start"]),
            "end": str(row["period_end"]),
            "label": period_label(kind, dt.date.fromisoformat(row["period_start"]),
                                  dt.date.fromisoformat(row["period_end"])),
            "article_count": int(row["article_count"] or 0), "report_id": None,
        })
        bucket["report_id"] = int(row["id"])
    ordered = sorted(buckets.values(), key=lambda item: item["key"],
                     reverse=True)
    return ordered[:max(1, limit)]


def _fingerprint(kind: str, key: str, docs: list[dict[str, Any]]) -> str:
    digest = hashlib.sha1()
    digest.update(f"{kind}|{key}".encode("utf-8"))
    for doc in docs:
        digest.update(
            f"|{doc['id']}:{doc.get('text_hash') or ''}".encode("utf-8"))
    return digest.hexdigest()


def _compact_article(brief: dict[str, Any]) -> dict[str, Any]:
    return {
        "article_id": int(brief["article_id"]),
        "title": str(brief.get("title") or "未命名文稿"),
        "date": str(brief.get("date") or ""),
        "chars": int(brief.get("chars") or 0),
        "paragraphs": int(brief.get("paragraphs") or 0),
        "mentions": int(brief.get("mentions") or 0),
        "scanned": bool(brief.get("scanned")),
        "collection": str(brief.get("collection") or ""),
        "collection_color": str(brief.get("collection_color") or "#8A8178"),
        "lead": str(brief.get("lead") or ""),
        "summary": str(brief.get("summary") or ""),
        "cards": [
            {
                "key": str(card.get("key") or ""),
                "name": str(card.get("name") or ""),
                "color": str(card.get("color") or "#AE8A45"),
                "strength": str(card.get("strength") or ""),
                "mention_count": int(card.get("mention_count") or 0),
            }
            for card in brief.get("cards") or []
        ],
        "quotes": [
            {"text": str(quote.get("text") or "")}
            for quote in (brief.get("quotes") or [])[:2]
            if str(quote.get("text") or "").strip()
        ],
    }


def _aggregate_themes(briefs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    themes: dict[str, dict[str, Any]] = {}
    for brief in briefs:
        for card in brief.get("cards") or []:
            key = str(card.get("key") or card.get("name") or "")
            if not key:
                continue
            theme = themes.setdefault(key, {
                "key": key,
                "name": str(card.get("name") or key),
                "color": str(card.get("color") or "#AE8A45"),
                "mention_count": 0,
                "segments": 0,
                "article_count": 0,
                "main_count": 0,
                "words": Counter(),
            })
            theme["mention_count"] += int(card.get("mention_count") or 0)
            theme["segments"] += int(card.get("segments") or 0)
            theme["article_count"] += 1
            if str(card.get("strength")) == "主要":
                theme["main_count"] += 1
            for word in card.get("words") or []:
                theme["words"][str(word.get("name") or "")] += int(
                    word.get("count") or 0)
    result = []
    for theme in themes.values():
        words = [{"name": name, "count": count}
                 for name, count in theme["words"].most_common(6) if name]
        result.append({
            **{k: v for k, v in theme.items() if k != "words"},
            "strength": "主线" if theme["main_count"] else "涉及",
            "words": words,
        })
    result.sort(key=lambda item: (-item["article_count"],
                                  -item["mention_count"], item["name"]))
    return result


def _aggregate_entities(briefs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[str, dict[str, Any]] = {}
    for brief in briefs:
        for item in (brief.get("entities") or {}).get("all") or []:
            code = str(item.get("dimension_code") or "")
            if not code:
                continue
            group = groups.setdefault(code, {
                "code": code,
                "name": str(item.get("dimension") or code),
                "color": str(item.get("color") or "#AE8A45"),
                "count": 0,
                "articles": set(),
                "items": {},
            })
            name = str(item.get("name") or "")
            if not name:
                continue
            entry = group["items"].setdefault(name, {
                "name": name, "count": 0, "article_count": 0,
                "first_seen": False, "rare": False,
            })
            entry["count"] += int(item.get("count") or 0)
            entry["article_count"] += 1
            entry["first_seen"] = entry["first_seen"] or bool(
                item.get("first_seen"))
            entry["rare"] = entry["rare"] or bool(item.get("rare"))
            group["count"] += int(item.get("count") or 0)
            group["articles"].add(int(brief["article_id"]))
    result = []
    for group in groups.values():
        items = sorted(group["items"].values(),
                       key=lambda item: (-item["count"], item["name"]))
        result.append({
            "code": group["code"], "name": group["name"],
            "color": group["color"], "count": group["count"],
            "article_count": len(group["articles"]), "items": items,
        })
    result.sort(key=lambda group: (-group["count"], group["name"]))
    return result


def _aggregate_collections(articles: list[dict[str, Any]]) -> list[dict[str, Any]]:
    counts: Counter[str] = Counter()
    colors: dict[str, str] = {}
    for article in articles:
        name = str(article.get("collection") or "").strip()
        if not name:
            continue
        counts[name] += 1
        colors.setdefault(name, str(article.get("collection_color")
                                   or "#8A8178"))
    return [{"name": name, "count": count, "color": colors[name]}
            for name, count in counts.most_common()]


def _aggregate_quotes(briefs: list[dict[str, Any]],
                      limit: int = 8) -> list[dict[str, Any]]:
    scored = []
    for brief in briefs:
        for quote in brief.get("quotes") or []:
            text = str(quote.get("text") or "").strip()
            if not text:
                continue
            scored.append({
                "text": text,
                "score": int(quote.get("score") or 0),
                "entities": [str(item) for item in quote.get("entities") or []],
                "article_id": int(brief["article_id"]),
                "title": str(brief.get("title") or ""),
                "date": str(brief.get("date") or ""),
            })
    scored.sort(key=lambda item: (-item["score"], -item["article_id"]))
    picked, seen = [], set()
    for item in scored:
        marker = item["text"][:24]
        if marker in seen:
            continue
        seen.add(marker)
        picked.append(item)
        if len(picked) >= limit:
            break
    return picked


def _aggregate_bridges(briefs: list[dict[str, Any]],
                       limit: int = 4) -> list[dict[str, Any]]:
    bridges: dict[tuple[str, str], dict[str, Any]] = {}
    for brief in briefs:
        for bridge in brief.get("bridges") or []:
            key = (str(bridge.get("left") or ""), str(bridge.get("right") or ""))
            if not key[0] or not key[1]:
                continue
            item = bridges.setdefault(key, {
                "left": key[0], "left_color": str(bridge.get("left_color")
                                                  or "#AE8A45"),
                "right": key[1], "right_color": str(bridge.get("right_color")
                                                    or "#AE8A45"),
                "segments": 0, "article_count": 0, "pairs": Counter(),
            })
            item["segments"] += int(bridge.get("segments") or 0)
            item["article_count"] += 1
            for pair in bridge.get("pairs") or []:
                item["pairs"][(str(pair.get("a") or ""),
                               str(pair.get("b") or ""))] += int(
                    pair.get("count") or 0)
    result = []
    for item in bridges.values():
        result.append({
            "left": item["left"], "left_color": item["left_color"],
            "right": item["right"], "right_color": item["right_color"],
            "segments": item["segments"],
            "article_count": item["article_count"],
            "pairs": [{"a": a, "b": b, "count": count}
                      for (a, b), count in item["pairs"].most_common(3)],
        })
    result.sort(key=lambda item: (-item["segments"], -item["article_count"]))
    return result[:limit]


def _previous_snapshot(topics_conn: sqlite3.Connection, kind: str,
                       start: dt.date) -> dict[str, Any] | None:
    row = topics_conn.execute(
        "SELECT content_json FROM reports WHERE kind=? AND period_start<? "
        "ORDER BY period_start DESC LIMIT 1",
        (kind, start.isoformat())).fetchone()
    if not row:
        return None
    try:
        data = json.loads(row["content_json"])
    except (TypeError, json.JSONDecodeError):
        return None
    return {
        "period_key": str(data.get("period_key") or ""),
        "period_label": str(data.get("period_label") or ""),
        "article_count": int(data.get("article_count") or 0),
        "char_count": int(data.get("char_count") or 0),
    }


def _overview(kind: str, start: dt.date, end: dt.date,
              articles: list[dict[str, Any]],
              themes: list[dict[str, Any]],
              entity_groups: list[dict[str, Any]],
              quotes: list[dict[str, Any]],
              previous: dict[str, Any] | None) -> str:
    kind_label = KINDS[kind]
    chars = sum(int(article.get("chars") or 0) for article in articles)
    parts = [f"本期{kind_label}收录 {len(articles)} 篇文稿，"
             f"共 {chars:,} 字（{_range_label(start, end)}）。"]
    if previous:
        delta = len(articles) - int(previous.get("article_count") or 0)
        if delta > 0:
            parts.append(f"较上期多 {delta} 篇，更新节奏在加快。")
        elif delta < 0:
            parts.append(f"较上期少 {abs(delta)} 篇，本期更偏整理与补记。")
        else:
            parts.append("篇数与上期持平。")
    if themes:
        names = "、".join(f"「{theme['name']}」" for theme in themes[:3])
        parts.append(f"讨论主要集中在{names}；"
                     f"其中「{themes[0]['name']}」覆盖 "
                     f"{themes[0]['article_count']} 篇，是本期主线。")
    else:
        parts.append("本期文稿没有落入四个研判专题，更像个案记录或方法补记。")
    flat = [item for group in entity_groups for item in group["items"]]
    if flat:
        top = sorted(flat, key=lambda item: (-item["count"], item["name"]))[:4]
        parts.append("反复出现的词条有" + "、".join(
            f"「{item['name']}」({item['count']} 次)" for item in top) + "。")
        first = [item["name"] for item in flat if item.get("first_seen")]
        if first:
            parts.append("全库首次出现的词条：" + "、".join(
                f"「{name}」" for name in first[:6]) + "。")
        else:
            parts.append("本期没有全库首次出现的词条，主要是既有词的重新组合。")
    if quotes:
        parts.append(f"最值得回看的一句出自《{quotes[0]['title']}》："
                     f"「{quotes[0]['text']}」")
    return "\n\n".join(parts)


def build_report(content_conn: sqlite3.Connection,
                 topics_conn: sqlite3.Connection, kind: str,
                 key: str) -> dict[str, Any]:
    kind = _clean_kind(kind)
    start, end = period_bounds(kind, key)
    key = period_key_for(kind, start)
    docs = _ready_docs(content_conn, start, end)
    label = period_label(kind, start, end)
    base = {
        "kind": kind,
        "kind_label": KINDS[kind],
        "period_key": key,
        "period_start": start.isoformat(),
        "period_end": end.isoformat(),
        "period_label": label,
        "title": report_title(kind, start),
        "generated_at": now(),
        "fingerprint": _fingerprint(kind, key, docs),
        "article_count": 0,
        "char_count": 0,
        "scanned_count": 0,
        "articles": [],
        "themes": [],
        "entity_groups": [],
        "entities": {"total_distinct": 0, "first_seen": [], "rare": []},
        "collections": [],
        "quotes": [],
        "bridges": [],
        "previous": None,
        "changes": {"article_delta": 0, "char_delta": 0},
        "overview": f"本期{label}还没有已入库的文稿。",
    }
    if not docs:
        return base

    briefs = brief_lib.build_briefs_for_articles(
        content_conn, topics_conn, [int(doc["id"]) for doc in docs])
    if not briefs:
        return base
    briefs.sort(key=lambda item: (str(item.get("date") or ""),
                                  int(item["article_id"])))
    articles = [_compact_article(brief) for brief in briefs]
    themes = _aggregate_themes(briefs)
    entity_groups = _aggregate_entities(briefs)
    collections = _aggregate_collections(articles)
    quotes = _aggregate_quotes(briefs)
    bridges = _aggregate_bridges(briefs)
    previous = _previous_snapshot(topics_conn, kind, start)

    flat = [item for group in entity_groups for item in group["items"]]
    first_seen = [item["name"] for item in flat if item.get("first_seen")]
    rare = [item["name"] for item in flat if item.get("rare")]
    char_count = sum(article["chars"] for article in articles)
    base.update({
        "article_count": len(articles),
        "char_count": char_count,
        "scanned_count": sum(1 for brief in briefs if brief.get("scanned")),
        "articles": articles,
        "themes": themes,
        "entity_groups": entity_groups,
        "entities": {
            "total_distinct": len(flat),
            "first_seen": first_seen,
            "rare": rare,
        },
        "collections": collections,
        "quotes": quotes,
        "bridges": bridges,
        "previous": previous,
        "changes": {
            "article_delta": len(articles) - int(
                (previous or {}).get("article_count") or 0),
            "char_delta": char_count - int(
                (previous or {}).get("char_count") or 0),
        },
    })
    base["overview"] = _overview(kind, start, end, articles, themes,
                                 entity_groups, quotes, previous)
    return base


def save_report(topics_conn: sqlite3.Connection,
                report: dict[str, Any]) -> int:
    kind = _clean_kind(str(report.get("kind") or ""))
    key = str(report.get("period_key") or "").strip()
    if not key:
        raise ReportError("报告缺少周期。")
    stamp = now()
    generated_at = str(report.get("generated_at") or stamp)
    payload = json.dumps(report, ensure_ascii=False, sort_keys=True)
    with topics_conn:
        topics_conn.execute(
            "INSERT INTO reports(kind, period_key, period_start, period_end, "
            "title, article_count, char_count, fingerprint, content_json, "
            "generated_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(kind, period_key) DO UPDATE SET "
            "period_start=excluded.period_start, "
            "period_end=excluded.period_end, title=excluded.title, "
            "article_count=excluded.article_count, "
            "char_count=excluded.char_count, "
            "fingerprint=excluded.fingerprint, "
            "content_json=excluded.content_json, "
            "generated_at=excluded.generated_at, updated_at=excluded.updated_at",
            (kind, key, str(report.get("period_start") or ""),
             str(report.get("period_end") or ""),
             str(report.get("title") or ""),
             int(report.get("article_count") or 0),
             int(report.get("char_count") or 0),
             str(report.get("fingerprint") or ""), payload,
             generated_at, stamp))
        row = topics_conn.execute(
            "SELECT id FROM reports WHERE kind=? AND period_key=?",
            (kind, key)).fetchone()
    if row is None:
        raise ReportError("报告保存失败。")
    return int(row["id"])


def list_reports(topics_conn: sqlite3.Connection,
                 kind: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
    sql = ("SELECT id, kind, period_key, period_start, period_end, title, "
           "article_count, char_count, generated_at, updated_at "
           "FROM reports")
    params: list[Any] = []
    if kind:
        sql += " WHERE kind=?"
        params.append(_clean_kind(kind))
    sql += " ORDER BY period_start DESC, id DESC LIMIT ?"
    params.append(max(1, int(limit)))
    result = []
    for row in topics_conn.execute(sql, params):
        item = dict(row)
        item["kind_label"] = KINDS.get(str(item.get("kind") or ""), "报告")
        try:
            start = dt.date.fromisoformat(str(item["period_start"]))
            end = dt.date.fromisoformat(str(item["period_end"]))
            item["period_label"] = period_label(
                str(item["kind"]), start, end)
        except (ValueError, KeyError):
            item["period_label"] = str(item.get("period_key") or "")
        result.append(item)
    return result


def get_report(topics_conn: sqlite3.Connection,
               report_id: int) -> dict[str, Any] | None:
    row = topics_conn.execute(
        "SELECT * FROM reports WHERE id=?", (int(report_id),)).fetchone()
    if row is None:
        return None
    try:
        report = json.loads(row["content_json"])
    except (TypeError, json.JSONDecodeError):
        return None
    if not isinstance(report, dict):
        return None
    report["id"] = int(row["id"])
    report["fingerprint"] = str(row["fingerprint"] or "")
    report["generated_at"] = str(row["generated_at"] or "")
    report["updated_at"] = str(row["updated_at"] or "")
    try:
        start = dt.date.fromisoformat(str(report.get("period_start")
                                          or row["period_start"]))
        end = dt.date.fromisoformat(str(report.get("period_end")
                                        or row["period_end"]))
        report["period_label"] = period_label(
            str(report.get("kind") or row["kind"]), start, end)
    except (KeyError, TypeError, ValueError):
        pass
    return report


def find_report(topics_conn: sqlite3.Connection, kind: str,
                key: str) -> dict[str, Any] | None:
    kind = _clean_kind(kind)
    row = topics_conn.execute(
        "SELECT id FROM reports WHERE kind=? AND period_key=?",
        (kind, str(key or "").strip())).fetchone()
    return get_report(topics_conn, int(row["id"])) if row else None


def load_originals(content_conn: sqlite3.Connection,
                   report: dict[str, Any]) -> dict[int, dict[str, Any]]:
    """读取报告所涉文章的库内原文，供 PDF 附录使用。"""
    ids: list[int] = []
    for article in report.get("articles") or []:
        article_id = int(article.get("article_id") or 0)
        if article_id and article_id not in ids:
            ids.append(article_id)
    originals: dict[int, dict[str, Any]] = {}
    if not ids:
        return originals
    placeholders = ",".join("?" for _ in ids)
    rows = content_conn.execute(
        f"SELECT id, title, pubdate, text_content, text_hash, source_url "
        f"FROM articles WHERE id IN ({placeholders})", ids).fetchall()
    for row in rows:
        originals[int(row["id"])] = {
            "title": str(row["title"] or ""),
            "pubdate": int(row["pubdate"] or 0),
            "text": str(row["text_content"] or ""),
            "text_hash": str(row["text_hash"] or ""),
            "source_url": str(row["source_url"] or ""),
        }
    return originals


def render_markdown(report: dict[str, Any]) -> str:
    """纯文本 / Markdown 版本，便于复制与归档。"""
    lines = [f"# {report.get('title') or '知识库报告'}",
             "", f"**周期：** {report.get('period_label') or ''}",
             f"**统计：** {int(report.get('article_count') or 0)} 篇 · "
             f"{int(report.get('char_count') or 0):,} 字",
             "", "## 本期综述", ""]
    lines.append(str(report.get("overview") or "").strip())
    lines.extend(["", "## 专题分布", ""])
    if report.get("themes"):
        for theme in report["themes"]:
            words = "、".join(f"{word['name']}({word['count']})"
                             for word in (theme.get("words") or [])[:5])
            lines.append(
                f"- **{theme['name']}**（{theme['strength']}）："
                f"{theme['article_count']} 篇 · {theme['mention_count']} 次提及"
                + (f"；{words}" if words else ""))
    else:
        lines.append("- 本期没有命中研判专题。")
    lines.extend(["", "## 词条", ""])
    if report.get("entity_groups"):
        for group in report["entity_groups"]:
            names = "、".join(
                f"{item['name']}({item['count']})"
                + ("（首次）" if item.get("first_seen") else
                   "（罕见）" if item.get("rare") else "")
                for item in group["items"][:10])
            lines.append(f"- **{group['name']}**：{names}")
    else:
        lines.append("- 本期没有词条数据。")
    lines.extend(["", "## 文稿", ""])
    for article in report.get("articles") or []:
        lines.append(f"### {article['title']}")
        meta = [article.get("date"), f"{int(article.get('chars') or 0):,} 字"]
        if article.get("collection"):
            meta.append(str(article["collection"]))
        lines.append(" · ".join(item for item in meta if item))
        lines.append("")
        lines.append(str(article.get("summary") or ""))
        if article.get("lead"):
            lines.extend(["", f"> {article['lead']}"])
        lines.append("")
    if report.get("quotes"):
        lines.extend(["## 可回原文的引用", ""])
        for quote in report["quotes"]:
            lines.append(f"- 「{quote['text']}」——《{quote['title']}》")
        lines.append("")
    return "\n".join(lines)
