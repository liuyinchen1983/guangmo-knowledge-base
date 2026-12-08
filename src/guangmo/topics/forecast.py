# -*- coding: utf-8 -*-
"""动向研判：从“还没写完的句子”和词条动量里，整理下一步要看什么。

全部本地现算，不调用模型。研判可以存档到数据目录，之后用新文章回检：
命中、未命中、待观察或只能人工判断。存档只写本机数据目录，不写项目目录。
"""
from __future__ import annotations

import datetime
import json
import re
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

STRONG_MARKERS = (
    "还没有", "还没", "尚未", "没有决定", "再深挖", "深挖", "我要",
    "我打算", "我准备", "我计划", "我会", "我将", "下一次", "下次",
    "想再",
)
# 这些是行文里的“我要说”，不是行动预告。
HOOK_EXCLUDE = (
    "我要说的", "我要强调的是", "我要指出", "我要问", "我将不我",
    "如果我要", "只要我", "不是我要",
)
WEAK_MARKERS = ("接下来", "往后", "之后", "以后", "继续", "即将", "快要")
TRANSITION_PHRASES = (
    "接下来我讲", "下一篇", "全文完", "关注公众号", "今天就到这里",
    "下面我们", "最后再说",
)
RETRO_MARKERS = ("过去的我", "当年的我", "曾经的我", "以前的我")

GENERIC_SIGNALS = {
    "广莫道人", "普通人", "我", "我们", "你", "你们", "他", "她",
    "大家", "作者", "老师", "导师", "文章", "公众号",
}

HOOK_MIN_CHARS = 18
HOOK_QUOTE_CHARS = 140
MAX_HOOKS = 12


def _date(ts: Any) -> str:
    try:
        return datetime.date.fromtimestamp(int(ts)).strftime("%Y-%m-%d")
    except (OverflowError, OSError, TypeError, ValueError):
        return ""


def _month(ts: Any) -> str:
    return _date(ts)[:7]


def _clip(text: str, limit: int = 140) -> str:
    value = " ".join(str(text or "").split())
    return value if len(value) <= limit else value[:limit].rstrip() + "…"


def _article_rows(content_conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = content_conn.execute(
        "SELECT id, title, pubdate, char_count, text_content "
        "FROM articles WHERE text_content IS NOT NULL "
        "AND length(trim(text_content))>0 ORDER BY pubdate, id").fetchall()
    return [dict(row) for row in rows]


def _alias_index(topics_conn: sqlite3.Connection) -> dict[str, str]:
    """别名 → 规范名，只收录非通用、长度不少于 2 的词。"""
    index: dict[str, str] = {}
    rows = topics_conn.execute(
        "SELECT e.name, a.alias FROM topic_entities e "
        "LEFT JOIN topic_aliases a ON a.entity_id=e.id").fetchall()
    for row in rows:
        name = str(row["name"] or "").strip()
        if not name or name in GENERIC_SIGNALS or len(name) < 2:
            continue
        index[name.casefold()] = name
        alias = str(row["alias"] or "").strip()
        if alias and alias not in GENERIC_SIGNALS and len(alias) >= 2:
            index.setdefault(alias.casefold(), name)
    return index


def _article_entities(topics_conn: sqlite3.Connection) -> dict[int, list[str]]:
    """每篇文章的 top 词条，作为句内没有信号词时的后备。"""
    result: dict[int, list[str]] = defaultdict(list)
    rows = topics_conn.execute(
        "SELECT m.article_id, e.name, COUNT(*) AS n "
        "FROM topic_mentions m JOIN topic_entities e ON e.id=m.entity_id "
        "GROUP BY m.article_id, e.id "
        "ORDER BY m.article_id, n DESC, e.name").fetchall()
    for row in rows:
        name = str(row["name"] or "").strip()
        if not name or name in GENERIC_SIGNALS:
            continue
        bucket = result[int(row["article_id"])]
        if len(bucket) < 6 and name not in bucket:
            bucket.append(name)
    return result


def _split_sentences(text: str) -> list[str]:
    raw = re.split(r"(?<=[。！？!?；;])", str(text or ""))
    merged: list[str] = []
    carry = ""
    for part in raw:
        part = part.strip()
        if not part:
            continue
        if len(part) < 16:
            carry += part
            continue
        merged.append((carry + part).strip())
        carry = ""
    if carry:
        if merged:
            merged[-1] += carry
        else:
            merged.append(carry)
    return merged


def _sentence_signals(sentence: str, alias_index: dict[str, str],
                      fallback: list[str]) -> list[str]:
    found: list[tuple[int, str]] = []
    lowered = sentence.casefold()
    for alias, name in alias_index.items():
        position = lowered.find(alias)
        if position >= 0 and name not in [item[1] for item in found]:
            found.append((position, name))
    found.sort(key=lambda item: (-len(item[1]), item[0]))
    names = [name for _position, name in found[:3]]
    if not names:
        names = fallback[:3]
    return names


def _hook_kind(sentence: str) -> tuple[str, str]:
    if any(word in sentence for word in ("还没有", "还没", "尚未", "没有决定")):
        return "unfinished", "尚未落定"
    if any(word in sentence for word in ("再深挖", "深挖", "继续")):
        return "continue", "继续展开"
    if any(word in sentence for word in ("我要", "我打算", "我准备", "我计划", "想再")):
        return "action", "行动预告"
    return "shift", "叙事重心转移"


def _watch_for(kind: str) -> tuple[str, str]:
    if kind == "unfinished":
        return ("后续是否出现完成、决定或结果。",
                "若长期没有下文，可能只是行文中的过渡句。")
    if kind == "continue":
        return ("是否出现同主题的续篇或更细的展开。",
                "若只是重复旧观点，不能算动量增强。")
    if kind == "action":
        return ("预告之后是否真的付诸行动，并有文字记录。",
                "预告不等于执行；要以实际文章为准。")
    return ("后续文章是否继续沿这条叙事推进。",
            "单句可能只是修辞，需要第二篇同向文本。")


def _extract_hooks(articles: list[dict[str, Any]],
                   alias_index: dict[str, str],
                   article_entities: dict[int, list[str]]) -> list[dict[str, Any]]:
    hooks: list[dict[str, Any]] = []
    seen: set[str] = set()
    for article in articles:
        text = str(article.get("text_content") or "")
        taken = 0
        for index, sentence in enumerate(_split_sentences(text)):
            if taken >= 2:
                break
            if any(word in sentence for word in TRANSITION_PHRASES):
                continue
            if any(word in sentence for word in RETRO_MARKERS):
                continue
            if any(word in sentence for word in HOOK_EXCLUDE):
                continue
            strong = sum(1 for word in STRONG_MARKERS if word in sentence)
            weak = sum(1 for word in WEAK_MARKERS if word in sentence)
            if strong == 0 and not (weak >= 2 and "我" in sentence):
                continue
            if strong == 0 and "我" not in sentence:
                continue
            if len(sentence) < HOOK_MIN_CHARS:
                continue
            score = strong * 3 + weak + (1 if "我" in sentence else 0)
            if len(sentence) > 220:
                score -= 1
            if score < 3:
                continue
            quote = _clip(sentence, HOOK_QUOTE_CHARS)
            fingerprint = re.sub(r"\s+", "", quote)[:18]
            if fingerprint in seen:
                continue
            seen.add(fingerprint)
            signals = _sentence_signals(
                sentence, alias_index,
                article_entities.get(int(article["id"]), []))
            kind, title = _hook_kind(sentence)
            watch, counter = _watch_for(kind)
            hooks.append({
                "id": f"hook-{int(article['id'])}-{index}",
                "kind": "hook",
                "title": title,
                "confidence": "高" if strong else "中",
                "basis": "文中的未完成句或行动预告",
                "score": score,
                "evidence": [{
                    "quote": quote,
                    "title": article["title"],
                    "date": _date(article["pubdate"]),
                    "article_id": int(article["id"]),
                }],
                "signals": signals,
                "check": "signals" if signals else "manual",
                "watch": watch,
                "counter": counter,
                "_article_id": int(article["id"]),
                "_pubdate": int(article["pubdate"]),
            })
            taken += 1
    hooks.sort(key=lambda item: (-item["score"], -item["_pubdate"],
                                 item["_article_id"]))
    return hooks[:MAX_HOOKS]


def _merge_candidates(hooks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    for hook in hooks:
        merged = False
        for candidate in candidates:
            if set(hook["signals"]) & set(candidate["signals"]):
                candidate["evidence"].extend(hook["evidence"])
                merged_signals = list(candidate["signals"])
                for signal in hook["signals"]:
                    if signal not in merged_signals:
                        merged_signals.append(signal)
                candidate["signals"] = merged_signals[:4]
                if candidate["confidence"] == "中" and len(candidate["evidence"]) >= 2:
                    candidate["confidence"] = "高"
                candidate["score"] = max(candidate["score"], hook["score"])
                merged = True
                break
        if not merged:
            item = dict(hook)
            item.pop("_article_id", None)
            item.pop("_pubdate", None)
            item["evidence"] = list(hook["evidence"])
            candidates.append(item)
    candidates.sort(key=lambda item: (-item["score"], -len(item["evidence"])))
    return candidates[:4]


def _momentum(content_conn: sqlite3.Connection,
              topics_conn: sqlite3.Connection,
              articles: list[dict[str, Any]],
              recent: int) -> dict[str, Any]:
    recent = max(1, min(recent, max(1, len(articles) - 1)))
    recent_articles = articles[-recent:]
    base_articles = articles[:-recent]
    recent_ids = {int(a["id"]) for a in recent_articles}
    base_ids = {int(a["id"]) for a in base_articles}
    recent_chars = sum(int(a.get("char_count") or 0) for a in recent_articles) or 1
    base_chars = sum(int(a.get("char_count") or 0) for a in base_articles) or 1

    counts: dict[str, dict[str, int]] = defaultdict(lambda: {"recent": 0, "base": 0})
    rows = topics_conn.execute(
        "SELECT m.article_id, e.name, COUNT(*) AS n "
        "FROM topic_mentions m JOIN topic_entities e ON e.id=m.entity_id "
        "GROUP BY m.article_id, e.id").fetchall()
    for row in rows:
        name = str(row["name"] or "").strip()
        if not name or name in GENERIC_SIGNALS:
            continue
        article_id = int(row["article_id"])
        if article_id in recent_ids:
            counts[name]["recent"] += int(row["n"] or 0)
        elif article_id in base_ids:
            counts[name]["base"] += int(row["n"] or 0)

    first_seen: dict[str, str] = {}
    for row in topics_conn.execute(
            "SELECT e.name, MIN(m.pubdate) AS first_ts "
            "FROM topic_mentions m JOIN topic_entities e ON e.id=m.entity_id "
            "GROUP BY e.id").fetchall():
        name = str(row["name"] or "").strip()
        if name:
            first_seen[name] = _date(row["first_ts"])

    warming = []
    cooling = []
    fresh = []
    for name, value in counts.items():
        recent_rate = value["recent"] / recent_chars * 10000
        base_rate = value["base"] / base_chars * 10000
        delta = recent_rate - base_rate
        item = {
            "name": name, "recent": value["recent"], "base": value["base"],
            "recent_rate": round(recent_rate, 2), "base_rate": round(base_rate, 2),
            "delta": round(delta, 2), "first_seen": first_seen.get(name, ""),
        }
        if value["recent"] >= 3 and delta > 0:
            warming.append(item)
        if value["recent"] >= 2 and value["base"] == 0:
            fresh.append(item)
        if value["base"] >= 5 and delta < 0:
            item["drop"] = round(-delta, 2)
            cooling.append(item)
    warming.sort(key=lambda item: (-item["delta"], -item["recent"]))
    fresh.sort(key=lambda item: (-item["recent"], item["name"]))
    cooling.sort(key=lambda item: (-item["drop"], item["name"]))
    return {
        "recent_docs": len(recent_articles),
        "recent_chars": recent_chars,
        "base_docs": len(base_articles),
        "base_chars": base_chars,
        "warming": warming[:6],
        "new": fresh[:6],
        "cooling": cooling[:4],
    }


def _signal_candidate(prefix: str, title: str, items: list[dict[str, Any]],
                      check: str = "signals") -> dict[str, Any] | None:
    names = [item["name"] for item in items]
    if not names:
        return None
    return {
        "id": prefix,
        "kind": "momentum",
        "title": title,
        "confidence": "中",
        "basis": "每万字提及率相对基线的变化",
        "evidence": [],
        "signals": names[:4],
        "check": check,
        "watch": "后续文稿是否继续提高这些词的出现频率。",
        "counter": "语料量还小，单次长文就可能拉高比率；要结合第二篇看。",
        "score": 0,
    }


def _mode_stats(articles: list[dict[str, Any]], recent: int) -> dict[str, Any]:
    recent = max(1, min(recent, len(articles) or 1))
    recent_articles = articles[-recent:]
    base_articles = articles[:-recent]
    recent_chars = sum(int(a.get("char_count") or 0) for a in recent_articles)
    base_chars = sum(int(a.get("char_count") or 0) for a in base_articles)
    return {
        "recent_docs": len(recent_articles),
        "base_docs": len(base_articles),
        "recent_avg_chars": round(recent_chars / len(recent_articles))
        if recent_articles else 0,
        "base_avg_chars": round(base_chars / len(base_articles))
        if base_articles else 0,
        "switched": False,
        "label": "当前语料全部为公众号文章，不存在图文/视频形态切换。",
    }


def build_forecast(content_conn: sqlite3.Connection,
                   topics_conn: sqlite3.Connection,
                   data_dir: str,
                   recent: int = 0) -> dict[str, Any]:
    articles = _article_rows(content_conn)
    if not articles:
        return {"ready": False, "reason": "还没有可研判的文稿。",
                "hooks": [], "candidates": [], "ledger": []}
    if recent <= 0:
        recent = max(3, min(10, (len(articles) + 1) // 2))
    recent = max(1, min(recent, max(1, len(articles) - 1)))

    alias_index = _alias_index(topics_conn)
    article_entities = _article_entities(topics_conn)
    hooks = _extract_hooks(articles, alias_index, article_entities)
    candidates = _merge_candidates(hooks)
    momentum = _momentum(content_conn, topics_conn, articles, recent)

    extra_candidates = [
        _signal_candidate(
            "momentum-1", "升温：" + "、".join(
                item["name"] for item in momentum["warming"][:3]),
            momentum["warming"]),
        _signal_candidate(
            "new-1", "新出现：" + "、".join(
                item["name"] for item in momentum["new"][:4]),
            momentum["new"]),
    ]
    for item in extra_candidates:
        if item:
            candidates.append(item)
    candidates = candidates[:8]

    corpus = {
        "docs": len(articles),
        "chars": sum(int(a.get("char_count") or 0) for a in articles),
        "first_date": _date(articles[0]["pubdate"]),
        "last_date": _date(articles[-1]["pubdate"]),
        "last_pubdate": int(articles[-1]["pubdate"]),
        "last_id": int(articles[-1]["id"]),
    }
    forecast = {
        "ready": True,
        "generated_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "corpus": corpus,
        "recent": {
            "docs": momentum["recent_docs"],
            "chars": momentum["recent_chars"],
            "base_docs": momentum["base_docs"],
            "base_chars": momentum["base_chars"],
        },
        "mode": _mode_stats(articles, recent),
        "hooks": [{k: v for k, v in hook.items() if not k.startswith("_")}
                  for hook in hooks],
        "candidates": candidates,
        "momentum": momentum,
        "stats": {
            "hooks": len(hooks),
            "candidates": len(candidates),
            "warming": len(momentum["warming"]),
            "new": len(momentum["new"]),
            "cooling": len(momentum["cooling"]),
        },
    }
    forecast["ledger"] = review_ledger(content_conn, data_dir, forecast)
    return forecast


# ---------- 台账 ----------
def ledger_dir(data_dir: str) -> Path:
    return Path(data_dir) / "insight" / "forecasts"


def save_forecast(data_dir: str, forecast: dict[str, Any]) -> dict[str, Any]:
    directory = ledger_dir(data_dir)
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    path = directory / f"forecast_{stamp}.json"
    suffix = 1
    while path.exists():
        path = directory / f"forecast_{stamp}_{suffix}.json"
        suffix += 1
    payload = {
        "saved_at": forecast.get("generated_at") or
        datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "corpus": forecast.get("corpus") or {},
        "outlooks": [
            {key: value for key, value in item.items() if key != "evidence"}
            for item in forecast.get("candidates") or []
        ],
    }
    temp = path.with_suffix(".json.tmp")
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                    encoding="utf-8")
    temp.replace(path)
    return {"ok": True, "path": str(path), "name": path.name,
            "saved_at": payload["saved_at"],
            "outlooks": len(payload["outlooks"])}


def _load_ledger_files(data_dir: str, limit: int = 20) -> list[dict[str, Any]]:
    directory = ledger_dir(data_dir)
    if not directory.is_dir():
        return []
    items = []
    for path in sorted([p for p in directory.glob("forecast_*.json")
                        if p.is_file()], reverse=True)[:limit]:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        if isinstance(data, dict):
            data["_name"] = path.name
            items.append(data)
    return items


def review_ledger(content_conn: sqlite3.Connection, data_dir: str,
                  forecast: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    ledger = _load_ledger_files(data_dir)
    if not ledger:
        return []
    rows = content_conn.execute(
        "SELECT id, title, pubdate, text_content FROM articles "
        "WHERE text_content IS NOT NULL ORDER BY pubdate, id").fetchall()
    articles = [dict(row) for row in rows]
    for entry in ledger:
        corpus = entry.get("corpus") or {}
        boundary_ts = int(corpus.get("last_pubdate") or 0)
        boundary_id = int(corpus.get("last_id") or 0)
        fresh = [a for a in articles
                 if int(a["pubdate"]) > boundary_ts
                 or (int(a["pubdate"]) == boundary_ts
                     and int(a["id"]) > boundary_id)]
        counts = Counter()
        reviews = []
        for outlook in entry.get("outlooks") or []:
            if not isinstance(outlook, dict):
                continue
            signals = [str(s) for s in outlook.get("signals") or [] if s]
            check = str(outlook.get("check") or "signals")
            if check != "signals" or not signals:
                status = "manual"
                hits = []
            elif not fresh:
                status = "pending"
                hits = []
            else:
                hits = []
                for article in fresh:
                    text = str(article.get("text_content") or "")
                    matched = [signal for signal in signals if signal in text]
                    if matched:
                        hits.append({
                            "title": article["title"],
                            "date": _date(article["pubdate"]),
                            "article_id": int(article["id"]),
                            "signals": matched[:3],
                        })
                status = "hit" if hits else "miss"
            counts[status] += 1
            reviews.append({
                "id": outlook.get("id"), "title": outlook.get("title"),
                "confidence": outlook.get("confidence"),
                "signals": signals, "check": check, "status": status,
                "hits": hits[:3],
            })
        decided = counts["hit"] + counts["miss"]
        entry["review"] = {
            "items": reviews,
            "fresh_docs": len(fresh),
            "hit": counts["hit"], "miss": counts["miss"],
            "pending": counts["pending"], "manual": counts["manual"],
            "accuracy": round(counts["hit"] / decided * 100, 1) if decided else None,
        }
    return ledger
