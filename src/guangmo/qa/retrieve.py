# -*- coding: utf-8 -*-
"""本地检索：从文章、专题提及和文集分类中找出可引用的原文片段。

检索不调用模型，结果可复现。关键词命中只是入口，最终送给问答模型的
是文章原始段落，并要求回答逐条标注 [S1]、[S2]。
"""
from __future__ import annotations

import datetime
import re
import sqlite3
from dataclasses import dataclass, field
from typing import Any

from guangmo.storage.repositories import ContentRepo

MAX_PASSAGES = 12
MAX_PASSAGE_CHARS = 620
WINDOW_RADIUS = 1

STOP_PHRASES = sorted([
    "知识库", "广莫知识库", "广莫曰", "广莫道长", "这篇文章", "那篇文章",
    "文中", "作者", "原文", "观点", "内容", "问题", "回答", "告诉我",
    "帮我", "一下", "怎么样", "为什么", "是什么", "有什么", "有哪些",
    "如何", "怎么", "哪些", "是否", "能不能", "可不可以", "请问",
    "根据", "结合", "谈谈", "说说", "分析", "总结", "概括", "解释",
    "以及", "还有", "但是", "不过", "因为", "所以", "如果", "那么",
], key=len, reverse=True)

BROAD_WORDS = ("主要", "总体", "整体", "核心", "总结", "概括", "讲了什么",
               "说了什么", "是什么", "有哪些", "脉络", "思想")

INTENTS: dict[str, list[str]] = {
    "有用无用": ["有用之人", "无用之人", "无用之用", "有用", "无用",
                 "儒家", "道家", "佛教", "现代性"],
    "定价边界": ["定价", "日常生活", "工作", "金钱", "市场", "边界",
                 "幸福", "时间", "精力", "人脉", "体制"],
    "劳动爱好": ["劳动", "生产力", "爱好", "输入型爱好", "输出型爱好",
                 "共产主义", "马克思", "按需分配", "自由时间", "旧式分工"],
    "修行工夫": ["修行", "工夫", "写作", "抄写", "书法", "艺术", "凝视",
                 "发愿", "审美", "经典", "业余"],
}


@dataclass
class Passage:
    article_id: int
    title: str
    pubdate: str
    seq_no: int
    text: str
    entities: list[str] = field(default_factory=list)
    source: str = ""
    collection: str = ""
    ref: str = ""
    href: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "article_id": self.article_id,
            "title": self.title,
            "pubdate": self.pubdate,
            "seq_no": self.seq_no,
            "text": self.text,
            "entities": list(self.entities),
            "source": self.source,
            "collection": self.collection,
            "ref": self.ref,
            "href": self.href,
        }


@dataclass
class RetrievalResult:
    passages: list[Passage]
    overview: str
    matched: list[str]
    suggestions: list[str]
    broad: bool = False


def _fmt_date(value: Any) -> str:
    try:
        return datetime.date.fromtimestamp(int(value)).strftime("%Y-%m-%d")
    except (TypeError, ValueError, OSError, OverflowError):
        return "日期未知"


def load_catalog(topics_conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = topics_conn.execute(
        "SELECT e.id, e.name, e.dimension_code, e.summary, "
        "d.name AS dimension_name, "
        "GROUP_CONCAT(a.alias, '||') AS aliases "
        "FROM topic_entities e "
        "JOIN topic_dimensions d ON d.code=e.dimension_code "
        "LEFT JOIN topic_aliases a ON a.entity_id=e.id "
        "GROUP BY e.id ORDER BY e.id").fetchall()
    catalog: list[dict[str, Any]] = []
    for row in rows:
        aliases = [str(row["name"])]
        for alias in str(row["aliases"] or "").split("||"):
            alias = alias.strip()
            if alias and alias not in aliases:
                aliases.append(alias)
        catalog.append({
            "id": int(row["id"]),
            "name": str(row["name"]),
            "dimension": str(row["dimension_name"] or ""),
            "summary": str(row["summary"] or ""),
            "aliases": aliases,
        })
    return catalog


def match_entities(question: str, catalog: list[dict[str, Any]],
                   limit: int = 6) -> list[dict[str, Any]]:
    text = (question or "").lower()
    # “知识库”里的“知识”不是作者的概念，避免把通用提问误判成实体命中。
    for phrase in ("广莫知识库", "知识库"):
        text = text.replace(phrase, " ")
    found: list[tuple[int, int, dict[str, Any]]] = []
    for entity in catalog:
        best = 0
        for alias in entity["aliases"]:
            alias_l = str(alias).lower().strip()
            if len(alias_l) >= 2 and alias_l in text:
                best = max(best, len(alias_l))
        if best:
            found.append((best, len(entity["name"]), entity))
    found.sort(key=lambda item: (-item[0], -item[1], item[2]["name"]))
    return [item[2] for item in found[:limit]]


def expand_intent(question: str) -> list[str]:
    text = question or ""
    result: list[str] = []
    for words in INTENTS.values():
        if any(word in text for word in words):
            for word in words:
                if word not in result:
                    result.append(word)
    return result


def _extract_terms(text: str, entity_names: list[str]) -> list[str]:
    cleaned = text or ""
    for phrase in STOP_PHRASES:
        cleaned = cleaned.replace(phrase, " ")
    for name in sorted(entity_names, key=len, reverse=True):
        cleaned = cleaned.replace(name, " ")
    chunks = [chunk for chunk in re.split(r"[^一-龥A-Za-z0-9]+", cleaned)
              if len(chunk) >= 2]
    terms: list[str] = []

    def add(term: str) -> None:
        term = term.strip()
        if len(term) >= 2 and term not in terms and term not in STOP_PHRASES:
            terms.append(term)

    for chunk in chunks:
        if len(chunk) <= 8:
            add(chunk)
        if len(chunk) >= 4:
            for index in range(len(chunk) - 1):
                add(chunk[index:index + 2])
            for index in range(len(chunk) - 2):
                add(chunk[index:index + 3])
    return terms[:12]


def _mention_rows(topics_conn: sqlite3.Connection, entity_ids: list[int],
                  limit: int = 120) -> list[dict[str, Any]]:
    if not entity_ids:
        return []
    marks = ",".join("?" for _ in entity_ids)
    rows = topics_conn.execute(
        "SELECT m.entity_id, e.name AS entity_name, m.article_id, m.seq_no, "
        "m.quote, m.pubdate "
        "FROM topic_mentions m JOIN topic_entities e ON e.id=m.entity_id "
        f"WHERE m.entity_id IN ({marks}) "
        "ORDER BY m.pubdate DESC, m.id DESC LIMIT ?",
        (*entity_ids, int(limit))).fetchall()
    return [dict(row) for row in rows]


def _pick_diverse(rows: list[dict[str, Any]], limit: int,
                  seen_articles: set[int]) -> list[dict[str, Any]]:
    picked: list[dict[str, Any]] = []
    used: set[int] = set()
    for row in rows:
        article_id = int(row["article_id"])
        if article_id in used or article_id in seen_articles:
            continue
        used.add(article_id)
        seen_articles.add(article_id)
        picked.append(row)
        if len(picked) >= limit:
            break
    return picked


def _cooccurring(topics_conn: sqlite3.Connection, entity_ids: list[int],
                 limit: int = 6) -> list[dict[str, Any]]:
    if not entity_ids:
        return []
    marks = ",".join("?" for _ in entity_ids)
    rows = topics_conn.execute(
        "SELECT m2.article_id, m2.seq_no, m2.quote, m2.pubdate, "
        "e2.name AS entity_name "
        "FROM topic_mentions m1 "
        "JOIN topic_mentions m2 ON m1.block_id=m2.block_id "
        "JOIN topic_entities e2 ON e2.id=m2.entity_id "
        f"WHERE m1.entity_id IN ({marks}) "
        f"AND m2.entity_id NOT IN ({marks}) "
        "GROUP BY m2.article_id, m2.block_id "
        "ORDER BY m2.pubdate DESC LIMIT ?",
        (*entity_ids, *entity_ids, int(limit))).fetchall()
    return [dict(row) for row in rows]


def _top_entities(topics_conn: sqlite3.Connection,
                  limit: int = 10) -> list[str]:
    rows = topics_conn.execute(
        "SELECT e.name, COUNT(*) AS n FROM topic_mentions m "
        "JOIN topic_entities e ON e.id=m.entity_id "
        "GROUP BY e.id ORDER BY n DESC, e.name LIMIT ?", (limit,)).fetchall()
    return [str(row["name"]) for row in rows]


def _block_window(content_conn: sqlite3.Connection, article_id: int,
                  seq_no: int | None, quote: str = "") -> tuple[str, int]:
    if seq_no is None:
        return "", 0
    anchor = max(0, int(seq_no))
    rows = content_conn.execute(
        "SELECT seq_no, text FROM article_blocks "
        "WHERE article_id=? AND kind='text' AND seq_no BETWEEN ? AND ? "
        "ORDER BY seq_no",
        (article_id, anchor - WINDOW_RADIUS, anchor + WINDOW_RADIUS)).fetchall()
    if not rows:
        rows = content_conn.execute(
            "SELECT seq_no, text FROM article_blocks "
            "WHERE article_id=? AND kind='text' ORDER BY ABS(seq_no-?) LIMIT 1",
            (article_id, anchor)).fetchall()
    text = " ".join(" ".join(str(row["text"] or "").split()) for row in rows)
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return "", anchor
    if len(text) > MAX_PASSAGE_CHARS:
        center = text.find(quote) if quote else -1
        if center < 0:
            center = len(text) // 2
        start = max(0, min(center - MAX_PASSAGE_CHARS // 2,
                           len(text) - MAX_PASSAGE_CHARS))
        text = ("…" if start > 0 else "") + text[start:start + MAX_PASSAGE_CHARS] + "…"
    return text, int(rows[0]["seq_no"])


def _article_meta(content_conn: sqlite3.Connection,
                  article_ids: list[int]) -> dict[int, dict[str, Any]]:
    if not article_ids:
        return {}
    marks = ",".join("?" for _ in article_ids)
    rows = content_conn.execute(
        "SELECT id, title, pubdate FROM articles WHERE id IN (%s)" % marks,
        tuple(article_ids)).fetchall()
    meta = {int(row["id"]): dict(row) for row in rows}
    try:
        collection_rows = content_conn.execute(
            "SELECT ac.article_id, c.name FROM article_collections ac "
            "JOIN collections c ON c.id=ac.collection_id "
            "WHERE ac.is_primary=1 AND ac.article_id IN (%s)" % marks,
            tuple(article_ids)).fetchall()
        for row in collection_rows:
            meta.setdefault(int(row["article_id"]), {})["collection"] = str(
                row["name"] or "")
    except sqlite3.Error:
        pass
    return meta


def _passage_entities(topics_conn: sqlite3.Connection,
                      article_ids: list[int],
                      anchors: dict[int, int]) -> dict[int, list[str]]:
    if not article_ids:
        return {}
    marks = ",".join("?" for _ in article_ids)
    try:
        rows = topics_conn.execute(
            "SELECT m.article_id, m.seq_no, e.name FROM topic_mentions m "
            "JOIN topic_entities e ON e.id=m.entity_id "
            f"WHERE m.article_id IN ({marks}) "
            "ORDER BY m.article_id, m.seq_no", tuple(article_ids)).fetchall()
    except sqlite3.Error:
        return {}
    result: dict[int, list[str]] = {}
    for row in rows:
        article_id = int(row["article_id"])
        anchor = anchors.get(article_id, 0)
        if abs(int(row["seq_no"] or 0) - anchor) > 2:
            continue
        name = str(row["name"])
        bucket = result.setdefault(article_id, [])
        if name not in bucket:
            bucket.append(name)
    return result


def _overview(content_conn: sqlite3.Connection,
              topics_conn: sqlite3.Connection) -> str:
    row = content_conn.execute(
        "SELECT COUNT(*) AS n, COALESCE(SUM(char_count),0) AS chars, "
        "MIN(pubdate) AS first, MAX(pubdate) AS last FROM articles").fetchone()
    count = int(row["n"] or 0)
    if not count:
        return "知识库当前没有可用文章。"
    parts = [
        f"当前语料共 {count} 篇，约 {int(row['chars'] or 0):,} 字，"
        f"时间范围 {_fmt_date(row['first'])} 至 {_fmt_date(row['last'])}。"
    ]
    try:
        dims = topics_conn.execute(
            "SELECT d.name, COUNT(m.id) AS n FROM topic_dimensions d "
            "JOIN topic_entities e ON e.dimension_code=d.code "
            "LEFT JOIN topic_mentions m ON m.entity_id=e.id "
            "GROUP BY d.code ORDER BY d.sort_order").fetchall()
        dim_text = "、".join(f"{d['name']}{int(d['n'] or 0)}次" for d in dims
                             if int(d["n"] or 0))
        if dim_text:
            parts.append("专题分布：" + dim_text + "。")
        tops = _top_entities(topics_conn, 8)
        if tops:
            parts.append("高频概念：" + "、".join(tops) + "。")
    except sqlite3.Error:
        pass
    try:
        cols = content_conn.execute(
            "SELECT c.name, COUNT(ac.article_id) AS n FROM collections c "
            "LEFT JOIN article_collections ac ON ac.collection_id=c.id "
            "AND ac.is_primary=1 GROUP BY c.id ORDER BY c.sort_order").fetchall()
        col_text = "、".join(f"{c['name']}{int(c['n'] or 0)}篇" for c in cols
                             if int(c["n"] or 0))
        if col_text:
            parts.append("文集分布：" + col_text + "。")
    except sqlite3.Error:
        pass
    return "".join(parts)


def retrieve(content_conn: sqlite3.Connection,
             topics_conn: sqlite3.Connection,
             question: str, max_chars: int = 9000) -> RetrievalResult:
    question = (question or "").strip()
    catalog = load_catalog(topics_conn)
    matched_entities = match_entities(question, catalog)
    names = [e["name"] for e in matched_entities]
    entity_ids = [int(e["id"]) for e in matched_entities]
    overview = _overview(content_conn, topics_conn)

    intents = expand_intent(question)
    intent_ids: list[int] = []
    for entity in catalog:
        if entity["name"] in intents and int(entity["id"]) not in entity_ids:
            intent_ids.append(int(entity["id"]))

    rows_by_key: dict[tuple[int, int], dict[str, Any]] = {}

    def put(row: dict[str, Any], source: str, entities: list[str]) -> None:
        key = (int(row["article_id"]), int(row.get("seq_no") or 0))
        existing = rows_by_key.get(key)
        if existing:
            for name in entities:
                if name not in existing["entities"]:
                    existing["entities"].append(name)
            return
        rows_by_key[key] = {
            "article_id": int(row["article_id"]),
            "seq_no": int(row.get("seq_no") or 0),
            "quote": str(row.get("quote") or ""),
            "entities": list(entities),
            "source": source,
        }

    seen_articles: set[int] = set()
    mention_limit = 3 if len(matched_entities) <= 2 else 2
    for entity in matched_entities:
        rows = _mention_rows(topics_conn, [int(entity["id"])], 42)
        for row in _pick_diverse(rows, mention_limit, seen_articles):
            put(row, "entity", [entity["name"], str(row["entity_name"])])

    broad = not matched_entities and any(word in question for word in BROAD_WORDS)
    if broad:
        rows_by_key.clear()
        seen_articles.clear()
        for name in _top_entities(topics_conn, 10):
            found = next((e for e in catalog if e["name"] == name), None)
            if not found:
                continue
            rows = _mention_rows(topics_conn, [int(found["id"])], 30)
            for row in _pick_diverse(rows, 1, seen_articles):
                put(row, "overview", [name])
                break

    terms = _extract_terms(question, names)
    if not broad and not matched_entities:
        for name in intents:
            if name not in terms:
                terms.append(name)
    repo = ContentRepo(content_conn)
    for term in terms[:10]:
        for hit in repo.search(term, limit=6):
            if hit.get("seq_no") is None:
                continue
            put({"article_id": hit["article_id"], "seq_no": hit["seq_no"],
                 "quote": hit.get("excerpt") or ""}, "keyword", [])

    if not broad and len(rows_by_key) < 6 and intent_ids:
        for entity_id in intent_ids[:8]:
            rows = _mention_rows(topics_conn, [entity_id], 20)
            for row in _pick_diverse(rows, 2, seen_articles):
                put(row, "intent", [str(row["entity_name"])])

    if not broad and len(rows_by_key) < 6:
        for row in _cooccurring(topics_conn, entity_ids or intent_ids, 6):
            if len(rows_by_key) >= 10:
                break
            put(row, "related", [str(row["entity_name"])])

    selected = list(rows_by_key.values())
    selected.sort(key=lambda item: (
        0 if item["source"] in ("entity", "overview") else
        1 if item["source"] in ("intent", "related") else 2,
        -item["article_id"], item["seq_no"]))
    article_ids = list(dict.fromkeys(int(r["article_id"]) for r in selected))
    meta = _article_meta(content_conn, article_ids)
    anchors = {int(r["article_id"]): int(r["seq_no"]) for r in selected}
    passage_entities = _passage_entities(topics_conn, article_ids, anchors)

    passages: list[Passage] = []
    used: set[tuple[int, int]] = set()
    total_chars = 0
    for row in selected:
        article_id = int(row["article_id"])
        info = meta.get(article_id, {})
        text, anchor = _block_window(content_conn, article_id,
                                     int(row["seq_no"]), row.get("quote") or "")
        if not text:
            text = " ".join(str(row.get("quote") or "").split())
        if not text:
            continue
        key = (article_id, anchor)
        if key in used:
            continue
        used.add(key)
        if passages and total_chars + len(text) > max_chars:
            break
        total_chars += len(text)
        passage = Passage(
            article_id=article_id,
            title=str(info.get("title") or "未命名文稿"),
            pubdate=_fmt_date(info.get("pubdate")),
            seq_no=anchor,
            text=text,
            entities=passage_entities.get(article_id, []),
            source=str(row["source"]),
            collection=str(info.get("collection") or ""),
        )
        passage.ref = f"S{len(passages) + 1}"
        passage.href = (f"/read/{article_id}#p-{anchor}"
                        if anchor else f"/read/{article_id}")
        passages.append(passage)
        if len(passages) >= MAX_PASSAGES:
            break

    suggestions = [e["name"] for e in catalog if e["name"] not in names][:6]
    return RetrievalResult(
        passages=passages,
        overview=overview,
        matched=names,
        suggestions=suggestions,
        broad=broad,
    )


def build_user_prompt(question: str, result: RetrievalResult) -> str:
    lines = ["【问题】", question.strip(), "", "【知识库概览】", result.overview, "",
             "【语料片段】"]
    for passage in result.passages:
        suffix = f" · 文集《{passage.collection}》" if passage.collection else ""
        lines.append(
            f"[{passage.ref}] 《{passage.title}》｜公众号文章｜"
            f"{passage.pubdate}{suffix}")
        lines.append(passage.text)
        lines.append("")
    if not result.passages:
        lines.append("（没有检索到可靠片段）")
    return "\n".join(lines)
