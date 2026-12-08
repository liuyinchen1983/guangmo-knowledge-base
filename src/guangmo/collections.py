# -*- coding: utf-8 -*-
"""把文章按主题归入文集。

公众号合集接口目前只有一个总合集「广莫曰」，没有作者维护的子文集。
因此这里的「文集」是本地编辑分类：按标题、摘要、正文关键词和专题词条
给每篇文章选一个主文集，并保留置信度和归类依据。新文章入库后自动归类，
也可以在后续版本中人工调整（manual 记录不会被自动覆盖）。
"""
from __future__ import annotations

import re
import sqlite3
from typing import Any

COLLECTIONS: tuple[dict[str, Any], ...] = (
    {
        "code": "civilization",
        "name": "文明与哲学",
        "description": "有用与无用、文明底色、历史比较与现代化",
        "color": "#A8402F",
        "keywords": [
            "有用之人", "无用之人", "无用之用", "有用", "无用", "文明",
            "哲学", "儒家", "道家", "佛教", "现代性", "天行健", "功成",
            "大一统", "历史", "宗教", "印度", "西藏",
        ],
    },
    {
        "code": "work-life",
        "name": "工作与生活",
        "description": "工作边界、日常定价、金钱、体制与生活秩序",
        "color": "#B8852E",
        "keywords": [
            "定价", "日常生活", "工作", "金钱", "市场", "体制", "幸福",
            "边界", "时间", "精力", "人脉", "择业", "收入", "社交",
            "付费", "咨询", "闲暇", "机会成本",
        ],
    },
    {
        "code": "labor-hobby",
        "name": "劳动与爱好",
        "description": "生产力、劳动、共产主义与输入型爱好",
        "color": "#2E6E63",
        "keywords": [
            "生产力", "劳动", "输入型爱好", "输出型爱好", "爱好",
            "共产主义", "马克思", "按需分配", "按劳分配", "自由时间",
            "旧式分工", "分工", "生产资料", "剩余", "消费",
        ],
    },
    {
        "code": "practice",
        "name": "修行与工夫",
        "description": "修行、写作、抄写、书法、审美与无人凝视的练习",
        "color": "#4C5F8A",
        "keywords": [
            "修行", "工夫", "写作", "抄写", "书法", "艺术", "凝视",
            "发愿", "审美", "经典", "练习", "业余", "专业", "创作",
            "读者", "受众", "正心诚意", "抄经",
        ],
    },
    {
        "code": "daodejing",
        "name": "道德经",
        "description": "《道德经》原文、老子思想、注疏与道家经典研读",
        "color": "#5F7A3D",
        "keywords": [
            "道德经", "老子", "五千言", "道可道", "道可", "上善若水", "道法自然",
            "无为而无不为", "反者道之动", "天地不仁", "治大国若烹小鲜",
            "小国寡民", "见素抱朴", "少私寡欲", "为学日益", "为道日损",
            "致虚极", "守静笃", "玄牝", "谷神", "抱一", "守中",
            "函谷关", "尹喜", "河上公", "王弼", "帛书", "郭店楚简",
        ],
    },
    {
        "code": "misc",
        "name": "其他文稿",
        "description": "暂时没有足够主题证据归入以上各类的文章",
        "color": "#8A8178",
        "keywords": [],
    },
)

MISC_CODE = "misc"
BY_CODE = {item["code"]: item for item in COLLECTIONS}


def _definition_rows() -> list[tuple[str, str, str, str, int]]:
    return [(item["code"], item["name"], item["description"], item["color"], index)
            for index, item in enumerate(COLLECTIONS)]


def seed_definitions(conn: sqlite3.Connection) -> None:
    """把文集定义补进内容库；不覆盖已有名称和描述。"""
    with conn:
        for code, name, description, color, order in _definition_rows():
            conn.execute(
                "INSERT INTO collections(code, name, description, color, "
                "sort_order, created_at, updated_at) VALUES(?,?,?,?,?,"
                "datetime('now','localtime'),datetime('now','localtime')) "
                "ON CONFLICT(code) DO UPDATE SET "
                "sort_order=excluded.sort_order, updated_at=excluded.updated_at",
                (code, name, description, color, order))


def _topic_names(topics_conn: sqlite3.Connection | None,
                 article_id: int) -> set[str]:
    if topics_conn is None:
        return set()
    try:
        rows = topics_conn.execute(
            "SELECT DISTINCT e.name FROM topic_mentions m "
            "JOIN topic_entities e ON e.id=m.entity_id "
            "WHERE m.article_id=?", (article_id,)).fetchall()
        return {str(row["name"]) for row in rows}
    except sqlite3.Error:
        return set()


def _score_article(row: sqlite3.Row, topic_names: set[str]) -> tuple[str, float, list[str], float]:
    title = str(row["title"] or "")
    digest = str(row["digest"] or "")
    body = str(row["text_content"] or "")
    best_code = MISC_CODE
    best_score = 0.0
    best_reasons: list[str] = []

    for definition in COLLECTIONS:
        if definition["code"] == MISC_CODE:
            continue
        score = 0.0
        reasons: list[str] = []
        for keyword in definition["keywords"]:
            if keyword in title:
                score += 8
                reasons.append(f"标题「{keyword}」")
            if keyword in digest:
                score += min(2, digest.count(keyword)) * 3
                if f"摘要「{keyword}」" not in reasons:
                    reasons.append(f"摘要「{keyword}」")
            count = body.count(keyword)
            if count:
                score += min(count, 6)
                reasons.append(f"正文「{keyword}」×{count}")
        for name in topic_names:
            if name in definition["keywords"]:
                score += 4
                reasons.append(f"专题词条「{name}」")
        if score > best_score:
            best_code = str(definition["code"])
            best_score = score
            best_reasons = list(dict.fromkeys(reasons))

    if best_score < 4:
        return MISC_CODE, 0.0, ["没有足够主题证据"], 0.25
    confidence = min(0.98, 0.4 + best_score / 80.0)
    return best_code, best_score, best_reasons[:6], round(confidence, 3)


def classify_article(conn: sqlite3.Connection,
                     article_id: int,
                     topics_conn: sqlite3.Connection | None = None
                     ) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT id, title, digest, text_content FROM articles WHERE id=?",
        (int(article_id),)).fetchone()
    if row is None:
        return None
    manual = conn.execute(
        "SELECT c.code, c.name FROM article_collections ac "
        "JOIN collections c ON c.id=ac.collection_id "
        "WHERE ac.article_id=? AND ac.is_primary=1 AND ac.source='manual'",
        (int(article_id),)).fetchone()
    if manual:
        return {"article_id": int(article_id), "title": str(row["title"] or ""),
                "code": str(manual["code"]), "name": str(manual["name"]),
                "score": 0.0, "confidence": 1.0, "reasons": ["人工指定"],
                "manual": True}

    topic_names = _topic_names(topics_conn, int(article_id))
    code, score, reasons, confidence = _score_article(row, topic_names)
    collection = conn.execute(
        "SELECT id, name FROM collections WHERE code=?", (code,)).fetchone()
    if collection is None:
        return None
    conn.execute(
        "DELETE FROM article_collections WHERE article_id=? AND source='auto'",
        (int(article_id),))
    conn.execute(
        "INSERT INTO article_collections(article_id, collection_id, is_primary, "
        "confidence, source, assigned_at) VALUES(?,?,1,?,'auto',"
        "datetime('now','localtime')) "
        "ON CONFLICT(article_id, collection_id) DO UPDATE SET "
        "is_primary=1, confidence=excluded.confidence, source='auto', "
        "assigned_at=excluded.assigned_at",
        (int(article_id), int(collection["id"]), confidence))
    return {"article_id": int(article_id), "title": str(row["title"] or ""),
            "code": code, "name": str(collection["name"]),
            "score": round(score, 2), "confidence": confidence,
            "reasons": reasons, "manual": False}


def _primary_map(conn: sqlite3.Connection) -> dict[int, str]:
    rows = conn.execute(
        "SELECT ac.article_id, c.code FROM article_collections ac "
        "JOIN collections c ON c.id=ac.collection_id "
        "WHERE ac.is_primary=1").fetchall()
    return {int(row["article_id"]): str(row["code"]) for row in rows}


def classify_all(conn: sqlite3.Connection,
                 topics_conn: sqlite3.Connection | None = None,
                 log=lambda _message: None) -> dict[str, Any]:
    """给所有文章重新归类。没有手动归类的文章以自动结果为准。"""
    article_ids = [int(row["id"]) for row in conn.execute(
        "SELECT id FROM articles ORDER BY pubdate, id").fetchall()]
    before = _primary_map(conn)
    changed: list[dict[str, Any]] = []
    counts: dict[str, int] = {}
    with conn:
        for article_id in article_ids:
            result = classify_article(conn, article_id, topics_conn)
            if not result:
                continue
            counts[result["code"]] = counts.get(result["code"], 0) + 1
            if before.get(article_id) != result["code"]:
                changed.append(result)
    if changed:
        log(f"文集归类：{len(article_ids)} 篇，变更 {len(changed)} 篇。")
        for item in changed[:8]:
            log(f"  《{item.get('title') or item['article_id']}》"
                f"→ {item['name']}（{item['confidence']:.0%}）")
    return {"total": len(article_ids), "changed": len(changed),
            "counts": counts, "items": changed}


def collection_stats(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT c.id, c.code, c.name, c.description, c.color, c.sort_order, "
        "COUNT(ac.article_id) AS article_count "
        "FROM collections c LEFT JOIN article_collections ac "
        "ON ac.collection_id=c.id AND ac.is_primary=1 "
        "GROUP BY c.id ORDER BY c.sort_order, c.id").fetchall()
    return [dict(row) for row in rows]


def collection_map(conn: sqlite3.Connection,
                   article_ids: list[int] | None = None
                   ) -> dict[int, dict[str, Any]]:
    sql = ("SELECT ac.article_id, c.code, c.name, c.color, ac.confidence, "
           "ac.source FROM article_collections ac "
           "JOIN collections c ON c.id=ac.collection_id WHERE ac.is_primary=1")
    params: list[Any] = []
    if article_ids:
        marks = ",".join("?" for _ in article_ids)
        sql += f" AND ac.article_id IN ({marks})"
        params.extend(int(item) for item in article_ids)
    rows = conn.execute(sql, params).fetchall()
    return {int(row["article_id"]): dict(row) for row in rows}


def primary_for_article(conn: sqlite3.Connection,
                        article_id: int) -> dict[str, Any] | None:
    return collection_map(conn, [int(article_id)]).get(int(article_id))


# ---------- 人工调整与文集管理 ----------

class CollectionError(ValueError):
    """文集操作失败，例如文章不存在、名称重复或内置文集被改名。"""


CUSTOM_PREFIX = "custom-"
CUSTOM_PALETTE = ("#5F7A3D", "#A8402F", "#B8852E", "#2E6E63",
                  "#4C5F8A", "#8A8178")


def _collection_row(conn: sqlite3.Connection,
                    code: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT id, code, name, description, color, sort_order "
        "FROM collections WHERE code=?", (code,)).fetchone()


def _article_row(conn: sqlite3.Connection,
                 article_id: int) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT id, title FROM articles WHERE id=?",
        (int(article_id),)).fetchone()


def _collection_payload(article: sqlite3.Row, collection: sqlite3.Row,
                        confidence: float, source: str,
                        reasons: list[str]) -> dict[str, Any]:
    return {
        "article_id": int(article["id"]),
        "title": str(article["title"] or ""),
        "code": str(collection["code"]),
        "name": str(collection["name"]),
        "color": str(collection["color"] or "#8A8178"),
        "confidence": round(float(confidence), 3),
        "source": source,
        "manual": source == "manual",
        "reasons": reasons,
    }


def set_manual_collection(conn: sqlite3.Connection, article_id: int,
                          code: str) -> dict[str, Any]:
    """把文章的人工文集固定下来；之后的自动归类不会覆盖。"""
    article = _article_row(conn, article_id)
    if article is None:
        raise CollectionError("文章不存在或已被删除")
    collection = _collection_row(conn, str(code or "").strip())
    if collection is None:
        raise CollectionError("文集不存在")
    with conn:
        conn.execute("DELETE FROM article_collections WHERE article_id=?",
                     (int(article_id),))
        conn.execute(
            "INSERT INTO article_collections(article_id, collection_id, "
            "is_primary, confidence, source, assigned_at) VALUES(?,?,1,1.0,"
            "'manual',datetime('now','localtime'))",
            (int(article_id), int(collection["id"])))
    return _collection_payload(article, collection, 1.0, "manual",
                               ["人工指定"])


def reset_auto_collection(conn: sqlite3.Connection, article_id: int,
                          topics_conn: sqlite3.Connection | None = None
                          ) -> dict[str, Any]:
    """清除人工指定，按当前正文和专题词条重新自动归类。"""
    article = _article_row(conn, article_id)
    if article is None:
        raise CollectionError("文章不存在或已被删除")
    with conn:
        conn.execute("DELETE FROM article_collections WHERE article_id=?",
                     (int(article_id),))
        result = classify_article(conn, int(article_id), topics_conn)
    if result is None:
        raise CollectionError("自动归类失败，请稍后重试")
    collection = _collection_row(conn, str(result["code"]))
    if collection is None:
        raise CollectionError("文集数据不完整，请刷新后重试")
    return _collection_payload(
        article, collection, float(result.get("confidence") or 0.0), "auto",
        list(result.get("reasons") or []))


def set_article_collection(conn: sqlite3.Connection, article_id: int,
                           code: str,
                           topics_conn: sqlite3.Connection | None = None
                           ) -> dict[str, Any]:
    """code 为空或 auto 时恢复自动归类，否则固定为人工指定。"""
    code = str(code or "").strip()
    if not code or code == "auto":
        return reset_auto_collection(conn, article_id, topics_conn)
    return set_manual_collection(conn, article_id, code)


def management_articles(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """管理页用的文章列表：带上当前主文集、置信度和来源。"""
    rows = conn.execute(
        "SELECT a.id, a.title, a.pubdate, a.char_count, a.source_url, "
        "a.created_at, c.code AS collection_code, "
        "c.name AS collection_name, c.color AS collection_color, "
        "ac.source AS collection_source, ac.confidence AS collection_confidence "
        "FROM articles a "
        "LEFT JOIN article_collections ac ON ac.article_id=a.id "
        "AND ac.is_primary=1 "
        "LEFT JOIN collections c ON c.id=ac.collection_id "
        "ORDER BY a.pubdate DESC, a.id DESC").fetchall()
    return [dict(row) for row in rows]


def _clean_text(value: Any, limit: int, label: str) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    if len(text) > limit:
        raise CollectionError(f"{label}不能超过 {limit} 个字")
    return text


def _clean_name(conn: sqlite3.Connection, value: Any,
                *, ignore_code: str = "") -> str:
    name = _clean_text(value, 30, "文集名称")
    if not name:
        raise CollectionError("请填写文集名称")
    row = conn.execute(
        "SELECT code FROM collections WHERE name=? AND code<>?",
        (name, ignore_code)).fetchone()
    if row is not None:
        raise CollectionError("已经存在同名文集")
    return name


def _clean_color(value: Any, fallback: str) -> str:
    text = str(value or "").strip()
    return text.upper() if re.fullmatch(r"#[0-9a-fA-F]{6}", text) else fallback


def create_collection(conn: sqlite3.Connection, *, name: str,
                      description: str = "", color: str = ""
                      ) -> dict[str, Any]:
    """新建一个自定义文集；自定义文集只用于人工归类。"""
    clean_name = _clean_name(conn, name)
    clean_description = _clean_text(description, 100, "文集说明")
    customs = conn.execute(
        "SELECT code FROM collections WHERE code LIKE 'custom-%'").fetchall()
    numbers = [int(str(row["code"])[len(CUSTOM_PREFIX):])
               for row in customs
               if str(row["code"])[len(CUSTOM_PREFIX):].isdigit()]
    code = f"{CUSTOM_PREFIX}{max(numbers, default=0) + 1}"
    order = int(conn.execute(
        "SELECT COALESCE(MAX(sort_order), -1) FROM collections").fetchone()[0]) + 1
    clean_color = _clean_color(color, CUSTOM_PALETTE[
        (len(customs)) % len(CUSTOM_PALETTE)])
    with conn:
        conn.execute(
            "INSERT INTO collections(code, name, description, color, "
            "sort_order, created_at, updated_at) VALUES(?,?,?,?,?,"
            "datetime('now','localtime'),datetime('now','localtime'))",
            (code, clean_name, clean_description, clean_color, order))
    row = _collection_row(conn, code)
    assert row is not None
    item = dict(row)
    item["article_count"] = 0
    return item


def update_collection(conn: sqlite3.Connection, code: str, *,
                      name: str, description: str = "",
                      color: str = "") -> dict[str, Any]:
    """修改自定义文集的名称、说明和颜色；内置文集不能改名。"""
    code = str(code or "").strip()
    if not code.startswith(CUSTOM_PREFIX):
        raise CollectionError("系统内置文集不能改名")
    row = _collection_row(conn, code)
    if row is None:
        raise CollectionError("文集不存在")
    clean_name = _clean_name(conn, name, ignore_code=code)
    clean_description = _clean_text(description, 100, "文集说明")
    clean_color = _clean_color(color, str(row["color"] or "#8A8178"))
    with conn:
        conn.execute(
            "UPDATE collections SET name=?, description=?, color=?, "
            "updated_at=datetime('now','localtime') WHERE code=?",
            (clean_name, clean_description, clean_color, code))
    item = dict(_collection_row(conn, code))
    item["article_count"] = int(conn.execute(
        "SELECT COUNT(*) FROM article_collections WHERE collection_id=? "
        "AND is_primary=1", (int(item["id"]),)).fetchone()[0])
    return item


def delete_collection(conn: sqlite3.Connection, code: str) -> dict[str, Any]:
    """删除空的自定义文集；还有文章时要求先移走。"""
    code = str(code or "").strip()
    if not code.startswith(CUSTOM_PREFIX):
        raise CollectionError("系统内置文集不能删除")
    row = _collection_row(conn, code)
    if row is None:
        raise CollectionError("文集不存在")
    count = int(conn.execute(
        "SELECT COUNT(*) FROM article_collections WHERE collection_id=? "
        "AND is_primary=1", (int(row["id"]),)).fetchone()[0])
    if count:
        raise CollectionError(
            f"《{row['name']}》下还有 {count} 篇文章，请先改到其他文集")
    with conn:
        conn.execute("DELETE FROM collections WHERE id=?", (int(row["id"]),))
    return {"code": code, "name": str(row["name"])}
