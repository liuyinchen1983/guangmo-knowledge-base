# -*- coding: utf-8 -*-
"""把专题提及整理成可读的研判：数据观察 + 编辑判断 + 新文提示。

自动部分只做可验证的事：统计、段落摘录、变化检测；
判断部分来自 research.py 的研判卡。新文章会进入本期观察区并标记可能受影响的卡，
但不会让程序悄悄改写结论。
"""
from __future__ import annotations

import copy
import datetime
import json
import os
import sqlite3
from typing import Any

from guangmo.core.config import Config
from guangmo.storage.db import now
from guangmo.topics import research, store as topic_store
from guangmo.topics.extractor import is_boilerplate

CUE_WEIGHTS = {
    # 强判断：几乎一定是在下结论
    "我认为": 3, "我的判断": 3, "根本原因": 3, "结论": 3,
    "是的，我说的就是": 3, "归根结底": 3, "问题在于": 3, "关键在于": 3,
    # 中判断：解释、改写、强调
    "换句话说": 2, "也就是说": 2, "这意味着": 2, "因此": 2,
    "本质": 2, "真正": 2, "原因在于": 2, "换言之": 2,
    "这就可以解释": 2, "直白地说": 2, "最重要的是": 2, "我想到": 2,
    # 弱连接词：单独出现不足以当作论点
    "所以": 1,
}
MIN_CLAIM_SCORE = 2


def _clip(text: str, limit: int = 220) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[:limit] + "…"


def _date(ts: Any) -> str:
    try:
        return datetime.date.fromtimestamp(int(ts)).strftime("%Y-%m-%d")
    except (TypeError, ValueError, OSError, OverflowError):
        return "—"


def extract_claims(content_conn: sqlite3.Connection,
                   per_article: int = 3) -> list[dict[str, Any]]:
    """从段落中挑出带判断词的句子，作为新文章的论点线索。"""
    articles = content_conn.execute(
        "SELECT id, title, pubdate FROM articles ORDER BY pubdate, id").fetchall()
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for article in articles:
        rows = content_conn.execute(
            "SELECT seq_no, text FROM article_blocks "
            "WHERE article_id=? AND kind='text' ORDER BY seq_no",
            (int(article["id"]),)).fetchall()
        candidates: list[tuple[int, int, int, str]] = []
        for row in rows:
            text = (row["text"] or "").strip()
            if len(text) < 16 or is_boilerplate(text):
                continue
            score = sum(weight for cue, weight in CUE_WEIGHTS.items()
                        if cue in text)
            if score < MIN_CLAIM_SCORE:
                continue
            # 偏好能独立成句、不过长的段落
            length_bonus = 1 if 35 <= len(text) <= 220 else 0
            candidates.append((score, length_bonus, int(row["seq_no"]), text))
        candidates.sort(key=lambda item: (-item[0], -item[1], item[2]))
        picked = 0
        for score, _bonus, seq_no, text in candidates:
            fingerprint = text[:48]
            if fingerprint in seen:
                continue
            seen.add(fingerprint)
            result.append({
                "article_id": int(article["id"]),
                "article_title": article["title"],
                "pubdate": article["pubdate"],
                "seq_no": seq_no,
                "quote": _clip(text),
                "score": score,
            })
            picked += 1
            if picked >= per_article:
                break
    return result


def _article_profiles(topics_conn: sqlite3.Connection,
                      articles: list[dict[str, Any]],
                      limit: int = 6) -> dict[int, list[dict[str, Any]]]:
    profiles: dict[int, list[dict[str, Any]]] = {}
    for article in articles:
        rows = topics_conn.execute(
            "SELECT e.name, d.name AS dimension_name, d.color, COUNT(*) AS n "
            "FROM topic_mentions m "
            "JOIN topic_entities e ON e.id=m.entity_id "
            "JOIN topic_dimensions d ON d.code=e.dimension_code "
            "WHERE m.article_id=? GROUP BY e.id "
            "ORDER BY n DESC, e.name LIMIT ?",
            (int(article["id"]), limit)).fetchall()
        profiles[int(article["id"])] = [dict(r) for r in rows]
    return profiles


def _article_entity_names(topics_conn: sqlite3.Connection,
                          articles: list[dict[str, Any]]
                          ) -> dict[int, set[str]]:
    """用于研判卡匹配的完整词条集合，不只看画像里的前几个。"""
    names: dict[int, set[str]] = {}
    for article in articles:
        rows = topics_conn.execute(
            "SELECT DISTINCT e.name FROM topic_mentions m "
            "JOIN topic_entities e ON e.id=m.entity_id WHERE m.article_id=?",
            (int(article["id"]),)).fetchall()
        names[int(article["id"])] = {str(r["name"]) for r in rows}
    return names


def _state(topics_conn: sqlite3.Connection) -> dict[int, str]:
    try:
        rows = topics_conn.execute(
            "SELECT article_id, text_hash FROM insight_article_state").fetchall()
    except sqlite3.Error:
        return {}
    return {int(r["article_id"]): str(r["text_hash"] or "") for r in rows}


def latest_report(topics_conn: sqlite3.Connection) -> dict[str, Any] | None:
    try:
        row = topics_conn.execute(
            "SELECT * FROM insight_reports ORDER BY id DESC LIMIT 1").fetchone()
    except sqlite3.Error:
        return None
    if not row:
        return None
    item = dict(row)
    for key in ("new_article_ids", "changed_article_ids"):
        try:
            item[key] = json.loads(item.get(key) or "[]")
        except (TypeError, json.JSONDecodeError):
            item[key] = []
    try:
        item["summary"] = json.loads(item.get("summary_json") or "{}")
    except (TypeError, json.JSONDecodeError):
        item["summary"] = {}
    return item


def collect_data(content_conn: sqlite3.Connection,
                 topics_conn: sqlite3.Connection,
                 include_latest: bool = True) -> dict[str, Any]:
    articles = [dict(row) for row in content_conn.execute(
        "SELECT id, title, pubdate, text_hash, char_count, updated_at "
        "FROM articles ORDER BY pubdate, id").fetchall()]
    state = _state(topics_conn)
    article_ids = {int(a["id"]) for a in articles}
    pending_new = [int(a["id"]) for a in articles
                   if int(a["id"]) not in state]
    pending_changed = [
        int(a["id"]) for a in articles
        if int(a["id"]) in state
        and state[int(a["id"])] != str(a["text_hash"] or "")
    ]

    try:
        dimensions = topic_store.dimension_stats(topics_conn)
        entities = topic_store.entity_stats(topics_conn)
        totals = topic_store.topic_totals(topics_conn)
    except sqlite3.Error:
        dimensions, entities, totals = [], [], {
            "entities": 0, "aliases": 0, "mentions": 0, "scanned": 0}

    top_entities = [e for e in entities if int(e["mention_count"]) > 0][:14]
    profiles = _article_profiles(topics_conn, articles)
    entity_names = _article_entity_names(topics_conn, articles)
    claims = extract_claims(content_conn)
    latest = latest_report(topics_conn) if include_latest else None

    return {
        "articles": articles,
        "article_ids": article_ids,
        "first_pubdate": articles[0]["pubdate"] if articles else None,
        "last_pubdate": articles[-1]["pubdate"] if articles else None,
        "chars": sum(int(a.get("char_count") or 0) for a in articles),
        "dimensions": dimensions,
        "entities": entities,
        "top_entities": top_entities,
        "totals": totals,
        "profiles": profiles,
        "article_entity_names": entity_names,
        "claims": claims,
        "pending_new_ids": pending_new,
        "pending_changed_ids": pending_changed,
        "latest_report": latest,
    }


def _new_ids(data: dict[str, Any]) -> set[int]:
    ids = set(data.get("pending_new_ids") or [])
    latest = data.get("latest_report") or {}
    ids.update(int(x) for x in latest.get("new_article_ids") or [])
    ids.update(int(x) for x in latest.get("changed_article_ids") or [])
    return ids


def resolve_cards(data: dict[str, Any]) -> list[dict[str, Any]]:
    by_title = {str(a["title"]): a for a in data.get("articles") or []}
    new_ids = _new_ids(data)
    new_articles = [a for a in data.get("articles") or []
                    if int(a["id"]) in new_ids]
    entity_names = data.get("article_entity_names") or {}
    cards: list[dict[str, Any]] = []
    for raw in research.CARDS:
        card = copy.deepcopy(raw)
        evidence = []
        article_ids: set[int] = set()
        for item in card.get("evidence", []):
            found = by_title.get(str(item.get("article_title") or ""))
            entry = dict(item)
            entry["article_id"] = int(found["id"]) if found else None
            if found:
                article_ids.add(int(found["id"]))
            evidence.append(entry)
        card["evidence"] = evidence
        card["article_ids"] = sorted(article_ids)
        card["coverage"] = len(article_ids)
        new_links = []
        for article in new_articles:
            names = entity_names.get(int(article["id"]), set())
            matched = [topic for topic in card.get("topics", []) if topic in names]
            if matched:
                new_links.append({
                    "article_id": int(article["id"]),
                    "article_title": article["title"],
                    "pubdate": article["pubdate"],
                    "matched": matched,
                })
        card["new_links"] = new_links
        card["needs_review"] = bool(new_links)
        cards.append(card)
    return cards


def new_claims(data: dict[str, Any]) -> list[dict[str, Any]]:
    ids = _new_ids(data)
    return [c for c in data.get("claims") or [] if int(c["article_id"]) in ids]


def build_view(content_conn: sqlite3.Connection,
               topics_conn: sqlite3.Connection) -> dict[str, Any]:
    data = collect_data(content_conn, topics_conn)
    cards = resolve_cards(data)
    ids = _new_ids(data)
    articles = [a for a in data["articles"] if int(a["id"]) in ids]
    return {
        "ready": True,
        "core": research.CORE,
        "timeline": research.TIMELINE,
        "cards": cards,
        "signals": research.NEXT_SIGNALS,
        "data": data,
        "new_articles": articles,
        "new_claims": new_claims(data),
        "latest_report": data.get("latest_report"),
        "articles": data["articles"],
    }


def _article_link(title: str, by_title: dict[str, dict[str, Any]]) -> str:
    found = by_title.get(title)
    if not found:
        return f"《{title}》"
    return f"《[{title}](/read/{int(found['id'])})》"


def _render_markdown(data: dict[str, Any], cards: list[dict[str, Any]],
                     generated_at: str) -> str:
    by_title = {str(a["title"]): a for a in data.get("articles") or []}
    lines: list[str] = [
        "# 广莫知识库 · 专题研判",
        "",
        f"生成时间：{generated_at}",
        f"覆盖文稿：{len(data.get('articles') or [])} 篇，"
        f"共 {int(data.get('chars') or 0):,} 字",
        "",
        "> 自动统计负责事实，研判卡负责判断。新文章会自动进入本期观察区并提示复核，"
        "但不会让程序悄悄改写结论。",
        "",
        "## 一、结论先行",
        "",
        f"### {research.CORE['title']}",
        "",
        f"**{research.CORE['one_liner']}**",
        "",
    ]
    lines += [f"{p}\n" for p in research.CORE["summary"]]
    lines += [
        f"- 置信度：{research.CORE['confidence']}",
        f"- 依据：{research.CORE['basis']}",
        "",
        "## 二、三期脉络",
        "",
    ]
    for step in research.TIMELINE:
        lines.append(
            f"- **{step['date']} · {step['role']}**："
            f"{_article_link(step['title'], by_title)}——{step['note']}")
    lines += ["", "## 三、研判卡", ""]
    for card in cards:
        lines += [
            f"### {card['kicker']}｜{card['title']}",
            "",
            f"**命题：** {card['thesis']}",
            "",
            f"**置信度：** {card['confidence']}　"
            f"**证据覆盖：** {card['coverage']} 篇",
            "",
            "**原文证据：**",
            "",
        ]
        for ev in card["evidence"]:
            lines += [
                f"> {ev['quote']}",
                ">",
                f"> ——{_article_link(ev['article_title'], by_title)}"
                f"（{ev['note']}）",
                "",
            ]
        lines += ["**推理链：**", ""]
        lines += [f"{i}. {step}" for i, step in enumerate(card["reasoning"], 1)]
        lines += ["", "**这意味着：**", ""]
        lines += [f"- {item}" for item in card["implications"]]
        lines += ["", "**边界与反例：**", ""]
        lines += [f"- {item}" for item in card["risks"]]
        if card.get("new_links"):
            lines += ["", "**本期新增文章涉及本卡：**", ""]
            for link in card["new_links"]:
                lines.append(
                    f"- 《{link['article_title']}》"
                    f"（{', '.join(link['matched'])}）")
        lines.append("")

    lines += ["## 四、数据观察", "", "### 维度分布", "",
              "| 维度 | 词条数 | 提及数 | 覆盖文稿 |",
              "| --- | ---: | ---: | ---: |"]
    for dim in data.get("dimensions") or []:
        lines.append(
            f"| {dim['name']} | {dim['entity_count']} | "
            f"{dim['mention_count']} | {dim['article_count']} |")
    lines += ["", "### 高频词条", ""]
    for entity in data.get("top_entities") or []:
        lines.append(
            f"- {entity['name']}（{entity['dimension_name']}）："
            f"{entity['mention_count']} 次，{entity['article_count']} 篇")
    lines += ["", "### 各篇专题画像", ""]
    for article in data.get("articles") or []:
        names = "、".join(
            f"{p['name']}×{p['n']}"
            for p in (data.get("profiles") or {}).get(int(article["id"]), []))
        lines.append(
            f"- {_article_link(article['title'], by_title)}"
            f"（{_date(article['pubdate'])}）：{names or '暂无专题提及'}")
    lines += ["", "## 五、新文章观察", ""]
    new_articles = [a for a in data.get("articles") or []
                    if int(a["id"]) in _new_ids(data)]
    if new_articles:
        lines += [f"- 《{a['title']}》（{_date(a['pubdate'])}）"
                  for a in new_articles]
    else:
        lines.append("本轮没有新增或修改的文章。")
    claims = new_claims(data)
    if claims:
        lines += ["", "### 自动摘出的判断句", ""]
        for claim in claims:
            lines.append(
                f"- [{claim['article_title']}](/read/{claim['article_id']}"
                f"#p-{claim['seq_no']})：{claim['quote']}")
    lines += ["", "## 六、下一步观察", ""]
    lines += [f"- {signal}" for signal in research.NEXT_SIGNALS]
    lines += [
        "",
        "---",
        "",
        "说明：本报告由本地规则与编辑研判卡生成，不调用外部大模型。"
        "自动统计可复现；研判卡是阶段性判断，新增文章后应复核。",
        "",
    ]
    return "\n".join(lines)


def write_report(cfg: Config, data: dict[str, Any],
                 cards: list[dict[str, Any]]) -> str:
    os.makedirs(cfg.research_dir, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    generated_at = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    body = _render_markdown(data, cards, generated_at)
    base = os.path.join(cfg.research_dir, f"研判报告_{stamp}")
    path = base + ".md"
    index = 2
    while os.path.exists(path):
        path = f"{base}_{index}.md"
        index += 1
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(body)
    latest_path = os.path.join(cfg.research_dir, "最新研判.md")
    with open(latest_path, "w", encoding="utf-8") as fh:
        fh.write(body)
    return path


def refresh_insights(cfg: Config, content_conn: sqlite3.Connection,
                     topics_conn: sqlite3.Connection,
                     log=lambda _message: None) -> dict[str, Any]:
    """重算数据、写入研判报告，并记录本轮纳入了哪些文章。"""
    data = collect_data(content_conn, topics_conn, include_latest=False)
    current_ids = {int(article["id"]) for article in data["articles"]}
    previous = latest_report(topics_conn)
    if previous:
        # 文章被删除后，上一次报告里的“新纳入/有改动”不应再指向不存在的文章。
        previous["new_article_ids"] = [
            int(i) for i in previous.get("new_article_ids") or []
            if int(i) in current_ids]
        previous["changed_article_ids"] = [
            int(i) for i in previous.get("changed_article_ids") or []
            if int(i) in current_ids]
    if (previous and previous["new_article_ids"]
            and not data["pending_new_ids"]
            and not data["pending_changed_ids"]):
        # 没有新内容时，保留上一次的“新纳入”标记，避免页面刚展示过就消失。
        data["latest_report"] = previous
        data["carried_forward"] = True
    cards = resolve_cards(data)
    path = write_report(cfg, data, cards)
    generated_at = now()
    display_ids = sorted(_new_ids(data))
    summary = {
        "entities": data["totals"]["entities"],
        "mentions": data["totals"]["mentions"],
        "scanned": data["totals"]["scanned"],
        "carried_forward": bool(data.get("carried_forward")),
        "dimensions": [
            {"name": d["name"], "mentions": d["mention_count"],
             "articles": d["article_count"]}
            for d in data.get("dimensions") or []
        ],
    }
    with topics_conn:
        topics_conn.execute(
            "INSERT INTO insight_reports(generated_at, article_count, "
            "new_article_ids, changed_article_ids, report_path, summary_json) "
            "VALUES(?,?,?,?,?,?)",
            (generated_at, len(data["articles"]),
             json.dumps(display_ids),
             json.dumps([] if data.get("carried_forward")
                        else data["pending_changed_ids"]),
             path, json.dumps(summary, ensure_ascii=False)))
        for article in data["articles"]:
            topics_conn.execute(
                "INSERT INTO insight_article_state(article_id, text_hash, "
                "first_included_at, last_included_at) VALUES(?,?,?,?) "
                "ON CONFLICT(article_id) DO UPDATE SET "
                "text_hash=excluded.text_hash, "
                "last_included_at=excluded.last_included_at",
                (int(article["id"]), str(article.get("text_hash") or ""),
                 generated_at, generated_at))
    log(f"研判已更新：{path}")
    if data["pending_new_ids"]:
        log(f"  本轮纳入新文章 {len(data['pending_new_ids'])} 篇，"
            f"研判卡已标记待复核。")
    elif data.get("carried_forward"):
        log(f"  没有新的文稿，继续展示最近一次纳入的 {len(display_ids)} 篇。")
    return {
        "path": path,
        "articles": len(data["articles"]),
        "new_article_ids": display_ids,
        "changed_article_ids": data["pending_changed_ids"],
        "cards": len(cards),
    }
