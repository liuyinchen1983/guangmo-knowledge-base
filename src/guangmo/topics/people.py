# -*- coding: utf-8 -*-
"""关系图谱：以作者为圆心，看人物词条在文章段落里的同段共现。

只使用内容库的文章段落和专题库的「人物与存在」词条，全部本地现算。
同段共现只表示作者在同一段里提到过两个人，不代表现实关系，也不代表因果。
数据目录下可选的 ``people.json`` 可以补充人物分类、说明和人工关系标签。
"""
from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

NARRATOR = {
    "key": "narrator",
    "name": "广莫道人",
    "subtitle": "本库作者 · 讲述者",
    "note": "圆心不是一个人物词条，而是这些文章的作者。金线表示作者在哪几篇文稿里提到过此人。",
}

# 人物分类只影响图谱配色和图例，不改变统计。
CATEGORIES = {
    "daoist": ("道家与道教", "#B9553F"),
    "confucian": ("儒家与士人", "#AE8A45"),
    "buddhist": ("佛门", "#5C8757"),
    "western": ("西方思想", "#7568A4"),
    "modern": ("当代人物", "#3D7B74"),
    "other": ("其他人物", "#8A8178"),
}

CATEGORY_BY_NAME = {
    "老子": "daoist", "庄子": "daoist", "列子": "daoist",
    "王重阳": "daoist", "吕洞宾": "daoist", "张道陵": "daoist",
    "许逊": "daoist", "葛洪": "daoist", "陶弘景": "daoist",
    "陈抟": "daoist", "张三丰": "daoist",
    "孔子": "confucian", "孟子": "confucian", "荀子": "confucian",
    "王阳明": "confucian", "程颢": "confucian",
    "苏轼": "confucian", "陶渊明": "confucian",
    "佛陀": "buddhist", "惠能": "buddhist",
    "尼采": "western", "荣格": "western", "马克思": "western",
    "程乐松": "modern", "陈丹青": "modern", "马斯克": "modern",
}

# 这些词条虽然归在「人物与存在」，但不是具体人名，不上人物图谱。
NON_PERSON = {"普通人", "广莫道人"}

RELATION_WORDS = (
    "朋友", "老师", "师父", "师傅", "学生", "弟子", "同事", "同学",
    "父亲", "母亲", "儿子", "女儿", "兄弟", "姐妹", "夫妻", "结婚",
    "认识", "见过", "拜访", "采访", "对话", "请教", "跟随", "影响",
)

QUOTE_MIN = 12
QUOTE_GOOD = 30
QUOTE_MAX = 420


def _date(ts: Any) -> str:
    try:
        import datetime
        return datetime.date.fromtimestamp(int(ts)).strftime("%Y-%m-%d")
    except (OverflowError, OSError, TypeError, ValueError):
        return ""


def _month(ts: Any) -> str:
    return _date(ts)[:7]


def _month_end(month: str) -> int:
    import calendar
    import datetime
    try:
        year, mon = (int(part) for part in month.split("-", 1))
        last = calendar.monthrange(year, mon)[1]
        return int(datetime.datetime(year, mon, last, 23, 59, 59).timestamp())
    except (TypeError, ValueError, OverflowError, OSError):
        return 0


def _clip(text: str, limit: int = 220) -> str:
    value = " ".join(str(text or "").split())
    return value if len(value) <= limit else value[:limit].rstrip() + "…"


def _norm(text: str) -> str:
    return str(text or "").strip().casefold()


def load_extra(path: str | Path) -> tuple[dict[str, Any] | None, list[str]]:
    """读取可选的 people.json；文件不存在视为没有扩展，不报错。"""
    file_path = Path(path)
    if not file_path.is_file():
        return None, []
    try:
        data = json.loads(file_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return None, [f"people.json 读取失败：{exc}"]
    if not isinstance(data, dict):
        return None, ["people.json 顶层必须是对象。"]
    return data, []


def _load_catalog(topics_conn: sqlite3.Connection,
                  extra: dict[str, Any] | None) -> tuple[list[dict], dict, list[str]]:
    """合并专题库人物与 people.json 扩展。返回人物、关系标签和警告。"""
    warnings: list[str] = []
    aliases: dict[int, list[str]] = defaultdict(list)
    for row in topics_conn.execute(
            "SELECT e.id, e.name, e.summary, d.name AS dimension_name, "
            "d.color FROM topic_entities e "
            "JOIN topic_dimensions d ON d.code=e.dimension_code "
            "WHERE e.dimension_code='being' ORDER BY e.id"):
        aliases[int(row["id"])].append(str(row["name"]))
    for row in topics_conn.execute(
            "SELECT a.entity_id, a.alias FROM topic_aliases a "
            "JOIN topic_entities e ON e.id=a.entity_id "
            "WHERE e.dimension_code='being'"):
        alias = str(row["alias"] or "").strip()
        if alias and alias not in aliases[int(row["entity_id"])]:
            aliases[int(row["entity_id"])].append(alias)

    people: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    for row in topics_conn.execute(
            "SELECT e.id, e.name, e.summary, d.name AS dimension_name, "
            "d.color FROM topic_entities e "
            "JOIN topic_dimensions d ON d.code=e.dimension_code "
            "WHERE e.dimension_code='being' ORDER BY e.id"):
        name = str(row["name"] or "").strip()
        if not name or name in NON_PERSON:
            continue
        key = f"e{int(row['id'])}"
        seen_names.add(name)
        people.append({
            "key": key,
            "name": name,
            "aliases": aliases[int(row["id"])],
            "category": CATEGORY_BY_NAME.get(name, "other"),
            "relation": "",
            "note": str(row["summary"] or ""),
            "provenance": "catalog",
        })

    if not extra:
        return people, {}, warnings

    by_name = {item["name"]: item for item in people}
    by_key = {item["key"]: item for item in people}
    raw_people = extra.get("people")
    if isinstance(raw_people, list):
        for index, raw in enumerate(raw_people):
            if not isinstance(raw, dict):
                warnings.append(f"people[{index}] 不是对象，已跳过。")
                continue
            name = str(raw.get("name") or "").strip()
            if not name:
                warnings.append(f"people[{index}] 缺少 name，已跳过。")
                continue
            key = str(raw.get("key") or "").strip() or f"x-{index}"
            target = by_name.get(name) or by_key.get(key)
            if target is None:
                target = {
                    "key": key,
                    "name": name,
                    "aliases": [name],
                    "category": "other",
                    "relation": "",
                    "note": "",
                    "provenance": "extra",
                }
                people.append(target)
                by_name[name] = target
                by_key[key] = target
            raw_aliases = raw.get("aliases")
            if isinstance(raw_aliases, str):
                raw_aliases = re.split(r"[,，、/|]", raw_aliases)
            for alias in raw_aliases if isinstance(raw_aliases, list) else []:
                alias = str(alias or "").strip()
                if alias and alias not in target["aliases"]:
                    target["aliases"].append(alias)
            category = str(raw.get("category") or "").strip()
            if category and category not in CATEGORIES:
                warnings.append(f"{name} 的 category「{category}」不认识，按 other 处理。")
                category = "other"
            if category:
                target["category"] = category
            relation = str(raw.get("relation") or "").strip()
            if relation:
                target["relation"] = relation
            note = str(raw.get("note") or "").strip()
            if note:
                target["note"] = note

    relations: dict[tuple[str, str], str] = {}
    raw_relations = extra.get("relations")
    if isinstance(raw_relations, list):
        for index, raw in enumerate(raw_relations):
            if not isinstance(raw, dict):
                continue
            left = by_name.get(str(raw.get("a") or "").strip()) or by_key.get(
                str(raw.get("a") or "").strip())
            right = by_name.get(str(raw.get("b") or "").strip()) or by_key.get(
                str(raw.get("b") or "").strip())
            label = str(raw.get("label") or "").strip()
            if not left or not right or left is right or not label:
                warnings.append(f"relations[{index}] 无法匹配双方或缺少 label，已跳过。")
                continue
            pair = tuple(sorted((left["key"], right["key"])))
            relations[pair] = label
    return people, relations, warnings


def _alias_map(people: list[dict[str, Any]]) -> tuple[re.Pattern[str] | None, dict[str, str]]:
    alias_to_key: dict[str, str] = {}
    for person in people:
        for alias in person.get("aliases") or []:
            alias = str(alias or "").strip()
            if len(alias) < 2:
                continue
            normalized = _norm(alias)
            alias_to_key.setdefault(normalized, person["key"])
    if not alias_to_key:
        return None, {}
    ordered = sorted(alias_to_key, key=len, reverse=True)
    pattern = re.compile("|".join(re.escape(alias) for alias in ordered),
                         re.IGNORECASE)
    return pattern, alias_to_key


def _quote_score(text: str, people_count: int) -> float:
    length = len(text)
    score = 0.0
    if QUOTE_GOOD <= length <= 220:
        score += 2.0
    elif length <= 320:
        score += 1.0
    if length < QUOTE_MIN:
        score -= 2.0
    if length > QUOTE_MAX:
        score -= 1.0
    score += 1.5 * min(max(people_count, 1), 4)
    score += sum(0.8 for word in RELATION_WORDS if word in text)
    if "《" in text or "》" in text:
        score += 0.4
    return score


def _pick_quotes(blocks: list[dict[str, Any]], limit: int = 3) -> list[dict[str, Any]]:
    ranked = sorted(
        blocks,
        key=lambda item: (-item["score"], item["date"], item["article_id"]),
    )
    chosen: list[dict[str, Any]] = []
    seen_articles: set[int] = set()
    for item in ranked:
        if item["article_id"] in seen_articles:
            continue
        chosen.append(item)
        seen_articles.add(item["article_id"])
        if len(chosen) >= limit:
            break
    for item in ranked:
        if len(chosen) >= limit:
            break
        if item not in chosen:
            chosen.append(item)
    return [{k: v for k, v in item.items() if k != "score"} for item in chosen]


def _parse_until(until: str, months: list[str]) -> str:
    value = str(until or "").strip()
    return value if value in months else ""


def build_people_graph(content_conn: sqlite3.Connection,
                       topics_conn: sqlite3.Connection,
                       *, extra: dict[str, Any] | None = None,
                       until: str = "") -> dict[str, Any]:
    people, relations, warnings = _load_catalog(topics_conn, extra)

    rows = content_conn.execute(
        "SELECT id, title, pubdate FROM articles "
        "WHERE pubdate>0 ORDER BY pubdate, id").fetchall()
    months = sorted({_month(row["pubdate"]) for row in rows}, reverse=True)
    months = [month for month in months if month]
    selected = _parse_until(until, months) or (months[0] if months else "")
    cutoff = _month_end(selected) if selected else 0

    articles = [dict(row) for row in rows
                if not cutoff or int(row["pubdate"]) <= cutoff]
    article_by_id = {int(item["id"]): item for item in articles}
    article_ids = set(article_by_id)
    if not articles:
        return {
            "ready": False, "reason": "这个时间范围里还没有文稿。",
            "narrator": NARRATOR, "nodes": [], "edges": [],
            "categories": [], "months": months, "until": selected,
            "selected_month": selected, "timeline_months": [],
            "stats": {}, "catalog_warning": " ".join(warnings),
        }

    pattern, alias_to_key = _alias_map(people)
    people_by_key = {item["key"]: item for item in people}
    blocks = []
    if pattern is not None:
        placeholders = ",".join("?" * len(article_ids))
        for row in content_conn.execute(
                "SELECT b.id, b.article_id, b.seq_no, b.text "
                "FROM article_blocks b "
                "WHERE b.kind='text' AND b.text IS NOT NULL AND length(b.text)>0 "
                f"AND b.article_id IN ({placeholders}) "
                "ORDER BY b.article_id, b.seq_no", list(article_ids)):
            text = str(row["text"] or "")
            matched: dict[str, int] = {}
            for match in pattern.finditer(text):
                key = alias_to_key.get(_norm(match.group(0)))
                if key:
                    matched[key] = matched.get(key, 0) + 1
            if not matched:
                continue
            blocks.append({
                "block_id": int(row["id"]),
                "article_id": int(row["article_id"]),
                "seq_no": int(row["seq_no"] or 0),
                "text": text,
                "matched": matched,
            })

    node_state: dict[str, dict[str, Any]] = {}
    for block in blocks:
        article = article_by_id[block["article_id"]]
        date = _date(article["pubdate"])
        month = _month(article["pubdate"])
        keys = [key for key in block["matched"] if key in people_by_key]
        for key in keys:
            state = node_state.setdefault(key, {
                "docs": set(), "segments": 0, "mentions": 0,
                "first_seen": date, "last_seen": date,
                "month_counts": Counter(), "blocks": [],
            })
            state["docs"].add(block["article_id"])
            state["segments"] += 1
            state["mentions"] += block["matched"][key]
            state["month_counts"][month] += 1
            if date and (not state["first_seen"] or date < state["first_seen"]):
                state["first_seen"] = date
            if date > state["last_seen"]:
                state["last_seen"] = date
            state["blocks"].append({
                "text": _clip(block["text"]),
                "article_id": block["article_id"],
                "title": article["title"],
                "date": date,
                "t": block["seq_no"],
                "score": _quote_score(block["text"], len(keys)),
            })

    pair_state: dict[tuple[str, str], dict[str, Any]] = {}
    for block in blocks:
        keys = sorted(key for key in block["matched"] if key in people_by_key)
        for index, left in enumerate(keys):
            for right in keys[index + 1:]:
                pair = (left, right)
                state = pair_state.setdefault(pair, {
                    "blocks": set(), "docs": set(), "quotes": [],
                })
                state["blocks"].add(block["block_id"])
                state["docs"].add(block["article_id"])
                state["quotes"].append({
                    "text": _clip(block["text"]),
                    "article_id": block["article_id"],
                    "title": article_by_id[block["article_id"]]["title"],
                    "date": _date(article_by_id[block["article_id"]]["pubdate"]),
                    "t": block["seq_no"],
                    "score": _quote_score(block["text"], len(keys)),
                })

    nodes: list[dict[str, Any]] = []
    connected_map: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for (left, right), state in pair_state.items():
        weight = len(state["blocks"])
        label = relations.get(tuple(sorted((left, right))), "同段出现")
        connected_map[left].append({
            "key": right, "name": people_by_key[right]["name"],
            "weight": weight, "label": label,
        })
        connected_map[right].append({
            "key": left, "name": people_by_key[left]["name"],
            "weight": weight, "label": label,
        })

    for key, state in node_state.items():
        person = people_by_key[key]
        connected = sorted(connected_map.get(key, []),
                           key=lambda item: (-item["weight"], item["name"]))
        category = person.get("category", "other")
        first_month = str(state["first_seen"] or "")[:7]
        nodes.append({
            "key": key,
            "name": person["name"],
            "category": category,
            "category_name": CATEGORIES.get(category, CATEGORIES["other"])[0],
            "color": CATEGORIES.get(category, CATEGORIES["other"])[1],
            "relation": person.get("relation") or "文中提及",
            "note": person.get("note") or "",
            "provenance": person.get("provenance", "catalog"),
            "docs": len(state["docs"]),
            "segments": state["segments"],
            "mentions": state["mentions"],
            "first_seen": state["first_seen"],
            "last_seen": state["last_seen"],
            "month_counts": dict(state["month_counts"]),
            "degree": len(connected),
            "connected": connected,
            "quotes": _pick_quotes(state["blocks"]),
            "new": bool(selected and first_month == selected),
        })
    nodes.sort(key=lambda item: (-item["docs"], -item["mentions"], item["name"]))

    edges: list[dict[str, Any]] = []
    for node in nodes:
        edges.append({
            "source": NARRATOR["key"], "target": node["key"],
            "kind": "narrator", "weight": node["docs"],
            "segments": node["segments"],
            "label": "作者提及", "quotes": [],
        })
    for (left, right), state in pair_state.items():
        curated = tuple(sorted((left, right))) in relations
        edges.append({
            "source": left, "target": right, "kind": "co",
            "weight": len(state["blocks"]), "docs": len(state["docs"]),
            "label": relations.get(tuple(sorted((left, right))), "同段出现"),
            "curated": curated,
            "quotes": _pick_quotes(state["quotes"], limit=1),
        })

    categories = []
    for code, (name, color) in CATEGORIES.items():
        count = sum(1 for node in nodes if node["category"] == code)
        categories.append({"key": code, "name": name, "color": color,
                           "count": count})

    timeline_months = sorted({_month(article["pubdate"]) for article in articles})
    active_docs = {block["article_id"] for block in blocks}
    stats = {
        "people": len(nodes),
        "edges": sum(1 for edge in edges if edge["kind"] == "co"),
        "docs": len(active_docs),
        "articles": len(articles),
        "mentions": sum(node["mentions"] for node in nodes),
        "until": selected,
        "until_label": selected.replace("-", " 年 ") + " 月" if selected else "",
        "latest_date": _date(articles[-1]["pubdate"]),
    }
    return {
        "ready": bool(nodes),
        "reason": "" if nodes else "这个范围里没有扫描到人物词条。",
        "narrator": NARRATOR,
        "nodes": nodes,
        "edges": edges,
        "categories": categories,
        "months": months,
        "timeline_months": timeline_months,
        "until": selected,
        "selected_month": selected,
        "stats": stats,
        "catalog_warning": " ".join(warnings),
    }
