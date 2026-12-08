# -*- coding: utf-8 -*-
"""网页版的 HTML 模板。所有动态文本都经过转义。"""
from __future__ import annotations

import datetime
import html
import math
import re
from typing import Any
from urllib.parse import quote, urlencode

from guangmo.core.textutil import fmt_datetime, reading_minutes

SAFE_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
SEARCH_SUGGESTIONS = ["有用", "无用", "定价", "爱好", "生产力", "修行",
                      "道家", "幸福", "自由", "意义"]


def esc(value: Any) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def safe_url(value: Any) -> str:
    url = str(value or "").strip()
    return url if url.startswith(("https://", "http://")) else ""


def safe_color(value: Any, fallback: str = "#AE8A45") -> str:
    value = str(value or "").strip()
    return value if SAFE_HEX.match(value) else fallback


def fmt_date(ts: Any) -> str:
    try:
        return datetime.date.fromtimestamp(int(ts)).strftime("%Y-%m-%d")
    except (OverflowError, OSError, TypeError, ValueError):
        return ""


def day_of(ts: Any) -> str:
    try:
        return datetime.date.fromtimestamp(int(ts)).strftime("%d")
    except (OverflowError, OSError, TypeError, ValueError):
        return "—"


def month_of(ts: Any) -> str:
    try:
        return datetime.date.fromtimestamp(int(ts)).strftime("%Y.%m")
    except (OverflowError, OSError, TypeError, ValueError):
        return ""


def highlight(text: Any, keyword: str = "") -> str:
    source = "" if text is None else str(text)
    keyword = (keyword or "").strip()
    if not keyword:
        return esc(source)
    pattern = re.compile(re.escape(keyword), re.IGNORECASE)
    parts: list[str] = []
    pos = 0
    for match in pattern.finditer(source):
        parts.append(esc(source[pos:match.start()]))
        parts.append("<mark>%s</mark>" % esc(match.group(0)))
        pos = match.end()
    parts.append(esc(source[pos:]))
    return "".join(parts)


def clean_snippet(text: Any, limit: int = 140) -> str:
    value = re.sub(r"\s+", " ", str(text or "")).strip()
    return value if len(value) <= limit else value[:limit] + "…"


def _meta(parts: list[Any]) -> str:
    items = [esc(p) for p in parts if str(p or "").strip()]
    return '<span class="sep">·</span>'.join(items)


def _collection_options(collections: list[dict[str, Any]],
                        selected: str = "") -> str:
    items = []
    for item in collections:
        code = str(item.get("code") or "")
        mark = " selected" if code == selected else ""
        items.append(f'<option value="{esc(code)}"{mark}>'
                     f'{esc(item.get("name"))}</option>')
    return "".join(items)


def _nav_links(active: str, stats: dict[str, Any]) -> str:
    entries = [
        ("library", "/", "文稿库", f"{int(stats.get('articles') or 0)} 篇"),
        ("collections", "/collections", "管理文集", ""),
        ("search", "/search", "全文搜索", ""),
        ("topics", "/topics", "专题库", f"{int(stats.get('entities') or 0)} 词"),
        ("knowledge", "/knowledge", "知识图谱", ""),
        ("briefs", "/briefs", "简报", ""),
        ("reports", "/reports", "周报月报", ""),
        ("insights", "/insights", "研判", ""),
        ("forecast", "/forecast", "动向", ""),
        ("people", "/people", "关系图谱", ""),
        ("ask", "/ask", "问答", ""),
        ("avatar", "/avatar/", "数字人", ""),
        ("admin", "/admin", "采集管理", ""),
    ]
    links = []
    for key, href, label, count in entries:
        badge = f'<span class="nav-count">{esc(count)}</span>' if count else ""
        current = ' aria-current="page"' if key == active else ""
        links.append(
            f'<a class="nav-link{" is-active" if key == active else ""}" '
            f'href="{href}"{current}>'
            f'<span>{esc(label)}</span>{badge}</a>')
    return "".join(links)


def _shell(title: str, active: str, body: str, stats: dict[str, Any],
           query: str = "", body_class: str = "",
           head_extra: str = "", scripts: str = "") -> str:
    articles = int(stats.get("articles") or 0)
    chars = int(stats.get("chars") or 0)
    entities = int(stats.get("entities") or 0)
    mentions = int(stats.get("mentions") or 0)
    collections = int(stats.get("collections") or 0)
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="theme-color" content="#1d2321">
<meta name="color-scheme" content="light">
<title>{esc(title)} · 广莫知识库</title>
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="/static/app.css?v=8">
{head_extra}
</head>
<body class="{esc(body_class)}">
<div class="reading-progress" id="reading-progress" aria-hidden="true"></div>
<aside class="sidebar">
  <a class="brand" href="/">
    <span class="brand-mark">广</span>
    <span class="brand-copy"><strong>广莫知识库</strong><small>广莫曰 · 本地典藏</small></span>
  </a>
  <nav class="side-nav" aria-label="主导航">{_nav_links(active, stats)}</nav>
  <div class="side-foot">
    <span class="readonly-pill"><span class="dot"></span>本机存储</span>
    <p>{articles} 篇文稿 · {collections} 个文集<br>{chars:,} 字 · {entities} 个专题词</p>
    <p class="side-since">收录起点 2026-11-05</p>
  </div>
</aside>
<header class="mobile-head">
  <a class="brand" href="/">
    <span class="brand-mark">广</span>
    <span class="brand-copy"><strong>广莫知识库</strong><small>本地典藏</small></span>
  </a>
  <nav class="mobile-nav" aria-label="主导航">{_nav_links(active, stats)}</nav>
</header>
<main class="page">
  <div class="page-inner">
    <div class="topline">
      <form class="top-search" action="/search" method="get" role="search">
        <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7"></circle><path d="M20 20l-4.2-4.2"></path></svg>
        <input type="search" name="q" value="{esc(query)}" placeholder="在广莫曰的字里行间搜索…" aria-label="搜索全部文稿">
        <button type="submit">搜索</button>
      </form>
    </div>
    {body}
    <footer class="site-foot">
      <span>广莫知识库 · 本地网页版</span>
      <span>文稿与专题数据均保存在本机</span>
    </footer>
  </div>
</main>
<script src="/static/app.js?v=7" defer></script>
{scripts}
</body>
</html>"""


def _page_head(eyebrow: str, title: str, hint: str,
               extra: str = "") -> str:
    return f"""
<section class="page-head">
  <div>
    <p class="eyebrow">{esc(eyebrow)}</p>
    <h1>{esc(title)}</h1>
    <p class="hint">{esc(hint)}</p>
  </div>
  {extra}
</section>"""


def _stat_chips(stats: dict[str, Any]) -> str:
    latest = stats.get("latest")
    chips = [
        (f"{int(stats.get('articles') or 0)}", "篇文稿"),
        (f"{int(stats.get('chars') or 0):,}", "字"),
        (f"{int(stats.get('entities') or 0)}", "个专题词"),
        (fmt_date(latest) if latest else "—", "最近一篇"),
    ]
    body = "".join(
        f'<span class="stat"><b>{esc(value)}</b>{esc(label)}</span>'
        for value, label in chips)
    return f'<div class="stat-row">{body}</div>'


def _entry_card(article: dict[str, Any], keyword: str = "") -> str:
    chars = int(article.get("char_count") or 0)
    images = int(article.get("image_count") or 0)
    meta = _meta([f"{chars:,} 字", f"{reading_minutes(chars)} 分钟",
                  f"{images} 图"] if images else
                 [f"{chars:,} 字", f"{reading_minutes(chars)} 分钟"])
    snippet = clean_snippet(article.get("snippet"))
    snippet_html = (f'<p class="entry-snippet">{highlight(snippet, keyword)}</p>'
                    if snippet else "")
    collection = str(article.get("collection_name") or "")
    color = safe_color(article.get("collection_color"), "#8A8178")
    collection_html = (
        f'<span class="collection-badge" style="--collection:{color}">'
        f'{esc(collection)}</span>' if collection else "")
    article_id = int(article['id'])
    article_title = esc(article.get('title'))
    return f"""
<div class="entry-row">
  <a class="entry-card" href="/read/{article_id}">
    <div class="entry-date">
      <span class="entry-day">{esc(day_of(article.get('pubdate')))}</span>
      <span class="entry-month">{esc(month_of(article.get('pubdate')))}</span>
    </div>
    <div class="entry-body">
      <div class="entry-kicker">{collection_html}</div>
      <h2 class="entry-title">{highlight(article.get('title'), keyword)}</h2>
      {snippet_html}
      <p class="entry-meta">{meta}</p>
    </div>
    <span class="entry-arrow" aria-hidden="true">→</span>
  </a>
  <button class="entry-delete" type="button" data-delete-id="{article_id}"
          data-delete-title="{article_title}"
          aria-label="删除《{article_title}》" title="删除这篇文章">删</button>
</div>"""


def library_page(stats: dict[str, Any], months: list[dict[str, Any]],
                 articles: list[dict[str, Any]], total: int, page: int,
                 month: str | None, keyword: str, page_size: int,
                 collections: list[dict[str, Any]] | None = None,
                 collection: str | None = None) -> str:
    keyword = (keyword or "").strip()
    collections = collections or []
    collection = (collection or "").strip() or None
    pages = max(1, math.ceil(total / page_size)) if page_size else 1
    page = min(max(1, page), pages)

    def url_with(**changes: Any) -> str:
        params: dict[str, Any] = {}
        if month:
            params["month"] = month
        if collection:
            params["collection"] = collection
        if keyword:
            params["q"] = keyword
        if page > 1:
            params["page"] = page
        for key, value in changes.items():
            if value is None:
                params.pop(key, None)
            else:
                params[key] = value
        query = urlencode(params)
        return "/" + (f"?{query}" if query else "")

    chips = [
        f'<a class="filter-chip{" is-active" if not month else ""}" '
        f'href="{esc(url_with(month=None, page=None))}">全部 '
        f'<span>{int(stats.get("articles") or 0)}</span></a>']
    for item in months:
        code = str(item["month"])
        active = " is-active" if month == code else ""
        chips.append(
            f'<a class="filter-chip{active}" '
            f'href="{esc(url_with(month=code, page=None))}">'
            f'{esc(code)} <span>{int(item["n"])}</span></a>')

    collection_chips = [
        f'<a class="collection-chip{" is-active" if not collection else ""}" '
        f'href="{esc(url_with(collection=None, page=None))}">全部</a>']
    for item in collections:
        count = int(item.get("article_count") or 0)
        code = str(item["code"])
        active = " is-active" if collection == code else ""
        collection_chips.append(
            f'<a class="collection-chip{active}" '
            f'style="--collection:{safe_color(item.get("color"), "#8A8178")}" '
            f'href="{esc(url_with(collection=code, page=None))}">'
            f'{esc(item["name"])} <span>{count}</span></a>')

    cards = "".join(_entry_card(a, keyword) for a in articles)
    if not cards:
        if int(stats.get("articles") or 0) == 0:
            cards = """
<div class="empty-state">
  <p class="empty-title">书架还是空的</p>
  <p>打开<a href="/admin">采集管理</a>，点「立即检查」，从 2026-11-05 起收录广莫曰的文章。</p>
</div>"""
        else:
            cards = """
<div class="empty-state">
  <p class="empty-title">没有找到文稿</p>
  <p>换个标题关键词，或选择「全部」月份。</p>
</div>"""

    collection_name = next(
        (str(item["name"]) for item in collections
         if str(item.get("code")) == collection), "")
    count_text = f"共 {total} 篇"
    if collection_name:
        count_text = f"《{collection_name}》共 {total} 篇"
    if keyword:
        count_text += f" · 标题含「{keyword}」"
    if pages > 1:
        count_text += f" · 第 {page} / {pages} 页"

    pager = ""
    if pages > 1:
        previous = (f'<a class="pager-btn" href="{esc(url_with(page=page - 1))}">← 上一页</a>'
                    if page > 1 else '<span class="pager-btn is-disabled">← 上一页</span>')
        following = (f'<a class="pager-btn" href="{esc(url_with(page=page + 1))}">下一页 →</a>'
                     if page < pages else '<span class="pager-btn is-disabled">下一页 →</span>')
        pager = (f'<nav class="pager" aria-label="分页">{previous}'
                 f'<span class="pager-pos">{page} / {pages}</span>{following}</nav>')

    body = f"""
<section class="library-hero">
  <div class="hero-copy">
    <p class="eyebrow">GUANGMO ARCHIVE · 2026</p>
    <h1><span>广莫曰</span>文稿库</h1>
    <p class="hero-hint">从 2026 年 11 月 5 日开始，按日收录广莫道人的公众号文章。<br>本地留存正文、配图与原始页面，可随时检索回看。</p>
  </div>
  {_stat_chips(stats)}
</section>
<section class="collection-bar">
  <span class="collection-label">主题文集</span>
  <div class="collection-chips">{''.join(collection_chips)}</div>
  <a class="collection-manage" href="/collections">管理文集 →</a>
</section>
<section class="filter-bar">
  <div class="filter-chips">{''.join(chips)}</div>
  <form class="mini-form" action="/" method="get" role="search">
    {f'<input type="hidden" name="month" value="{esc(month)}">' if month else ''}
    {f'<input type="hidden" name="collection" value="{esc(collection)}">' if collection else ''}
    <input type="search" name="q" value="{esc(keyword)}" placeholder="按标题筛选…" aria-label="按标题筛选">
    <button type="submit">筛选</button>
    {f'<a class="mini-clear" href="{esc(url_with(q=None, page=None))}">清除</a>' if keyword else ''}
  </form>
</section>
<p class="list-count">{esc(count_text)}</p>
<div class="card-list">{cards}</div>
{pager}
"""
    return _shell("文稿库", "library", body, stats, query=keyword)


def collections_page(stats: dict[str, Any],
                     collections: list[dict[str, Any]],
                     articles: list[dict[str, Any]]) -> str:
    collections = collections or []
    articles = articles or []
    cards = []
    for item in collections:
        code = str(item.get("code") or "")
        custom = code.startswith("custom-")
        actions = ""
        if custom:
            actions = (
                '<div class="collection-card-actions">'
                f'<button class="mini-link" type="button" '
                f'data-collection-rename="{esc(code)}" '
                f'data-name="{esc(item.get("name"))}" '
                f'data-description="{esc(item.get("description"))}" '
                f'data-color="{safe_color(item.get("color"), "#8A8178")}">'
                '改名</button>'
                f'<button class="mini-link danger" type="button" '
                f'data-collection-delete="{esc(code)}" '
                f'data-name="{esc(item.get("name"))}">删除</button>'
                '</div>')
        cards.append(f"""
<article class="collection-manage-card"
         style="--collection:{safe_color(item.get("color"), "#8A8178")}">
  <div class="collection-manage-top">
    <span class="collection-badge">{esc(item.get("name"))}</span>
    <b>{int(item.get("article_count") or 0)} 篇</b>
  </div>
  <p>{esc(item.get("description") or "暂无说明")}</p>
  {actions}
</article>""")

    rows = []
    for article in articles:
        article_id = int(article["id"])
        title = str(article.get("title") or "未命名文稿")
        code = str(article.get("collection_code") or "")
        source = str(article.get("collection_source") or "")
        manual = source == "manual" and bool(code)
        selected = code if manual else ""
        name = str(article.get("collection_name") or "未归类")
        if manual:
            current_text = f"当前：{name}（人工）"
        elif code:
            confidence = float(article.get("collection_confidence") or 0)
            current_text = f"当前：{name}（自动 {confidence:.0%}）"
        else:
            current_text = "当前：未归类"
        auto_selected = " selected" if not selected else ""
        options = _collection_options(collections, selected)
        rows.append(f"""
<div class="manage-row" data-manage-row="{article_id}">
  <div class="manage-main">
    <a href="/read/{article_id}">{esc(title)}</a>
    <p>{esc(fmt_date(article.get("pubdate")))} ·
      <span data-collection-current>{esc(current_text)}</span></p>
  </div>
  <label class="manage-pick"><span>文集</span>
    <select data-collection-for="{article_id}"
            aria-label="设置《{esc(title)}》的文集">
      <option value="auto"{auto_selected}>自动识别</option>
      {options}
    </select>
  </label>
  <span class="manage-status" data-collection-status role="status"></span>
</div>""")
    rows_html = "".join(rows) or """
<div class="empty-state compact">
  <p class="empty-title">还没有文稿</p>
  <p>先在采集管理页收录文章，或粘贴正文补录。</p>
</div>"""

    body = f"""
<section class="page-head collections-head">
  <div>
    <p class="eyebrow">EDITORIAL DESK</p>
    <h1>管理文集</h1>
    <p class="hint">自动归类不准时，直接在下方为文章选择文集。人工选择会固定下来，
    之后的自动归类不会覆盖；选“自动识别”可恢复自动归类的当前结果。</p>
  </div>
  <a class="btn ghost" href="/">返回文稿库</a>
</section>

<section class="collection-manage-grid">{''.join(cards)}</section>

<section class="collection-toolbar">
  <p class="panel-note">自动识别会参考标题、正文关键词和专题词条。新建的自定义文集
  只用于人工归类，不参与自动识别；内置的六个文集不能改名或删除。</p>
  <button class="btn primary" type="button" data-collection-new>＋ 新建文集</button>
</section>

<section class="manage-panel">
  <div class="manage-panel-head">
    <h2>文稿归属</h2>
    <span>{len(articles)} 篇</span>
  </div>
  <div class="manage-list">{rows_html}</div>
</section>

<dialog class="collection-dialog" id="collection-dialog">
  <div class="collection-dialog-inner">
    <h2 id="collection-dialog-title">新建文集</h2>
    <p class="collection-dialog-note" id="collection-dialog-note" hidden></p>
    <div id="collection-dialog-fields">
      <label class="collection-dialog-field"><span>名称</span>
        <input id="collection-form-name" maxlength="30" placeholder="例如：论语">
      </label>
      <label class="collection-dialog-field"><span>说明（可选）</span>
        <input id="collection-form-description" maxlength="100"
               placeholder="一句话说明这个文集收录什么">
      </label>
      <label class="collection-dialog-field"><span>颜色</span>
        <input id="collection-form-color" type="color" value="#5F7A3D">
      </label>
    </div>
    <p class="collection-dialog-msg" id="collection-dialog-msg" role="status"></p>
    <div class="collection-dialog-actions">
      <button class="btn ghost" type="button"
              data-collection-dialog-cancel>取消</button>
      <button class="btn primary" type="button"
              id="collection-dialog-save">保存</button>
    </div>
  </div>
</dialog>
"""
    return _shell("管理文集", "collections", body, stats,
                  body_class="collections")


def _result_card(result: dict[str, Any], keyword: str) -> str:
    if result.get("kind") == "title":
        badge = '<span class="kind-badge">标题命中</span>'
    else:
        badge = '<span class="kind-badge article">文中命中</span>'
    meta = _meta([fmt_date(result.get("pubdate")),
                  f"{int(result.get('char_count') or 0):,} 字"])
    article_id = int(result["article_id"])
    href = f"/read/{article_id}?q={quote(keyword)}"
    seq = result.get("seq_no")
    if seq is not None:
        href += f"#p-{int(seq)}"
    excerpt = clean_snippet(result.get("excerpt"), 180)
    return f"""
<a class="result-card" href="{esc(href)}">
  <div class="result-top">{badge}<span class="result-date">{esc(fmt_date(result.get('pubdate')))}</span></div>
  <h2>{highlight(result.get('title'), keyword)}</h2>
  <p class="entry-meta">{meta}</p>
  <p class="result-excerpt">{highlight(excerpt, keyword)}</p>
</a>"""


def search_page(stats: dict[str, Any], keyword: str,
                results: list[dict[str, Any]]) -> str:
    keyword = (keyword or "").strip()
    if keyword:
        cards = "".join(_result_card(r, keyword) for r in results)
        if cards:
            result_body = (f'<p class="list-count">“{esc(keyword)}” 找到 '
                           f'{len(results)} 条结果</p>'
                           f'<div class="card-list">{cards}</div>')
        else:
            result_body = f"""
<div class="empty-state">
  <p class="empty-title">没有找到“{esc(keyword)}”</p>
  <p>试试更短的关键词，或换一个相近的说法。</p>
</div>"""
    else:
        suggestions = "".join(
            f'<a class="suggest-chip" href="/search?q={quote(word)}">{esc(word)}</a>'
            for word in SEARCH_SUGGESTIONS)
        result_body = f'<div class="suggest-row"><span>试试：</span>{suggestions}</div>'

    body = f"""
<section class="search-hero">
  <p class="eyebrow">SEARCH THE ARCHIVE</p>
  <h1>全文搜索</h1>
  <p class="hint">支持中文短词检索；结果会定位到具体段落，并高亮命中位置。</p>
  <form class="search-big" action="/search" method="get" role="search">
    <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7"></circle><path d="M20 20l-4.2-4.2"></path></svg>
    <input type="search" name="q" value="{esc(keyword)}" placeholder="输入关键词，如：有用、定价、爱好、修行…" aria-label="搜索关键词" data-autofocus>
    <button type="submit">搜索</button>
  </form>
</section>
{result_body}
"""
    return _shell("全文搜索", "search", body, stats, query=keyword,
                  body_class="searching")


def _action_buttons(article: dict[str, Any]) -> str:
    buttons: list[str] = []
    source = safe_url(article.get("source_url"))
    if source:
        buttons.append(
            f'<a class="btn primary" href="{esc(source)}" target="_blank" '
            f'rel="noopener noreferrer">查看公众号原文</a>')
    buttons.append(
        f'<button class="btn ghost" type="button" '
        f'data-copy-url="/text/{int(article["id"])}">复制全文</button>')
    buttons.append(
        '<button class="btn ghost" type="button" data-font-toggle '
        'title="切换正文字号">字号</button>')
    buttons.append(
        '<button class="btn ghost" type="button" data-collection-edit>'
        '改文集</button>')
    buttons.append(
        f'<button class="btn ghost danger" type="button" '
        f'data-delete-id="{int(article["id"])}" '
        f'data-delete-title="{esc(article.get("title"))}">删除文章</button>')
    return "".join(buttons)


def _facts(article: dict[str, Any], reader: dict[str, Any]) -> str:
    rows: list[tuple[str, str]] = [
        ("公众号", article.get("account") or "广莫曰"),
    ]
    collection = reader.get("collection") or {}
    if collection.get("name"):
        source = "人工" if collection.get("source") == "manual" else "自动"
        rows.append(("文集", f"{collection['name']}（{source}）"))
    else:
        rows.append(("文集", "未归类"))
    if article.get("author"):
        rows.append(("作者", str(article["author"])))
    rows += [
        ("发布", fmt_date(article.get("pubdate"))),
        ("入库", str(article.get("first_collected_at") or "")[:16]),
        ("字数", f"{int(article.get('char_count') or 0):,}"),
        ("段落", f"{int(article.get('paragraph_count') or 0):,}"),
        ("配图", f"{int(article.get('image_count') or 0):,}"),
    ]
    items = "".join(
        f'<div class="fact"{" data-fact-collection" if k == "文集" else ""}>'
        f'<dt>{esc(k)}</dt><dd>{esc(v)}</dd></div>'
        for k, v in rows if v)
    return f'<dl class="facts">{items}</dl>'


def _related_topics(topics: list[dict[str, Any]]) -> str:
    if not topics:
        return ""
    chips = "".join(
        f'<a class="topic-chip" style="--dim:{safe_color(t.get("color"))}" '
        f'href="/topics?entity={int(t["id"])}">'
        f'<i></i>{esc(t["name"])}<span>{int(t["mention_count"])}</span></a>'
        for t in topics)
    return f"""
<aside class="panel">
  <h3>涉及专题</h3>
  <div class="topic-chips">{chips}</div>
</aside>"""


def _prev_next(reader: dict[str, Any]) -> str:
    older = reader.get("older")
    newer = reader.get("newer")
    if not older and not newer:
        return ""
    left = (f'<a class="neighbor" href="/read/{int(older["id"])}">'
            f'<span class="neighbor-label">← 上一篇</span>'
            f'<span class="neighbor-title">{esc(older["title"])}</span></a>'
            if older else '<span class="neighbor is-empty"></span>')
    right = (f'<a class="neighbor right" href="/read/{int(newer["id"])}">'
             f'<span class="neighbor-label">下一篇 →</span>'
             f'<span class="neighbor-title">{esc(newer["title"])}</span></a>'
             if newer else '<span class="neighbor is-empty"></span>')
    return f'<nav class="neighbor-nav" aria-label="相邻文稿">{left}{right}</nav>'


def reader_page(stats: dict[str, Any], reader: dict[str, Any],
                keyword: str = "",
                collections: list[dict[str, Any]] | None = None) -> str:
    article = reader["article"]
    title = str(article.get("title") or "未命名文稿")
    chars = int(article.get("char_count") or 0)
    date = fmt_date(article.get("pubdate"))
    meta = _meta([date, f"{chars:,} 字", f"{reading_minutes(chars)} 分钟"])
    collections = collections or []
    collection = reader.get("collection") or {}
    selected_code = str(collection.get("code") or "")
    selected = (selected_code if collection.get("source") == "manual"
                else "auto")
    collection_options = _collection_options(collections, selected)
    collection_badge = ""
    if collection.get("name"):
        collection_badge = (
            f'<a class="collection-badge" data-collection-badge '
            f'style="--collection:{safe_color(collection.get("color"), "#8A8178")}" '
            f'href="/?collection={quote(str(collection.get("code") or ""))}">'
            f'{esc(collection["name"])}</a>')
    else:
        collection_badge = (
            '<span class="collection-badge" data-collection-badge>未归类</span>')

    blocks = []
    for block in reader.get("blocks") or []:
        if block.get("type") == "image":
            blocks.append(
                '<figure class="article-figure">'
                f'<img src="{esc(block["src"])}" alt="文章配图" loading="lazy" '
                'referrerpolicy="no-referrer"></figure>')
        else:
            seq = block.get("seq")
            anchor = f' id="p-{int(seq)}"' if seq is not None else ""
            blocks.append(
                f'<p class="article-p"{anchor}>'
                f'{highlight(block.get("text"), keyword)}</p>')
    if not blocks:
        blocks.append('<p class="article-p muted">这篇文稿暂时没有正文内容。</p>')
    prose = f'<article class="prose article">{"".join(blocks)}</article>'

    body = f"""
<div class="reader-top">
  <a class="back-link" href="/">← 返回文稿库</a>
  <span class="reader-position">{esc(date)}</span>
</div>
<div class="reader-grid">
  <div class="reader-main">
    <header class="reader-head">
      <div class="reader-badges"><span class="kind-badge article">广莫曰</span>{collection_badge}</div>
      <div class="collection-editor" data-collection-editor
           data-article-id="{int(article['id'])}" hidden>
        <label class="collection-editor-label"><span>归属文集</span>
          <select data-collection-select aria-label="选择这篇文章的文集">
            <option value="auto">自动识别</option>
            {collection_options}
          </select>
        </label>
        <button class="btn primary small" type="button" data-collection-save>保存</button>
        <button class="btn ghost small" type="button" data-collection-cancel>取消</button>
        <span class="collection-editor-msg" data-collection-msg role="status"></span>
      </div>
      <h1>{highlight(title, keyword)}</h1>
      <p class="reader-meta">{meta}</p>
      <div class="reader-actions">{_action_buttons(article)}</div>
    </header>
    {prose}
    {_prev_next(reader)}
  </div>
  <aside class="reader-side">
    <section class="panel">
      <h3>文稿信息</h3>
      {_facts(article, reader)}
    </section>
    {_related_topics(reader.get("topics") or [])}
    <section class="panel quiet">
      <h3>检索提示</h3>
      <p class="panel-note">正文里的关键词来自搜索页；点击专题词可查看它在全部文章中的出现位置。</p>
    </section>
  </aside>
</div>
"""
    return _shell(title, "library", body, stats, query=keyword,
                  body_class="reading")


def _dimension_pill(color: str, label: str) -> str:
    return (f'<span class="dim-pill" style="--dim:{safe_color(color)}">'
            f'<i></i>{esc(label)}</span>')


def topics_page(stats: dict[str, Any], overview: dict[str, Any]) -> str:
    head = _page_head(
        "TOPICS", "专题库",
        "按六个维度自动汇集人物、场域、概念、方法与事件；点击引文可回到原文段落",
        '<a class="btn primary" href="/insights">看专题研判 →</a>')

    if not overview.get("ready"):
        body = head + """
<div class="empty-state">
  <p class="empty-title">专题库还没有生成</p>
  <p>先到<a href="/admin">采集管理</a>收录文章，再点「重建专题」。</p>
</div>"""
        return _shell("专题库", "topics", body, stats)

    dimensions = overview["dimensions"]
    entities = overview["entities"]
    selected_id = overview.get("selected_id")
    dimension = overview.get("dimension")
    entity = overview.get("entity")
    mentions = overview.get("mentions") or []
    total_mentions = int(overview.get("total_mentions") or 0)

    dim_links = [(
        f'<a class="dim-item{" is-active" if not dimension else ""}" href="/topics">'
        f'<span class="dim-glyph all">全</span><span class="dim-name">全部维度</span>'
        f'<span class="count">{total_mentions}</span></a>')]
    for dim in dimensions:
        code = dim["code"]
        active = " is-active" if dimension == code else ""
        color = safe_color(dim.get("color"))
        dim_links.append(
            f'<a class="dim-item{active}" style="--dim:{color};--dim-soft:{color}22" '
            f'href="/topics?dim={quote(code)}">'
            f'<span class="dim-glyph">{esc(dim.get("glyph") or "·")}</span>'
            f'<span class="dim-name">{esc(dim.get("name"))}</span>'
            f'<span class="count">{int(dim.get("mention_count") or 0)}</span></a>')

    entity_links = []
    for item in entities:
        active = " is-active" if int(item["id"]) == selected_id else ""
        href = f'/topics?entity={int(item["id"])}'
        if dimension:
            href += f'&dim={quote(dimension)}'
        color = safe_color(item.get("dimension_color"), "#AE8A45")
        entity_links.append(
            f'<a class="entity-item{active}" style="--dim:{color}" href="{esc(href)}">'
            f'<span class="entity-name">{esc(item.get("name"))}</span>'
            f'<span class="count">{int(item.get("mention_count") or 0)}</span></a>')
    if not entity_links:
        entity_links.append('<p class="panel-empty">这个维度下还没有专题词。</p>')

    if entity:
        color = safe_color(entity.get("dimension_color"), "#AE8A45")
        mention_cards = []
        for mention in mentions:
            article_id = int(mention["article_id"])
            alias = str(mention.get("alias") or "")
            seq = mention.get("seq_no")
            href = f"/read/{article_id}?q={quote(alias)}"
            if seq is not None:
                href += f"#p-{int(seq)}"
            where = (f"《{esc(mention.get('article_title') or '已移除')}》"
                     f'<span class="sep">·</span>{esc(fmt_date(mention.get("pubdate")))}')
            if article_id:
                card = f"""
<a class="mention-card" href="{esc(href)}">
  <blockquote>{highlight(mention.get("quote"), alias)}</blockquote>
  <div class="mention-meta">{where}<span class="sep">·</span>命中“{esc(alias)}”</div>
</a>"""
            else:
                card = f"""
<div class="mention-card is-disabled">
  <blockquote>{highlight(mention.get("quote"), alias)}</blockquote>
  <div class="mention-meta">（文稿已移除）<span class="sep">·</span>命中“{esc(alias)}”</div>
</div>"""
            mention_cards.append(card)

        if not mention_cards:
            mention_cards.append('<p class="panel-empty">暂时没有可显示的引文。</p>')

        detail = f"""
<section class="detail-panel">
  <header class="detail-head">
    {_dimension_pill(color, entity.get("dimension_name") or "")}
    <h2>{esc(entity.get("name"))}</h2>
    <p class="detail-summary">{esc(entity.get("summary") or "暂无说明")}</p>
    <p class="detail-count">{int(entity.get("mention_count") or 0)} 条提及 · {int(entity.get("article_count") or 0)} 篇文稿</p>
  </header>
  <div class="mention-list">{''.join(mention_cards)}</div>
</section>"""
    else:
        detail = '<section class="detail-panel"><p class="panel-empty">请选择一个专题词。</p></section>'

    dim_title = "全部维度" if not dimension else next(
        (d["name"] for d in dimensions if d["code"] == dimension), "专题")
    body = head + f"""
<div class="topics-layout">
  <aside class="dim-panel" aria-label="专题维度">
    <p class="panel-label">六个维度</p>
    {''.join(dim_links)}
  </aside>
  <section class="entity-panel" aria-label="专题词">
    <p class="panel-label">{esc(dim_title)}<span>{len(entities)} 个词</span></p>
    <div class="entity-list">{''.join(entity_links)}</div>
  </section>
  {detail}
</div>
"""
    return _shell("专题库", "topics", body, stats)


def _confidence_class(value: str) -> str:
    return {"高": "high", "中高": "mid-high", "中": "mid",
            "低": "low"}.get(str(value or "").strip(), "mid")


def _insight_article_link(title: str,
                          by_title: dict[str, dict[str, Any]]) -> str:
    found = by_title.get(str(title or ""))
    if found:
        return (f'<a href="/read/{int(found["id"])}">'
                f'《{esc(title)}》</a>')
    return f'《{esc(title)}》'


def _ai_text(text: str) -> str:
    paragraphs = [part.strip() for part in
                  re.split(r"\n\s*\n|\n", str(text or "")) if part.strip()]
    return "".join(f"<p>{esc(part)}</p>" for part in paragraphs)


def insight_ai_block(card: dict[str, Any],
                     error: dict[str, Any] | None = None) -> str:
    ai = card.get("ai") or {}
    configured = bool(ai.get("configured"))
    cache = ai.get("cache") or {}
    card_id = esc(card.get("id"))
    error_html = ""
    if error:
        error_html = (f'<p class="insight-ai-error">'
                      f'{esc(error.get("error") or "生成失败")}</p>')
    if not configured:
        path = ai.get("config_path") or "数据目录\\llm.toml"
        return f"""
<div class="insight-ai">
  <div class="insight-ai-head"><p class="mini-label">AI 深度研判</p></div>
  <p class="insight-ai-hint">还没有配置 API Key。编辑
    <code>{esc(path)}</code>，填入 <code>api_key</code> 后刷新页面，
    就可以让模型只根据这张卡的证据写一段深化研判。</p>
  {error_html}
</div>"""
    if cache:
        stale = ""
        if cache.get("stale"):
            stale = ('<p class="insight-ai-stale">语料已经变化；这份研判基于'
                     '旧语料，建议重新生成。</p>')
        try:
            cost = f'¥{float(cache.get("cost") or 0):.4f}'
        except (TypeError, ValueError):
            cost = "¥0.0000"
        meta = " · ".join(part for part in (
            str(cache.get("model") or ""),
            str(cache.get("generated_at") or ""),
            cost,
        ) if part)
        return f"""
<div class="insight-ai is-ready">
  <div class="insight-ai-head">
    <p class="mini-label">AI 深度研判</p>
    <span class="insight-ai-meta">{esc(meta)}</span>
  </div>
  {stale}
  {error_html}
  <div class="insight-ai-text">{_ai_text(cache.get("text"))}</div>
  <form class="insight-ai-form" method="post"
        action="/insight/card/{card_id}/ai">
    <button class="btn ghost" type="submit">重新生成</button>
  </form>
</div>"""
    return f"""
<div class="insight-ai">
  <div class="insight-ai-head"><p class="mini-label">AI 深度研判</p></div>
  {error_html}
  <p class="insight-ai-hint">把这张卡的命题、原文证据、推理链和边界发给模型，
    只生成一段 500–800 字的阶段性深化，不发送全库正文。按现有问答账本计费。</p>
  <form class="insight-ai-form" method="post"
        action="/insight/card/{card_id}/ai">
    <button class="btn primary" type="submit">生成 AI 研判</button>
  </form>
</div>"""


def _insight_card(card: dict[str, Any],
                  by_title: dict[str, dict[str, Any]],
                  ai_error: dict[str, Any] | None = None) -> str:
    evidence = []
    for item in card.get("evidence") or []:
        evidence.append(f"""
<figure class="insight-quote">
  <blockquote>{esc(item.get("quote"))}</blockquote>
  <figcaption>{_insight_article_link(item.get("article_title"), by_title)}
    <span>{esc(item.get("note"))}</span></figcaption>
</figure>""")
    reasoning = "".join(
        f"<li>{esc(step)}</li>" for step in card.get("reasoning") or [])
    implications = "".join(
        f"<li>{esc(item)}</li>" for item in card.get("implications") or [])
    risks = "".join(
        f"<li>{esc(item)}</li>" for item in card.get("risks") or [])
    review = ""
    if card.get("new_links"):
        links = "".join(
            f'<li><a href="/read/{int(link["article_id"])}">'
            f'《{esc(link["article_title"])}》</a>'
            f'<span>命中 {esc("、".join(link["matched"]))}</span></li>'
            for link in card["new_links"])
        review = f"""
<div class="insight-review">
  <p class="mini-label">本期新文章涉及本卡 · 待复核</p>
  <ul>{links}</ul>
</div>"""
    return f"""
<article class="insight-card" id="card-{esc(card.get('id'))}">
  <header class="insight-card-head">
    <div>
      <p class="insight-kicker">{esc(card.get("kicker"))}</p>
      <h3>{esc(card.get("title"))}</h3>
    </div>
    <span class="confidence {_confidence_class(card.get("confidence"))}">
      置信度 {esc(card.get("confidence"))}
    </span>
  </header>
  <p class="insight-thesis">{esc(card.get("thesis"))}</p>
  <div class="insight-columns">
    <div class="insight-evidence">
      <p class="mini-label">原文证据 · {int(card.get("coverage") or 0)} 篇</p>
      {''.join(evidence)}
    </div>
    <div class="insight-reason">
      <p class="mini-label">推理链</p>
      <ol>{reasoning}</ol>
    </div>
  </div>
  <div class="insight-takeaways">
    <div>
      <p class="mini-label">这意味着</p>
      <ul class="takeaway-list">{implications}</ul>
    </div>
    <div class="is-risk">
      <p class="mini-label">边界与反例</p>
      <ul class="takeaway-list">{risks}</ul>
    </div>
  </div>
  {review}
  {insight_ai_block(card, ai_error)}
</article>"""


def insights_page(stats: dict[str, Any], view: dict[str, Any],
                  ai_error: dict[str, Any] | None = None) -> str:
    if not view.get("ready"):
        body = _page_head(
            "RESEARCH", "专题研判",
            "把词条提及整理成可追溯的判断，而不是继续堆砌碎片") + """
<div class="empty-state">
  <p class="empty-title">研判还没有生成</p>
  <p>先到<a href="/admin">采集管理</a>完成采集与专题重建，
     再点「更新研判」。</p>
</div>"""
        return _shell("专题研判", "insights", body, stats)

    core = view["core"]
    data = view.get("data") or {}
    articles = view.get("articles") or []
    by_title = {str(a["title"]): a for a in articles}
    latest = view.get("latest_report") or {}
    new_articles = view.get("new_articles") or []
    claims = view.get("new_claims") or []
    totals = data.get("totals") or {}
    dimensions = data.get("dimensions") or []
    top_entities = data.get("top_entities") or []
    profiles = data.get("profiles") or {}
    total_mentions = sum(int(d.get("mention_count") or 0)
                         for d in dimensions) or 1
    generated = str(latest.get("generated_at") or "尚未生成")
    report_path = str(latest.get("report_path") or "")

    summary = "".join(f"<p>{esc(p)}</p>" for p in core.get("summary") or [])
    timeline = "".join(f"""
<a class="timeline-item" href="/read/{int(by_title[step['title']]['id'])}">
  <span class="timeline-date">{esc(step.get("date"))}</span>
  <span class="timeline-role">{esc(step.get("role"))}</span>
  <strong>{esc(step.get("title"))}</strong>
  <span class="timeline-note">{esc(step.get("note"))}</span>
</a>""" for step in view.get("timeline") or [] if step.get("title") in by_title)

    if new_articles:
        new_cards = []
        for article in new_articles:
            article_claims = [c for c in claims
                              if int(c["article_id"]) == int(article["id"])]
            claim_html = "".join(
                f'<li><a href="/read/{int(article["id"])}#p-{int(c["seq_no"])}">'
                f'{esc(c.get("quote"))}</a></li>' for c in article_claims)
            claim_block = (f'<p class="mini-label">自动摘出的判断句</p>'
                           f'<ul class="claim-list">{claim_html}</ul>'
                           if claim_html else
                           '<p class="insight-empty-line">这篇文章没有命中判断词，'
                           '请直接阅读原文。</p>')
            new_cards.append(f"""
<article class="new-article">
  <p class="new-date">{esc(fmt_date(article.get("pubdate")))}</p>
  <h3><a href="/read/{int(article["id"])}">{esc(article.get("title"))}</a></h3>
  {claim_block}
</article>""")
        review_names = {
            card["title"] for card in view.get("cards") or []
            if card.get("needs_review")}
        review_note = (f'涉及 {len(review_names)} 张研判卡，已在下方标记待复核。'
                       if review_names else
                       '暂未匹配到研判卡的核心词条，请人工判断。')
        new_block = f"""
<section class="insight-section" id="new">
  <header class="section-head">
    <div><p class="eyebrow">WHAT'S NEW</p><h2>本期新纳入</h2></div>
    <p class="section-note">{len(new_articles)} 篇新增或改动 · {esc(review_note)}</p>
  </header>
  <div class="new-grid">{''.join(new_cards)}</div>
</section>"""
    else:
        new_block = """
<section class="insight-section" id="new">
  <header class="section-head">
    <div><p class="eyebrow">WHAT'S NEW</p><h2>本期新纳入</h2></div>
  </header>
  <p class="insight-empty-line">上次生成研判后没有新增或改动的文稿。下一次采集到新文章时，
  这里会自动列出原文和判断句，并提示相关研判卡复核。</p>
</section>"""

    cards = "".join(
        _insight_card(
            card, by_title,
            ai_error if ai_error and str(ai_error.get("card_id")) ==
            str(card.get("id")) else None)
        for card in view.get("cards") or [])

    dim_bars = []
    for dim in dimensions:
        count = int(dim.get("mention_count") or 0)
        width = max(2.0, count / total_mentions * 100) if count else 0
        dim_bars.append(f"""
<a class="dim-bar-row" href="/topics?dim={quote(str(dim.get('code')))}">
  <span class="dim-bar-name"><i style="--dim:{safe_color(dim.get('color'))}"></i>{esc(dim.get("name"))}</span>
  <span class="dim-bar-track"><span class="dim-bar-fill" style="width:{width:.1f}%;--dim:{safe_color(dim.get('color'))}"></span></span>
  <span class="dim-bar-count">{count} 次 · {int(dim.get("article_count") or 0)} 篇</span>
</a>""")

    entity_chips = "".join(
        f'<a class="insight-entity" style="--dim:{safe_color(e.get("color"))}" '
        f'href="/topics?entity={int(e["id"])}">{esc(e.get("name"))}'
        f'<span>{int(e.get("mention_count") or 0)}</span></a>'
        for e in top_entities)

    profile_rows = []
    for article in articles:
        names = profiles.get(int(article["id"]), [])
        chips = "".join(
            f'<span class="profile-chip" style="--dim:{safe_color(p.get("color"))}">'
            f'{esc(p.get("name"))}<i>{int(p.get("n") or 0)}</i></span>'
            for p in names)
        profile_rows.append(f"""
<div class="profile-row">
  <a class="profile-title" href="/read/{int(article["id"])}">{esc(article.get("title"))}</a>
  <div class="profile-chips">{chips or '<span class="insight-empty-line">暂无专题提及</span>'}</div>
</div>""")

    signals = "".join(f"<li>{esc(item)}</li>"
                      for item in view.get("signals") or [])

    body = f"""
<section class="insight-hero">
  <div class="insight-hero-copy">
    <p class="eyebrow">RESEARCH NOTE · 专题研判</p>
    <h1>{esc(core.get("title"))}</h1>
    <p class="insight-oneliner">{esc(core.get("one_liner"))}</p>
    <div class="core-summary">{summary}</div>
    <div class="core-meta">
      <span>置信度 <b>{esc(core.get("confidence"))}</b></span>
      <span>{len(articles)} 篇文稿</span>
      <span>{int(data.get("chars") or 0):,} 字</span>
      <span>{int(totals.get("entities") or 0)} 个专题词</span>
    </div>
    <p class="core-basis"><strong>依据：</strong>{esc(core.get("basis"))}</p>
  </div>
  <aside class="insight-method">
    <p class="mini-label">这份研判怎么来的</p>
    <ol>
      <li>词表扫描段落，保留提及与上下文引文。</li>
      <li>把证据、推理、行动含义和边界写成研判卡。</li>
      <li>新文章自动进入本期观察区，并提示相关卡复核。</li>
    </ol>
    <div class="method-status">
      <span>报告生成</span>
      <b>{esc(generated)}</b>
      <span>自动更新</span>
      <b>采集成功后重建</b>
    </div>
    <a class="method-link" href="/admin">去采集管理 →</a>
  </aside>
</section>

<section class="insight-section">
  <header class="section-head">
    <div><p class="eyebrow">THE ARC</p><h2>三期脉络</h2></div>
    <p class="section-note">首轮三篇不是三个碎片，是后续判断的起点。</p>
  </header>
  <div class="timeline">{timeline}</div>
</section>

{new_block}

<section class="insight-section">
  <header class="section-head">
    <div><p class="eyebrow">JUDGEMENT CARDS</p><h2>四张研判卡</h2></div>
    <p class="section-note">每张卡都给出命题、原文证据、推理链、行动含义与边界。</p>
  </header>
  <div class="insight-cards">{cards}</div>
</section>

<section class="insight-section">
  <header class="section-head">
    <div><p class="eyebrow">EVIDENCE BASE</p><h2>数据观察</h2></div>
    <p class="section-note">统计只说明作者把笔墨花在哪里，不替代判断。</p>
  </header>
  <div class="evidence-grid">
    <div class="evidence-panel">
      <p class="mini-label">六维分布</p>
      <div class="dim-bars">{''.join(dim_bars)}</div>
    </div>
    <div class="evidence-panel">
      <p class="mini-label">高频词条</p>
      <div class="insight-entities">{entity_chips or '<p class="insight-empty-line">暂无提及。</p>'}</div>
      <p class="mini-label profile-label">各篇专题画像</p>
      <div class="profile-list">{''.join(profile_rows)}</div>
    </div>
  </div>
</section>

<section class="insight-section insight-signals">
  <div class="signal-copy">
    <p class="eyebrow">NEXT SIGNALS</p>
    <h2>下一步看什么</h2>
    <p>研判不是一次性结论。以下信号一旦出现，应优先复核对应卡片，而不是让旧结论自动续期。</p>
  </div>
  <ul>{signals}</ul>
</section>

<p class="insight-foot">报告文件：{esc(report_path or "尚未写入")}<br>
  自动统计可复现；研判卡是阶段性判断，新增文章后会标记复核。</p>
"""
    return _shell("专题研判", "insights", body, stats, body_class="insights")


# ---------- 文章简报 ----------
def _brief_short_name(name: Any) -> str:
    text = str(name or "")
    return text.split("：")[0].split(":", 1)[0]


def _brief_word_chip(entity: dict[str, Any]) -> str:
    flag = ""
    if entity.get("first_seen"):
        flag = '<em class="brief-flag is-first">首次</em>'
    elif entity.get("rare"):
        flag = '<em class="brief-flag">罕见</em>'
    return (f'<span class="brief-word" '
            f'style="--dim:{safe_color(entity.get("color"))}">'
            f'{esc(entity.get("name"))}'
            f'<i>{int(entity.get("count") or 0)}</i>{flag}</span>')


def _brief_card(item: dict[str, Any]) -> str:
    tags = "".join(
        f'<span class="brief-tag" '
        f'style="--brief:{safe_color(card.get("color"))}">'
        f'{esc(_brief_short_name(card.get("name")))} · '
        f'{esc(card.get("strength"))}</span>'
        for card in (item.get("cards") or [])[:4])
    words = "".join(_brief_word_chip(entity)
                    for entity in (item.get("entities") or {}).get("all", [])[:5])
    collection = ""
    if item.get("collection"):
        collection = (
            f'<span class="brief-collection" '
            f'style="--collection:{safe_color(item.get("collection_color"), "#8A8178")}">'
            f'{esc(item.get("collection"))}</span>')
    return f"""
<a class="brief-card" href="/brief/{int(item["article_id"])}">
  <div class="brief-card-top">
    <span class="brief-date">{esc(item.get("date"))}</span>
    {collection}
  </div>
  <h2>{esc(item.get("title"))}</h2>
  <p class="brief-summary">{esc(item.get("summary"))}</p>
  <div class="brief-tags">{tags or '<span class="brief-tag is-muted">未归入研判卡</span>'}</div>
  <div class="brief-words">{words or '<span class="brief-empty">暂无专题提及</span>'}</div>
  <span class="brief-more">查看简报 →</span>
</a>"""


def briefs_page(stats: dict[str, Any],
                briefs: list[dict[str, Any]]) -> str:
    briefs = briefs or []
    if briefs:
        grid = ('<div class="brief-grid">'
                + "".join(_brief_card(item) for item in briefs) + '</div>')
    else:
        grid = """
<div class="empty-state">
  <p class="empty-title">还没有可生成的简报</p>
  <p>先在<a href="/admin">采集管理</a>收录文章并重建专题，简报会自动出现。</p>
</div>"""
    scanned = sum(1 for item in briefs if item.get("scanned"))
    mentions = sum(int(item.get("mentions") or 0) for item in briefs)
    body = f"""
<section class="briefs-hero">
  <div>
    <p class="eyebrow">ARTICLE BRIEFS · 单篇研判</p>
    <h1>文章简报</h1>
    <p class="hint">每篇文稿一页：一句话结论、研判卡归属、六维词条、关联旧文
    与结论原句。全部在本地现算，不调用模型、不产生费用。</p>
  </div>
  <div class="brief-stats">
    <span><b>{len(briefs)}</b> 篇简报</span>
    <span><b>{scanned}</b> 篇已扫描</span>
    <span><b>{mentions}</b> 条提及</span>
  </div>
</section>
{grid}
"""
    return _shell("文章简报", "briefs", body, stats, body_class="briefs")


def _brief_dimension_groups(brief: dict[str, Any]) -> str:
    groups = (brief.get("entities") or {}).get("groups") or []
    if not groups:
        return '<p class="brief-empty">这篇文稿还没有专题提及。</p>'
    blocks = []
    for group in groups:
        chips = "".join(_brief_word_chip(item) for item in group["items"])
        blocks.append(f"""
<div class="brief-dim-group" style="--dim:{safe_color(group.get("color"))}">
  <div class="brief-dim-head">
    <span>{esc(group.get("name"))}</span>
    <b>{int(group.get("count") or 0)} 次 · {len(group.get("items") or [])} 个词</b>
  </div>
  <div class="brief-word-row">{chips}</div>
</div>""")
    return "".join(blocks)


def _brief_cards(brief: dict[str, Any]) -> str:
    cards = brief.get("cards") or []
    if not cards:
        return ('<p class="brief-empty">没有命中四张研判卡的核心词；'
                '这类文稿更适合当作个案记录来读。</p>')
    blocks = []
    for card in cards:
        words = "".join(
            f'<span class="brief-card-word" '
            f'style="--dim:{safe_color(word.get("color"))}">'
            f'{esc(word.get("name"))}<i>{int(word.get("count") or 0)}</i></span>'
            for word in card.get("words") or [])
        blocks.append(f"""
<article class="brief-card-item"
         style="--brief:{safe_color(card.get("color"))}">
  <div class="brief-card-head">
    <div><p class="brief-kicker">{esc(card.get("kicker"))}</p>
      <h3>{esc(card.get("name"))}</h3></div>
    <span class="brief-strength">{esc(card.get("strength"))}</span>
  </div>
  <p class="brief-card-stats">{int(card.get("mention_count") or 0)} 次提及 ·
    {int(card.get("segments") or 0)} 段 · 占全篇 {float(card.get("share") or 0):.1f}%</p>
  <div class="brief-word-row">{words}</div>
</article>""")
    return "".join(blocks)


def _brief_related(brief: dict[str, Any]) -> str:
    related = brief.get("related") or []
    if not related:
        return ('<p class="brief-empty">没有找到带稀有共同词的旧文；'
                '与已有语料主要共享通用词。</p>')
    rows = []
    for item in related:
        shared = "、".join(
            f'{esc(word.get("name"))}({int(word.get("df") or 0)}篇)'
            for word in item.get("shared") or [])
        rows.append(f"""
<a class="brief-related-item" href="/brief/{int(item["article_id"])}">
  <span class="brief-related-date">{esc(item.get("date"))}</span>
  <strong>《{esc(item.get("title"))}》</strong>
  <span class="brief-related-shared">共同词条 {int(item.get("shared_count") or 0)} 个 · {shared}</span>
</a>""")
    return "".join(rows)


def _brief_bridges(brief: dict[str, Any]) -> str:
    bridges = brief.get("bridges") or []
    if not bridges:
        return ""
    rows = []
    for bridge in bridges:
        pairs = "、".join(
            f'{esc(item.get("a"))}×{esc(item.get("b"))}'
            for item in bridge.get("pairs") or [])
        rows.append(f"""
<div class="brief-bridge">
  <span style="--dim:{safe_color(bridge.get("left_color"))}">{esc(bridge.get("left"))}</span>
  <i>↔</i>
  <span style="--dim:{safe_color(bridge.get("right_color"))}">{esc(bridge.get("right"))}</span>
  <b>{int(bridge.get("segments") or 0)} 段同段出现</b>
  <p>{pairs}</p>
</div>""")
    return f"""
<section class="brief-section">
  <header class="brief-section-head">
    <div><p class="eyebrow">BRIDGES</p><h2>维度桥接</h2></div>
    <p>同一段里出现两个维度的不同词条，说明这篇把哪两个面向连了起来。</p>
  </header>
  {''.join(rows)}
</section>"""


def brief_page(stats: dict[str, Any], brief: dict[str, Any]) -> str:
    article_id = int(brief["article_id"])
    meta = _meta([
        brief.get("date"), brief.get("collection"),
        f"{int(brief.get('chars') or 0):,} 字",
        f"{int(brief.get('paragraphs') or 0)} 段",
        f"{int(brief.get('mentions') or 0)} 条提及",
    ])
    scanned = "" if brief.get("scanned", True) else (
        '<p class="brief-warning">这篇文稿还没有完成专题扫描，'
        '词条和关联可能不完整；请先在采集管理里重建专题。</p>')
    lead = ""
    if brief.get("lead"):
        lead = f'<blockquote class="brief-lead">{esc(brief.get("lead"))}</blockquote>'
    quotes = brief.get("quotes") or []
    if quotes:
        quote_html = "".join(
            f'<figure class="brief-quote">'
            f'<a href="/read/{article_id}#p-{int(item.get("seq_no") or 0)}">'
            f'{esc(item.get("text"))}</a>'
            f'<figcaption>{esc("、".join(item.get("entities") or []))}</figcaption>'
            f'</figure>'
            for item in quotes)
    else:
        quote_html = '<p class="brief-empty">没有筛出结论性原句。</p>'
    body = f"""
<article class="brief-detail">
  <header class="brief-hero">
    <p class="eyebrow">BRIEF · 单篇研判</p>
    <h1>{esc(brief.get("title"))}</h1>
    <p class="brief-meta">{meta}</p>
    <p class="brief-oneliner">{esc(brief.get("summary"))}</p>
    <div class="brief-actions">
      <button class="btn ghost" type="button"
              data-copy-url="/brief/{article_id}/md">复制简报</button>
      <a class="btn ghost" href="/read/{article_id}">阅读原文</a>
      <a class="btn ghost" href="/briefs">返回简报列表</a>
    </div>
  </header>
  {scanned}
  {lead}
  <section class="brief-section">
    <header class="brief-section-head">
      <div><p class="eyebrow">JUDGEMENT CARDS</p><h2>研判卡归属</h2></div>
      <p>只按研判卡的核心词统计；同一段里的提及会合并计算。</p>
    </header>
    <div class="brief-card-grid">{_brief_cards(brief)}</div>
  </section>
  <section class="brief-section">
    <header class="brief-section-head">
      <div><p class="eyebrow">SIX DIMENSIONS</p><h2>六维词条</h2></div>
      <p>“首次”表示该词在全库第一次出现；“罕见”表示全库只有一两篇提到。</p>
    </header>
    {_brief_dimension_groups(brief)}
  </section>
  <section class="brief-section">
    <header class="brief-section-head">
      <div><p class="eyebrow">RELATED</p><h2>关联文稿</h2></div>
      <p>用稀有度加权的共同词条找最相关的旧文；只共享通用词时不会硬凑。</p>
    </header>
    {_brief_related(brief)}
  </section>
  {_brief_bridges(brief)}
  <section class="brief-section">
    <header class="brief-section-head">
      <div><p class="eyebrow">QUOTES</p><h2>结论原句</h2></div>
      <p>按词条密度和“也就是说 / 总之 / 关键在于”等结论词打分，点句子回到原文。</p>
    </header>
    <div class="brief-quotes">{quote_html}</div>
  </section>
</article>
"""
    return _shell("文章简报", "briefs", body, stats, body_class="briefs")


# ---------- 关系图谱 ----------
def _people_detail_overview(graph: dict[str, Any]) -> str:
    stats = graph.get("stats") or {}
    narrator = graph.get("narrator") or {}
    categories = [item for item in graph.get("categories") or []
                  if int(item.get("count") or 0) > 0]
    rows = "".join(
        f'<li><span class="people-dot" style="--rel:{safe_color(item.get("color"))}"></span>'
        f'{esc(item.get("name"))}<small>{int(item.get("count") or 0)} 人</small></li>'
        for item in categories)
    month = str(graph.get("selected_month") or "")
    return f"""
<div class="people-detail-head">
  <span class="people-dot center" style="--rel:#C8A24A"></span>
  <div>
    <p class="eyebrow">NARRATOR · 图谱中心</p>
    <h2>{esc(narrator.get("name"))}</h2>
  </div>
</div>
<p class="people-relation">{esc(narrator.get("subtitle"))}</p>
<p class="people-note">{esc(narrator.get("note"))}</p>
<div class="people-metrics">
  <span><b>{int(stats.get("people") or 0)}</b>位人物</span>
  <span><b>{int(stats.get("docs") or 0)}</b>篇文稿</span>
  <span><b>{int(stats.get("edges") or 0)}</b>条共现</span>
</div>
<div class="people-subhead"><h3>人物分类</h3><span>点击图例可高亮</span></div>
<ul class="people-category-list">{rows}</ul>
<p class="people-note">截止 {esc(month or "—")}。金线表示作者提到此人；
灰线表示两个人在同一段里出现。共现只说明笔墨相邻，不代表现实关系。</p>
"""


def _people_month_chips(graph: dict[str, Any]) -> str:
    selected = str(graph.get("until") or graph.get("selected_month") or "")
    items = []
    for month in graph.get("months") or []:
        active = " is-active" if month == selected else ""
        items.append(
            f'<a class="people-chip{active}" '
            f'href="/people?until={quote(str(month))}">{esc(month)}</a>')
    return "".join(items)


def _people_index(graph: dict[str, Any]) -> str:
    nodes = graph.get("nodes") or []
    if not nodes:
        return '<p class="people-empty">这个范围里还没有可索引的人物。</p>'
    groups = []
    for category in graph.get("categories") or []:
        members = [node for node in nodes
                   if node.get("category") == category.get("key")]
        if not members:
            continue
        cards = "".join(f"""
<button class="people-card" type="button" data-person="{esc(node.get("key"))}"
        style="--rel:{safe_color(node.get("color"))}">
  <span class="people-card-name">{esc(node.get("name"))}</span>
  <span class="people-card-meta">{int(node.get("docs") or 0)} 篇 ·
    {int(node.get("segments") or 0)} 段</span>
  <span class="people-card-quote">{esc((node.get("quotes") or [{}])[0].get("text", "暂无原句"))}</span>
</button>""" for node in members)
        groups.append(f"""
<section class="people-index-group">
  <header><span class="people-dot" style="--rel:{safe_color(category.get("color"))}"></span>
    <h3>{esc(category.get("name"))}</h3>
    <small>{len(members)} 人</small></header>
  <div class="people-card-grid">{cards}</div>
</section>""")
    return "".join(groups)


def people_page(stats: dict[str, Any], graph: dict[str, Any]) -> str:
    if not graph.get("ready"):
        body = _page_head(
            "PEOPLE GRAPH", "关系图谱",
            "把人物词条放回段落，看看作者把谁和谁写在一起") + f"""
<div class="empty-state">
  <p class="empty-title">还没有可画的人物关系</p>
  <p>{esc(graph.get("reason") or "先完成采集与专题重建，再来看看。")}
     <a href="/admin">去采集管理</a></p>
</div>"""
        return _shell("关系图谱", "people", body, stats, body_class="people-page")

    total = graph.get("stats") or {}
    until = str(graph.get("selected_month") or "")
    api = "/api/people?until=" + quote(until) if until else "/api/people"
    warning = ""
    if graph.get("catalog_warning"):
        warning = (f'<p class="people-warning">'
                   f'{esc(graph.get("catalog_warning"))}</p>')
    legend = "".join(
        f'<button type="button" class="people-legend-item" '
        f'data-category="{esc(item.get("key"))}">'
        f'<span class="people-legend-dot" '
        f'style="--rel:{safe_color(item.get("color"))}"></span>'
        f'{esc(item.get("name"))}</button>'
        for item in graph.get("categories") or [] if int(item.get("count") or 0) > 0)
    body = f"""
<section class="people-hero">
  <div>
    <p class="eyebrow">PEOPLE GRAPH · 同段共现</p>
    <h1>关系图谱</h1>
    <p class="hint">以作者为圆心，统计「人物与存在」词条出现在哪些段落。
    两个人落在同一段，就在图上连一条灰线；它表示笔墨相邻，不表示现实关系。</p>
  </div>
  <div class="people-hero-stats">
    <span><b>{int(total.get("people") or 0)}</b>位人物</span>
    <span><b>{int(total.get("articles") or 0)}</b>篇文稿</span>
    <span><b>{int(total.get("mentions") or 0)}</b>次提及</span>
  </div>
</section>

<section class="people-toolbar">
  <div class="people-tool-row">
    <div class="people-tool-group">
      <span class="people-tool-label">截止月份</span>
      <div class="people-chips">{_people_month_chips(graph)}</div>
    </div>
    <span class="people-until">统计到 {esc(total.get("latest_date") or "—")}</span>
  </div>
  {warning}
</section>

<div class="people-layout">
  <section class="people-graph-panel">
    <div class="people-legend">{legend}</div>
    <div id="people-graph" data-api="{esc(api)}" data-default="">
      <p class="people-loading">正在加载图谱…</p>
    </div>
    <p class="people-graph-hint">点击节点看证据；按 Esc 或点圆心回到总览。</p>
  </section>
  <aside class="people-detail" id="people-detail">
    {_people_detail_overview(graph)}
  </aside>
</div>

<section class="people-index-section">
  <header class="section-head">
    <div><p class="eyebrow">INDEX</p><h2>人物索引</h2></div>
    <p class="section-note">按分类排列；点击卡片可在图谱中定位。</p>
  </header>
  {_people_index(graph)}
</section>

<section class="people-method">
  <p class="eyebrow">METHOD</p>
  <h2>图谱怎么来的</h2>
  <ol>
    <li>从专题库取出「人物与存在」的词条和别名，跳过“普通人”这类非具体人名。</li>
    <li>逐段扫描文章正文；同一段里命中两个人物，记一次共现。</li>
    <li>证据原句按长度、同段人数和关系词打分，优先选不同文稿里的句子。</li>
    <li>停止词、别名重叠和未扫描文章都会影响结果；图谱只反映本库语料。</li>
  </ol>
  <p class="people-note">可选扩展：在数据目录放一个 <code>people.json</code>，
  可以补充人物分类、说明和人工关系标签。文件为 JSON 对象，用 people 和
  relations 两个字段填写。</p>
</section>
"""
    return _shell("关系图谱", "people", body, stats, body_class="people-page",
                  head_extra='<link rel="stylesheet" href="/static/people.css?v=1">',
                  scripts='<script src="/static/people.js?v=1" defer></script>')


# ---------- 知识图谱 ----------
def _knowledge_url(collection: str = "", chapter: str = "",
                   show_all: bool = False) -> str:
    path = "/knowledge"
    if collection:
        path += "/" + quote(str(collection), safe="")
    params: list[tuple[str, str]] = []
    if chapter:
        params.append(("chapter", str(chapter)))
    if show_all:
        params.append(("all", "1"))
    return path + ("?" + urlencode(params) if params else "")


def _knowledge_collection_chips(graph: dict[str, Any]) -> str:
    scope = graph.get("scope") or {}
    active = str(scope.get("collection") or "")
    items = [f'<a class="people-chip{" is-active" if not active else ""}" '
             f'href="{_knowledge_url()}">全库</a>']
    for item in graph.get("collections") or []:
        count = int(item.get("article_count") or 0)
        if count <= 0:
            continue
        code = str(item.get("code") or "")
        is_active = " is-active" if code == active else ""
        items.append(
            f'<a class="people-chip{is_active}" '
            f'href="{esc(_knowledge_url(code))}">'
            f'{esc(item.get("name"))}<small>{count}</small></a>')
    return "".join(items)


def _knowledge_chapter_chips(graph: dict[str, Any]) -> str:
    chapters = graph.get("chapters") or []
    if not chapters:
        return ""
    scope = graph.get("scope") or {}
    collection = str(scope.get("collection") or "")
    selected = str(scope.get("chapter") or "")
    items = [f'<a class="people-chip{" is-active" if not selected else ""}" '
             f'href="{esc(_knowledge_url(collection))}">总览</a>']
    for chapter in chapters:
        key = str(chapter.get("key") or "")
        active = " is-active" if key == selected else ""
        items.append(
            f'<a class="people-chip{active}" '
            f'href="{esc(_knowledge_url(collection, key))}">'
            f'{esc(key)} {esc(chapter.get("label"))}'
            f'<small>{int(chapter.get("count") or 0)}</small></a>')
    return "".join(items)


def _knowledge_detail_overview(graph: dict[str, Any]) -> str:
    stats = graph.get("stats") or {}
    narrator = graph.get("narrator") or {}
    scope = graph.get("scope") or {}
    categories = [item for item in graph.get("categories") or []
                  if int(item.get("count") or 0) > 0]
    rows = "".join(
        f'<li><span class="people-dot" style="--rel:{safe_color(item.get("color"))}"></span>'
        f'{esc(item.get("name"))}<small>{int(item.get("count") or 0)} 个</small></li>'
        for item in categories)
    scope_name = str(scope.get("collection_name") or "全库")
    chapter_label = str(scope.get("chapter_label") or "")
    scope_line = f"当前范围：{scope_name}"
    if chapter_label:
        scope_line += f" · {chapter_label}"
    return f"""
<div class="people-detail-head">
  <span class="people-dot center" style="--rel:#C8A24A"></span>
  <div>
    <p class="eyebrow">SCOPE · 图谱中心</p>
    <h2>{esc(narrator.get("name"))}</h2>
  </div>
</div>
<p class="people-relation">{esc(narrator.get("subtitle"))}</p>
<p class="people-note">{esc(narrator.get("note"))}</p>
<div class="people-metrics">
  <span><b>{int(stats.get("people") or 0)}</b>个词条</span>
  <span><b>{int(stats.get("docs") or 0)}</b>篇文稿</span>
  <span><b>{int(stats.get("edges") or 0)}</b>条共现</span>
</div>
<div class="people-subhead"><h3>维度分类</h3><span>点击图例可高亮</span></div>
<ul class="people-category-list">{rows}</ul>
<p class="people-note">统计到 {esc(stats.get("latest_date") or "—")}。{esc(scope_line)}。
金线表示该词条在本范围被提及；灰线表示两个词条在同一段里出现。
共现只说明笔墨相邻，不代表因果。</p>
"""


def _knowledge_index(graph: dict[str, Any]) -> str:
    nodes = graph.get("nodes") or []
    if not nodes:
        return '<p class="people-empty">这个范围里还没有可索引的词条。</p>'
    groups = []
    for category in graph.get("categories") or []:
        members = [node for node in nodes
                   if node.get("category") == category.get("key")]
        if not members:
            continue
        cards = "".join(f"""
<button class="people-card" type="button" data-person="{esc(node.get("key"))}"
        style="--rel:{safe_color(node.get("color"))}">
  <span class="people-card-name">{esc(node.get("name"))}</span>
  <span class="people-card-meta">{int(node.get("docs") or 0)} 篇 ·
    {int(node.get("segments") or 0)} 段 · {int(node.get("mentions") or 0)} 次</span>
  <span class="people-card-quote">{esc((node.get("quotes") or [{}])[0].get("text", "暂无原句"))}</span>
</button>""" for node in members)
        groups.append(f"""
<section class="people-index-group">
  <header><span class="people-dot" style="--rel:{safe_color(category.get("color"))}"></span>
    <h3>{esc(category.get("name"))}</h3>
    <small>{len(members)} 个</small></header>
  <div class="people-card-grid">{cards}</div>
</section>""")
    return "".join(groups)


def _knowledge_chapter_cards(graph: dict[str, Any]) -> str:
    chapters = graph.get("chapters") or []
    if not chapters:
        return ""
    scope = graph.get("scope") or {}
    collection = str(scope.get("collection") or "")
    cards = []
    for chapter in chapters:
        key = str(chapter.get("key") or "")
        prefix = " is-active" if chapter.get("active") else ""
        current = ' aria-current="page"' if chapter.get("active") else ""
        href = _knowledge_url(collection, key)
        terms = "".join(
            f'<span class="kn-term" style="--rel:{safe_color(item.get("color"))}">'
            f'{esc(item.get("name"))}<small>{int(item.get("count") or 0)}</small></span>'
            for item in chapter.get("top") or [])
        if not terms:
            terms = '<span class="kn-term-empty">这一章还没有词条命中</span>'
        article_items = "".join(
            f'<li><a href="/read/{int(article.get("id") or 0)}" '
            f'title="{esc(article.get("title"))}">{esc(article.get("title"))}</a>'
            f'<span>{esc(article.get("date"))}</span></li>'
            for article in chapter.get("articles") or [])
        if not article_items:
            article_items = '<li class="kn-chapter-noarticle">暂无文稿</li>'
        cards.append(f"""
<article class="kn-chapter-card{prefix}">
  <a class="kn-chapter-head" href="{esc(href)}"{current}>
    <span class="kn-chapter-no">{esc(key)}</span>
    <span class="kn-chapter-copy">
      <strong>{esc(chapter.get("label"))}</strong>
      <small>{int(chapter.get("count") or 0)} 篇 ·
        {int(chapter.get("mentions") or 0)} 次词条提及</small>
    </span>
    <span class="kn-chapter-arrow" aria-hidden="true">→</span>
  </a>
  <div class="kn-chapter-terms">{terms}</div>
  <ul class="kn-chapter-articles">{article_items}</ul>
</article>""")
    return "".join(cards)


def knowledge_page(stats: dict[str, Any], graph: dict[str, Any],
                   show_all: bool = False) -> str:
    scope = graph.get("scope") or {}
    collection = str(scope.get("collection") or "")
    scope_name = str(scope.get("collection_name") or "全库")
    chapter_label = str(scope.get("chapter_label") or "")
    is_daodejing = collection == "daodejing"
    page_title = f"{scope_name}图谱" if collection else "知识图谱"
    if is_daodejing:
        eyebrow = "DAODEJING GRAPH · 分章共现"
        hint = ("从整库大图谱里单独抽出「道德经」文集：只统计这个文集里的文稿，"
                "按 00 序、01 道可……分章收窄。顶部仍可切回整库大图谱。")
    elif collection:
        eyebrow = "COLLECTION GRAPH · 文集共现"
        hint = (f"只统计「{scope_name}」文集里的文稿。"
                "两个词条落在同一段，就在图上连一条灰线；可以切回整库大图谱。")
    else:
        eyebrow = "KNOWLEDGE GRAPH · 六维共现"
        hint = ("把整个知识库摊成一张图：六个维度的词条是节点，"
                "两个词条落在同一段，就连一条线。也可以单独进入《道德经》图谱，"
                "按章查看这一部经典。")
    accent = "#C8A24A"
    for item in graph.get("collections") or []:
        if str(item.get("code") or "") == collection:
            accent = safe_color(item.get("color"), accent)
            break
    has_daodejing = any(
        str(item.get("code") or "") == "daodejing"
        and int(item.get("article_count") or 0) > 0
        for item in graph.get("collections") or [])
    mark = "道" if is_daodejing else ("库" if not collection
                                     else str(scope_name or "图")[:1])
    chapter_rows = graph.get("chapters") or []
    levels = ""
    if has_daodejing:
        levels = f"""
<nav class="kn-levels" aria-label="图谱层级">
  <a class="kn-level{" is-active" if not collection else ""}" href="/knowledge">
    <span class="kn-level-kicker">WHOLE LIBRARY</span>
    <strong>整库大图谱</strong>
    <small>整个知识库的六维词条共现</small>
  </a>
  <a class="kn-level{" is-active" if is_daodejing else ""}" href="/knowledge/daodejing">
    <span class="kn-level-kicker">DAODEJING</span>
    <strong>道德经图谱</strong>
    <small>只取道德经文集 · 可按章收窄</small>
  </a>
</nav>"""

    if not graph.get("ready"):
        body = f"""
<div class="kn-scope" style="--kn-accent:{accent}">
<section class="kn-hero">
  <div class="kn-hero-copy">
    <span class="kn-mark" aria-hidden="true">{esc(mark)}</span>
    <div>
      <p class="eyebrow">{eyebrow}</p>
      <h1>{esc(page_title)}</h1>
      <p class="hint">专题库完成扫描后，这里会自动出现词条和共现线。</p>
    </div>
  </div>
</section>
{levels}
<div class="empty-state">
  <p class="empty-title">图谱还画不出来</p>
  <p>{esc(graph.get("reason") or "这个范围里还没有专题提及。")}
     <a href="/admin">去采集管理</a> · <a href="/knowledge">返回整库图谱</a></p>
</div>
</div>"""
        return _shell(page_title, "knowledge", body, stats,
                      body_class="people-page knowledge-page",
                      head_extra=('<link rel="stylesheet" href="/static/people.css?v=1">'
                                  '<link rel="stylesheet" href="/static/knowledge.css?v=1">'),
                      scripts='<script src="/static/people.js?v=2" defer></script>')

    total = graph.get("stats") or {}
    nodes_total = int(total.get("nodes_total") or total.get("people") or 0)
    nodes_shown = int(total.get("nodes_shown") or total.get("people") or 0)
    limit = int(graph.get("limit") or 0)
    default_limit = int(graph.get("default_limit") or 60)
    warning = ""
    if graph.get("catalog_warning"):
        warning = (f'<p class="people-warning">'
                   f'{esc(graph.get("catalog_warning"))}</p>')
    legend = "".join(
        f'<button type="button" class="people-legend-item" '
        f'data-category="{esc(item.get("key"))}">'
        f'<span class="people-legend-dot" '
        f'style="--rel:{safe_color(item.get("color"))}"></span>'
        f'{esc(item.get("name"))}</button>'
        for item in graph.get("categories") or [] if int(item.get("count") or 0) > 0)
    params: list[tuple[str, str]] = []
    if collection:
        params.append(("collection", collection))
    if scope.get("chapter"):
        params.append(("chapter", str(scope.get("chapter"))))
    if show_all:
        params.append(("all", "1"))
    api = "/api/knowledge" + ("?" + urlencode(params) if params else "")
    limit_note = ""
    if nodes_total > nodes_shown:
        limit_note = (
            f'<p class="kn-limit-note">当前显示按文稿数与提及量排序的前 '
            f'{nodes_shown} 个词条，共 {nodes_total} 个。'
            f'<a href="{esc(_knowledge_url(collection, str(scope.get("chapter") or ""), True))}">'
            f'显示全部 {nodes_total} 个</a></p>')
    elif limit == 0 and nodes_total > default_limit:
        limit_note = (
            f'<p class="kn-limit-note">当前显示全部 {nodes_total} 个词条。'
            f'<a href="{esc(_knowledge_url(collection, str(scope.get("chapter") or ""), False))}">'
            f'只看前 {default_limit} 个</a></p>')
    chapter_row = ""
    chapter_chips = _knowledge_chapter_chips(graph)
    if chapter_chips:
        chapter_row = f"""
  <div class="people-tool-row kn-chapter-row">
    <div class="people-tool-group">
      <span class="people-tool-label">章节</span>
      <div class="people-chips">{chapter_chips}</div>
    </div>
    <span class="kn-row-note">按标题开头的章节号分组</span>
  </div>"""
    chapter_section = ""
    if is_daodejing and chapter_rows:
        chapter_section = f"""
<section class="kn-chapter-section">
  <header class="section-head">
    <div><p class="eyebrow">CHAPTERS</p><h2>分章索引</h2></div>
    <p class="section-note">点章节把图谱收窄到这一章；点「总览」回到整个道德经文集。</p>
  </header>
  <div class="kn-chapter-grid">{_knowledge_chapter_cards(graph)}</div>
</section>"""
    scope_pill = f'当前范围 · {esc(scope_name)}'
    if chapter_label:
        scope_pill += f' · {esc(chapter_label)}'
    body = f"""
<div class="kn-scope" style="--kn-accent:{accent}">
<section class="kn-hero">
  <div class="kn-hero-copy">
    <span class="kn-mark" aria-hidden="true">{esc(mark)}</span>
    <div>
      <p class="eyebrow">{eyebrow}</p>
      <h1>{esc(page_title)}</h1>
      <p class="hint">{esc(hint)}</p>
      <p class="kn-scope-line"><span>{scope_pill}</span>
        <span>节点是词条 · 边是同段共现</span></p>
    </div>
  </div>
  <div class="people-hero-stats kn-stats">
    <span><b>{nodes_shown}</b>个词条{(" <small>共 %d</small>" % nodes_total) if nodes_total > nodes_shown else ""}</span>
    <span><b>{int(total.get("articles") or 0)}</b>篇文稿</span>
    <span><b>{int(total.get("edges") or 0)}</b>条共现</span>
  </div>
</section>

{levels}

<section class="people-toolbar kn-toolbar">
  <div class="people-tool-row">
    <div class="people-tool-group">
      <span class="people-tool-label">文集</span>
      <div class="people-chips">{_knowledge_collection_chips(graph)}</div>
    </div>
    <span class="people-until">统计到 {esc(total.get("latest_date") or "—")}</span>
  </div>
  {chapter_row}
  {limit_note}
  {warning}
</section>

<div class="people-layout kn-layout">
  <section class="people-graph-panel kn-graph-panel">
    <div class="people-legend">{legend}</div>
    <div id="people-graph" data-mode="knowledge" data-api="{esc(api)}" data-default="">
      <p class="people-loading">正在生成知识图谱…</p>
    </div>
    <p class="people-graph-hint">点击节点看证据；灰线表示同段共现；按 Esc 或点圆心回到总览。</p>
  </section>
  <aside class="people-detail" id="people-detail">
    {_knowledge_detail_overview(graph)}
  </aside>
</div>

{chapter_section}

<section class="people-index-section">
  <header class="section-head">
    <div><p class="eyebrow">INDEX</p><h2>词条索引</h2></div>
    <p class="section-note">按六个维度排列；点击卡片可在图谱中定位。</p>
  </header>
  {_knowledge_index(graph)}
</section>

<section class="people-method kn-method">
  <p class="eyebrow">METHOD</p>
  <h2>这张图怎么来的</h2>
  <ol>
    <li>节点来自专题库固定的六维词条：人物与存在、境界与状态、概念与法则、
      修行与实践、事件与经历、时代与地域。</li>
    <li>逐段扫描文稿；同一段里出现两个词条，就记一条共现边。
      金的放射线表示这个词条在本范围被提及，灰线表示词条之间同段出现。</li>
    <li>整库图谱默认展示高频前 {default_limit} 个词条，可以切换全部；
      道德经图谱只取主文集为「道德经」的文稿。</li>
    <li>章节号从标题开头读取，00 或没有章名的导论归入「序」。
      章节筛选只改变统计范围，不改变专题词条目录。</li>
    <li>共现只说明笔墨相邻，不代表因果，也不代表作者明确建立关系；
      图谱只反映本库语料和当前专题扫描结果。</li>
  </ol>
</section>
</div>"""
    return _shell(page_title, "knowledge", body, stats,
                  body_class="people-page knowledge-page",
                  head_extra=('<link rel="stylesheet" href="/static/people.css?v=1">'
                              '<link rel="stylesheet" href="/static/knowledge.css?v=1">'),
                  scripts='<script src="/static/people.js?v=2" defer></script>')


# ---------- 动向研判 ----------
def _forecast_evidence(items: list[dict[str, Any]]) -> str:
    if not items:
        return ""
    rows = []
    for item in items[:4]:
        article_id = int(item.get("article_id") or 0)
        quote = esc(item.get("quote"))
        if article_id:
            quote = f'<a href="/read/{article_id}">{quote}</a>'
        rows.append(f"""
<figure class="forecast-quote">
  <blockquote>{quote}</blockquote>
  <figcaption>《{esc(item.get("title"))}》<span>{esc(item.get("date"))}</span></figcaption>
</figure>""")
    return '<div class="forecast-evidence">' + "".join(rows) + "</div>"


def _forecast_signals(items: list[str]) -> str:
    if not items:
        return '<p class="forecast-empty">没有可自动回检的信号词。</p>'
    chips = "".join(f'<span class="forecast-signal">{esc(item)}</span>'
                    for item in items)
    return f'<div class="forecast-signals">{chips}</div>'


def _forecast_candidate(card: dict[str, Any]) -> str:
    kind = str(card.get("kind") or "")
    label = "伏笔" if kind == "hook" else "动量"
    check = str(card.get("check") or "")
    check_label = ("可自动回检" if check == "signals"
                   else "需人工判断")
    return f"""
<article class="forecast-card" id="{esc(card.get("id"))}">
  <header class="forecast-card-head">
    <span class="forecast-kind">{label}</span>
    <span class="forecast-confidence">置信 {esc(card.get("confidence"))}</span>
  </header>
  <h3>{esc(card.get("title"))}</h3>
  <p class="forecast-basis">{esc(card.get("basis"))}</p>
  {_forecast_evidence(card.get("evidence") or [])}
  {_forecast_signals(card.get("signals") or [])}
  <div class="forecast-watch">
    <p><b>看什么</b>{esc(card.get("watch"))}</p>
    <p><b>反证</b>{esc(card.get("counter"))}</p>
  </div>
  <p class="forecast-check">{check_label}</p>
</article>"""


def _forecast_hooks(hooks: list[dict[str, Any]]) -> str:
    if not hooks:
        return ('<p class="forecast-empty">没有从近期文稿里找到明显的未完成句。'
                '这可能是作者这一阶段以完成性写作为主，也可能是提示词还需要调整。</p>')
    rows = []
    for hook in hooks:
        evidence = (hook.get("evidence") or [{}])[0]
        article_id = int(evidence.get("article_id") or 0)
        quote = esc(evidence.get("quote"))
        if article_id:
            quote = f'<a href="/read/{article_id}">{quote}</a>'
        signals = "".join(f'<span class="forecast-signal">{esc(s)}</span>'
                          for s in hook.get("signals") or [])
        rows.append(f"""
<div class="forecast-hook">
  <div class="forecast-hook-top">
    <span class="forecast-kind">{esc(hook.get("title"))}</span>
    <span class="forecast-date">{esc(evidence.get("date"))}</span>
  </div>
  <blockquote>{quote}</blockquote>
  <div class="forecast-hook-foot">
    <span>《{esc(evidence.get("title"))}》</span>
    <div class="forecast-signals">{signals}</div>
  </div>
</div>""")
    return "".join(rows)


def _momentum_column(title: str, note: str,
                     items: list[dict[str, Any]], mode: str) -> str:
    rows = []
    for item in items:
        if mode == "cooling":
            value = f'基 {int(item.get("base") or 0)} → 近 {int(item.get("recent") or 0)}'
            delta = f'{float(item.get("delta") or 0):+.2f}'
        else:
            value = f'近 {int(item.get("recent") or 0)} · 基 {int(item.get("base") or 0)}'
            delta = f'{float(item.get("delta") or 0):+.2f}'
        rows.append(f"""
<li>
  <span class="momentum-name">{esc(item.get("name"))}</span>
  <span class="momentum-value">{value}</span>
  <b class="{mode}">{delta}</b>
</li>""")
    return f"""
<div class="momentum-panel">
  <header><h3>{esc(title)}</h3><p>{esc(note)}</p></header>
  <ul>{''.join(rows) or '<li class="forecast-empty">暂无</li>'}</ul>
</div>"""


def _ledger_section(ledger: list[dict[str, Any]]) -> str:
    if not ledger:
        return """
<div class="forecast-empty-box">
  <p>还没有存档。点「存档本次研判」后，系统会把候选动向和当时的语料边界写入
  数据目录的 <code>insight/forecasts</code>；以后有新文章时会自动回检。</p>
</div>"""
    cards = []
    status_labels = {"hit": "命中", "miss": "未命中",
                     "pending": "待观察", "manual": "人工"}
    for entry in ledger:
        review = entry.get("review") or {}
        items = []
        for item in review.get("items") or []:
            status = str(item.get("status") or "")
            hits = "".join(
                f'<a href="/read/{int(hit.get("article_id") or 0)}">'
                f'《{esc(hit.get("title"))}》</a>'
                for hit in item.get("hits") or [])
            items.append(f"""
<li class="ledger-outlook">
  <span class="ledger-status {esc(status)}">{esc(status_labels.get(status, status))}</span>
  <span class="ledger-title">{esc(item.get("title"))}</span>
  <span class="ledger-signals">{esc("、".join(item.get("signals") or []))}</span>
  {f'<span class="ledger-hits">{hits}</span>' if hits else ''}
</li>""")
        accuracy = review.get("accuracy")
        accuracy_text = (f"{accuracy:.1f}%" if accuracy is not None
                         else "—")
        cards.append(f"""
<details class="ledger-card">
  <summary>
    <span class="ledger-stamp">{esc(entry.get("saved_at"))}</span>
    <span class="ledger-corpus">{int((entry.get("corpus") or {}).get("docs") or 0)} 篇 ·
      {int((entry.get("corpus") or {}).get("chars") or 0):,} 字</span>
    <span class="ledger-rate">命中率 {accuracy_text}</span>
  </summary>
  <div class="ledger-body">
    <p class="ledger-counts">新文稿 {int(review.get("fresh_docs") or 0)} 篇 ·
      命中 {int(review.get("hit") or 0)} · 未命中 {int(review.get("miss") or 0)} ·
      待观察 {int(review.get("pending") or 0)} · 人工 {int(review.get("manual") or 0)}</p>
    <ul>{''.join(items) or '<li class="forecast-empty">这份存档里没有候选动向。</li>'}</ul>
    <p class="ledger-file">{esc(entry.get("_name"))}</p>
  </div>
</details>""")
    return "".join(cards)


def forecast_page(stats: dict[str, Any], data: dict[str, Any],
                  saved: bool = False, error: str = "") -> str:
    if not data.get("ready"):
        body = _page_head(
            "FORECAST", "动向研判",
            "从没写完的句子和词条动量里，整理下一步要看什么") + f"""
<div class="empty-state">
  <p class="empty-title">还没有可研判的文稿</p>
  <p>{esc(data.get("reason") or "先完成采集与专题重建。")}
     <a href="/admin">去采集管理</a></p>
</div>"""
        return _shell("动向研判", "forecast", body, stats,
                      body_class="forecast-page")

    corpus = data.get("corpus") or {}
    stats_data = data.get("stats") or {}
    momentum = data.get("momentum") or {}
    mode = data.get("mode") or {}
    notice = ""
    if saved:
        notice = ('<p class="forecast-notice">已存档。当前研判已写入本机数据目录，'
                  '后续新文章会自动回检。</p>')
    if error:
        notice = f'<p class="forecast-notice is-error">{esc(error)}</p>'
    candidates = "".join(_forecast_candidate(card)
                         for card in data.get("candidates") or [])
    if not candidates:
        candidates = '<p class="forecast-empty">暂时没有成形的候选动向。</p>'
    body = f"""
<section class="forecast-hero">
  <div>
    <p class="eyebrow">FORECAST · 未完成与动量</p>
    <h1>动向研判</h1>
    <p class="hint">先找作者还没写完的句子，再看哪些词条在近期文稿里加速出现。
    这不是预测模型，而是一张“下一期该盯什么”的观察清单。</p>
  </div>
  <div class="forecast-hero-stats">
    <span><b>{int(stats_data.get("candidates") or 0)}</b>条候选</span>
    <span><b>{int(stats_data.get("hooks") or 0)}</b>条伏笔</span>
    <span><b>{int(stats_data.get("warming") or 0)}</b>个升温词</span>
    <span><b>{len(data.get("ledger") or [])}</b>份台账</span>
  </div>
</section>

<section class="forecast-toolbar">
  <div class="forecast-corpus">
    <span>数据截止 <b>{esc(corpus.get("last_date"))}</b></span>
    <span>{int(corpus.get("docs") or 0)} 篇 · {int(corpus.get("chars") or 0):,} 字</span>
    <span>近期 {int((data.get("recent") or {}).get("docs") or 0)} 篇 /
      基线 {int((data.get("recent") or {}).get("base_docs") or 0)} 篇</span>
    <span>{esc(mode.get("label"))}</span>
  </div>
  <form method="post" action="/forecast/save">
    <button class="btn primary" type="submit">存档本次研判</button>
  </form>
</section>
{notice}

<section class="forecast-section">
  <header class="section-head">
    <div><p class="eyebrow">CANDIDATES</p><h2>候选动向</h2></div>
    <p class="section-note">由未完成句和动量词合并而来；置信度是规则打分，不是概率。</p>
  </header>
  <div class="forecast-grid">{candidates}</div>
</section>

<section class="forecast-section">
  <header class="section-head">
    <div><p class="eyebrow">OPEN LOOPS</p><h2>待续伏笔</h2></div>
    <p class="section-note">“还没 / 我要 / 下次 / 打算”一类的句子，最多每篇两条。</p>
  </header>
  <div class="forecast-hooks">{_forecast_hooks(data.get("hooks") or [])}</div>
</section>

<section class="forecast-section">
  <header class="section-head">
    <div><p class="eyebrow">MOMENTUM</p><h2>词条动量</h2></div>
    <p class="section-note">按每万字提及率比较近期与基线；语料越小，波动越大。</p>
  </header>
  <div class="momentum-grid">
    {_momentum_column("升温", "近期每万字提及率高于基线", momentum.get("warming") or [], "warming")}
    {_momentum_column("新出现", "基线没有、近期开始出现", momentum.get("new") or [], "new")}
    {_momentum_column("降温", "基线常见、近期明显减少", momentum.get("cooling") or [], "cooling")}
  </div>
</section>

<section class="forecast-section">
  <header class="section-head">
    <div><p class="eyebrow">LEDGER</p><h2>研判台账</h2></div>
    <p class="section-note">存档时的语料边界固定；之后新增的文章只用来回检，不改写旧研判。</p>
  </header>
  {_ledger_section(data.get("ledger") or [])}
</section>

<section class="forecast-method">
  <p class="eyebrow">METHOD</p>
  <h2>这些判断怎么来的</h2>
  <ol>
    <li>按句号、问号、感叹号和分号切句，短句并入相邻句。</li>
    <li>只保留带强提示词、或两个弱提示词且有“我”的句子；过渡句和回顾句排除。</li>
    <li>句内命中专题词条就作为回检信号，否则退回该篇的高频词条。</li>
    <li>动量按每万字提及率计算；近期篇数默认为总篇数的一半，夹在 3–10 篇之间。</li>
    <li>存档后，以存档时的最后一篇为界，新文章命中信号记“命中”，否则“未命中”。</li>
  </ol>
</section>
"""
    return _shell("动向研判", "forecast", body, stats,
                  body_class="forecast-page",
                  head_extra='<link rel="stylesheet" href="/static/forecast.css?v=1">')


ASK_EXAMPLES = [
    ("有用与无用", "“有用之人”和“无用之人”的区别是什么？"),
    ("给生活定价", "作者为什么反对给自己的日常生活定价？"),
    ("输入型爱好", "什么是输入型爱好？它和工作的关系是什么？"),
    ("业余的修行", "作者说的“把想做的事做业余”是什么意思？"),
]

ASK_ERROR_TITLES = {
    "missing_key": "还没有配置 API Key",
    "no_hits": "没有检索到相关原文",
    "quota": "今天的问答次数已用完",
    "budget": "今天的问答预算已用完",
    "busy": "上一条问答还在处理",
    "invalid_key": "API Key 无效",
    "no_balance": "账户余额不足",
    "rate_limit": "请求过于频繁",
    "timeout": "模型响应超时",
    "network": "网络连接失败",
    "truncated": "回答被截断",
    "too_long": "问题太长",
    "empty": "问题为空",
}


def _money(value: Any, digits: int = 4) -> str:
    try:
        return f"¥{float(value):.{digits}f}"
    except (TypeError, ValueError):
        return "¥0.0000"


def _ask_examples() -> str:
    items = "".join(
        f'<button class="ask-example" type="button" data-ask-example="{esc(q)}">'
        f'<span>{esc(label)}</span><b>{esc(q)}</b></button>'
        for label, q in ASK_EXAMPLES)
    return f'<div class="ask-examples"><p class="ask-label">可以这样问</p>{items}</div>'


def _ask_answer_body(answer: str, valid_refs: set[str]) -> str:
    escaped = esc(answer)
    if valid_refs:
        def link(match: re.Match[str]) -> str:
            ref = match.group(1)
            if ref not in valid_refs:
                return match.group(0)
            return f'<a class="cite-ref" href="#cite-{ref.lower()}">{ref}</a>'
        escaped = re.sub(r"\[(S\d+)\]", link, escaped)
    parts = [part.strip() for part in escaped.splitlines() if part.strip()]
    return "".join(f"<p>{part}</p>" for part in parts) or "<p>（空回答）</p>"


def _ask_cite_card(citation: dict[str, Any]) -> str:
    ref = str(citation.get("ref") or "")
    passage = citation.get("passage") or {}
    verified = bool(citation.get("verified"))
    quote = str(citation.get("quote") or passage.get("text") or "")
    title = str(passage.get("title") or "原文片段")
    date = str(passage.get("pubdate") or "")
    collection = str(passage.get("collection") or "")
    href = str(passage.get("href") or "")
    badge = ('<span class="cite-state verified">逐字核对通过</span>'
             if verified else '<span class="cite-state unverified">未能逐字核对</span>')
    collection_html = (f'<span class="cite-collection">{esc(collection)}</span>'
                       if collection else "")
    link_open = (f'<a class="cite-open" href="{esc(href)}">打开原文 →</a>'
                 if href else "")
    reason = ("" if verified else
              f'<p class="cite-reason">{esc(citation.get("reason") or "")}</p>')
    return f"""
<article class="ask-cite" id="cite-{esc(ref.lower())}">
  <div class="ask-cite-head">
    <span class="cite-badge">{esc(ref)}</span>
    <span class="cite-title">《{esc(title)}》</span>
    {collection_html}
    {badge}
  </div>
  <div class="ask-cite-meta">{esc(date)} · 公众号文章</div>
  <blockquote>{esc(clean_snippet(quote, 300))}</blockquote>
  {reason}
  <div class="ask-cite-foot">{link_open}</div>
</article>"""


def ask_result_html(result: dict[str, Any] | None) -> str:
    if not result:
        return ""
    if not result.get("ok"):
        kind = str(result.get("error_kind") or "error")
        title = ASK_ERROR_TITLES.get(kind, "这次没有回答出来")
        config = result.get("config") or {}
        extra = ""
        if kind == "missing_key":
            extra = (
                '<p class="ask-error-tip">请在本机文件 '
                f'<code>{esc(config.get("config_path") or "llm.toml")}</code> '
                '的 <code>[llm]</code> 段填写 <code>api_key</code>，保存后刷新本页。'
                '本项目不会自动读取或复制其他知识库项目的 Key。</p>')
        elif kind == "no_hits" and result.get("suggestions"):
            links = "".join(
                f'<a class="topic-chip" href="/search?q={quote(str(name))}">'
                f'{esc(name)}</a>' for name in result["suggestions"])
            extra = f'<div class="ask-suggest"><span>可以试试这些词条：</span>{links}</div>'
        return f"""
<article class="ask-error-card" data-ask-result>
  <p class="eyebrow">NO ANSWER</p>
  <h2>{esc(title)}</h2>
  <p>{esc(result.get("error") or "请稍后再试。")}</p>
  {extra}
</article>"""

    retrieval = result.get("retrieval")
    passages = list(getattr(retrieval, "passages", []) or [])
    citations = list(result.get("citations") or [])
    valid_refs = {str(item.get("ref")) for item in citations}
    usage = result.get("usage") or {}
    answer_html = _ask_answer_body(str(result.get("answer") or ""),
                                   valid_refs)
    citation_html = "".join(_ask_cite_card(item) for item in citations)
    if not citation_html:
        citation_html = ('<p class="ask-no-cite">模型没有给出可核对的原文引用；'
                         '这条回答只能作为阅读线索，不能当作原文结论。</p>')
    verified_count = sum(1 for item in citations if item.get("verified"))
    gaps = [str(item) for item in (result.get("gaps") or []) if str(item).strip()]
    gaps_html = ""
    if gaps:
        gaps_html = ('<div class="ask-gaps"><h3>语料没有覆盖</h3><ul>'
                     + "".join(f"<li>{esc(item)}</li>" for item in gaps)
                     + "</ul></div>")
    plain_note = ('<p class="ask-plain-note">模型返回的是纯文本，未按结构给出引用；'
                  '请以文末原文片段为准。</p>' if result.get("plain") else "")
    matched = list(getattr(retrieval, "matched", []) or [])
    matched_text = (" · 命中词条：" + "、".join(matched)) if matched else ""
    metrics = f"""
<div class="ask-metrics">
  <span><b>{int(usage.get("prompt_tokens") or 0):,}</b> 输入 tok</span>
  <span><b>{int(usage.get("completion_tokens") or 0):,}</b> 输出 tok</span>
  <span><b>{int(usage.get("prompt_cache_hit_tokens") or 0):,}</b> 缓存命中</span>
  <span><b>{esc(usage.get("cost_text") or _money(usage.get("cost_cny")))}</b> 本次费用</span>
  <span><b>{int(result.get("latency_ms") or 0) / 1000:.1f}s</b> 耗时</span>
  <span><b>{len(citations)}</b> 处引用</span>
</div>"""
    return f"""
<article class="ask-answer-card" data-ask-result>
  <div class="ask-answer-head">
    <div>
      <p class="eyebrow">ANSWER · {esc(result.get("model") or "")}</p>
      <h2>基于 {len(passages)} 个原文片段</h2>
    </div>
    <span class="ask-verified">{verified_count}/{len(citations)} 已核对</span>
  </div>
  <div class="ask-answer-body">{answer_html}</div>
  {plain_note}
  {metrics}
  <p class="ask-retrieval-note">检索到 {len(passages)} 个片段{esc(matched_text)}</p>
  <section class="ask-cites">
    <h3>原文引用</h3>
    {citation_html}
  </section>
  {gaps_html}
  <div class="ask-answer-foot">
    <span>回答由模型基于本地原文生成，请以引用片段为准。</span>
    <button class="btn ghost small" type="button" data-ask-again>再问一个</button>
  </div>
</article>"""


def _usage_recent_rows(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return '<p class="usage-empty">还没有问答记录。</p>'
    items = []
    for row in rows:
        ok = str(row.get("status") or "") == "ok"
        status = "成功" if ok else "失败"
        question = str(row.get("question_preview") or "（无问题）")
        items.append(
            f'<div class="usage-row{" is-error" if not ok else ""}">'
            f'<div><span class="usage-q">{esc(clean_snippet(question, 46))}</span>'
            f'<small>{esc(str(row.get("created_at") or "")[5:16])} · {status}</small></div>'
            f'<div class="usage-num"><b>{int(row.get("total_tokens") or 0):,}</b>'
            f'<small>{_money(row.get("cost_cny"))}</small></div></div>')
    return "".join(items)


def _ask_usage_card(config: dict[str, Any],
                    usage: dict[str, Any]) -> str:
    today_cost = float(usage.get("today_cost") or 0)
    budget = float(config.get("daily_budget_cny") or 0)
    pct = min(100.0, today_cost / budget * 100) if budget > 0 else 0.0
    recent = _usage_recent_rows(list(usage.get("recent") or []))
    return f"""
<section class="ask-card ask-usage-card">
  <div class="ask-card-head">
    <div><p class="eyebrow">TOKEN LEDGER</p><h3>用量账本</h3></div>
    <span class="usage-live"><i></i>本地记录</span>
  </div>
  <div class="usage-today">
    <span>今日费用</span>
    <b data-usage-cost>{_money(today_cost)}</b>
    <small>预算 {_money(budget, 2)}</small>
  </div>
  <div class="usage-bar" aria-label="今日预算使用比例">
    <i data-usage-bar style="width:{pct:.1f}%"></i>
  </div>
  <div class="usage-pairs">
    <div><span>今日问答</span><b data-usage-runs>{int(usage.get("today_runs") or 0)}</b></div>
    <div><span>本月费用</span><b data-usage-month>{_money(usage.get("month_cost"))}</b></div>
    <div><span>今日 token</span><b data-usage-tokens>{int(usage.get("today_tokens") or 0):,}</b></div>
    <div><span>本月问答</span><b data-usage-month-runs>{int(usage.get("month_runs") or 0)}</b></div>
  </div>
  <div class="usage-recent" data-usage-recent>{recent}</div>
  <button class="btn ghost small usage-test" type="button" data-ask-test>测试 API Key</button>
  <p class="usage-test-result" data-ask-test-result></p>
</section>"""


def _ask_config_card(config: dict[str, Any]) -> str:
    configured = bool(config.get("configured"))
    state = ("<span class=\"config-state ok\"><i></i>已配置</span>"
             if configured else
             "<span class=\"config-state warn\"><i></i>未配置</span>")
    key_line = (f'Key：{esc(config.get("key_hint") or "已配置")}'
                if configured else "Key：未配置")
    setup = ""
    if not configured:
        setup = (
            '<p class="config-tip">把 <code>api_key</code> 填进下面的本机文件，'
            '保存后刷新页面。程序不会自动读取或复制其他知识库项目的 Key。</p>')
    return f"""
<section class="ask-card ask-config-card">
  <div class="ask-card-head">
    <div><p class="eyebrow">MODEL CONFIG</p><h3>问答配置</h3></div>
    {state}
  </div>
  <dl class="config-list">
    <div><dt>模型</dt><dd>{esc(config.get("model") or "—")}</dd></div>
    <div><dt>接口</dt><dd>{esc(config.get("base_url") or "—")}</dd></div>
    <div><dt>密钥</dt><dd>{esc(key_line)}</dd></div>
    <div><dt>单次上限</dt><dd>{int(config.get("max_context_chars") or 0):,} 字 / {int(config.get("max_output_tokens") or 0):,} tok</dd></div>
    <div><dt>每日上限</dt><dd>{int(config.get("max_questions_per_day") or 0)} 次 / {_money(config.get("daily_budget_cny"), 2)}</dd></div>
  </dl>
  <p class="config-path-label">本机配置文件</p>
  <code class="path-code">{esc(config.get("config_path") or "")}</code>
  <p class="config-note">用量账本：<code>{esc(config.get("usage_path") or "")}</code>。只记录 token、费用和问题预览，不保存回答全文。</p>
  {setup}
</section>"""


def ask_page(stats: dict[str, Any], page: dict[str, Any],
             question: str = "", result: dict[str, Any] | None = None) -> str:
    config = page.get("config") or {}
    usage = page.get("usage") or {}
    configured = bool(config.get("configured"))
    result_html = ask_result_html(result)
    if configured:
        ask_panel = f"""
<section class="ask-card ask-compose">
  <form class="ask-form" data-ask-form action="/ask" method="post">
    <label class="ask-label" for="ask-question">问广莫曰</label>
    <textarea id="ask-question" name="q" maxlength="500" rows="4"
      placeholder="例如：作者为什么反对给日常生活定价？" data-autofocus>{esc(question)}</textarea>
    <div class="ask-form-foot">
      <span class="ask-count" data-ask-count>0 / 500</span>
      <button class="btn primary ask-submit" type="submit">提问</button>
    </div>
  </form>
  {_ask_examples()}
  <div class="ask-loading" data-ask-loading hidden>
    <span class="ask-spinner" aria-hidden="true"></span>
    <span>正在检索原文并组织回答…</span>
    <small data-ask-timer>0.0s</small>
  </div>
</section>
<div id="ask-result" class="ask-result" aria-live="polite">{result_html}</div>"""
    else:
        ask_panel = f"""
<section class="ask-card ask-setup">
  <p class="eyebrow">ONE MORE STEP</p>
  <h2>填写 API Key 后即可提问</h2>
  <p>智能问答会把本地检索到的原文片段交给模型，并在回答里标注出处。为了让服务真正可用，还需要一个兼容 OpenAI Chat Completions 的 API Key。</p>
  <p>请打开本机文件：</p>
  <code class="path-code">{esc(config.get("config_path") or "llm.toml")}</code>
  <p>把 <code>[llm]</code> 段的 <code>api_key</code> 填成你自己的密钥，保存后刷新本页。</p>
  <p class="ask-setup-note">本项目不会自动读取或复制其他知识库项目的 Key；Key 只在本机读取，网页接口不会返回完整密钥。</p>
  <div class="ask-setup-actions">
    <a class="btn" href="/admin">查看数据位置</a>
    <button class="btn ghost" type="button" data-ask-test>测试连接</button>
    <span class="usage-test-result" data-ask-test-result></span>
  </div>
  <div id="ask-result" class="ask-result" aria-live="polite">{result_html}</div>
</section>"""
    body = f"""
<section class="page-head ask-head">
  <div>
    <p class="eyebrow">RETRIEVAL Q&amp;A · 先原文，后回答</p>
    <h1>问广莫曰</h1>
    <p class="hint">从本地文稿里检索证据，再让模型回答；每个关键判断都给出可点开的原文引用，token 与费用逐次记账。</p>
  </div>
  <div class="ask-head-badges">
    <span class="ask-pill">本地检索</span>
    <span class="ask-pill">引用核对</span>
    <span class="ask-pill">Token 统计</span>
  </div>
</section>
<div class="ask-layout">
  <div class="ask-main">{ask_panel}
    <p class="ask-disclaimer">问答会调用外部模型服务，按 token 计费；费用以模型接口返回的 usage 为准。回答是阅读辅助，不是作者本人的新表述。</p>
  </div>
  <aside class="ask-side-col">{_ask_usage_card(config, usage)}{_ask_config_card(config)}</aside>
</div>
"""
    return _shell("智能问答", "ask", body, stats, body_class="ask")


def _run_rows(runs: list[dict[str, Any]]) -> str:
    if not runs:
        return ('<tr><td colspan="6" class="table-empty">'
                '还没有采集记录。</td></tr>')
    rows = []
    for run in runs:
        status = str(run.get("status") or "")
        label = {"finished": "完成", "partial": "部分完成",
                 "failed": "失败", "running": "进行中"}.get(status, status)
        rows.append(
            f'<tr><td>{esc(str(run.get("started_at") or "")[:16])}</td>'
            f'<td><span class="run-state {esc(status)}">{esc(label)}</span></td>'
            f'<td>{int(run.get("found_count") or 0)}</td>'
            f'<td>{int(run.get("new_count") or 0)}</td>'
            f'<td>{int(run.get("updated_count") or 0)}</td>'
            f'<td>{esc(run.get("message") or "")}</td></tr>')
    return "".join(rows)


def admin_page(stats: dict[str, Any], cfg: Any, status: dict[str, Any],
               runs: list[dict[str, Any]],
               collections: list[dict[str, Any]] | None = None) -> str:
    collections = collections or []
    collection_options = _collection_options(collections)
    last_run = stats.get("last_run") or {}
    last_check = stats.get("last_album_check") or "尚未检查"
    in_scope = int(stats.get("album_in_scope") or 0)
    collected = int(stats.get("album_collected") or 0)
    pending = max(0, in_scope - collected)
    last_scan = stats.get("last_scan") or {}
    log_text = "\n".join(status.get("logs") or []) or "等待操作…"
    state = str(status.get("state") or "idle")
    state_label = "正在运行" if state == "running" else "空闲"
    today_value = datetime.date.today().isoformat()
    auto_label = getattr(cfg, "sync_schedule_label", "定时")
    auto_text = (f"{auto_label} 完整采集 · 启动时立即采集"
                 if getattr(cfg, "auto_sync", False) else "自动检查已关闭")

    body = f"""
<section class="page-head admin-head">
  <div>
    <p class="eyebrow">COLLECTION DESK</p>
    <h1>采集管理</h1>
    <p class="hint">只在本机可用。最新文章从公众号合集发现，正文逐篇抓取并归档；微信拦住抓取时可粘贴正文补录。</p>
  </div>
  <span class="admin-state {esc(state)}" id="admin-state">
    <i></i>{esc(state_label)}
  </span>
</section>

<section class="admin-stats">
  <div class="admin-stat"><span>已收录</span><b>{int(stats.get("articles") or 0)}</b><small>篇文稿</small></div>
  <div class="admin-stat"><span>收录范围</span><b>{in_scope}</b><small>合集内 {collected} 篇已入库</small></div>
  <div class="admin-stat"><span>待补文章</span><b>{pending}</b><small>发现但尚未抓取</small></div>
  <div class="admin-stat"><span>最近检查</span><b class="small-value">{esc(str(last_check)[:16])}</b><small>{esc(auto_text)}</small></div>
</section>

<section class="action-panel">
  <div class="action-copy">
    <h2>采集与维护</h2>
    <p>日常点「立即检查」即可：只拉合集第一页判断有没有新文章，发现新文章才抓正文。首次运行请用「完整同步」。</p>
  </div>
  <div class="action-buttons">
    <button class="btn primary" type="button" data-action="sync-quick">立即检查</button>
    <button class="btn" type="button" data-action="sync-full">完整同步</button>
    <button class="btn" type="button" data-action="topics">重建专题</button>
    <button class="btn" type="button" data-action="insights">更新研判</button>
    <button class="btn" type="button" data-action="export">导出文稿</button>
    <button class="btn" type="button" data-action="backup">备份数据库</button>
    <a class="btn ghost" href="/collections">管理文集</a>
  </div>
</section>

<section class="admin-card wide paste-card">
  <div class="paste-head">
    <div>
      <h2>粘贴正文补录</h2>
      <p class="panel-note">微信提示“环境异常”、打不开或不让下载时，在微信里打开文章、全选复制正文，粘贴到这里。正文会直接进入文稿库，并参与搜索、文集归类和专题统计；配图不会自动保存。</p>
    </div>
    <span class="paste-tag">无需网络</span>
  </div>
  <form id="paste-form" class="paste-form">
    <div class="paste-row paste-row-triple">
      <label class="paste-field grow"><span>标题</span>
        <input name="title" maxlength="200" placeholder="留空则取正文第一行">
      </label>
      <label class="paste-field"><span>发布日期</span>
        <input name="pubdate" type="date" value="{today_value}">
      </label>
      <label class="paste-field"><span>文集</span>
        <select name="collection">
          <option value="">自动识别</option>
          <option value="auto">恢复自动归类</option>
          {collection_options}
        </select>
      </label>
    </div>
    <div class="paste-row reverse">
      <label class="paste-field"><span>作者（可选）</span>
        <input name="author" maxlength="100" placeholder="如：广莫道人">
      </label>
      <label class="paste-field grow"><span>原文链接（可选）</span>
        <input name="url" inputmode="url" placeholder="https://mp.weixin.qq.com/s/…">
      </label>
    </div>
    <label class="paste-field full"><span>正文</span>
      <textarea name="content" rows="10" placeholder="把文章正文粘贴到这里。&#10;段落之间保留空行或换行即可，每行会成为一个段落。"></textarea>
    </label>
    <div class="paste-foot">
      <p class="panel-note" id="paste-msg">同一篇文稿重复粘贴会更新原记录；有原文链接时会用于对齐合集条目。文集留空时自动识别，人工选择会固定下来。微信不让下载时，优先用这里补录。</p>
      <button class="btn primary" type="submit">导入正文</button>
    </div>
  </form>
</section>

<section class="admin-grid">
  <div class="admin-card">
    <h2>手动补录链接</h2>
    <p class="panel-note">如果某篇文章没有进合集，可把公众号文章链接粘贴到这里，每行一个。导入后会立即抓取。</p>
    <form id="manual-form">
      <textarea name="urls" rows="4" placeholder="https://mp.weixin.qq.com/s/…&#10;https://mp.weixin.qq.com/s/…"></textarea>
      <button class="btn primary" type="submit">导入链接</button>
    </form>
  </div>
  <div class="admin-card">
    <h2>运行日志</h2>
    <pre class="admin-log" id="admin-log">{esc(log_text)}</pre>
  </div>
</section>

<section class="admin-card wide">
  <h2>最近采集</h2>
  <div class="table-wrap">
    <table class="run-table">
      <thead><tr><th>开始时间</th><th>状态</th><th>发现</th><th>新增</th><th>更新</th><th>说明</th></tr></thead>
      <tbody id="run-body">{_run_rows(runs)}</tbody>
    </table>
  </div>
</section>

<section class="admin-card wide quiet">
  <h2>数据位置</h2>
  <dl class="path-list">
    <div><dt>数据目录</dt><dd>{esc(cfg.data_dir)}</dd></div>
    <div><dt>内容库</dt><dd>{esc(cfg.content_db)}</dd></div>
    <div><dt>专题库</dt><dd>{esc(cfg.topics_db)}</dd></div>
    <div><dt>问答配置</dt><dd>{esc(cfg.llm_config_path)}</dd></div>
    <div><dt>问答用量</dt><dd>{esc(cfg.qa_usage_db)}</dd></div>
    <div><dt>正文与图片</dt><dd>{esc(cfg.weixin_raw_dir)}</dd></div>
    <div><dt>导出目录</dt><dd>{esc(cfg.export_dir)}</dd></div>
    <div><dt>研判报告</dt><dd>{esc(cfg.research_dir)}</dd></div>
    <div><dt>备份目录</dt><dd>{esc(cfg.backup_dir)}</dd></div>
  </dl>
  <p class="panel-note">最近一次专题扫描：{esc(str(last_scan.get("finished_at") or "尚未扫描"))}；采集状态：{esc(str(last_run.get("status") or "无记录"))}。</p>
</section>
"""
    return _shell("采集管理", "admin", body, stats, body_class="admin")


def error_page(stats: dict[str, Any], title: str, message: str,
               status_hint: str = "") -> str:
    body = f"""
<section class="error-wrap">
  <p class="eyebrow">OOPS</p>
  <h1>{esc(title)}</h1>
  <p class="hint">{esc(message)}</p>
  {f'<p class="error-hint">{esc(status_hint)}</p>' if status_hint else ''}
  <a class="btn primary" href="/">回到文稿库</a>
</section>"""
    return _shell(title, "library", body, stats)
