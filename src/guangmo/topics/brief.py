# -*- coding: utf-8 -*-
"""单篇文章研判简报：词条、专题归属、旧文关联与结论原句。

只读计算，不改数据库。一篇文稿进来后，用已有的段落级提及就能回答：
这篇在讲什么、落在哪些研判卡、和哪些旧文有关、有哪些可引用的原句。
"""
from __future__ import annotations

import datetime
import math
import re
import sqlite3
from collections import Counter, defaultdict
from typing import Any

from guangmo.topics import research
from guangmo.topics.extractor import is_boilerplate
from guangmo.topics.insights import CUE_WEIGHTS

META_LINE = re.compile(r"^\d{1,2}\s*月\s*\d{1,2}\s*日")
RARE_DF = 3          # 全库只有 1~3 篇提到，算“罕见词”
DISTINCTIVE_DF = 10  # 关联旧文时，至少共享一个不超过 10 篇的词
CARD_COLORS = ("#A8402F", "#3D7B74", "#AE8A45", "#5C8757",
               "#C0843C", "#7568A4")


def _date(ts: Any) -> str:
    try:
        return datetime.date.fromtimestamp(int(ts)).strftime("%Y-%m-%d")
    except (OverflowError, OSError, TypeError, ValueError):
        return ""


def _trim(text: str, limit: int = 160) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[:limit] + "…"


def _idf(df: int, total_docs: int) -> float:
    return math.log((total_docs + 1) / (df + 1))


def _load_context(content_conn: sqlite3.Connection,
                  topics_conn: sqlite3.Connection) -> dict[str, Any]:
    dimensions = [dict(r) for r in topics_conn.execute(
        "SELECT code, name, color, sort_order FROM topic_dimensions "
        "ORDER BY sort_order")]
    entities: dict[int, dict[str, Any]] = {}
    for row in topics_conn.execute(
            "SELECT e.id, e.name, e.dimension_code, d.name AS dimension_name, "
            "d.color AS dimension_color "
            "FROM topic_entities e "
            "JOIN topic_dimensions d ON d.code=e.dimension_code"):
        item = dict(row)
        item["id"] = int(item["id"])
        entities[item["id"]] = item
    by_name = {str(e["name"]): e for e in entities.values()}

    articles = {int(a["id"]): dict(a) for a in content_conn.execute(
        "SELECT id, title, pubdate, char_count, paragraph_count, text_hash, "
        "digest, source_url, article_key FROM articles")}
    scan_state = {}
    try:
        scan_state = {int(row["article_id"]): dict(row) for row in
                      topics_conn.execute(
                          "SELECT article_id, text_hash, mention_count "
                          "FROM topic_scan_state")}
    except sqlite3.Error:
        scan_state = {}
    blocks = {int(b["id"]): dict(b) for b in content_conn.execute(
        "SELECT id, article_id, seq_no, text FROM article_blocks "
        "WHERE kind='text'")}

    doc_mentions: dict[int, list[dict[str, Any]]] = defaultdict(list)
    block_mentions: dict[tuple[int, int], list[dict[str, Any]]] = defaultdict(list)
    doc_entities: dict[int, Counter[int]] = defaultdict(Counter)
    entity_df: Counter[int] = Counter()
    entity_docs: dict[int, set[int]] = defaultdict(set)
    for row in topics_conn.execute(
            "SELECT m.entity_id, m.article_id, m.block_id, m.seq_no, "
            "m.alias, m.quote FROM topic_mentions m"):
        item = dict(row)
        aid = int(item["article_id"])
        eid = int(item["entity_id"])
        if aid not in articles or eid not in entities:
            continue
        item["article_id"] = aid
        item["entity_id"] = eid
        item["block_id"] = int(item["block_id"])
        doc_mentions[aid].append(item)
        block_mentions[(aid, int(item["block_id"]))].append(item)
        doc_entities[aid][eid] += 1
        entity_docs[eid].add(aid)
    for eid, aids in entity_docs.items():
        entity_df[eid] = len(aids)

    # 首次出现：发布时间最早、同时间取 id 最小的那篇。
    ordered = sorted(
        (a for a in articles.values() if a.get("pubdate")),
        key=lambda a: (int(a["pubdate"]), int(a["id"])))
    entity_first_doc: dict[int, int] = {}
    for article in ordered:
        aid = int(article["id"])
        for eid in doc_entities.get(aid, {}):
            entity_first_doc.setdefault(eid, aid)

    collections: dict[int, dict[str, Any]] = {}
    for row in content_conn.execute(
            "SELECT ac.article_id, c.code, c.name, c.color "
            "FROM article_collections ac "
            "JOIN collections c ON c.id=ac.collection_id "
            "WHERE ac.is_primary=1"):
        collections[int(row["article_id"])] = dict(row)

    return {
        "dimensions": dimensions,
        "entities": entities,
        "by_name": by_name,
        "articles": articles,
        "collections": collections,
        "blocks": blocks,
        "doc_mentions": doc_mentions,
        "block_mentions": block_mentions,
        "doc_entities": doc_entities,
        "entity_df": entity_df,
        "entity_first_doc": entity_first_doc,
        "scan_state": scan_state,
        "total_docs": len(articles),
    }


def _card_specs(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    by_name = ctx["by_name"]
    specs = []
    for index, card in enumerate(research.CARDS):
        core_ids = {int(by_name[name]["id"]) for name in card.get("topics") or []
                    if name in by_name}
        specs.append({
            "key": str(card.get("id")),
            "name": str(card.get("title")),
            "kicker": str(card.get("kicker") or ""),
            "question": str(card.get("thesis") or ""),
            "color": CARD_COLORS[index % len(CARD_COLORS)],
            "core_ids": core_ids,
        })
    return specs


def _card_breakdown(ctx: dict[str, Any], aid: int,
                    specs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    mentions = ctx["doc_mentions"].get(aid, [])
    total = len(mentions)
    entities = ctx["entities"]
    result = []
    for spec in specs:
        hits = [m for m in mentions if int(m["entity_id"]) in spec["core_ids"]]
        if not hits:
            continue
        counts: Counter[int] = Counter(int(m["entity_id"]) for m in hits)
        words = []
        for eid, count in counts.most_common(5):
            entity = entities.get(eid)
            if not entity:
                continue
            words.append({
                "id": eid,
                "name": str(entity["name"]),
                "count": count,
                "role": "core",
                "color": str(entity.get("dimension_color") or "#B08D57"),
            })
        core_hits = len(hits)
        if core_hits >= 3:
            strength = "主要"
        elif core_hits >= 1:
            strength = "涉及"
        else:
            continue
        result.append({
            "key": spec["key"],
            "name": spec["name"],
            "kicker": spec["kicker"],
            "question": spec["question"],
            "color": spec["color"],
            "mention_count": len(hits),
            "core_hits": core_hits,
            "segments": len({int(m["block_id"]) for m in hits}),
            "share": round(len(hits) / total * 100, 1) if total else 0.0,
            "strength": strength,
            "words": words,
        })
    result.sort(key=lambda item: (-item["core_hits"],
                                  -item["mention_count"],
                                  item["name"]))
    return result


def _entity_breakdown(ctx: dict[str, Any], aid: int) -> dict[str, Any]:
    counts = ctx["doc_entities"].get(aid, Counter())
    entities = ctx["entities"]
    entity_df = ctx["entity_df"]
    first_doc = ctx["entity_first_doc"]
    dimensions = {str(d["code"]): d for d in ctx["dimensions"]}
    items = []
    for eid, count in counts.items():
        entity = entities.get(eid)
        if not entity:
            continue
        df = int(entity_df.get(eid, 0))
        is_first = first_doc.get(eid) == aid
        items.append({
            "id": eid,
            "name": str(entity["name"]),
            "count": int(count),
            "dimension": str(entity.get("dimension_name") or ""),
            "dimension_code": str(entity.get("dimension_code") or ""),
            "color": str(entity.get("dimension_color") or "#B08D57"),
            "df": df,
            "first_seen": is_first,
            "rare": (not is_first) and df <= RARE_DF,
        })
    items.sort(key=lambda item: (-item["count"], item["df"], item["name"]))

    groups: dict[str, dict[str, Any]] = {}
    for item in items:
        code = item["dimension_code"]
        group = groups.setdefault(code, {
            "code": code,
            "name": item["dimension"] or code,
            "color": item["color"],
            "count": 0,
            "items": [],
        })
        group["count"] += item["count"]
        group["items"].append(item)
    ordered = []
    for code, group in groups.items():
        group["sort"] = int(dimensions.get(code, {}).get("sort_order") or 99)
        ordered.append(group)
    ordered.sort(key=lambda group: (group["sort"], -group["count"]))

    return {
        "all": items,
        "groups": ordered,
        "total_distinct": len(items),
        "first_seen": [item for item in items if item["first_seen"]],
        "rare": [item for item in items if item["rare"]],
    }


def _related_articles(ctx: dict[str, Any], aid: int) -> list[dict[str, Any]]:
    mine = set(ctx["doc_entities"].get(aid, {}))
    if not mine:
        return []
    entity_df = ctx["entity_df"]
    entities = ctx["entities"]
    total_docs = ctx["total_docs"]
    related = []
    for other, counts in ctx["doc_entities"].items():
        if other == aid or other not in ctx["articles"]:
            continue
        shared = mine & set(counts)
        if not shared:
            continue
        distinctive = [eid for eid in shared if entity_df[eid] <= DISTINCTIVE_DF]
        if not distinctive:
            continue
        score = sum(_idf(int(entity_df[eid]), total_docs) for eid in shared)
        names = sorted(shared, key=lambda eid: (-_idf(int(entity_df[eid]),
                                                      total_docs),
                                                 str(entities[eid]["name"])))
        related.append({
            "article_id": other,
            "title": str(ctx["articles"][other].get("title") or ""),
            "date": _date(ctx["articles"][other].get("pubdate")),
            "score": round(score, 2),
            "shared_count": len(shared),
            "shared": [
                {
                    "name": str(entities[eid]["name"]),
                    "df": int(entity_df[eid]),
                }
                for eid in names[:6]
            ],
        })
    related.sort(key=lambda item: (-item["score"], item["date"]))
    return related[:3]


def _bridges(ctx: dict[str, Any], aid: int) -> list[dict[str, Any]]:
    """这篇文章把哪两个维度连在一起（同段出现两个维度的不同词条）。"""
    entities = ctx["entities"]
    dimensions = {str(d["code"]): d for d in ctx["dimensions"]}
    rows_by_block: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for (article_id, block_id), rows in ctx["block_mentions"].items():
        if article_id == aid:
            rows_by_block[block_id] = rows
    result = []
    codes = [str(d["code"]) for d in ctx["dimensions"]]
    for index, left_code in enumerate(codes):
        for right_code in codes[index + 1:]:
            pairs: Counter[tuple[int, int]] = Counter()
            block_count = 0
            for rows in rows_by_block.values():
                left_ids = {int(m["entity_id"]) for m in rows
                            if entities[int(m["entity_id"])]["dimension_code"]
                            == left_code}
                right_ids = {int(m["entity_id"]) for m in rows
                             if entities[int(m["entity_id"])]["dimension_code"]
                             == right_code}
                if left_ids and right_ids:
                    block_count += 1
                    for ea in left_ids:
                        for eb in right_ids:
                            pairs[(ea, eb)] += 1
            if not block_count:
                continue
            top_pairs = []
            for (ea, eb), count in pairs.most_common(3):
                top_pairs.append({
                    "a": str(entities[ea]["name"]),
                    "b": str(entities[eb]["name"]),
                    "count": count,
                })
            left = dimensions[left_code]
            right = dimensions[right_code]
            result.append({
                "left": str(left["name"]),
                "left_color": str(left["color"]),
                "right": str(right["name"]),
                "right_color": str(right["color"]),
                "segments": block_count,
                "pairs": top_pairs,
            })
    result.sort(key=lambda item: -item["segments"])
    return result


def _block_text(ctx: dict[str, Any], block_id: int) -> str:
    block = ctx["blocks"].get(block_id) or {}
    return " ".join(str(block.get("text") or "").split())


def _quotes(ctx: dict[str, Any], aid: int,
            skip_block: int | None = None) -> list[dict[str, Any]]:
    scored = []
    for (article_id, block_id), rows in ctx["block_mentions"].items():
        if article_id != aid or block_id == skip_block:
            continue
        text = _block_text(ctx, block_id)
        if len(text) < 20 or (META_LINE.match(text) and len(text) < 40):
            continue
        if is_boilerplate(text):
            continue
        entity_ids = {int(m["entity_id"]) for m in rows}
        markers = sum(1 for mark in CUE_WEIGHTS if mark in text)
        score = len(entity_ids) * 2 + markers * 2
        score += min(len(text) // 100, 2)
        if text.endswith(("？", "?")) and markers == 0:
            score -= 2
        if score < 3:
            continue
        seq_no = int(rows[0].get("seq_no") or 0)
        scored.append({
            "score": score,
            "block_id": block_id,
            "seq_no": seq_no,
            "text": _trim(text, 160),
            "entities": [
                str(ctx["entities"][int(m["entity_id"])]["name"])
                for m in rows
                if int(m["entity_id"]) in ctx["entities"]
            ][:4],
            "markers": markers,
        })
    scored.sort(key=lambda item: (-item["score"], item["seq_no"]))
    picked = []
    seen: set[str] = set()
    for item in scored:
        key = item["text"][:24]
        if key in seen:
            continue
        seen.add(key)
        picked.append(item)
        if len(picked) >= 3:
            break
    return picked


def _lead(ctx: dict[str, Any], aid: int) -> tuple[str, int | None]:
    rows = []
    for (article_id, block_id), mentions in ctx["block_mentions"].items():
        if article_id != aid:
            continue
        seq = int(mentions[0].get("seq_no") or 0) if mentions else 0
        rows.append((seq, block_id))
    rows.sort(key=lambda item: item[0])
    for _seq, block_id in rows:
        text = _block_text(ctx, block_id)
        if len(text) < 20 or (META_LINE.match(text) and len(text) < 40):
            continue
        return _trim(text, 150), block_id
    return "", None


def _summary(cards: list[dict[str, Any]], entities: dict[str, Any],
             total_mentions: int) -> str:
    top = entities["all"][:3]
    parts = []
    if cards:
        primary = cards[0]
        parts.append(f"主线落在「{primary['name'].split('：')[0]}」"
                     f"（{primary['strength']}）")
        others = [item["name"].split("：")[0] for item in cards[1:3]]
        if others:
            parts.append("同时触及" + "、".join(f"「{name}」" for name in others))
    elif total_mentions <= 8:
        parts.append("没有落入四张研判卡，更像个案记录或方法补记")
    else:
        parts.append("没有命中四张研判卡的核心词")
    if top:
        parts.append("谈得最多的是" + "、".join(
            f"「{item['name']}」({item['count']})" for item in top))
    if entities["first_seen"]:
        parts.append("其中" + "、".join(
            f"「{item['name']}」为全库首次出现"
            for item in entities["first_seen"][:3]))
    elif entities["rare"]:
        parts.append("罕见词条：" + "、".join(
            f"「{item['name']}」" for item in entities["rare"][:3]))
    elif entities["all"]:
        parts.append("没有首次出现或罕见词条，主要是既有词的重新组合")
    return "；".join(parts) + "。"


def _brief_for(ctx: dict[str, Any], aid: int,
               specs: list[dict[str, Any]]) -> dict[str, Any] | None:
    article = ctx["articles"].get(aid)
    if not article:
        return None
    mentions = ctx["doc_mentions"].get(aid, [])
    cards = _card_breakdown(ctx, aid, specs)
    entities = _entity_breakdown(ctx, aid)
    related = _related_articles(ctx, aid)
    bridges = _bridges(ctx, aid)
    lead, lead_block = _lead(ctx, aid)
    state = ctx["scan_state"].get(aid)
    scanned = bool(state) and (
        not article.get("text_hash")
        or str(state.get("text_hash") or "") == str(article.get("text_hash")))
    summary = _summary(cards, entities, len(mentions))
    if not scanned:
        summary = ("这篇文稿还没有完成专题扫描，暂时只能给出基本信息；"
                   "先在采集管理里点「重建专题」，刷新后即有词条和关联。")
    collection = ctx["collections"].get(aid) or {}
    paragraphs = int(article.get("paragraph_count") or 0)
    if not paragraphs:
        paragraphs = sum(1 for b in ctx["blocks"].values()
                         if int(b.get("article_id") or 0) == aid)
    return {
        "article_id": aid,
        "title": str(article.get("title") or "未命名文稿"),
        "date": _date(article.get("pubdate")),
        "chars": int(article.get("char_count") or 0),
        "paragraphs": paragraphs,
        "mentions": len(mentions),
        "scanned": scanned,
        "collection": str(collection.get("name") or ""),
        "collection_color": str(collection.get("color") or "#8A8178"),
        "lead": lead,
        "summary": summary,
        "cards": cards,
        "entities": entities,
        "related": related,
        "bridges": bridges,
        "quotes": _quotes(ctx, aid, lead_block),
        "has_card": bool(cards),
    }


def build_brief(content_conn: sqlite3.Connection,
                topics_conn: sqlite3.Connection,
                article_id: int) -> dict[str, Any] | None:
    ctx = _load_context(content_conn, topics_conn)
    return _brief_for(ctx, int(article_id), _card_specs(ctx))


def build_latest_briefs(content_conn: sqlite3.Connection,
                        topics_conn: sqlite3.Connection,
                        limit: int = 10) -> list[dict[str, Any]]:
    ctx = _load_context(content_conn, topics_conn)
    specs = _card_specs(ctx)
    ordered = sorted(
        ctx["articles"].values(),
        key=lambda a: (-(int(a.get("pubdate") or 0)), -int(a["id"])))
    briefs = []
    for article in ordered[:max(1, limit)]:
        brief = _brief_for(ctx, int(article["id"]), specs)
        if brief:
            briefs.append(brief)
    return briefs


def build_briefs_for_articles(content_conn: sqlite3.Connection,
                              topics_conn: sqlite3.Connection,
                              article_ids: list[int]) -> list[dict[str, Any]]:
    """一次加载上下文，批量生成指定文章的简报（周报/月报复用）。"""
    ctx = _load_context(content_conn, topics_conn)
    specs = _card_specs(ctx)
    briefs = []
    for article_id in article_ids:
        brief = _brief_for(ctx, int(article_id), specs)
        if brief:
            briefs.append(brief)
    return briefs


def render_markdown(brief: dict[str, Any]) -> str:
    """给复制/导出用的纯文本简报。"""
    lines = [f"# 《{brief['title']}》研判简报", ""]
    meta = [brief["date"], "公众号文章", f"{brief['chars']:,} 字",
            f"{brief['paragraphs']} 段", f"{brief['mentions']} 条提及"]
    if brief.get("collection"):
        meta.append(brief["collection"])
    lines.append(" · ".join(item for item in meta if item))
    if not brief.get("scanned", True):
        lines.append("")
        lines.append("**状态：** 待专题扫描（词条与关联可能不完整）")
    lines.extend(["", f"**一句话：** {brief['summary']}", ""])
    if brief.get("lead"):
        lines.extend([f"> {brief['lead']}", ""])
    lines.append("## 研判卡归属")
    if brief["cards"]:
        for card in brief["cards"]:
            words = "、".join(
                f"{item['name']}({item['count']})"
                for item in card["words"][:4])
            lines.append(
                f"- {card['name']}（{card['strength']}）："
                f"{card['mention_count']} 次提及，{card['segments']} 段；"
                f"涉及 {words}")
    else:
        lines.append("- 不属于四张研判卡。")
    lines.append("")
    lines.append("## 六维词条")
    for group in brief["entities"]["groups"]:
        names = "、".join(
            f"{item['name']}×{item['count']}"
            + ("（首次）" if item["first_seen"] else
               "（罕见）" if item["rare"] else "")
            for item in group["items"])
        lines.append(f"- {group['name']}：{names}")
    if not brief["entities"]["groups"]:
        lines.append("- 无")
    lines.append("")
    lines.append("## 关联文稿")
    if brief["related"]:
        for item in brief["related"]:
            shared = "、".join(
                f"{word['name']}({word['df']}篇)"
                for word in item["shared"][:5])
            lines.append(f"- 《{item['title']}》（{item['date']}）："
                         f"共同词条 {item['shared_count']} 个，{shared}")
    else:
        lines.append("- 没有找到带稀有共同词的旧文；与已有语料主要共享通用词。")
    lines.append("")
    if brief["bridges"]:
        lines.append("## 维度桥接")
        for bridge in brief["bridges"]:
            pairs = "、".join(
                f"{item['a']}×{item['b']}"
                for item in bridge["pairs"][:3])
            lines.append(f"- {bridge['left']} ↔ {bridge['right']}："
                         f"{bridge['segments']} 段同段出现（{pairs}）")
        lines.append("")
    lines.append("## 结论原句")
    if brief["quotes"]:
        for item in brief["quotes"]:
            lines.append(f"- 「{item['text']}」")
    else:
        lines.append("- 没有筛出结论性原句。")
    lines.append("")
    return "\n".join(lines)
