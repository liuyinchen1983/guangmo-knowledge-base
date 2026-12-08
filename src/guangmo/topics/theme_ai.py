# -*- coding: utf-8 -*-
"""专题研判卡的 AI 深度研判。

只把研判卡本身、原文证据和语料统计发给模型，不发送全库正文。
结果缓存在数据目录，按语料指纹判断是否过期；费用写入现有问答账本。
"""
from __future__ import annotations

import datetime
import json
import re
import sqlite3
import threading
from pathlib import Path
from typing import Any

from guangmo.qa import client, usage
from guangmo.qa.config import LLMConfig, load_llm_config
from guangmo.qa.service import compute_cost, estimate_tokens

SYSTEM_PROMPT = """你是「广莫知识库」的专题研判助手。知识库收录公众号「广莫曰」的文章，作者为广莫道人。

你的任务是对一张已经写好的研判卡做阶段性深化，而不是替作者下结论。必须遵守：
1. 只依据给出的研判卡、原文证据和语料统计，不补充外部事实、人物、引文或历史细节。
2. 区分「原文明确说」与「你的归纳」；归纳要写明“可以看出/更准确地说”，不要伪装成作者原话。
3. 指出这张卡最有解释力的一点、最薄弱的证据、以及下一步最值得观察的信号。
4. 不判断宗教、历史、政治主张的真伪，不提供投资、医疗、法律建议。
5. 总字数控制在 500–800 字，分 3–5 段，不要 Markdown 标题。
6. 只输出简体中文 JSON，不要代码围栏，不要 JSON 之外的文字。格式为：
{"conclusion":"中文研判正文"}"""

_BUSY_LOCK = threading.Lock()
_BUSY: set[str] = set()


def cache_dir(data_dir: str) -> Path:
    return Path(data_dir) / "insight" / "theme_conclusions"


def signature(view: dict[str, Any]) -> str:
    data = view.get("data") or {}
    totals = data.get("totals") or {}
    return (f"{len(view.get('articles') or [])}:"
            f"{int(data.get('chars') or 0)}:"
            f"{int(totals.get('mentions') or 0)}")


def _cache_path(data_dir: str, key: str) -> Path:
    safe = re.sub(r"[^0-9A-Za-z_-]", "_", key or "card")[:80]
    return cache_dir(data_dir) / f"{safe}.json"


def load_cache(data_dir: str, key: str) -> dict[str, Any] | None:
    path = _cache_path(data_dir, key)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict) or not str(data.get("text") or "").strip():
        return None
    return data


def save_cache(data_dir: str, key: str, payload: dict[str, Any]) -> None:
    path = _cache_path(data_dir, key)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".json.tmp")
        temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                        encoding="utf-8")
        temp.replace(path)
    except OSError:
        pass


def attach(view: dict[str, Any], data_dir: str) -> None:
    """把缓存和配置状态挂到每张研判卡上；任何异常都不影响研判页。"""
    try:
        cfg = load_llm_config(data_dir)
    except (OSError, ValueError):
        cfg = LLMConfig()
    current = signature(view)
    for card in view.get("cards") or []:
        key = str(card.get("id") or "")
        cached = load_cache(data_dir, key)
        if cached:
            cached = dict(cached)
            cached["stale"] = str(cached.get("signature") or "") != current
        card["ai"] = {
            "configured": cfg.key_configured,
            "model": cfg.model,
            "config_path": str(cfg.path) if cfg.path else "",
            "cache": cached,
        }


def _extract_conclusion(raw: str) -> str:
    text = (raw or "").strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    if fenced:
        text = fenced.group(1).strip()
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            value = data.get("conclusion") or data.get("answer")
            if isinstance(value, str) and value.strip():
                return value.strip()
    except (json.JSONDecodeError, TypeError, ValueError):
        pass
    return text.strip()


def _today_theme_runs(data_dir: str) -> int:
    path = usage.db_path(data_dir)
    if not path.is_file():
        return 0
    try:
        conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
        try:
            row = conn.execute(
                "SELECT COUNT(*) FROM qa_runs WHERE kind='theme' AND status='ok' "
                "AND date(created_at)=date('now','localtime')").fetchone()
            return int(row[0] or 0) if row else 0
        finally:
            conn.close()
    except (OSError, sqlite3.Error):
        return 0


def _record(data_dir: str, card: dict[str, Any], cfg: LLMConfig,
            usage_data: dict[str, int], cost: float, latency_ms: int,
            status: str, error_kind: str) -> None:
    usage.record(
        data_dir, kind="theme", question=f"AI研判：{card.get('title')}",
        model=cfg.model, usage=usage_data, cost_cny=cost,
        latency_ms=latency_ms, status=status, error_kind=error_kind)


def _prompt(view: dict[str, Any], card: dict[str, Any]) -> str:
    data = view.get("data") or {}
    totals = data.get("totals") or {}
    lines = [
        f"【研判卡】{card.get('title')}",
        f"命题：{card.get('thesis')}",
        f"核心词条：{'、'.join(card.get('topics') or [])}",
        f"语料规模：{len(view.get('articles') or [])} 篇 / "
        f"{int(data.get('chars') or 0)} 字 / "
        f"{int(totals.get('mentions') or 0)} 条专题提及",
        "",
        "【原文证据】",
    ]
    for item in (card.get("evidence") or [])[:3]:
        lines.append(f"- 《{item.get('article_title')}》：{item.get('quote')}")
    lines.append("")
    lines.append("【现有推理链】")
    for step in card.get("reasoning") or []:
        lines.append(f"- {step}")
    lines.append("")
    lines.append("【行动含义】")
    for item in (card.get("implications") or [])[:3]:
        lines.append(f"- {item}")
    lines.append("")
    lines.append("【边界与反例】")
    for item in (card.get("risks") or [])[:3]:
        lines.append(f"- {item}")
    lines.append("")
    lines.append("请按系统要求输出 JSON。")
    return "\n".join(lines)


def generate(view: dict[str, Any], data_dir: str,
             card_id: str) -> dict[str, Any]:
    card = next((item for item in view.get("cards") or []
                 if str(item.get("id")) == card_id), None)
    if not card:
        return {"ok": False, "error": "没有这张研判卡。",
                "error_kind": "not_found"}
    cfg = load_llm_config(data_dir)
    if not cfg.key_configured:
        return {
            "ok": False, "error_kind": "missing_key",
            "error": f"还没有配置 API Key。请编辑 {cfg.path}，"
                     "填入 api_key 后刷新页面。",
        }
    with _BUSY_LOCK:
        if card_id in _BUSY:
            return {"ok": False, "error_kind": "busy",
                    "error": "这张卡的上一次研判还在生成，请稍后再试。"}
        _BUSY.add(card_id)
    try:
        summary = usage.summary(data_dir, 1)
        if (cfg.max_questions_per_day
                and _today_theme_runs(data_dir) >= cfg.max_questions_per_day):
            return {"ok": False, "error_kind": "quota",
                    "error": "今天的 AI 研判次数已用完，可以在 llm.toml 调整上限。"}
        if (cfg.daily_budget_cny
                and float(summary.get("today_cost") or 0) >= cfg.daily_budget_cny):
            return {"ok": False, "error_kind": "budget",
                    "error": "今天的模型费用预算已用完，明天再试或调整 llm.toml。"}

        prompt = _prompt(view, card)
        started = datetime.datetime.now()
        try:
            result = client.chat(cfg, [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ], json_mode=True)
        except client.ChatError as exc:
            usage_data = {
                "prompt_tokens": estimate_tokens(prompt),
                "completion_tokens": 0, "total_tokens": 0,
                "prompt_cache_hit_tokens": 0,
                "prompt_cache_miss_tokens": estimate_tokens(prompt),
            }
            usage_data["total_tokens"] = usage_data["prompt_tokens"]
            cost = compute_cost(cfg, usage_data)
            _record(data_dir, card, cfg, usage_data, cost, 0,
                    "error", exc.kind)
            return {"ok": False, "error_kind": exc.kind,
                    "error": exc.message, "cost_cny": cost}
        except Exception as exc:  # noqa: BLE001 - 兜底，不影响页面
            return {"ok": False, "error_kind": "unknown",
                    "error": f"生成失败：{exc}"}

        text = _extract_conclusion(result.content)
        if not text:
            return {"ok": False, "error_kind": "empty",
                    "error": "模型没有返回可用的研判正文。"}
        usage_data = dict(result.usage or {})
        for key in ("prompt_tokens", "completion_tokens", "total_tokens",
                    "prompt_cache_hit_tokens", "prompt_cache_miss_tokens"):
            usage_data[key] = int(usage_data.get(key) or 0)
        if usage_data["prompt_tokens"] <= 0:
            usage_data["prompt_tokens"] = estimate_tokens(prompt)
        if usage_data["completion_tokens"] <= 0:
            usage_data["completion_tokens"] = estimate_tokens(text)
        if usage_data["total_tokens"] <= 0:
            usage_data["total_tokens"] = (usage_data["prompt_tokens"]
                                          + usage_data["completion_tokens"])
        if (usage_data["prompt_cache_hit_tokens"]
                + usage_data["prompt_cache_miss_tokens"]
                < usage_data["prompt_tokens"]):
            usage_data["prompt_cache_miss_tokens"] = max(
                0, usage_data["prompt_tokens"]
                - usage_data["prompt_cache_hit_tokens"])
        cost = compute_cost(cfg, usage_data)
        _record(data_dir, card, cfg, usage_data, cost,
                result.latency_ms, "ok", "")
        payload = {
            "key": card_id,
            "text": text,
            "model": result.model,
            "generated_at": started.strftime("%Y-%m-%d %H:%M:%S"),
            "signature": signature(view),
            "cost": round(cost, 6),
            "latency_ms": result.latency_ms,
            "usage": usage_data,
        }
        save_cache(data_dir, card_id, payload)
        return {"ok": True, "text": text, "cost_cny": cost,
                "generated_at": payload["generated_at"],
                "model": result.model, "error_kind": ""}
    finally:
        with _BUSY_LOCK:
            _BUSY.discard(card_id)
