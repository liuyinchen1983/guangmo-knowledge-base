# -*- coding: utf-8 -*-
"""六维知识图谱：全库词条共现，以及按文集/章节收窄的子图谱。

节点来自专题库的六维词条，边表示两个词条在同一段落里出现。
「道德经图谱」只统计主文集为 daodejing 的文稿，并按标题开头的
两位章节号（00 序、01 道可……）分组，方便一章一章地看。

同段共现只表示笔墨相邻，不代表因果，也不代表作者明确建立的关系。
"""
from __future__ import annotations

import datetime
import re
import sqlite3
from collections import Counter, defaultdict
from typing import Any

DEFAULT_LIMIT = 60
QUOTE_MIN = 10
QUOTE_GOOD = 28
QUOTE_MAX = 320

CHAPTER_RE = re.compile(r"^\s*0*(\d{1,2})\s*([一-鿿]{2})?")

# 这些词条太泛，画进图谱只会变成一团噪音；保留在专题库统计里。
GRAPH_EXCLUDE = {"普通人", "广莫道人"}


def _date(ts: Any) -> str:
    try:
        return datetime.date.fromtimestamp(int(ts)).strftime("%Y-%m-%d")
    except (OverflowError, OSError, TypeError, ValueError):
        return ""


def _month(ts: Any) -> str:
    return _date(ts)[:7]


def _clip(text: Any, limit: int = 240) -> str:
    value = " ".join(str(text or "").split())
    return value if len(value) <= limit else value[:limit].rstrip() + "…"


def _quote_score(text: str, entity_count: int) -> float:
    length = len(text)
    score = 0.0
    if QUOTE_GOOD <= length <= 180:
        score += 2.0
    elif length <= 260:
        score += 1.0
    if length < QUOTE_MIN:
        score -= 2.0
    if length > QUOTE_MAX:
        score -= 1.0
    score += 1.2 * min(max(entity_count, 1), 5)
    if "《" in text or "》" in text:
        score += 0.3
    return score


def _pick_quotes(blocks: list[dict[str, Any]],
                 limit: int = 3) -> list[dict[str, Any]]:
    ranked = sorted(
        blocks,
        key=lambda item: (-float(item.get("score") or 0),
                          str(item.get("date") or ""),
                          int(item.get("article_id") or 0)),
    )
    chosen: list[dict[str, Any]] = []
    seen_articles: set[int] = set()
    for item in ranked:
        article_id = int(item.get("article_id") or 0)
        if article_id in seen_articles:
            continue
        chosen.append(item)
        seen_articles.add(article_id)
        if len(chosen) >= limit:
            break
    for item in ranked:
        if len(chosen) >= limit:
            break
        if item not in chosen:
            chosen.append(item)
    return [{k: v for k, v in item.items() if k != "score"} for item in chosen]


def chapter_of(title: Any) -> tuple[str, str]:
    """从「01 道可丨……」这类标题里取出章节号和章名。

    返回 (chapter_key, label)。00 或没有章名的导论统一归到「序」。
    """
    text = str(title or "").strip()
    match = CHAPTER_RE.match(text)
    if not match:
        return "99", "其他"
    try:
        number = int(match.group(1))
    except (TypeError, ValueError):
        return "99", "其他"
    if number <= 0:
        return "00", "序"
    label = str(match.group(2) or "").strip() or f"第{number:02d}章"
    return f"{number:02d}", label


def _build_chapters(articles: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[str, dict[str, Any]] = {}
    for article in articles:
        key, label = chapter_of(article.get("title"))
        group = groups.setdefault(key, {
            "key": key, "label": label,
            "display": f"{key} {label}",
            "article_ids": [], "articles": [],
        })
        group["article_ids"].append(int(article["id"]))
        group["articles"].append({
            "id": int(article["id"]),
            "title": str(article.get("title") or "未命名文稿"),
            "date": _date(article.get("pubdate")),
            "chars": int(article.get("char_count") or 0),
        })
    chapters = sorted(groups.values(), key=lambda item: item["key"])
    for chapter in chapters:
        chapter["count"] = len(chapter["article_ids"])
        chapter["articles"].sort(key=lambda item: item["date"])
    return chapters


def _empty(reason: str, *, collection: str, chapter: str,
           collections: list[dict[str, Any]],
           dimensions: list[dict[str, Any]],
           collection_name: str = "") -> dict[str, Any]:
    return {
        "ready": False,
        "reason": reason,
        "nodes": [], "edges": [], "articles": [], "chapters": [],
        "collections": collections,
        "limit": 0, "default_limit": DEFAULT_LIMIT,
        "categories": [
            {"key": row["code"], "name": row["name"],
             "color": row["color"], "count": 0}
            for row in dimensions
        ],
        "stats": {},
        "narrator": {
            "key": "center",
            "name": collection_name or "广莫知识库",
            "subtitle": "六维词条",
            "note": "先采集文稿并完成专题扫描，再来看图谱。",
        },
        "center_subtitle": "图谱中心",
        "center_edge_title": "本范围提及",
        "aria_label": "六维知识图谱",
        "scope": {
            "collection": collection,
            "collection_name": collection_name or "全库",
            "chapter": chapter, "chapter_label": "",
        },
        "months": [], "timeline_months": [],
        "catalog_warning": "",
    }


def build_knowledge_graph(content_conn: sqlite3.Connection,
                          topics_conn: sqlite3.Connection, *,
                          collection: str = "", chapter: str = "",
                          limit: int = DEFAULT_LIMIT) -> dict[str, Any]:
    collection = str(collection or "").strip()
    chapter = str(chapter or "").strip()
    try:
        limit = max(0, int(limit or 0))
    except (TypeError, ValueError):
        limit = DEFAULT_LIMIT

    dimensions = [dict(row) for row in topics_conn.execute(
        "SELECT code, name, glyph, color, sort_order "
        "FROM topic_dimensions ORDER BY sort_order, code")]
    collections = [dict(row) for row in content_conn.execute(
        "SELECT c.code, c.name, c.color, c.sort_order, "
        "COUNT(ac.article_id) AS article_count "
        "FROM collections c "
        "LEFT JOIN article_collections ac "
        "ON ac.collection_id=c.id AND ac.is_primary=1 "
        "GROUP BY c.id ORDER BY c.sort_order, c.id")]
    for item in collections:
        item["active"] = str(item.get("code")) == collection

    articles = [dict(row) for row in content_conn.execute(
        "SELECT a.id, a.title, a.pubdate, a.char_count, "
        "c.code AS collection_code, c.name AS collection_name, "
        "c.color AS collection_color "
        "FROM articles a "
        "LEFT JOIN article_collections ac "
        "ON ac.article_id=a.id AND ac.is_primary=1 "
        "LEFT JOIN collections c ON c.id=ac.collection_id "
        "ORDER BY a.pubdate, a.id")]

    collection_name = ""
    if collection:
        matched = next((item for item in collections
                        if str(item.get("code")) == collection), None)
        if not matched:
            return _empty("没有这个文集。", collection=collection,
                          chapter=chapter, collections=collections,
                          dimensions=dimensions,
                          collection_name=collection)
        collection_name = str(matched.get("name") or collection)
        articles = [item for item in articles
                    if str(item.get("collection_code") or "") == collection]
        if not articles:
            return _empty("这个文集里还没有文稿。", collection=collection,
                          chapter=chapter, collections=collections,
                          dimensions=dimensions,
                          collection_name=collection_name)

    chapters = _build_chapters(articles) if collection == "daodejing" else []
    chapter_map = {str(item["key"]): item for item in chapters}
    selected_chapter = chapter if chapter in chapter_map else ""
    scope_articles = articles
    if selected_chapter:
        wanted = set(chapter_map[selected_chapter]["article_ids"])
        scope_articles = [item for item in articles
                          if int(item["id"]) in wanted]

    collection_ids = [int(item["id"]) for item in articles]
    scope_ids = [int(item["id"]) for item in scope_articles]
    scope_id_set = set(scope_ids)
    article_titles = {int(item["id"]): str(item.get("title") or "未命名文稿")
                      for item in articles}
    collection_rows: list[dict[str, Any]] = []
    if collection_ids:
        placeholders = ",".join("?" * len(collection_ids))
        collection_rows = [dict(row) for row in topics_conn.execute(
            "SELECT m.entity_id, m.article_id, m.block_id, m.seq_no, "
            "m.pubdate, m.alias, m.quote, "
            "e.name, e.summary, d.code AS dimension_code, "
            "d.name AS dimension_name, d.color "
            "FROM topic_mentions m "
            "JOIN topic_entities e ON e.id=m.entity_id "
            "JOIN topic_dimensions d ON d.code=e.dimension_code "
            f"WHERE m.article_id IN ({placeholders}) "
            "ORDER BY m.article_id, m.block_id, e.id", collection_ids)]
        for row in collection_rows:
            row["article_title"] = article_titles.get(
                int(row["article_id"]), "未命名文稿")

    # 章节索引始终按整个文集统计；当前章节只收窄图谱节点和边。
    entity_meta: dict[int, dict[str, str]] = {}
    chapter_counts: dict[int, Counter[int]] = defaultdict(Counter)
    for row in collection_rows:
        entity_id = int(row["entity_id"])
        name = str(row["name"] or "")
        if name in GRAPH_EXCLUDE:
            continue
        entity_meta.setdefault(entity_id, {
            "name": name,
            "color": str(row["color"] or "#8A8178"),
            "category_name": str(row["dimension_name"] or ""),
        })
        chapter_counts[int(row["article_id"])][entity_id] += 1

    rows = [row for row in collection_rows
            if int(row["article_id"]) in scope_id_set]
    if not collection_rows:
        reason = ("这一章里还没有专题提及。" if selected_chapter
                  else "这个范围里还没有专题提及。")
        return _empty(reason, collection=collection, chapter=chapter,
                      collections=collections, dimensions=dimensions,
                      collection_name=collection_name)
    if not rows:
        reason = ("这一章里还没有专题提及。" if selected_chapter
                  else "这个范围里还没有专题提及。")
        return _empty(reason, collection=collection, chapter=chapter,
                      collections=collections, dimensions=dimensions,
                      collection_name=collection_name)

    states: dict[int, dict[str, Any]] = {}
    block_entities: dict[int, set[int]] = defaultdict(set)
    block_meta: dict[int, dict[str, Any]] = {}

    for row in rows:
        entity_id = int(row["entity_id"])
        article_id = int(row["article_id"])
        block_id = int(row["block_id"])
        if str(row["name"] or "") in GRAPH_EXCLUDE:
            continue
        date = _date(row["pubdate"])
        month = _month(row["pubdate"])
        state = states.get(entity_id)
        if state is None:
            state = {
                "entity_id": entity_id,
                "key": f"e{entity_id}",
                "name": str(row["name"] or ""),
                "category": str(row["dimension_code"] or ""),
                "category_name": str(row["dimension_name"] or ""),
                "color": str(row["color"] or "#8A8178"),
                "summary": str(row["summary"] or "").strip(),
                "docs": set(), "block_ids": set(),
                "mentions": 0, "first_seen": date, "last_seen": date,
                "month_counts": Counter(),
                "block_quotes": {},
            }
            states[entity_id] = state
        state["docs"].add(article_id)
        state["block_ids"].add(block_id)
        state["mentions"] += 1
        if date and (not state["first_seen"] or date < state["first_seen"]):
            state["first_seen"] = date
        if date > state["last_seen"]:
            state["last_seen"] = date
        state["month_counts"][month] += 1
        block_entities[block_id].add(entity_id)

        text = _clip(row["quote"] or "", 240)
        candidate = {
            "text": text,
            "article_id": article_id,
            "block_id": block_id,
            "title": str(row["article_title"] or "未命名文稿"),
            "date": date,
            "t": int(row["seq_no"] or 0),
        }
        previous = state["block_quotes"].get(block_id)
        if previous is None or len(candidate["text"]) > len(previous["text"]):
            state["block_quotes"][block_id] = candidate
        meta = block_meta.get(block_id)
        if meta is None or len(candidate["text"]) > len(meta["text"]):
            block_meta[block_id] = candidate

    if not states:
        return _empty("这个范围里只有泛称词条，暂时画不出图谱。",
                      collection=collection, chapter=chapter,
                      collections=collections, dimensions=dimensions,
                      collection_name=collection_name)

    # 词条的同段共现。先统计全部词条，再按展示数量决定画哪些节点。
    pair_state: dict[tuple[int, int], dict[str, Any]] = {}
    for block_id, entity_ids in block_entities.items():
        ordered = sorted(entity_ids)
        meta = block_meta.get(block_id)
        for index, left in enumerate(ordered):
            for right in ordered[index + 1:]:
                pair = (left, right)
                state = pair_state.setdefault(pair, {
                    "blocks": set(), "docs": set(), "quotes": [],
                })
                state["blocks"].add(block_id)
                if meta:
                    state["docs"].add(meta["article_id"])
                    state["quotes"].append(dict(meta))

    connected_all: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for (left, right), state in pair_state.items():
        left_state = states.get(left)
        right_state = states.get(right)
        if not left_state or not right_state:
            continue
        weight = len(state["blocks"])
        connected_all[left].append({
            "key": right_state["key"], "name": right_state["name"],
            "weight": weight, "label": "同段共现",
        })
        connected_all[right].append({
            "key": left_state["key"], "name": left_state["name"],
            "weight": weight, "label": "同段共现",
        })

    ordered_nodes = sorted(
        states.values(),
        key=lambda item: (-(len(item["docs"]) * 4 + item["mentions"]
                            + len(connected_all[item["entity_id"]]) * 0.8),
                          -len(item["docs"]), -item["mentions"],
                          item["name"]))
    if limit and len(ordered_nodes) > limit:
        selected_states = ordered_nodes[:limit]
    else:
        selected_states = ordered_nodes
    selected_ids = {item["entity_id"] for item in selected_states}
    selected_keys = {item["key"] for item in selected_states}

    nodes: list[dict[str, Any]] = []
    for state in selected_states:
        connected = sorted(
            [item for item in connected_all[state["entity_id"]]
             if item["key"] in selected_keys],
            key=lambda item: (-item["weight"], item["name"]))
        quotes = _pick_quotes([
            dict(candidate, score=_quote_score(
                candidate["text"], len(block_entities[block_id])))
            for block_id, candidate in state["block_quotes"].items()
        ])
        relation = (f"{state['category_name']} · "
                    f"出现于 {len(state['docs'])} 篇文稿")
        note = state["summary"]
        if not note:
            note = (f"{state['first_seen']} 至 {state['last_seen']} 出现，"
                    f"共 {state['mentions']} 次。")
        nodes.append({
            "key": state["key"],
            "name": state["name"],
            "category": state["category"],
            "category_name": state["category_name"],
            "color": state["color"],
            "relation": relation,
            "note": note,
            "provenance": "catalog",
            "docs": len(state["docs"]),
            "segments": len(state["block_ids"]),
            "mentions": state["mentions"],
            "first_seen": state["first_seen"],
            "last_seen": state["last_seen"],
            "month_counts": dict(state["month_counts"]),
            "degree": len(connected),
            "connected": connected,
            "quotes": quotes,
            "new": False,
        })

    edges: list[dict[str, Any]] = [
        {"source": "center", "target": node["key"], "kind": "center",
         "weight": node["docs"], "segments": node["segments"],
         "label": "本范围提及", "quotes": []}
        for node in nodes
    ]
    co_count = 0
    for (left, right), state in pair_state.items():
        if left not in selected_ids or right not in selected_ids:
            continue
        left_state = states[left]
        right_state = states[right]
        pair_quotes = _pick_quotes([
            dict(candidate, score=_quote_score(
                candidate["text"], len(block_entities.get(
                    int(candidate.get("block_id") or 0), set()))))
            for candidate in state["quotes"]], limit=1)
        edges.append({
            "source": left_state["key"], "target": right_state["key"],
            "kind": "co", "weight": len(state["blocks"]),
            "docs": len(state["docs"]), "label": "同段共现",
            "curated": False, "quotes": pair_quotes,
        })
        co_count += 1

    categories = []
    for dimension in dimensions:
        count = sum(1 for node in nodes
                    if node["category"] == dimension["code"])
        categories.append({
            "key": dimension["code"],
            "name": dimension["name"],
            "color": dimension["color"],
            "count": count,
        })

    chapter_rows: list[dict[str, Any]] = []
    for group in chapters:
        counter: Counter[int] = Counter()
        for article_id in group["article_ids"]:
            counter.update(chapter_counts.get(article_id, Counter()))
        top = []
        for entity_id, count in counter.most_common(6):
            meta = entity_meta.get(entity_id)
            if not meta:
                continue
            top.append({
                "key": f"e{entity_id}", "name": meta["name"],
                "color": meta["color"], "count": count,
                "category_name": meta["category_name"],
            })
        chapter_rows.append({
            "key": group["key"],
            "label": group["label"],
            "display": group["display"],
            "count": group["count"],
            "mentions": sum(counter.values()),
            "articles": group["articles"],
            "top": top,
            "active": group["key"] == selected_chapter,
            "article_ids": group["article_ids"],
        })

    active_article_ids = {int(item["id"]) for item in scope_articles}
    active_docs = {int(row["article_id"]) for row in rows}
    months = sorted({_month(item["pubdate"]) for item in scope_articles
                     if _month(item["pubdate"])})
    stats = {
        "people": len(nodes),
        "entities": len(nodes),
        "entities_total": len(states),
        "nodes_shown": len(nodes),
        "nodes_total": len(states),
        "docs": len(active_docs),
        "articles": len(active_article_ids),
        "mentions": len(rows),
        "edges": co_count,
        "blocks": len(block_entities),
        "latest_date": max((_date(item["pubdate"]) for item in scope_articles),
                           default=""),
    }

    if selected_chapter:
        selected_group = chapter_map[selected_chapter]
        subtitle = (f"第 {selected_chapter} 章 · {selected_group['label']} · "
                    f"{len(scope_articles)} 篇文稿")
        center_name = collection_name or "道德经"
        center_note = ("只统计这一章对应的文稿；灰线表示两个词条在同一段里出现。"
                       "点左侧章节可切换。")
        aria_label = f"道德经第 {selected_chapter} 章知识图谱"
    elif collection == "daodejing":
        subtitle = f"「{collection_name}」文集 · {len(scope_articles)} 篇文稿"
        center_name = collection_name or "道德经"
        center_note = ("只统计「道德经」文集里的文稿；上方章节条可以一章一章地看。"
                       "灰线只说明两个词条在同一段出现，不代表因果。")
        aria_label = "道德经知识图谱"
    elif collection:
        subtitle = f"「{collection_name}」文集 · {len(scope_articles)} 篇文稿"
        center_name = collection_name
        center_note = ("只统计这个文集里的文稿；灰线只说明两个词条在同一段出现，"
                       "不代表因果。")
        aria_label = f"{collection_name}知识图谱"
    else:
        subtitle = f"全库六维词条 · {len(scope_articles)} 篇文稿"
        center_name = "广莫知识库"
        center_note = ("全库的六维词条都可能出现在图上；两个词条落在同一段，"
                       "就连一条灰线。共现只说明笔墨相邻，不代表因果。")
        aria_label = "广莫知识库六维图谱"

    return {
        "ready": True,
        "reason": "",
        "nodes": nodes,
        "edges": edges,
        "categories": categories,
        "limit": limit,
        "default_limit": DEFAULT_LIMIT,
        "collections": collections,
        "chapters": chapter_rows,
        "articles": [{
            "id": int(item["id"]),
            "title": str(item.get("title") or "未命名文稿"),
            "date": _date(item.get("pubdate")),
            "chars": int(item.get("char_count") or 0),
            "collection": str(item.get("collection_name") or ""),
        } for item in scope_articles],
        "stats": stats,
        "narrator": {
            "key": "center",
            "name": center_name,
            "subtitle": subtitle,
            "note": center_note,
        },
        "center_subtitle": "图谱中心",
        "center_edge_title": "本范围提及",
        "aria_label": aria_label,
        "scope": {
            "collection": collection,
            "collection_name": collection_name or "全库",
            "chapter": selected_chapter,
            "chapter_label": (chapter_map[selected_chapter]["display"]
                              if selected_chapter else ""),
        },
        "months": list(reversed(months)),
        "timeline_months": months,
        "catalog_warning": "",
    }
