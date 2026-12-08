# -*- coding: utf-8 -*-
"""周报 / 月报的网页模板：列表、详情与打印版。"""
from __future__ import annotations

import re
from typing import Any

from guangmo.web.templates import _page_head, _shell, esc, safe_color

PRINT_VERSION = 1


def _overview_paragraphs(report: dict[str, Any]) -> list[str]:
    text = str(report.get("overview") or "").strip()
    parts = [part.strip() for part in re.split(r"\n\s*\n", text) if part.strip()]
    return parts or ["这一期还没有生成综述。"]


def _stats_html(report: dict[str, Any]) -> str:
    entities = report.get("entities") or {}
    chips = [
        (f"{int(report.get('article_count') or 0)}", "篇文稿"),
        (f"{int(report.get('char_count') or 0):,}", "字"),
        (f"{len(report.get('themes') or [])}", "个专题"),
        (f"{int(entities.get('total_distinct') or 0)}", "个词条"),
        (f"{int(report.get('scanned_count') or 0)}", "篇已扫描"),
    ]
    body = "".join(
        f'<span class="stat"><b>{esc(value)}</b>{esc(label)}</span>'
        for value, label in chips)
    return f'<div class="stat-row report-stat-row">{body}</div>'


def _delta_html(report: dict[str, Any]) -> str:
    previous = report.get("previous") or {}
    changes = report.get("changes") or {}
    if not previous:
        return '<p class="report-delta is-flat">这是该类型的第一份归档，暂无上期可比。</p>'
    article_delta = int(changes.get("article_delta") or 0)
    char_delta = int(changes.get("char_delta") or 0)
    if article_delta > 0:
        tone, word = "is-up", f"较上期多 {article_delta} 篇"
    elif article_delta < 0:
        tone, word = "is-down", f"较上期少 {abs(article_delta)} 篇"
    else:
        tone, word = "is-flat", "篇数与上期持平"
    char_word = ("字数增加" if char_delta > 0 else
                 "字数减少" if char_delta < 0 else "字数持平")
    return (f'<p class="report-delta {tone}">{esc(word)}；{esc(char_word)} '
            f'{abs(char_delta):,} 字。上期：'
            f'<a href="/reports?kind={esc(report.get("kind"))}">'
            f'{esc(previous.get("period_label") or previous.get("period_key"))}'
            f'</a></p>')


def _themes_html(report: dict[str, Any]) -> str:
    themes = report.get("themes") or []
    if not themes:
        return ('<p class="report-empty">这一期没有命中四个研判专题；'
                '可能更偏个案记录或方法补记。</p>')
    maximum = max(int(theme.get("mention_count") or 0)
                  for theme in themes) or 1
    items = []
    for theme in themes:
        color = safe_color(theme.get("color"))
        width = max(4, round(int(theme.get("mention_count") or 0)
                             / maximum * 100))
        words = "、".join(
            f"{esc(word.get('name'))}({int(word.get('count') or 0)})"
            for word in (theme.get("words") or [])[:5]) or "—"
        items.append(f"""
<article class="report-theme" style="--theme:{color}">
  <div class="report-theme-head">
    <strong>{esc(theme.get('name'))}</strong>
    <span>{esc(theme.get('strength'))} · {int(theme.get('article_count') or 0)} 篇 · {int(theme.get('mention_count') or 0)} 次提及</span>
  </div>
  <div class="report-theme-bar"><span style="width:{width}%"></span></div>
  <p class="report-theme-words">{words}</p>
</article>""")
    return f'<div class="report-themes">{"".join(items)}</div>'


def _entities_html(report: dict[str, Any]) -> str:
    groups = report.get("entity_groups") or []
    if not groups:
        return '<p class="report-empty">这一期还没有专题词条数据。</p>'
    blocks = []
    for group in groups:
        color = safe_color(group.get("color"))
        chips = []
        for item in (group.get("items") or [])[:14]:
            flags = ""
            if item.get("first_seen"):
                flags = '<em class="report-flag is-first">首次</em>'
            elif item.get("rare"):
                flags = '<em class="report-flag">罕见</em>'
            chips.append(
                f'<span class="report-chip" style="--chip:{color}">'
                f'{esc(item.get("name"))}<small>{int(item.get("count") or 0)}</small>'
                f'{flags}</span>')
        blocks.append(f"""
<article class="report-entity-group" style="--chip:{color}">
  <div class="report-entity-head">
    <strong>{esc(group.get("name"))}</strong>
    <span>{int(group.get("article_count") or 0)} 篇 · {int(group.get("count") or 0)} 次</span>
  </div>
  <div class="report-chips">{"".join(chips)}</div>
</article>""")
    return f'<div class="report-entity-groups">{"".join(blocks)}</div>'


def _bridges_html(report: dict[str, Any]) -> str:
    bridges = report.get("bridges") or []
    if not bridges:
        return ""
    items = []
    for bridge in bridges:
        pairs = "、".join(
            f"{esc(pair.get('a'))}×{esc(pair.get('b'))}"
            for pair in (bridge.get("pairs") or [])[:3])
        items.append(f"""
<article class="report-bridge">
  <div class="report-bridge-head">
    <span style="--chip:{safe_color(bridge.get('left_color'))}">{esc(bridge.get('left'))}</span>
    <em>↔</em>
    <span style="--chip:{safe_color(bridge.get('right_color'))}">{esc(bridge.get('right'))}</span>
  </div>
  <p>{int(bridge.get('article_count') or 0)} 篇 · {int(bridge.get('segments') or 0)} 段同段出现
     {f'；{pairs}' if pairs else ''}</p>
</article>""")
        if len(items) >= 4:
            break
    return f'<div class="report-bridges">{"".join(items)}</div>'


def _article_card(article: dict[str, Any], *, print_mode: bool = False) -> str:
    article_id = int(article.get("article_id") or 0)
    title = esc(article.get("title"))
    link = (f'<a href="/read/{article_id}">{title}</a>'
            if article_id and not print_mode else f"<strong>{title}</strong>")
    cards = "".join(
        f'<span class="report-theme-chip" style="--theme:'
        f'{safe_color(card.get("color"))}">'
        f'{esc(card.get("name"))} · {esc(card.get("strength"))}</span>'
        for card in (article.get("cards") or [])[:4])
    quotes = "".join(
        f'<li>「{esc(quote.get("text"))}」</li>'
        for quote in (article.get("quotes") or [])[:2])
    collection = ""
    if article.get("collection"):
        collection = (
            f'<span class="collection-badge" style="--collection:'
            f'{safe_color(article.get("collection_color"), "#8A8178")}">'
            f'{esc(article.get("collection"))}</span>')
    lead = (f'<blockquote class="report-lead">{esc(article.get("lead"))}</blockquote>'
            if article.get("lead") else "")
    return f"""
<article class="report-article">
  <header class="report-article-head">
    <div>
      <p class="report-article-meta">{esc(article.get('date'))} · {int(article.get('chars') or 0):,} 字
        {f' · {int(article.get("mentions") or 0)} 条提及' if article.get('mentions') else ''}</p>
      <h3>{link}</h3>
    </div>
    {collection}
  </header>
  <p class="report-article-summary">{esc(article.get('summary'))}</p>
  {lead}
  {f'<div class="report-card-chips">{cards}</div>' if cards else ''}
  {f'<ul class="report-article-quotes">{quotes}</ul>' if quotes else ''}
</article>"""


def _articles_html(report: dict[str, Any], *,
                   print_mode: bool = False) -> str:
    articles = report.get("articles") or []
    if not articles:
        return '<p class="report-empty">这一期还没有已入库的文稿。</p>'
    return "".join(_article_card(article, print_mode=print_mode)
                   for article in articles)


def _quotes_html(report: dict[str, Any], *,
                 print_mode: bool = False) -> str:
    quotes = report.get("quotes") or []
    if not quotes:
        return ""
    items = []
    for quote in quotes:
        if print_mode:
            source = f"——《{esc(quote.get('title'))}》"
        else:
            source = (
                f'<a href="/read/{int(quote.get("article_id") or 0)}">'
                f'——《{esc(quote.get("title"))}》</a>')
        items.append(f'<li><p>「{esc(quote.get("text"))}」</p>{source}</li>')
    return f'<ul class="report-quote-list">{"".join(items)}</ul>'


def reports_page(stats: dict[str, Any], data: dict[str, Any], kind: str,
                 notice: str = "", error: str = "") -> str:
    kind = "month" if kind == "month" else "week"
    label = "月报" if kind == "month" else "周报"
    periods = data.get("periods") or []
    reports = data.get("reports") or []
    options = []
    for period in periods:
        suffix = []
        if period.get("report_id"):
            suffix.append("已归档")
        suffix.append(f"{int(period.get('article_count') or 0)} 篇")
        options.append(
            f'<option value="{esc(period.get("key"))}">'
            f'{esc(period.get("label"))} · {" · ".join(suffix)}</option>')
    select_html = (f'<select name="key" aria-label="选择周期">'
                   f'{"".join(options)}</select>' if options else
                   '<p class="report-empty">库里还没有可统计的文稿。</p>')
    archive = []
    for report in reports:
        archive.append(f"""
<article class="report-archive-item">
  <div class="report-archive-main">
    <p class="report-archive-kicker">{esc(report.get('kind_label'))} · 已归档</p>
    <h2><a href="/report/{int(report.get('id'))}">{esc(report.get('title'))}</a></h2>
    <p class="report-archive-meta">{esc(report.get('period_label'))} · {int(report.get('article_count') or 0)} 篇 ·
      {int(report.get('char_count') or 0):,} 字 · 更新于 {esc(report.get('updated_at'))}</p>
  </div>
  <div class="report-archive-actions">
    <a class="report-btn ghost" href="/report/{int(report.get('id'))}">查看</a>
    <a class="report-btn" href="/report/{int(report.get('id'))}.pdf">PDF</a>
  </div>
</article>""")
    archive_html = ("".join(archive) if archive else
                    '<p class="report-empty">这一类型还没有归档报告，'
                    '选一个周期生成第一期。</p>')
    notice_html = ""
    if notice:
        notice_html = f'<p class="report-notice is-ok">{esc(notice)}</p>'
    if error:
        notice_html += f'<p class="report-notice is-error">{esc(error)}</p>'
    body = f"""
{_page_head("REPORTS", "周报月报", "按期汇总库内文稿、词条与专题归属；生成后可下载带原文附录的 PDF。")}
<div class="reports-tabs" role="tablist" aria-label="报告类型">
  <a class="reports-tab{' is-active' if kind == 'week' else ''}" href="/reports?kind=week">周报</a>
  <a class="reports-tab{' is-active' if kind == 'month' else ''}" href="/reports?kind=month">月报</a>
</div>
{notice_html}
<section class="panel report-generate">
  <div class="report-generate-copy">
    <p class="report-kicker">GENERATE · {esc(label)}</p>
    <h2>选一期，整理成{esc(label)}</h2>
    <p class="panel-note">只统计该周期内已入库的文稿；综述、词条与引用都来自库内原文，不改写结论。重复生成会覆盖同一期的最新版本。</p>
  </div>
  <form class="report-generate-form" method="post" action="/reports/generate">
    <input type="hidden" name="kind" value="{esc(kind)}">
    {select_html}
    <button type="submit"{'' if options else ' disabled'}>生成本期{esc(label)}</button>
  </form>
</section>
<section class="report-archive">
  <div class="section-head">
    <h2>{esc(label)}归档</h2>
    <span class="section-note">{len(reports)} 份</span>
  </div>
  {archive_html}
</section>"""
    return _shell(f"周报月报 · {label}", "reports", body, stats,
                  head_extra='<link rel="stylesheet" href="/static/reports.css?v=1">')


def report_page(stats: dict[str, Any], report: dict[str, Any]) -> str:
    report_id = int(report.get("id") or 0)
    pdf_href = f"/report/{report_id}.pdf"
    body = f"""
{_page_head(str(report.get('kind_label') or '报告'),
            str(report.get('title') or '知识库报告'),
            str(report.get('period_label') or ''),
            extra=f'<div class="report-hero-actions">'
                  f'<a class="report-btn" href="{pdf_href}">下载 PDF</a>'
                  f'<a class="report-btn ghost" href="/reports?kind={esc(report.get("kind"))}">返回列表</a></div>')}
{_delta_html(report)}
{_stats_html(report)}
<section class="report-overview panel">
  <p class="report-kicker">OVERVIEW · 本期综述</p>
  {"".join(f'<p>{esc(part)}</p>' for part in _overview_paragraphs(report))}
</section>
<section class="report-section">
  <div class="section-head"><h2>专题分布</h2><span class="section-note">按四张研判卡聚合</span></div>
  {_themes_html(report)}
</section>
<section class="report-section">
  <div class="section-head"><h2>词条</h2><span class="section-note">首次出现的词条标为「首次」</span></div>
  {_entities_html(report)}
</section>
{_bridges_html(report)}
<section class="report-section">
  <div class="section-head"><h2>本期文稿</h2><span class="section-note">{len(report.get('articles') or [])} 篇</span></div>
  <div class="report-articles">{_articles_html(report)}</div>
</section>
<section class="report-section">
  <div class="section-head"><h2>可回原文的引用</h2><span class="section-note">点篇名可回读全文</span></div>
  {_quotes_html(report)}
</section>
<div class="report-end-actions">
  <a class="report-btn ghost" href="/reports?kind={esc(report.get("kind"))}">返回{esc(report.get('kind_label'))}列表</a>
  <a class="report-btn" href="{pdf_href}">下载 PDF（含原文附录）</a>
</div>"""
    return _shell(f"{report.get('title') or '报告'}", "reports", body, stats,
                  body_class="report-page",
                  head_extra='<link rel="stylesheet" href="/static/reports.css?v=1">')


_PRINT_STYLE = """
@page { size: A4; margin: 17mm 16mm 18mm; }
* { box-sizing: border-box; }
body { margin: 0; color: #262d29; background: #fff;
  font-family: "Microsoft YaHei", "微软雅黑", "PingFang SC", sans-serif;
  font-size: 10.5pt; line-height: 1.75; }
h1, h2, h3 { font-family: "KaiTi", "楷体", "STKaiti", "Microsoft YaHei", serif;
  color: #1f2723; }
.report-print-cover { border-bottom: 2px solid #a8402f; padding-bottom: 14px;
  margin-bottom: 20px; }
.report-print-cover .kicker { margin: 0; color: #8a7f70; font-size: 8pt;
  letter-spacing: .24em; text-transform: uppercase; }
.report-print-cover h1 { margin: 6px 0 4px; font-size: 25pt; line-height: 1.3; }
.report-print-cover p { margin: 0; color: #6f6658; font-size: 10pt; }
.report-print-stats { display: flex; flex-wrap: wrap; gap: 7mm 12mm;
  margin: 6mm 0 8mm; padding: 4mm 5mm; background: #f7f3e9; border-radius: 3px; }
.report-print-stats span { font-size: 9pt; color: #7b7364; }
.report-print-stats b { display: block; font-size: 15pt; color: #1f2723; }
.report-print-section { margin-top: 7mm; }
.report-print-section > h2 { font-size: 14pt; border-left: 3px solid #a8402f;
  padding-left: 8px; margin: 0 0 3mm; }
.report-print-overview p { margin: 0 0 3mm; text-indent: 2em; }
.report-print-theme { border-bottom: 1px dotted #d8cfbf; padding: 2.5mm 0; }
.report-print-theme strong { font-size: 11pt; }
.report-print-theme span { color: #7b7364; font-size: 9pt; margin-left: 6px; }
.report-print-theme p { margin: 1mm 0 0; color: #6f6658; font-size: 9pt; }
.report-print-article { border-top: 1px solid #e5ddcd; padding: 4mm 0;
  break-inside: avoid; }
.report-print-article h3 { margin: 0 0 1mm; font-size: 12pt; }
.report-print-article .meta { color: #8a7f70; font-size: 8.5pt; }
.report-print-article p { margin: 1.5mm 0; }
.report-print-article blockquote { margin: 2mm 0; padding: 1.5mm 3mm;
  border-left: 2px solid #c9b896; color: #5e574c; background: #faf7ef;
  font-size: 9.5pt; }
.report-print-quote { margin: 2mm 0; padding-left: 3mm;
  border-left: 2px solid #a8402f; }
.report-print-quote p { margin: 0; font-family: "KaiTi", "楷体", serif;
  font-size: 11pt; }
.report-print-quote span { color: #8a7f70; font-size: 8.5pt; }
.report-print-original { margin-top: 7mm; border-top: 2px solid #1f2723;
  padding-top: 4mm; }
.report-print-original h2 { font-size: 16pt; }
.report-print-original article { margin-top: 6mm; break-before: auto; }
.report-print-original h3 { font-size: 13pt; margin: 0 0 2mm; }
.report-print-original p { margin: 0 0 2.6mm; text-indent: 2em;
  font-size: 10pt; }
.report-print-foot { margin-top: 8mm; padding-top: 3mm;
  border-top: 1px solid #ded5c6; color: #8a7f70; font-size: 8pt; }
"""


def report_print_page(report: dict[str, Any],
                      originals: dict[int, dict[str, Any]] | None = None) -> str:
    """生成用于浏览器打印的独立 HTML（含原文附录）。"""
    originals = originals or {}
    themes = []
    for theme in report.get("themes") or []:
        words = "、".join(
            f"{esc(word.get('name'))}({int(word.get('count') or 0)})"
            for word in (theme.get("words") or [])[:5])
        themes.append(
            f'<div class="report-print-theme"><strong>{esc(theme.get("name"))}</strong>'
            f'<span>{esc(theme.get("strength"))} · {int(theme.get("article_count") or 0)} 篇 · '
            f'{int(theme.get("mention_count") or 0)} 次提及</span>'
            f'<p>{words or "—"}</p></div>')
    articles = []
    for article in report.get("articles") or []:
        lead = (f'<blockquote>{esc(article.get("lead"))}</blockquote>'
                if article.get("lead") else "")
        articles.append(f"""
<article class="report-print-article">
  <h3>{esc(article.get('title'))}</h3>
  <p class="meta">{esc(article.get('date'))} · {int(article.get('chars') or 0):,} 字
    {f' · {esc(article.get("collection"))}' if article.get('collection') else ''}</p>
  <p>{esc(article.get('summary'))}</p>
  {lead}
</article>""")
    quotes = "".join(
        f'<div class="report-print-quote"><p>「{esc(quote.get("text"))}」</p>'
        f'<span>——《{esc(quote.get("title"))}》</span></div>'
        for quote in report.get("quotes") or [])
    original_blocks = []
    for article in report.get("articles") or []:
        article_id = int(article.get("article_id") or 0)
        original = originals.get(article_id) or {}
        text = str(original.get("text") or "").strip()
        if not text:
            continue
        paragraphs = "".join(
            f"<p>{esc(part.strip())}</p>" for part in text.split("\n")
            if part.strip())
        original_blocks.append(
            f'<article><h3>{esc(article.get("title"))}</h3>{paragraphs}</article>')
    original_html = ""
    if original_blocks:
        original_html = (
            '<section class="report-print-original"><h2>附录 · 库内原文</h2>'
            + "".join(original_blocks) + "</section>")
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>{esc(report.get('title'))}</title>
<style>{_PRINT_STYLE}</style>
</head>
<body>
<header class="report-print-cover">
  <p class="kicker">广莫知识库 · {esc(report.get('kind_label'))}</p>
  <h1>{esc(report.get('title'))}</h1>
  <p>{esc(report.get('period_label'))} · 生成于 {esc(report.get('updated_at') or report.get('generated_at'))}</p>
</header>
<div class="report-print-stats">
  <span><b>{int(report.get('article_count') or 0)}</b>篇文稿</span>
  <span><b>{int(report.get('char_count') or 0):,}</b>字</span>
  <span><b>{len(report.get('themes') or [])}</b>个专题</span>
  <span><b>{int((report.get('entities') or {}).get('total_distinct') or 0)}</b>个词条</span>
</div>
<section class="report-print-section report-print-overview">
  <h2>本期综述</h2>
  {"".join(f"<p>{esc(part)}</p>" for part in _overview_paragraphs(report))}
</section>
{f'<section class="report-print-section"><h2>专题分布</h2>{"".join(themes)}</section>' if themes else ''}
<section class="report-print-section">
  <h2>本期文稿</h2>
  {"".join(articles)}
</section>
{f'<section class="report-print-section"><h2>可回原文的引用</h2>{quotes}</section>' if quotes else ''}
{original_html}
<p class="report-print-foot">本报告由广莫知识库按库内文稿自动汇总；统计与引用均可回到原文核对，不代表作者新增表述。</p>
</body>
</html>"""
