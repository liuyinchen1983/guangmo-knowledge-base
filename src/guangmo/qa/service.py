# -*- coding: utf-8 -*-
"""智能问答编排：检索本地证据、调用模型、校验引用、记录 token 与费用。"""
from __future__ import annotations

import datetime
import json
import re
import sqlite3
import threading
from typing import Any

from guangmo.qa import client, usage
from guangmo.qa.config import (LLMConfig, ensure_template, load_llm_config)
from guangmo.qa.retrieve import RetrievalResult, build_user_prompt, retrieve

MAX_QUESTION_CHARS = 500
_ASK_LOCK = threading.Lock()

SYSTEM_PROMPT = """你是「广莫知识库」的检索问答助手。知识库收录公众号「广莫曰」从 2026-11-05 起的公开文章，作者为广莫道人。

必须遵守：
1. 只依据【语料片段】回答，不补充片段之外的事实、引文、人物或结论。
2. 先给一句直接回答，再用 2–4 点展开，总字数控制在 600 字以内。
3. 每个关键判断后标注来源，例如 [S1]、[S2]；引用编号必须来自【语料片段】。
4. 区分「原文明确说」与「你的归纳」：归纳要写明“可以看出/我的理解是”，不要把归纳写成作者原话。
5. 片段不足或互相矛盾时，明确说“语料里没有直接说明”或说明分歧，不要猜。
6. 不替作者判断历史、政治、宗教主张的真伪；不提供投资、医疗、法律等专业建议。
7. 只输出简体中文 JSON，不要 Markdown 代码围栏，不要输出 JSON 之外的文字。格式为：
{"answer":"带 [S1] 引用的中文回答","citations":[{"ref":"S1","quote":"原文中逐字出现的短引文"}],"gaps":["语料未覆盖的点"]}
citations 的 quote 必须是片段原文中连续出现的一小段，不得改写。没有把握的引用不要写。"""


def estimate_tokens(text: str) -> int:
    """离线估算：中文约 1 字 1 token，英文按 4 字符 1 token。"""
    if not text:
        return 0
    chinese = len(re.findall(r"[一-鿿]", text))
    other = len(text) - chinese
    return max(1, int(chinese + other / 4))


def compute_cost(cfg: LLMConfig, usage_data: dict[str, Any]) -> float:
    prices = cfg.effective_prices()
    hit = int(usage_data.get("prompt_cache_hit_tokens") or 0)
    miss = int(usage_data.get("prompt_cache_miss_tokens") or 0)
    prompt = int(usage_data.get("prompt_tokens") or 0)
    if hit + miss < prompt:
        miss = max(0, prompt - hit)
    output = int(usage_data.get("completion_tokens") or 0)
    return round(
        (hit * prices["cache_hit"] + miss * prices["cache_miss"]
         + output * prices["output"]) / 1_000_000, 6)


def _empty_usage() -> dict[str, int]:
    return {
        "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0,
        "prompt_cache_hit_tokens": 0, "prompt_cache_miss_tokens": 0,
    }


def _normalized_usage(raw: dict[str, Any], prompt_text: str,
                      answer_text: str) -> dict[str, int]:
    data = _empty_usage()
    for key in data:
        try:
            data[key] = int(raw.get(key) or 0)
        except (TypeError, ValueError):
            data[key] = 0
    if data["prompt_tokens"] <= 0:
        data["prompt_tokens"] = estimate_tokens(prompt_text)
    if data["completion_tokens"] <= 0:
        data["completion_tokens"] = estimate_tokens(answer_text)
    if data["total_tokens"] <= 0:
        data["total_tokens"] = data["prompt_tokens"] + data["completion_tokens"]
    if (data["prompt_cache_hit_tokens"] + data["prompt_cache_miss_tokens"]
            < data["prompt_tokens"]):
        data["prompt_cache_miss_tokens"] = max(
            0, data["prompt_tokens"] - data["prompt_cache_hit_tokens"])
    return data


def _public_usage(cfg: LLMConfig, data_dir: str,
                  usage_data: dict[str, Any], cost: float) -> dict[str, Any]:
    item = dict(usage_data)
    item["cost_cny"] = round(float(cost), 6)
    item["cost_text"] = f"¥{cost:.4f}"
    item["prices"] = cfg.effective_prices()
    try:
        item["today_cost"] = usage.summary(data_dir, 1)["today_cost"]
    except (OSError, sqlite3.Error):
        item["today_cost"] = 0.0
    return item


def _config_error(cfg: LLMConfig, kind: str, message: str) -> dict[str, Any]:
    return {
        "ok": False, "error": message, "error_kind": kind,
        "question": "", "config": cfg.public(),
    }


def _parse_answer(raw: str) -> dict[str, Any]:
    text = (raw or "").strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    if fenced:
        text = fenced.group(1).strip()
    try:
        data = json.loads(text)
        if isinstance(data, dict) and isinstance(data.get("answer"), str):
            return data
    except (json.JSONDecodeError, TypeError, ValueError):
        pass
    return {"answer": text, "citations": [], "gaps": [],
            "_plain": True}


def _norm(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


def _bind_citations(result: RetrievalResult,
                    parsed: dict[str, Any]) -> tuple[list[dict], list[dict]]:
    by_ref = {p.ref: p for p in result.passages}
    citations: list[dict[str, Any]] = []
    seen: set[str] = set()
    raw = parsed.get("citations")
    if not isinstance(raw, list):
        raw = []
    for item in raw:
        if isinstance(item, str):
            ref, quote = item, ""
        elif isinstance(item, dict):
            ref = str(item.get("ref") or "").strip()
            quote = str(item.get("quote") or "").strip()
        else:
            continue
        if not ref or ref in seen:
            continue
        seen.add(ref)
        passage = by_ref.get(ref)
        if not passage:
            citations.append({"ref": ref, "quote": quote, "verified": False,
                              "reason": "引用了不存在的片段", "passage": None})
            continue
        verified = bool(quote and _norm(quote) in _norm(passage.text))
        citations.append({
            "ref": ref, "quote": quote, "verified": verified,
            "reason": "" if verified else "引文没有在原文片段中逐字找到",
            "passage": passage.to_dict(),
        })
    return citations, []


def _answer_gaps(parsed: dict[str, Any]) -> list[str]:
    gaps = parsed.get("gaps")
    if not isinstance(gaps, list):
        return []
    return [str(item).strip() for item in gaps
            if str(item).strip()][:6]


def _run_record(data_dir: str, kind: str, question: str, model: str,
                usage_data: dict[str, Any], cost: float, latency_ms: int,
                status: str = "ok", error_kind: str = "") -> None:
    usage.record(
        data_dir, kind=kind, question=question, model=model,
        usage=usage_data, cost_cny=cost, latency_ms=latency_ms,
        status=status, error_kind=error_kind)


def ask_question(data_dir: str, content_conn: sqlite3.Connection,
                 topics_conn: sqlite3.Connection, question: str,
                 cfg: LLMConfig | None = None) -> dict[str, Any]:
    question = " ".join((question or "").split())
    if cfg is None:
        ensure_template(data_dir)
        cfg = load_llm_config(data_dir)
    if not question:
        return _config_error(cfg, "empty", "请输入问题。")
    if len(question) > MAX_QUESTION_CHARS:
        return _config_error(
            cfg, "too_long",
            f"问题请控制在 {MAX_QUESTION_CHARS} 字以内。")
    if not cfg.key_configured:
        return _config_error(
            cfg, "missing_key",
            "还没有配置 API Key。请在本机 llm.toml 中填写 api_key，"
            "或设置 DEEPSEEK_API_KEY 环境变量。")

    if not _ASK_LOCK.acquire(blocking=False):
        return _config_error(cfg, "busy", "上一条问答还在处理中，请稍候。")
    try:
        today = usage.summary(data_dir, 1)
        if int(today["today_runs"]) >= cfg.max_questions_per_day:
            return _config_error(
                cfg, "quota",
                f"今天已达到 {cfg.max_questions_per_day} 次问答上限，"
                "请明天再试。")
        if cfg.daily_budget_cny > 0 and float(today["today_cost"]) >= cfg.daily_budget_cny:
            return _config_error(
                cfg, "budget",
                f"今天问答费用已达到 ¥{cfg.daily_budget_cny:.2f} 的预算上限，"
                "请明天再试或调整 llm.toml。")

        try:
            result = retrieve(content_conn, topics_conn, question,
                              max_chars=cfg.max_context_chars)
        except sqlite3.Error as exc:
            return _config_error(cfg, "retrieval_error",
                                 f"本地检索失败：{exc}")
        if not result.passages:
            return {
                "ok": False, "error": "知识库里没有检索到足够相关的原文片段。",
                "error_kind": "no_hits", "question": question,
                "config": cfg.public(), "suggestions": result.suggestions,
                "usage": usage.summary(data_dir),
            }

        prompt = build_user_prompt(question, result)
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ]
        try:
            response = client.chat(cfg, messages, json_mode=True)
        except client.ChatError as exc:
            _run_record(data_dir, "ask", question, cfg.model, _empty_usage(),
                        0.0, 0, "error", exc.kind)
            return {
                "ok": False, "error": exc.message, "error_kind": exc.kind,
                "question": question, "config": cfg.public(),
                "retrieval": result,
                "usage": usage.summary(data_dir),
            }
        except Exception as exc:  # 不让未知异常把网页请求带崩
            _run_record(data_dir, "ask", question, cfg.model, _empty_usage(),
                        0.0, 0, "error", "unknown")
            return {
                "ok": False, "error": f"调用模型时出现异常：{exc}",
                "error_kind": "unknown", "question": question,
                "config": cfg.public(), "retrieval": result,
                "usage": usage.summary(data_dir),
            }

        parsed = _parse_answer(response.content)
        answer = str(parsed.get("answer") or "").strip()
        usage_data = _normalized_usage(
            response.usage, SYSTEM_PROMPT + "\n" + prompt, answer)
        cost = compute_cost(cfg, usage_data)
        if not answer:
            # 接口已经返回并计费，即使回答不可用也要记入账本。
            _run_record(data_dir, "ask", question, response.model or cfg.model,
                        usage_data, cost, response.latency_ms, "error", "empty")
            return {
                "ok": False, "error": "模型没有返回可用的回答。",
                "error_kind": "empty", "question": question,
                "config": cfg.public(), "retrieval": result,
                "usage": usage.summary(data_dir),
            }
        citations, _ = _bind_citations(result, parsed)
        _run_record(data_dir, "ask", question, response.model or cfg.model,
                    usage_data, cost, response.latency_ms)

        return {
            "ok": True,
            "question": question,
            "answer": answer,
            "citations": citations,
            "unverified": [c for c in citations if not c["verified"]],
            "gaps": _answer_gaps(parsed),
            "retrieval": result,
            "usage": _public_usage(cfg, data_dir, usage_data, cost),
            "summary": usage.summary(data_dir),
            "config": cfg.public(),
            "model": response.model or cfg.model,
            "latency_ms": response.latency_ms,
            "plain": bool(parsed.get("_plain")),
        }
    finally:
        _ASK_LOCK.release()


def test_connection(data_dir: str,
                    cfg: LLMConfig | None = None) -> dict[str, Any]:
    if cfg is None:
        ensure_template(data_dir)
        cfg = load_llm_config(data_dir)
    if not cfg.key_configured:
        return {"ok": False, "error": "还没有配置 API Key。",
                "error_kind": "missing_key", "config": cfg.public()}
    try:
        response = client.test_connection(cfg)
    except client.ChatError as exc:
        _run_record(data_dir, "test", "连接测试", cfg.model, _empty_usage(),
                    0.0, 0, "error", exc.kind)
        return {"ok": False, "error": exc.message, "error_kind": exc.kind,
                "config": cfg.public()}
    usage_data = _normalized_usage(
        response.usage, "只回复两个字：可用。连接测试", response.content)
    cost = compute_cost(cfg, usage_data)
    _run_record(data_dir, "test", "连接测试", response.model or cfg.model,
                usage_data, cost, response.latency_ms)
    return {
        "ok": True, "message": "API Key 可用，模型连接正常。",
        "model": response.model or cfg.model,
        "latency_ms": response.latency_ms,
        "usage": _public_usage(cfg, data_dir, usage_data, cost),
        "config": cfg.public(),
    }
