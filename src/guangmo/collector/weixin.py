# -*- coding: utf-8 -*-
"""公众号单篇文章：抓取 → 解析 → 正文/图片存档 → 内容库。

微信没有公开的公众号历史文章接口；本模块只负责单篇，发现新文章由
album.py 完成。正文、配图和原始 HTML 都会落盘，便于离线查阅。
"""
from __future__ import annotations

import hashlib
import html
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable

from guangmo.core.config import Config
from guangmo.storage.db import now
from guangmo.storage.repositories import ContentRepo

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36")
BASE_HEADERS = {
    "User-Agent": UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    "Referer": "https://mp.weixin.qq.com/",
}
RATE_MARKERS = (
    "环境异常",
    "完成验证",
    "安全验证",
    "请输入验证码",
    "访问过于频繁",
    "操作频繁",
)
BLOCK_MARKERS = (
    "请在微信客户端打开链接",
    "该内容已被发布者删除",
    "此内容因违规无法查看",
    "该公众号已迁移",
    "链接已过期",
)
MAX_IMAGES = 40
MAX_IMAGE_BYTES = 30 * 1024 * 1024
IMG_TOKEN = re.compile(r"^@@WXIMG:(\d+)@@$")


class WeixinError(RuntimeError):
    """公众号文章抓取/解析失败。"""


class RateLimited(WeixinError):
    """命中微信访问验证，需要退避后再试。"""


def normalize_url(raw: str) -> str:
    """只接受 mp.weixin.qq.com 的文章链接；其余返回空串。"""
    url = (raw or "").strip()
    if not url:
        return ""
    if url.startswith("//"):
        url = "https:" + url
    if not re.match(r"^https?://", url, re.I):
        if "mp.weixin.qq.com/" in url:
            url = "https://" + url.lstrip("/")
        else:
            return ""
    parsed = urllib.parse.urlparse(url)
    if parsed.netloc.lower() != "mp.weixin.qq.com":
        return ""
    if not parsed.path.startswith("/s"):
        return ""
    return url


def http_get(url: str, referer: str = "https://mp.weixin.qq.com/",
             timeout: int = 30, retries: int = 3) -> tuple[bytes, str]:
    last: Exception | None = None
    headers = dict(BASE_HEADERS)
    headers["Referer"] = referer
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read(), resp.headers.get("Content-Type", "")
        except urllib.error.HTTPError as exc:
            last = exc
            if exc.code in (403, 429):
                raise RateLimited(f"HTTP {exc.code}") from exc
        except Exception as exc:  # 网络/证书/超时统一重试
            last = exc
        if attempt + 1 < retries:
            time.sleep(2.0 * (attempt + 1))
    raise WeixinError(f"网络请求失败：{last}")


def _decode(raw: bytes) -> str:
    for encoding in ("utf-8", "gb18030"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="ignore")


def _check_page(page: str) -> None:
    if 'id="js_content"' in page:
        return
    for marker in RATE_MARKERS:
        if marker in page:
            raise RateLimited(marker)
    for marker in BLOCK_MARKERS:
        if marker in page:
            raise WeixinError(marker)
    title = re.search(r"<title[^>]*>(.*?)</title>", page, re.S | re.I)
    name = html.unescape(title.group(1)).strip() if title else ""
    if "verify" in page.lower() and len(page) < 20000:
        raise RateLimited("需要微信验证")
    raise WeixinError(f"页面不可用（{name or '未找到正文'}）")


def _find_container(page: str, marker: str = 'id="js_content"') -> str:
    index = page.find(marker)
    if index < 0:
        return ""
    start = page.rfind("<div", 0, index)
    depth = 0
    for match in re.finditer(r"<(/?)div\b[^>]*>", page[start:], re.I):
        depth += -1 if match.group(1) else 1
        if depth == 0:
            return page[start:start + match.end()]
    return page[start:]


def _meta(page: str, patterns: list[str]) -> str:
    for pattern in patterns:
        match = re.search(pattern, page, re.S | re.I)
        if match:
            return html.unescape(match.group(1)).strip()
    return ""


def parse_article_html(page: str, fallback_url: str = "") -> dict[str, Any]:
    """解析公众号文章页，返回标题、作者、正文段落、图片和链接。"""
    _check_page(page)
    title = _meta(page, [
        r"var msg_title\s*=\s*['\"](.*?)['\"]\.html\(",
        r"var msg_title\s*=\s*['\"](.*?)['\"]\s*;",
        r'<meta property="og:title" content="(.*?)"',
        r'<h1[^>]*id="activity-name"[^>]*>(.*?)</h1>',
    ])
    title = re.sub(r"\s+", " ", title).strip()
    account = _meta(page, [
        r'var nickname\s*=\s*htmlDecode\("(.*?)"\)',
        r"var nickname\s*=\s*['\"](.*?)['\"]",
    ])
    author = _meta(page, [r"var author\s*=\s*['\"](.*?)['\"]"])
    ct = _meta(page, [
        r"var ct\s*=\s*['\"](\d+)['\"]",
        r"var create_time\s*=\s*['\"](\d+)['\"]",
    ])
    biz = _meta(page, [
        r'var biz\s*=\s*""\s*\|\|\s*["\']([^"\']+)["\']',
        r'var biz\s*=\s*["\']([^"\']+)["\']',
    ])
    mid = _meta(page, [
        r'var mid\s*=\s*""\s*\|\|\s*["\']([^"\']+)["\']',
        r'var mid\s*=\s*["\']([^"\']+)["\']',
    ])
    idx = _meta(page, [
        r'var idx\s*=\s*""\s*\|\|\s*["\']([^"\']+)["\']',
        r'var idx\s*=\s*["\']([^"\']+)["\']',
    ])
    sn = _meta(page, [
        r'var sn\s*=\s*""\s*\|\|\s*["\']([^"\']+)["\']',
        r'var sn\s*=\s*["\']([^"\']+)["\']',
    ])
    cover = _meta(page, [r'var msg_cdn_url\s*=\s*["\'](.*?)["\']'])
    digest = _meta(page, [r'var msg_desc\s*=\s*htmlDecode\("(.*?)"\)'])

    body = _find_container(page)
    body = re.sub(r"<script\b.*?</script>", "", body, flags=re.S | re.I)
    body = re.sub(r"<style\b.*?</style>", "", body, flags=re.S | re.I)
    body = re.sub(r"<noscript\b.*?</noscript>", "", body, flags=re.S | re.I)

    links: list[dict[str, str]] = []
    seen_links: set[str] = set()
    for match in re.finditer(
            r'<a\b[^>]*href="([^"]*)"[^>]*>(.*?)</a>', body, re.S | re.I):
        href = html.unescape(match.group(1)).strip()
        if not href.lower().startswith(("http://", "https://")):
            continue
        if href in seen_links:
            continue
        seen_links.add(href)
        text = html.unescape(re.sub(r"<[^>]+>", "", match.group(2))).strip()
        links.append({"url": href, "text": text[:120]})
        if len(links) >= 50:
            break

    images: list[str] = []

    def replace_image(match: re.Match) -> str:
        tag = match.group(0)
        src = (re.search(r'data-src="([^"]+)"', tag)
               or re.search(r'src="([^"]+)"', tag))
        if not src:
            return "\n"
        url = html.unescape(src.group(1)).strip()
        if not url.startswith(("http://", "https://")):
            return "\n"
        images.append(url)
        return f"\n@@WXIMG:{len(images) - 1}@@\n"

    body = re.sub(r"<img\b[^>]*>", replace_image, body, flags=re.I)
    body = re.sub(r"<br\s*/?>", "\n", body, flags=re.I)
    body = re.sub(
        r"</(?:p|section|div|li|h[1-6]|blockquote|tr|table)\s*>", "\n",
        body, flags=re.I)
    body = re.sub(r"<[^>]+>", "", body)
    body = html.unescape(body)

    paragraphs: list[dict[str, Any]] = []
    for line in body.splitlines():
        line = (line.replace("​", "").replace("\xa0", " ")
                .replace("　", " ").strip())
        if not line:
            continue
        image_match = IMG_TOKEN.match(line)
        if image_match:
            paragraphs.append({"type": "image", "idx": int(image_match.group(1))})
        else:
            paragraphs.append({"type": "text", "text": line})

    text_content = "\n".join(
        item["text"] for item in paragraphs if item["type"] == "text")
    if len(text_content.strip()) < 10:
        raise WeixinError("正文为空或页面结构已变化")

    if not account:
        account = "未知公众号"
    if biz and mid and idx and sn:
        canonical = ("https://mp.weixin.qq.com/s?__biz=%s&mid=%s&idx=%s&sn=%s"
                     % (urllib.parse.quote(biz, safe=""), mid, idx, sn))
    else:
        canonical = fallback_url

    return {
        "title": title or "（无标题文章）",
        "account": account,
        "author": author,
        "ct": int(ct) if ct.isdigit() else None,
        "biz": biz,
        "mid": mid,
        "idx": idx,
        "sn": sn,
        "cover": cover,
        "digest": digest,
        "paragraphs": paragraphs,
        "images": images,
        "links": links,
        "text_content": text_content,
        "canonical_url": canonical,
        "page_html": page,
    }


def article_key_for(biz: str, mid: str, idx: str, fallback: str = "") -> str:
    if biz and mid and idx:
        tag = hashlib.md5(str(biz).encode("utf-8")).hexdigest()[:6]
        return f"wx{tag}_{mid}_{idx}"
    seed = fallback or f"{biz}-{mid}-{idx}"
    return "wx" + hashlib.md5(str(seed).encode("utf-8")).hexdigest()[:16]


def article_key(art: dict[str, Any], fallback_url: str) -> str:
    return article_key_for(art.get("biz") or "", art.get("mid") or "",
                           art.get("idx") or "",
                           art.get("sn") or fallback_url)


def _image_ext(url: str, content_type: str) -> str:
    fmt = urllib.parse.parse_qs(
        urllib.parse.urlparse(url).query).get("wx_fmt", [""])[0].lower()
    if fmt in ("jpeg", "jpg"):
        return "jpg"
    if fmt in ("png", "gif", "webp", "bmp"):
        return fmt
    ctype = (content_type or "").lower()
    for key, ext in (("png", "png"), ("jpeg", "jpg"), ("jpg", "jpg"),
                     ("gif", "gif"), ("webp", "webp")):
        if key in ctype:
            return ext
    return "jpg"


def _download_images(urls: list[str], dest_dir: str,
                     log: Callable[[str], None]) -> dict[str, str]:
    os.makedirs(dest_dir, exist_ok=True)
    mapping: dict[str, str] = {}
    unique: list[str] = []
    for url in urls:
        if url and url not in unique:
            unique.append(url)
    for index, url in enumerate(unique[:MAX_IMAGES], 1):
        try:
            raw, ctype = http_get(url, timeout=60, retries=2)
            if not (ctype or "").lower().startswith("image/") or len(raw) < 100:
                log(f"  跳过非图片资源：{url[:80]}")
                continue
            if len(raw) > MAX_IMAGE_BYTES:
                log(f"  图片过大，跳过：{url[:80]}")
                continue
            filename = f"img_{index:03d}.{_image_ext(url, ctype)}"
            with open(os.path.join(dest_dir, filename), "wb") as fh:
                fh.write(raw)
            mapping[url] = filename
        except Exception as exc:  # 单张图片失败不影响正文
            log(f"  图片下载失败：{url[:80]}（{exc}）")
    return mapping


def article_dir(cfg: Config, key: str) -> str:
    return os.path.join(cfg.weixin_raw_dir, "articles", key)


def _write_artifacts(cfg: Config, art: dict[str, Any], key: str,
                     blocks: list[dict[str, Any]]) -> tuple[str, str]:
    raw_dir = os.path.join(cfg.weixin_raw_dir, "raw")
    target_dir = article_dir(cfg, key)
    os.makedirs(raw_dir, exist_ok=True)
    os.makedirs(target_dir, exist_ok=True)

    raw_path = os.path.join(raw_dir, f"{key}.html")
    with open(raw_path, "w", encoding="utf-8") as fh:
        fh.write(art["page_html"])

    lines = [f"# {art['title']}", ""]
    lines.append(f"- 公众号：{art['account']}")
    if art.get("author"):
        lines.append(f"- 作者：{art['author']}")
    if art.get("ct"):
        lines.append("- 发布时间：" + time.strftime(
            "%Y-%m-%d %H:%M", time.localtime(art["ct"])))
    if art.get("canonical_url"):
        lines.append(f"- 原文链接：{art['canonical_url']}")
    lines += ["", "---", ""]

    for block in blocks:
        if block["kind"] == "text":
            lines += [block.get("text") or "", ""]
        else:
            filename = block.get("image_file")
            if filename:
                lines += [f"![]({filename})", ""]
            elif block.get("image_url"):
                lines += [f"![]({block['image_url']})", ""]

    markdown_path = os.path.join(target_dir, "article.md")
    with open(markdown_path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))
    return markdown_path, raw_path


def save_article(conn, cfg: Config, art: dict[str, Any], source_url: str,
                 force: bool = False,
                 log: Callable[[str], None] = lambda _m: None) -> str:
    """把解析结果写入内容库与 data/weixin/。返回 new/updated/unchanged。"""
    repo = ContentRepo(conn)
    key = article_key(art, source_url)
    text_paragraphs = [it["text"] for it in art["paragraphs"]
                       if it["type"] == "text"]
    text_content = "\n".join(text_paragraphs)
    text_hash = hashlib.sha256(text_content.encode("utf-8")).hexdigest()
    existing = repo.get_article_by_key(key)

    if existing and not force and existing["text_hash"] == text_hash:
        with conn:
            conn.execute(
                "UPDATE articles SET last_checked_at=?, updated_at=? WHERE id=?",
                (now(), now(), int(existing["id"])))
        return "unchanged"

    target_dir = article_dir(cfg, key)
    mapping = _download_images(art["images"], target_dir, log)

    blocks: list[dict[str, Any]] = []
    for item in art["paragraphs"]:
        if item["type"] == "text":
            blocks.append({"seq_no": len(blocks), "kind": "text",
                           "text": item["text"]})
            continue
        url = (art["images"][item["idx"]]
               if item["idx"] < len(art["images"]) else "")
        if not url:
            continue
        blocks.append({"seq_no": len(blocks), "kind": "image",
                       "image_url": url, "image_file": mapping.get(url)})

    markdown_path, raw_path = _write_artifacts(cfg, art, key, blocks)
    data = {
        "article_key": key,
        "biz": art.get("biz") or "",
        "mid": art.get("mid") or "",
        "idx": art.get("idx") or "",
        "sn": art.get("sn") or "",
        "title": art["title"],
        "account": art["account"],
        "author": art.get("author") or "",
        "digest": art.get("digest") or "",
        "pubdate": art.get("ct"),
        "source_url": art.get("canonical_url") or source_url,
        "cover_url": art.get("cover") or "",
        "text_content": text_content,
        "text_hash": text_hash,
        "char_count": sum(len(text) for text in text_paragraphs),
        "paragraph_count": len(text_paragraphs),
        "image_count": len(mapping),
        "raw_html_path": raw_path,
        "markdown_path": markdown_path,
        "first_collected_at": (existing["first_collected_at"]
                               if existing else now()),
        "last_checked_at": now(),
        "last_error": None,
    }
    with conn:
        article_id, created, old = repo.upsert_article(data)
        if old and old.get("text_hash") and old["text_hash"] != text_hash:
            repo.add_revision(article_id, old["text_hash"],
                              old.get("text_content") or "", "公众号文章更新")
        repo.replace_blocks(article_id, blocks)
    log(f"  {'新增' if created else '更新'}：{art['title']}"
        f"（{data['char_count']} 字，{data['image_count']} 图）")
    return "new" if created else "updated"


def fetch_article(url: str) -> dict[str, Any]:
    raw, _ctype = http_get(url)
    page = _decode(raw)
    return parse_article_html(page, fallback_url=url)


def parse_album_entry_url(url: str) -> dict[str, str]:
    """从合集条目链接里取出 biz/mid/idx/sn。"""
    parsed = urllib.parse.urlparse(html.unescape(url))
    query = urllib.parse.parse_qs(parsed.query)
    return {
        "biz": (query.get("__biz") or [""])[0],
        "mid": (query.get("mid") or [""])[0],
        "idx": (query.get("idx") or [""])[0],
        "sn": (query.get("sn") or [""])[0],
    }
