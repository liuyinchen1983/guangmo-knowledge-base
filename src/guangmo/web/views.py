# -*- coding: utf-8 -*-
"""网页版的数据访问层。

浏览页面全部以 mode=ro 打开 SQLite；写入只发生在采集管理页调用的
同步/导出/备份动作中，由 server.py 单独控制。
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from guangmo.core.config import Config, load_config
from guangmo.qa import service as qa_service
from guangmo.qa import usage as qa_usage
from guangmo.qa.config import ensure_template, load_llm_config
from guangmo.storage.repositories import ContentRepo
from guangmo.topics import brief as brief_mod
from guangmo.topics import forecast as forecast_mod
from guangmo.topics import knowledge as knowledge_mod
from guangmo.topics import people as people_mod
from guangmo.topics import reports as report_lib
from guangmo.topics import store as topic_store
from guangmo.topics import theme_ai
from guangmo.topics.insights import build_view

PAGE_SIZE = 12
MENTION_LIMIT = 300
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp"}


def connect_ro(path: str | Path) -> sqlite3.Connection:
    """以只读 URI 打开数据库，物理上禁止写入。"""
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"数据库不存在：{p}")
    conn = sqlite3.connect(f"{p.as_uri()}?mode=ro", uri=True, timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


class WebData:
    def __init__(self, config: Config | None = None):
        self.cfg = config or load_config()

    # ---------- 连接 ----------
    @contextmanager
    def content(self) -> Iterator[sqlite3.Connection]:
        conn = connect_ro(self.cfg.content_db)
        try:
            yield conn
        finally:
            conn.close()

    @contextmanager
    def topics(self) -> Iterator[sqlite3.Connection]:
        conn = connect_ro(self.cfg.topics_db)
        try:
            yield conn
        finally:
            conn.close()

    # ---------- 概况 ----------
    def stats(self) -> dict[str, Any]:
        with self.content() as conn:
            repo = ContentRepo(conn)
            stats = repo.stats()
            stats["last_album_check"] = repo.meta_get("last_album_check_at")
            stats["last_refresh_date"] = repo.meta_get("last_refresh_date")
        stats.update({"entities": 0, "mentions": 0, "scanned": 0,
                      "topics_ready": False, "last_scan": None})
        try:
            with self.topics() as conn:
                totals = topic_store.topic_totals(conn)
                stats["last_scan"] = topic_store.last_scan_run(conn)
            stats.update(totals)
            stats["topics_ready"] = bool(totals["mentions"] or totals["scanned"])
        except (sqlite3.Error, OSError):
            pass
        return stats

    def months(self) -> list[dict[str, Any]]:
        with self.content() as conn:
            return ContentRepo(conn).months()

    def recent_runs(self, limit: int = 10) -> list[dict[str, Any]]:
        with self.content() as conn:
            return ContentRepo(conn).recent_runs(limit)

    # ---------- 文稿库 ----------
    def list_articles(self, month: str | None = None, keyword: str = "",
                      page: int = 1, page_size: int = PAGE_SIZE,
                      collection: str | None = None
                      ) -> tuple[list[dict[str, Any]], int]:
        with self.content() as conn:
            return ContentRepo(conn).list_articles(
                month=month, keyword=keyword, page=page, page_size=page_size,
                collection=collection)

    def collections(self) -> list[dict[str, Any]]:
        with self.content() as conn:
            return ContentRepo(conn).collection_stats()

    def management_articles(self) -> list[dict[str, Any]]:
        from guangmo.collections import management_articles
        with self.content() as conn:
            return management_articles(conn)

    # ---------- 搜索 ----------
    def search(self, keyword: str, limit: int = 80) -> list[dict[str, Any]]:
        keyword = (keyword or "").strip()
        if not keyword:
            return []
        with self.content() as conn:
            return ContentRepo(conn).search(keyword, limit=limit)

    # ---------- 阅读器 ----------
    def reader(self, article_id: int) -> dict[str, Any] | None:
        with self.content() as conn:
            repo = ContentRepo(conn)
            row = repo.get_article_by_id(article_id)
            if not row:
                return None
            article = dict(row)
            raw_blocks = [dict(b) for b in repo.get_blocks(article_id)]
            older, newer = repo.prev_next(article_id)
            collection = repo.collection_for_article(article_id)

        blocks: list[dict[str, Any]] = []
        for block in raw_blocks:
            if block["kind"] == "image":
                src = ""
                filename = block.get("image_file") or ""
                if filename:
                    src = f"/media/article/{article_id}/{filename}"
                elif (block.get("image_url") or "").startswith(("https://", "http://")):
                    src = block["image_url"]
                if src:
                    blocks.append({"type": "image", "src": src})
                continue
            text = (block.get("text") or "").strip()
            if text:
                blocks.append({"type": "text", "text": text,
                               "seq": int(block["seq_no"])})
        return {
            "article": article,
            "blocks": blocks,
            "topics": self.topics_for_article(article_id),
            "collection": collection,
            "older": older,
            "newer": newer,
        }

    def topics_for_article(self, article_id: int) -> list[dict[str, Any]]:
        try:
            with self.topics() as conn:
                rows = conn.execute(
                    "SELECT e.id, e.name, d.name AS dimension_name, d.color, "
                    "COUNT(*) AS mention_count "
                    "FROM topic_mentions m "
                    "JOIN topic_entities e ON e.id=m.entity_id "
                    "JOIN topic_dimensions d ON d.code=e.dimension_code "
                    "WHERE m.article_id=? GROUP BY e.id "
                    "ORDER BY mention_count DESC, e.name LIMIT 30",
                    (article_id,)).fetchall()
            return [dict(r) for r in rows]
        except (sqlite3.Error, OSError):
            return []

    def full_text(self, article_id: int) -> str | None:
        with self.content() as conn:
            return ContentRepo(conn).full_text(article_id)

    # ---------- 智能问答 ----------
    def qa_page_data(self) -> dict[str, Any]:
        _path, _created = ensure_template(self.cfg.data_dir)
        cfg = load_llm_config(self.cfg.data_dir)
        return {
            "config": cfg.public(),
            "usage": qa_usage.summary(self.cfg.data_dir),
        }

    def ask(self, question: str) -> dict[str, Any]:
        ensure_template(self.cfg.data_dir)
        cfg = load_llm_config(self.cfg.data_dir)
        with self.content() as content, self.topics() as topics:
            return qa_service.ask_question(
                self.cfg.data_dir, content, topics, question, cfg)

    def qa_test(self) -> dict[str, Any]:
        ensure_template(self.cfg.data_dir)
        cfg = load_llm_config(self.cfg.data_dir)
        return qa_service.test_connection(self.cfg.data_dir, cfg)

    def qa_usage(self) -> dict[str, Any]:
        ensure_template(self.cfg.data_dir)
        cfg = load_llm_config(self.cfg.data_dir)
        return {
            "ok": True,
            "usage": qa_usage.summary(self.cfg.data_dir),
            "config": cfg.public(),
        }

    # ---------- 数字人 ----------
    def avatar_scripts(self) -> list[dict[str, Any]]:
        """把研判卡和原文证据整理成口播段落；不另写结论，不改写引文。"""
        scripts: list[dict[str, Any]] = []
        view = self.insights_overview()
        if view.get("ready"):
            core = view.get("core") or {}
            segments: list[dict[str, Any]] = []
            if core.get("one_liner"):
                segments.append({"kicker": "总览", "text": core["one_liner"],
                                 "quote": False})
            for paragraph in core.get("summary") or []:
                text = str(paragraph or "").strip()
                if text:
                    segments.append({"kicker": "总览", "text": text,
                                     "quote": False})
            if segments:
                scripts.append({
                    "id": "core",
                    "label": str(core.get("title") or "全书总览"),
                    "kicker": "总览 · 结论先行",
                    "intro": str(core.get("one_liner") or ""),
                    "segments": segments,
                })
            for card in view.get("cards") or []:
                card_segments: list[dict[str, Any]] = []
                thesis = str(card.get("thesis") or "").strip()
                kicker = str(card.get("kicker") or "").strip()
                if thesis:
                    card_segments.append({
                        "kicker": f"{kicker} · 命题", "text": thesis,
                        "quote": False,
                    })
                for evidence in (card.get("evidence") or [])[:3]:
                    quote = str(evidence.get("quote") or "").strip()
                    if not quote:
                        continue
                    card_segments.append({
                        "kicker": "原文证据",
                        "text": quote,
                        "quote": True,
                        "source": {
                            "title": str(evidence.get("article_title") or ""),
                            "note": str(evidence.get("note") or ""),
                        },
                    })
                implications = [str(item).strip()
                                for item in card.get("implications") or []
                                if str(item).strip()]
                if implications:
                    card_segments.append({
                        "kicker": "研判",
                        "text": "这意味着：" + "；".join(implications[:3]) + "。",
                        "quote": False,
                    })
                if card_segments:
                    scripts.append({
                        "id": str(card.get("id") or f"card-{len(scripts)}"),
                        "label": str(card.get("title") or "一段研判"),
                        "kicker": kicker,
                        "intro": thesis,
                        "segments": card_segments,
                    })
        if scripts:
            return scripts

        # 研判尚未生成时，退回到单篇简报，仍然只讲库里的摘要与原句。
        for brief in self.briefs(limit=6):
            brief_segments: list[dict[str, Any]] = []
            summary = str(brief.get("summary") or "").strip()
            if summary:
                brief_segments.append({"kicker": "单篇简报", "text": summary,
                                       "quote": False})
            lead = str(brief.get("lead") or "").strip()
            if lead:
                brief_segments.append({
                    "kicker": "原文", "text": lead, "quote": True,
                    "source": {"title": str(brief.get("title") or ""),
                               "note": "文章开头"},
                })
            for quote in (brief.get("quotes") or [])[:3]:
                text = str(quote.get("text") or "").strip()
                if text:
                    brief_segments.append({
                        "kicker": "原文", "text": text, "quote": True,
                        "source": {
                            "title": str(brief.get("title") or ""),
                            "note": "、".join(quote.get("entities") or []),
                        },
                    })
            if brief_segments:
                scripts.append({
                    "id": f"brief-{int(brief['article_id'])}",
                    "label": str(brief.get("title") or "一篇文稿"),
                    "kicker": "单篇简报",
                    "intro": summary,
                    "segments": brief_segments,
                })
        if scripts:
            return scripts

        # 最后退回到最近几篇原文的首段，仍然可点回原文核对。
        articles, _total = self.list_articles(page=1, page_size=5)
        for article in articles:
            article_id = int(article["id"])
            reader = self.reader(article_id)
            texts = [block.get("text", "") for block in
                     (reader or {}).get("blocks") or []
                     if block.get("type") == "text"]
            segments = []
            for text in texts[:2]:
                clean = re.sub(r"\s+", " ", str(text or "")).strip()
                if clean:
                    segments.append({
                        "kicker": "原文", "text": clean, "quote": True,
                        "source": {"title": str(article.get("title") or ""),
                                   "note": "原文段落"},
                    })
            if segments:
                scripts.append({
                    "id": f"article-{article_id}",
                    "label": str(article.get("title") or "一篇文稿"),
                    "kicker": "原文共读",
                    "intro": "直接读一段库里的原文。",
                    "segments": segments,
                })
        return scripts

    def _avatar_local_answer(self, question: str) -> dict[str, Any] | None:
        """不调用模型，直接取检索到的原文段落拼成有出处的回答。"""
        try:
            with self.content() as content, self.topics() as topics:
                result = qa_service.retrieve(
                    content, topics, question, max_chars=6000)
        except (sqlite3.Error, OSError, ValueError):
            return None
        passages = list(result.passages)[:3]
        if not passages:
            return None
        lines: list[str] = []
        citations: list[dict[str, Any]] = []
        for index, passage in enumerate(passages, 1):
            snippet = re.sub(r"\s+", " ", passage.text or "").strip()
            short = (snippet if len(snippet) <= 180
                     else snippet[:180].rstrip() + "…")
            lines.append(f"{index}. {short}（《{passage.title}》）")
            citations.append({
                "ref": passage.ref,
                "title": passage.title,
                "quote": short,
                "article_id": int(passage.article_id),
                "verified": True,
            })
        answer = "库里相关的原话有这几段：\n" + "\n".join(lines)
        return {
            "ok": True,
            "answer": answer,
            "citations": citations,
            "gaps": [],
            "mode": "local",
        }

    def avatar_ask(self, question: str) -> dict[str, Any]:
        question = " ".join(str(question or "").split())
        if not question:
            return {"ok": False, "error": "请先写下想问的问题。"}
        if len(question) > qa_service.MAX_QUESTION_CHARS:
            return {"ok": False,
                    "error": f"问题请控制在 "
                             f"{qa_service.MAX_QUESTION_CHARS} 字以内。"}
        result = self.ask(question)
        if result.get("ok"):
            citations: list[dict[str, Any]] = []
            seen: set[tuple[int, int]] = set()
            for item in result.get("citations") or []:
                passage = item.get("passage") or {}
                article_id = int(passage.get("article_id") or 0)
                seq_no = int(passage.get("seq_no") or 0)
                key = (article_id, seq_no)
                if key in seen:
                    continue
                seen.add(key)
                quote = str(item.get("quote") or passage.get("text") or "")
                quote = re.sub(r"\s+", " ", quote).strip()
                if len(quote) > 120:
                    quote = quote[:120].rstrip() + "…"
                citations.append({
                    "ref": str(item.get("ref") or ""),
                    "title": str(passage.get("title") or "库内文稿"),
                    "quote": quote,
                    "article_id": article_id or None,
                    "verified": bool(item.get("verified")),
                })
            return {
                "ok": True,
                "answer": result.get("answer") or "",
                "citations": citations,
                "gaps": result.get("gaps") or [],
                "mode": "llm",
            }

        local = self._avatar_local_answer(question)
        if local is not None:
            if result.get("error_kind") != "missing_key":
                local["note"] = "问答模型暂时不可用，以下直接摘录库内原文。"
            return local
        return {
            "ok": False,
            "error": result.get("error") or "没有找到有据的回答。",
            "error_kind": result.get("error_kind") or "",
        }

    # ---------- 专题库 ----------
    def topics_overview(self, dimension: str | None = None,
                        entity_id: int | None = None) -> dict[str, Any]:
        empty = {"ready": False, "dimensions": [], "total_mentions": 0,
                 "dimension": None, "entities": [], "entity": None,
                 "mentions": [], "selected_id": None, "totals": {}}
        try:
            with self.topics() as conn:
                dimensions = topic_store.dimension_stats(conn)
                if not dimensions:
                    return empty
                valid = {d["code"] for d in dimensions}
                if dimension not in valid:
                    dimension = None

                if entity_id:
                    entity = topic_store.entity_by_id(conn, int(entity_id))
                    if entity:
                        dimension = entity["dimension_code"]
                else:
                    entity = None
                entities = topic_store.entity_stats(conn, dimension)
                if entity is None:
                    pick = next((e for e in entities if e["mention_count"]),
                                entities[0] if entities else None)
                    if pick:
                        entity = topic_store.entity_by_id(conn, int(pick["id"]))
                if entity is None:
                    dimension = None

                mentions: list[dict[str, Any]] = []
                if entity:
                    mentions = topic_store.mentions(
                        conn, int(entity["id"]), limit=MENTION_LIMIT)
                totals = topic_store.topic_totals(conn)
        except (sqlite3.Error, OSError):
            return empty

        meta = self._article_meta_many(
            {int(m["article_id"]) for m in mentions})
        for mention in mentions:
            info = meta.get(int(mention["article_id"]))
            mention["article_title"] = info["title"] if info else "（已移除）"

        selected_id = int(entity["id"]) if entity else None
        if entity:
            entity = dict(entity)
            entity["mention_count"] = len(mentions)
            entity["article_count"] = len(
                {int(m["article_id"]) for m in mentions})

        return {
            "ready": True,
            "dimensions": dimensions,
            "total_mentions": sum(int(d["mention_count"]) for d in dimensions),
            "dimension": dimension,
            "entities": entities,
            "entity": entity,
            "mentions": mentions,
            "selected_id": selected_id,
            "totals": totals,
        }

    # ---------- 专题研判 ----------
    def insights_overview(self) -> dict[str, Any]:
        try:
            with self.content() as content, self.topics() as topics:
                view = build_view(content, topics)
        except (sqlite3.Error, OSError, FileNotFoundError):
            return {"ready": False}
        try:
            theme_ai.attach(view, self.cfg.data_dir)
        except (OSError, sqlite3.Error, ValueError):
            pass
        return view

    def theme_ai_generate(self, card_id: str) -> tuple[dict[str, Any],
                                                     dict[str, Any]]:
        view = self.insights_overview()
        if not view.get("ready"):
            return view, {"ok": False, "error": "研判还没有生成。",
                          "error_kind": "empty"}
        result = theme_ai.generate(view, self.cfg.data_dir, card_id)
        return self.insights_overview(), result

    # ---------- 文章简报 ----------
    def briefs(self, limit: int = 50) -> list[dict[str, Any]]:
        try:
            with self.content() as content, self.topics() as topics:
                return brief_mod.build_latest_briefs(content, topics,
                                                     limit=limit)
        except (sqlite3.Error, OSError, FileNotFoundError):
            return []

    def brief(self, article_id: int) -> dict[str, Any] | None:
        try:
            with self.content() as content, self.topics() as topics:
                return brief_mod.build_brief(content, topics, article_id)
        except (sqlite3.Error, OSError, FileNotFoundError):
            return None

    def brief_markdown(self, article_id: int) -> str | None:
        item = self.brief(article_id)
        return brief_mod.render_markdown(item) if item else None

    # ---------- 周报 / 月报 ----------
    def reports_index(self, kind: str = "week") -> dict[str, Any]:
        kind = "month" if kind == "month" else "week"
        try:
            with self.content() as content, self.topics() as topics:
                periods = report_lib.available_periods(content, topics, kind)
                reports = report_lib.list_reports(topics, kind)
        except (sqlite3.Error, OSError, FileNotFoundError):
            periods, reports = [], []
        return {"kind": kind, "periods": periods, "reports": reports}

    def report_detail(self, report_id: int) -> dict[str, Any] | None:
        try:
            with self.topics() as topics:
                return report_lib.get_report(topics, report_id)
        except (sqlite3.Error, OSError, FileNotFoundError):
            return None

    def report_originals(self, report: dict[str, Any]) -> dict[int, dict[str, Any]]:
        try:
            with self.content() as content:
                return report_lib.load_originals(content, report)
        except (sqlite3.Error, OSError, FileNotFoundError):
            return {}

    def generate_report(self, kind: str, key: str) -> dict[str, Any]:
        """生成并归档一期报告；专题库需要可写，因此单独打开连接。"""
        try:
            kind = report_lib.clean_kind(kind)
            report_lib.period_bounds(kind, key)
        except report_lib.ReportError as exc:
            return {"ok": False, "error": str(exc)}
        topics = None
        try:
            with self.content() as content:
                topics = topic_store.open_topics(self.cfg.topics_db)
                report = report_lib.build_report(content, topics, kind, key)
                if not report.get("article_count"):
                    return {"ok": False,
                            "error": "这一期还没有已入库的文稿，换一个周期试试。"}
                report_id = report_lib.save_report(topics, report)
                return {"ok": True, "id": report_id}
        except report_lib.ReportError as exc:
            return {"ok": False, "error": str(exc)}
        except (sqlite3.Error, OSError) as exc:
            return {"ok": False, "error": f"报告生成失败：{exc}"}
        finally:
            if topics is not None:
                topics.close()

    def report_pdf(self, report_id: int) -> Path | None:
        """按报告快照生成 PDF；内容未变时复用缓存。"""
        from guangmo.core.pdf import html_to_pdf
        from guangmo.web import report_views

        report = self.report_detail(report_id)
        if not report:
            return None
        out_dir = Path(self.cfg.data_dir) / "reports"
        out_dir.mkdir(parents=True, exist_ok=True)
        raw = json.dumps(report, ensure_ascii=False, sort_keys=True)
        token = hashlib.sha1(
            f"{raw}|v{report_views.PRINT_VERSION}".encode("utf-8")
        ).hexdigest()[:12]
        path = out_dir / (
            f"report-{int(report_id)}-{token}-v{report_views.PRINT_VERSION}.pdf")
        if path.is_file() and path.stat().st_size >= 512:
            return path
        originals = self.report_originals(report)
        html_text = report_views.report_print_page(report, originals)
        html_to_pdf(html_text, path)
        return path

    def reports_markdown(self, report_id: int) -> str | None:
        report = self.report_detail(report_id)
        return report_lib.render_markdown(report) if report else None

    # ---------- 动向研判 ----------
    def forecast_data(self) -> dict[str, Any]:
        try:
            with self.content() as content, self.topics() as topics:
                return forecast_mod.build_forecast(
                    content, topics, self.cfg.data_dir)
        except (sqlite3.Error, OSError, FileNotFoundError) as exc:
            return {"ready": False, "reason": f"研判数据读取失败：{exc}",
                    "hooks": [], "candidates": [], "ledger": [],
                    "momentum": {}, "stats": {}, "corpus": {}, "mode": {}}

    def forecast_save(self) -> dict[str, Any]:
        data = self.forecast_data()
        if not data.get("ready"):
            return {"ok": False, "error": data.get("reason") or "没有可存档的研判"}
        return forecast_mod.save_forecast(self.cfg.data_dir, data)

    # ---------- 知识图谱 ----------
    def knowledge_graph(self, collection: str = "", chapter: str = "",
                        show_all: bool = False) -> dict[str, Any]:
        limit = 0 if show_all else knowledge_mod.DEFAULT_LIMIT
        try:
            with self.content() as content, self.topics() as topics:
                return knowledge_mod.build_knowledge_graph(
                    content, topics, collection=collection,
                    chapter=chapter, limit=limit)
        except (sqlite3.Error, OSError, FileNotFoundError) as exc:
            return {
                "ready": False,
                "reason": f"图谱数据读取失败：{exc}",
                "nodes": [], "edges": [], "categories": [],
                "collections": [], "chapters": [], "articles": [],
                "stats": {}, "narrator": {},
                "scope": {
                    "collection": collection,
                    "collection_name": collection or "全库",
                    "chapter": chapter, "chapter_label": "",
                },
                "months": [], "timeline_months": [],
                "catalog_warning": "",
                "limit": 0,
                "default_limit": knowledge_mod.DEFAULT_LIMIT,
            }

    # ---------- 关系图谱 ----------
    def people_graph(self, until: str = "") -> dict[str, Any]:
        extra, warnings = people_mod.load_extra(
            Path(self.cfg.data_dir) / "people.json")
        try:
            with self.content() as content, self.topics() as topics:
                graph = people_mod.build_people_graph(
                    content, topics, extra=extra, until=until)
        except (sqlite3.Error, OSError, FileNotFoundError) as exc:
            return {"ready": False, "reason": f"关系数据读取失败：{exc}",
                    "narrator": people_mod.NARRATOR, "nodes": [], "edges": [],
                    "categories": [], "months": [], "until": "",
                    "selected_month": "", "timeline_months": [],
                    "stats": {}, "catalog_warning": ""}
        if warnings:
            graph["catalog_warning"] = " ".join(
                [graph.get("catalog_warning") or ""] + warnings).strip()
        return graph

    def _article_meta_many(self, ids: set[int]) -> dict[int, dict[str, Any]]:
        if not ids:
            return {}
        placeholders = ",".join("?" * len(ids))
        with self.content() as conn:
            rows = conn.execute(
                "SELECT id, title, pubdate FROM articles "
                f"WHERE id IN ({placeholders})", list(ids)).fetchall()
        return {int(r["id"]): dict(r) for r in rows}

    # ---------- 静态媒体 ----------
    def media_file(self, article_id: int, filename: str) -> Path | None:
        """返回文章配图的本地路径；只允许文章目录内的直接文件名。"""
        if not filename or Path(filename).name != filename:
            return None
        if Path(filename).suffix.lower() not in IMAGE_SUFFIXES:
            return None
        with self.content() as conn:
            row = ContentRepo(conn).get_article_by_id(article_id)
        if not row:
            return None
        base = Path(self.cfg.weixin_raw_dir, "articles",
                    str(row["article_key"])).resolve()
        target = (base / filename).resolve()
        try:
            target.relative_to(base)
        except ValueError:
            return None
        return target if target.is_file() else None
