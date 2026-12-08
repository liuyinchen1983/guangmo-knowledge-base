# -*- coding: utf-8 -*-
"""日期、文件名、摘要等通用文本处理。"""
from __future__ import annotations

import re
import time

_ILLEGAL = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def fmt_date(ts: int | None) -> str:
    if not ts:
        return ""
    return time.strftime("%Y-%m-%d", time.localtime(int(ts)))


def fmt_datetime(ts: int | None) -> str:
    if not ts:
        return ""
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(int(ts)))


def fmt_ts_text(value: str | None) -> str:
    """把数据库里的 'YYYY-MM-DD HH:MM:SS' 显示为 'YYYY-MM-DD HH:MM'。"""
    text = (value or "").strip()
    return text[:16] if len(text) >= 16 else text


def sanitize_filename(name: str, max_len: int = 80) -> str:
    name = _ILLEGAL.sub("_", (name or "").strip())
    name = re.sub(r"\s+", " ", name).strip(" .")
    if not name:
        name = "未命名"
    return name[:max_len]


def clip(text: str, limit: int = 120) -> str:
    text = re.sub(r"\s+", " ", (text or "")).strip()
    return text if len(text) <= limit else text[:limit].rstrip() + "…"


def reading_minutes(char_count: int) -> int:
    return max(1, round(int(char_count or 0) / 400))


def human_number(value: int | float) -> str:
    number = int(value or 0)
    if number >= 10000:
        return f"{number / 10000:.1f} 万"
    return f"{number:,}"


def pct(part: int, total: int) -> int:
    if not total:
        return 0
    return round(part * 100 / total)
