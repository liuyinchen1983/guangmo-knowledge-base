# -*- coding: utf-8 -*-
"""兼容 OpenAI Chat Completions 的最小 HTTPS 客户端。

只使用标准库。禁止非 HTTPS 地址、禁止重定向、限制响应体大小；
错误信息只描述 HTTP 状态或网络原因，不包含 API Key。
"""
from __future__ import annotations

import json
import socket
import ssl
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any

from guangmo.qa.config import LLMConfig

MAX_RESPONSE_BYTES = 4 * 1024 * 1024


@dataclass
class ChatResult:
    content: str
    model: str
    finish_reason: str
    usage: dict[str, Any] = field(default_factory=dict)
    http_status: int = 200
    latency_ms: int = 0


class ChatError(RuntimeError):
    def __init__(self, kind: str, message: str, status: int | None = None):
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.status = status


def _normalize_usage(raw: Any) -> dict[str, Any]:
    usage = raw if isinstance(raw, dict) else {}
    prompt = int(usage.get("prompt_tokens") or 0)
    completion = int(usage.get("completion_tokens") or 0)
    total = int(usage.get("total_tokens") or (prompt + completion))
    hit = int(usage.get("prompt_cache_hit_tokens") or 0)
    miss = int(usage.get("prompt_cache_miss_tokens") or 0)
    details = usage.get("prompt_tokens_details")
    if isinstance(details, dict):
        cached = int(details.get("cached_tokens") or 0)
        if cached and not hit:
            hit = cached
    if not hit and not miss and prompt:
        miss = prompt
    if hit + miss < prompt and not (hit and miss):
        miss = max(0, prompt - hit)
    return {
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "total_tokens": total,
        "prompt_cache_hit_tokens": hit,
        "prompt_cache_miss_tokens": miss,
    }


def _error_kind(status: int) -> str:
    if status in (401, 403):
        return "invalid_key"
    if status == 402:
        return "no_balance"
    if status == 429:
        return "rate_limit"
    if status == 400:
        return "bad_request"
    if 500 <= status < 600:
        return "server_error"
    return "http_error"


def _error_message(status: int, body: bytes) -> str:
    detail = ""
    try:
        parsed = json.loads(body.decode("utf-8", "replace"))
        if isinstance(parsed, dict):
            error = parsed.get("error")
            if isinstance(error, dict):
                detail = str(error.get("message") or "")
            elif error:
                detail = str(error)
            if not detail:
                detail = str(parsed.get("message") or "")
    except (ValueError, json.JSONDecodeError):
        pass
    detail = " ".join(detail.split())[:240]
    labels = {
        "invalid_key": "API Key 无效或没有权限",
        "no_balance": "账户余额不足",
        "rate_limit": "请求过于频繁，请稍后再试",
        "bad_request": "请求参数被接口拒绝",
        "server_error": "模型服务暂时不可用",
        "http_error": "接口返回异常",
    }
    label = labels.get(_error_kind(status), "接口返回异常")
    if detail:
        return f"{label}（HTTP {status}）：{detail}"
    return f"{label}（HTTP {status}）"


def chat(cfg: LLMConfig, messages: list[dict[str, str]],
         *, json_mode: bool = True) -> ChatResult:
    if not cfg.api_key.strip():
        raise ChatError("missing_key", "还没有配置 API Key。")
    if not cfg.base_url.lower().startswith("https://"):
        raise ChatError("bad_config", "接口地址必须是 HTTPS。")

    payload = {
        "model": cfg.model,
        "messages": messages,
        "temperature": cfg.temperature,
        "max_tokens": cfg.max_output_tokens,
        "stream": False,
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        f"{cfg.base_url.rstrip('/')}/chat/completions",
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {cfg.api_key.strip()}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "GuangmoKB-Web/1.0",
        },
    )

    started = time.perf_counter()
    try:
        with urllib.request.build_opener(
            urllib.request.HTTPSHandler(context=ssl.create_default_context())
        ).open(request, timeout=cfg.timeout_seconds) as response:
            raw = response.read(MAX_RESPONSE_BYTES + 1)
            status = int(getattr(response, "status", 200))
    except urllib.error.HTTPError as exc:
        try:
            raw = exc.read(MAX_RESPONSE_BYTES)
        except OSError:
            raw = b""
        raise ChatError(_error_kind(exc.code), _error_message(exc.code, raw),
                        exc.code) from None
    except (socket.timeout, TimeoutError):
        raise ChatError("timeout", "请求超时，模型服务没有在限定时间内返回。") from None
    except urllib.error.URLError as exc:
        reason = getattr(exc, "reason", exc)
        if isinstance(reason, (socket.timeout, TimeoutError)):
            raise ChatError("timeout", "请求超时，请稍后再试。") from None
        raise ChatError("network", f"网络连接失败：{reason}") from None
    except OSError as exc:
        raise ChatError("network", f"网络连接失败：{exc}") from None

    latency_ms = max(1, int((time.perf_counter() - started) * 1000))
    if len(raw) > MAX_RESPONSE_BYTES:
        raise ChatError("too_large", "接口响应超过 4 MB，已拒绝处理。")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ChatError("bad_response", "接口返回的内容不是合法 JSON。") from None

    choices = data.get("choices") if isinstance(data, dict) else None
    if not isinstance(choices, list) or not choices:
        raise ChatError("empty", "接口没有返回回答内容。")
    first = choices[0] if isinstance(choices[0], dict) else {}
    message = first.get("message") if isinstance(first.get("message"), dict) else {}
    content = str(message.get("content") or "").strip()
    finish_reason = str(first.get("finish_reason") or "")
    if finish_reason == "length":
        raise ChatError("truncated", "回答达到输出上限被截断，请缩短问题后重试。")
    if not content:
        raise ChatError("empty", "接口返回了空回答。")

    return ChatResult(
        content=content,
        model=str(data.get("model") or cfg.model),
        finish_reason=finish_reason,
        usage=_normalize_usage(data.get("usage")),
        http_status=status,
        latency_ms=latency_ms,
    )


def test_connection(cfg: LLMConfig) -> ChatResult:
    return chat(cfg, [
        {"role": "system", "content": "只回复两个字：可用。"},
        {"role": "user", "content": "连接测试"},
    ], json_mode=False)
