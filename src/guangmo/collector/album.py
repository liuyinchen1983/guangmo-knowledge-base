# -*- coding: utf-8 -*-
"""公众号合集（appmsgalbum）发现：未登录可读的文章列表。

合集由作者维护，返回标题、链接和发布时间；本项目只把它当作「新文章发现」
入口，按起始日期过滤，正文仍由 weixin.py 单篇抓取。
"""
from __future__ import annotations

import html
import json
import time
import urllib.parse
from typing import Any, Callable

from guangmo.collector.weixin import (
    RateLimited, WeixinError, http_get, parse_album_entry_url, article_key_for,
)

ALBUM_URL = "https://mp.weixin.qq.com/mp/appmsgalbum"
DEFAULT_DELAY = 1.2


def _request(biz: str, album_id: str, *, reverse: bool = True,
             count: int = 20, begin_msgid: str = "",
             begin_itemidx: str = "") -> dict[str, Any]:
    params = {
        "action": "getalbum",
        "__biz": biz,
        "album_id": album_id,
        "f": "json",
        "count": str(max(1, min(20, count))),
    }
    if reverse:
        params["is_reverse"] = "1"
    if begin_msgid:
        params["begin_msgid"] = begin_msgid
        params["begin_itemidx"] = begin_itemidx or "1"
    url = ALBUM_URL + "?" + urllib.parse.urlencode(params)
    raw, ctype = http_get(url, timeout=30, retries=3)
    text = raw.decode("utf-8", errors="ignore")
    if "json" not in (ctype or "").lower() and not text.lstrip().startswith("{"):
        if "环境异常" in text or "验证" in text:
            raise RateLimited("合集接口需要验证")
        raise WeixinError("合集接口返回了非 JSON 内容")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise WeixinError(f"合集接口 JSON 解析失败：{exc}") from exc
    base = data.get("base_resp") or {}
    if int(base.get("ret", 0) or 0) != 0:
        raise WeixinError(f"合集接口返回错误：{base.get('errmsg') or base.get('ret')}")
    return data


def _entry_from_article(item: dict[str, Any]) -> dict[str, Any]:
    url = html.unescape(str(item.get("url") or "")).replace("&amp;", "&")
    parts = parse_album_entry_url(url)
    key = article_key_for(parts["biz"], parts["mid"], parts["idx"], url)
    return {
        "article_key": key,
        "title": html.unescape(str(item.get("title") or "")).strip(),
        "create_time": int(item.get("create_time") or 0),
        "url": url,
        "msgid": str(item.get("msgid") or parts["mid"]),
        "itemidx": str(item.get("itemidx") or parts["idx"] or "1"),
    }


def fetch_entries(biz: str, album_id: str, *, reverse: bool = True,
                  count: int = 20, max_pages: int = 30,
                  stop_before_ts: int | None = None,
                  delay: float = DEFAULT_DELAY,
                  log: Callable[[str], None] = lambda _m: None
                  ) -> list[dict[str, Any]]:
    """读取合集条目。

    reverse=True 时最新在前，配合 stop_before_ts 可在拉到起始日期后立即停止。
    """
    entries: list[dict[str, Any]] = []
    seen: set[str] = set()
    begin_msgid = ""
    begin_itemidx = ""
    for page in range(1, max_pages + 1):
        data = _request(biz, album_id, reverse=reverse, count=count,
                        begin_msgid=begin_msgid, begin_itemidx=begin_itemidx)
        resp = data.get("getalbum_resp") or {}
        articles = resp.get("article_list") or []
        if not articles:
            break
        oldest = None
        for item in articles:
            entry = _entry_from_article(item)
            if entry["article_key"] in seen:
                continue
            seen.add(entry["article_key"])
            entries.append(entry)
            if oldest is None or entry["create_time"] < oldest:
                oldest = entry["create_time"]
        log(f"  合集第 {page} 页：{len(articles)} 条（累计 {len(entries)}）")
        if oldest is not None and stop_before_ts and oldest < stop_before_ts:
            break
        if str(resp.get("continue_flag")) != "1":
            break
        last = articles[-1]
        begin_msgid = str(last.get("msgid") or "")
        begin_itemidx = str(last.get("itemidx") or "1")
        if not begin_msgid:
            break
        time.sleep(max(0.5, delay))
    return entries


def fetch_newest(biz: str, album_id: str, count: int = 20,
                 delay: float = DEFAULT_DELAY) -> list[dict[str, Any]]:
    """只读第一页（最新在前），用于手动「立即检查」等轻量检查。"""
    return fetch_entries(biz, album_id, reverse=True, count=count,
                         max_pages=1, delay=delay)


def fetch_all(biz: str, album_id: str, count: int = 10,
              delay: float = DEFAULT_DELAY,
              log: Callable[[str], None] = lambda _m: None
              ) -> list[dict[str, Any]]:
    """完整读取合集（用于首次建立发现索引或手动完整同步）。"""
    return fetch_entries(biz, album_id, reverse=False, count=count,
                         max_pages=200, delay=delay, log=log)
