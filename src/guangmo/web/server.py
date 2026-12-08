# -*- coding: utf-8 -*-
"""广莫知识库 · 本地网页版。

浏览页面只读；采集管理页只允许本机访问，通过 JSON 接口触发
同步、重建专题、导出和备份。默认监听 127.0.0.1。
"""
from __future__ import annotations

import argparse
import datetime
import gzip
import json
import mimetypes
import socket
import sys
import threading
import time
import traceback
import webbrowser
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, unquote, urlparse

from guangmo.collections import (
    CollectionError, classify_all, create_collection, delete_collection,
    management_articles, primary_for_article, set_article_collection,
    update_collection,
)
from guangmo.collector.paste import (
    PasteError, import_pasted_article, normalize_source_url, parse_pubdate,
)
from guangmo.collector.sync import run_sync
from guangmo.collector.weixin import normalize_url
from guangmo.core.backup import create_backup
from guangmo.core.config import Config, load_config
from guangmo.core.exporter import export_all
from guangmo.core.removal import DeleteError, delete_article
from guangmo.qa.config import ensure_template, load_llm_config
from guangmo.storage.db import connect, now, open_content
from guangmo.storage.repositories import ContentRepo
from guangmo.topics.extractor import scan_topics
from guangmo.topics.insights import refresh_insights as build_insights
from guangmo.topics.store import open_topics
from guangmo.web import report_views, templates
from guangmo.web.views import PAGE_SIZE, WebData, connect_ro

STATIC_DIR = Path(__file__).with_name("static")
STATIC_TYPES = {
    "app.css": "text/css; charset=utf-8",
    "app.js": "application/javascript; charset=utf-8",
    "people.css": "text/css; charset=utf-8",
    "people.js": "application/javascript; charset=utf-8",
    "knowledge.css": "text/css; charset=utf-8",
    "forecast.css": "text/css; charset=utf-8",
    "reports.css": "text/css; charset=utf-8",
    "favicon.svg": "image/svg+xml",
}
AVATAR_DIR = STATIC_DIR / "avatar"
AVATAR_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".json": "application/json; charset=utf-8",
    ".png": "image/png",
    ".webp": "image/webp",
    ".glb": "model/gltf-binary",
    ".vrm": "model/gltf-binary",
    ".wav": "audio/wav",
}
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp"}

ZERO_STATS = {
    "articles": 0, "chars": 0, "paragraphs": 0, "images": 0,
    "earliest": None, "latest": None, "album_total": 0,
    "album_in_scope": 0, "album_collected": 0, "album_newest": None,
    "manual_pending": 0, "last_run": None, "last_album_check": None,
    "last_refresh_date": None, "collections": 0, "uncategorized": 0,
    "entities": 0, "mentions": 0, "scanned": 0, "topics_ready": False,
    "last_scan": None,
}

CSP = ("default-src 'self'; img-src 'self' https: data: blob:; "
       "connect-src 'self' blob:; "
       "style-src 'self' 'unsafe-inline'; script-src 'self'; "
       "form-action 'self'; base-uri 'none'; frame-ancestors 'none'")

ACTION_LABELS = {
    "sync-quick": "检查新文章",
    "sync-full": "完整同步",
    "topics": "重建专题",
    "insights": "更新研判",
    "export": "导出文稿",
    "backup": "备份数据库",
}


def _first(params: dict[str, list[str]], name: str,
           default: str = "") -> str:
    values = params.get(name)
    return values[0] if values else default


def _as_int(value: str, default: int | None = None) -> int | None:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


class AdminManager:
    """串行执行采集/维护任务，并把日志保存在内存里供页面轮询。"""

    def __init__(self, cfg: Config):
        self.cfg = cfg
        self._run_lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._state = "idle"
        self._action = ""
        self._started_at = ""
        self._logs: deque[str] = deque(maxlen=800)
        self._last_result: dict[str, Any] | None = None
        self._stop = threading.Event()

    # ---------- 状态 ----------
    @property
    def busy(self) -> bool:
        return self._run_lock.locked()

    def log(self, message: str) -> None:
        stamp = datetime.datetime.now().strftime("%H:%M:%S")
        line = f"[{stamp}] {message}"
        self._logs.append(line)
        print(line, flush=True)

    def snapshot(self) -> dict[str, Any]:
        with self._state_lock:
            return {
                "state": self._state,
                "action": self._action,
                "started_at": self._started_at,
                "logs": list(self._logs),
                "last_result": self._last_result,
                "auto_sync": bool(self.cfg.auto_sync),
                "schedule_label": self.cfg.sync_schedule_label,
            }

    def run(self, action: str) -> bool:
        if action not in ACTION_LABELS:
            return False
        if not self._run_lock.acquire(blocking=False):
            return False
        with self._state_lock:
            self._state = "running"
            self._action = action
            self._started_at = now()
        self.log(f"开始：{ACTION_LABELS[action]}")
        threading.Thread(target=self._execute, args=(action,),
                         daemon=True).start()
        return True

    def _execute(self, action: str) -> None:
        ok = True
        result: Any = None
        try:
            if action in ("sync-quick", "sync-full"):
                result = run_sync(self.cfg, log=self.log,
                                  quick=(action == "sync-quick"))
                ok = not result.get("message", "").startswith("采集失败")
            elif action == "topics":
                result = self._rebuild_topics()
            elif action == "insights":
                result = self._refresh_insights()
            elif action == "export":
                result = self._export()
            elif action == "backup":
                result = self._backup()
        except Exception as exc:  # noqa: BLE001 - 后台任务兜底
            ok = False
            result = {"error": str(exc)}
            self.log(f"任务失败：{exc}")
            traceback.print_exc()
        finally:
            with self._state_lock:
                self._state = "idle"
                self._action = ""
            self._last_result = {
                "action": action, "ok": ok, "finished_at": now(),
                "result": result,
            }
            self.log(f"结束：{ACTION_LABELS.get(action, action)}")
            self._run_lock.release()

    # ---------- 具体任务 ----------
    def _rebuild_topics(self) -> dict[str, Any]:
        content = connect(self.cfg.content_db, read_only=True)
        topics = open_topics(self.cfg.topics_db)
        try:
            counts = scan_topics(content, topics, force=True, log=self.log)
        finally:
            topics.close()
            content.close()
        self.log(f"专题重建完成：扫描 {counts['scanned']} 篇，"
                 f"{counts['mentions']} 条提及。")
        try:
            writable = open_content(self.cfg.content_db)
            topic_conn = open_topics(self.cfg.topics_db)
            try:
                classify_all(writable, topic_conn, log=self.log)
            finally:
                topic_conn.close()
                writable.close()
        except Exception as exc:  # 专题已重建，归类失败单独报告
            self.log(f"文集归类失败：{exc}")
            counts["collection_error"] = str(exc)
        try:
            insights = self._refresh_insights()
            counts["insight_report"] = insights.get("path")
        except Exception as exc:  # 专题已重建，研判失败单独报告
            self.log(f"研判更新失败：{exc}")
            counts["insight_error"] = str(exc)
        return counts

    def _refresh_insights(self) -> dict[str, Any]:
        content = connect(self.cfg.content_db, read_only=True)
        topics = open_topics(self.cfg.topics_db)
        try:
            return build_insights(self.cfg, content, topics, log=self.log)
        finally:
            topics.close()
            content.close()

    def _export(self) -> dict[str, Any]:
        content = connect(self.cfg.content_db, read_only=True)
        topics = open_topics(self.cfg.topics_db)
        try:
            return export_all(ContentRepo(content), topics, self.cfg,
                              log=self.log)
        finally:
            topics.close()
            content.close()

    def _backup(self) -> dict[str, Any]:
        connections: dict[str, Any] = {}
        content = connect(self.cfg.content_db, read_only=True)
        connections["content"] = content
        topics = None
        try:
            if Path(self.cfg.topics_db).is_file():
                topics = connect(self.cfg.topics_db, read_only=True)
                connections["topics"] = topics
            folder = create_backup(self.cfg, connections)
            self.log(f"备份完成：{folder}")
            return {"folder": folder}
        finally:
            if topics is not None:
                topics.close()
            content.close()

    # ---------- 自动检查 ----------
    def start_auto(self) -> None:
        if not self.cfg.auto_sync:
            self.log("自动检查已关闭（config.toml: auto_sync=false）。")
            return
        threading.Thread(target=self._auto_loop, daemon=True).start()
        self.log(f"自动检查已启动：{self.cfg.sync_schedule_label} 完整采集一次，"
                 "服务启动时也会立即采集。")

    def _auto_loop(self) -> None:
        startup_pending = True
        while not self._stop.is_set():
            try:
                if not self.busy:
                    action = self._auto_due(force=startup_pending)
                    if action:
                        if self.run(action):
                            startup_pending = False
                    else:
                        startup_pending = False
            except Exception as exc:  # noqa: BLE001
                self.log(f"自动检查异常：{exc}")
            self._stop.wait(30)

    def _auto_due(self, force: bool = False) -> str:
        """到点返回完整采集；force=True 用于服务启动后的首次检查。"""
        try:
            conn = connect_ro(self.cfg.content_db)
            try:
                rows = conn.execute(
                    "SELECT key, value FROM meta WHERE key IN "
                    "('album_full_synced','last_album_check_at')").fetchall()
            finally:
                conn.close()
        except Exception:
            return "sync-full"
        meta = {str(r["key"]): str(r["value"]) for r in rows}
        if meta.get("album_full_synced") != "1":
            return "sync-full"
        if force:
            return "sync-full"
        last = meta.get("last_album_check_at") or ""
        try:
            checked = datetime.datetime.strptime(last, "%Y-%m-%d %H:%M:%S")
        except ValueError:
            return "sync-full"
        # 最近一个“周一 10:00”之后还没采过，就补采；否则等下一个计划时刻。
        if checked < self.cfg.scheduled_sync_slot():
            return "sync-full"
        return ""

    def stop(self) -> None:
        self._stop.set()


class WebHandler(BaseHTTPRequestHandler):
    server_version = "GuangmoKB-Web/1.0"
    protocol_version = "HTTP/1.1"

    def __init__(self, *args, data: WebData, manager: AdminManager,
                 **kwargs):
        self.data = data
        self.manager = manager
        super().__init__(*args, **kwargs)

    # ---------- HTTP 方法 ----------
    def do_GET(self) -> None:  # noqa: N802
        self._dispatch("GET")

    def do_HEAD(self) -> None:  # noqa: N802
        self._dispatch("HEAD")

    def do_POST(self) -> None:  # noqa: N802
        self._dispatch("POST")

    def do_PUT(self) -> None:  # noqa: N802
        self._method_not_allowed()

    def do_DELETE(self) -> None:  # noqa: N802
        self._method_not_allowed()

    def do_PATCH(self) -> None:  # noqa: N802
        self._method_not_allowed()

    def _method_not_allowed(self) -> None:
        body = "不支持的请求方法。\n".encode("utf-8")
        self._send(405, body, "text/plain; charset=utf-8",
                   extra={"Allow": "GET, HEAD, POST"})

    # ---------- 日志 ----------
    def log_message(self, fmt: str, *args) -> None:
        sys.stdout.write("[web] %s\n" % (fmt % args))
        sys.stdout.flush()

    # ---------- 路由 ----------
    def _dispatch(self, method: str) -> None:
        try:
            parsed = urlparse(self.path)
            segments = [unquote(s) for s in parsed.path.split("/") if s]
            params = parse_qs(parsed.query, keep_blank_values=True)

            if method == "POST":
                self._post(segments)
                return

            if not segments:
                self._library(params)
            elif segments == ["search"]:
                self._search(params)
            elif segments == ["topics"]:
                self._topics(params)
            elif segments == ["collections"]:
                self._collections_page()
            elif segments == ["insights"]:
                self._insights()
            elif segments == ["briefs"]:
                self._briefs()
            elif segments == ["reports"]:
                self._reports(params)
            elif (len(segments) == 2 and segments[0] == "report"
                  and segments[1].endswith(".pdf")):
                self._report_pdf(segments[1][:-4])
            elif len(segments) == 2 and segments[0] == "report":
                self._report(segments[1])
            elif segments == ["people"]:
                self._people(params)
            elif segments == ["api", "people"]:
                self._api_people(params)
            elif segments == ["knowledge"]:
                self._knowledge(params, "")
            elif len(segments) == 2 and segments[0] == "knowledge":
                self._knowledge(params, segments[1])
            elif segments == ["api", "knowledge"]:
                self._api_knowledge(params)
            elif segments == ["forecast"]:
                self._forecast(params)
            elif parsed.path == "/avatar":
                self._send(302, b"", "text/plain; charset=utf-8",
                           extra={"Location": "/avatar/"})
            elif segments and segments[0] == "avatar":
                self._avatar(segments[1:])
            elif segments == ["ask"]:
                self._ask()
            elif segments == ["ask", "usage"]:
                self._ask_usage()
            elif segments == ["admin"]:
                self._admin()
            elif segments == ["admin", "status"]:
                self._admin_status()
            elif segments == ["health"]:
                self._health()
            elif segments in (["favicon.ico"], ["favicon.svg"]):
                self._favicon()
            elif (len(segments) == 3 and segments[0] == "brief"
                  and segments[2] == "md"):
                self._brief_md(segments[1])
            elif len(segments) == 2 and segments[0] == "brief":
                self._brief(segments[1])
            elif len(segments) == 2 and segments[0] == "read":
                self._read(segments[1], params)
            elif len(segments) == 2 and segments[0] == "text":
                self._text(segments[1])
            elif len(segments) == 2 and segments[0] == "static":
                self._static(segments[1])
            elif (len(segments) == 4 and segments[0] == "media"
                  and segments[1] == "article"):
                self._media(segments[2], segments[3])
            else:
                self._not_found()
        except (BrokenPipeError, ConnectionResetError):
            return
        except FileNotFoundError as exc:
            self._error(503, "数据库未找到", str(exc))
        except Exception:  # noqa: BLE001 - 顶层兜底，避免线程崩溃
            traceback.print_exc()
            self._error(500, "服务出错了", "请查看启动窗口里的错误信息。")

    def _post(self, segments: list[str]) -> None:
        if segments == ["reports", "generate"]:
            self._report_generate()
            return
        if segments == ["forecast", "save"]:
            self._forecast_save()
            return
        if (len(segments) == 4 and segments[0] == "insight"
                and segments[1] == "card" and segments[3] == "ai"):
            self._theme_ai_post(segments[2])
            return
        if segments == ["ask"]:
            self._ask_post()
            return
        if segments == ["ask", "test"]:
            self._ask_test()
            return
        if segments == ["avatar", "api", "ask"]:
            self._avatar_ask()
            return
        self._admin_post(segments)

    def _admin_post(self, segments: list[str]) -> None:
        if not self._is_loopback():
            self._send_json(403, {"ok": False, "error": "采集管理仅限本机访问"})
            return
        if self.headers.get("X-GM-Admin") != "1":
            self._send_json(403, {"ok": False, "error": "缺少管理请求标记"})
            return
        ctype = (self.headers.get("Content-Type") or "").lower()
        if not ctype.startswith("application/json"):
            self._send_json(415, {"ok": False, "error": "只接受 JSON 请求"})
            return
        origin = self.headers.get("Origin")
        if origin:
            host = urlparse(origin).hostname or ""
            if host not in ("127.0.0.1", "localhost", "::1"):
                self._send_json(403, {"ok": False, "error": "来源不被允许"})
                return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length > 2 * 1024 * 1024:
            self._send_json(413, {"ok": False, "error": "请求过大"})
            return
        try:
            payload = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(payload, dict):
                raise ValueError
        except (ValueError, json.JSONDecodeError):
            self._send_json(400, {"ok": False, "error": "请求格式不正确"})
            return

        if segments == ["admin", "sync"]:
            mode = str(payload.get("mode") or "quick")
            action = "sync-full" if mode == "full" else "sync-quick"
            if not self.manager.run(action):
                self._send_json(409, {"ok": False, "error": "已有任务在运行"})
                return
            self._send_json(200, {"ok": True, "action": action})
            return
        if segments in (["admin", "topics"], ["admin", "insights"],
                        ["admin", "export"], ["admin", "backup"]):
            action = segments[1]
            if not self.manager.run(action):
                self._send_json(409, {"ok": False, "error": "已有任务在运行"})
                return
            self._send_json(200, {"ok": True, "action": action})
            return
        if segments == ["admin", "paste"]:
            self._import_paste(payload)
            return
        if segments == ["admin", "delete"]:
            self._delete_article(payload)
            return
        if segments == ["admin", "collection"]:
            self._set_article_collection(payload)
            return
        if segments == ["admin", "collection", "create"]:
            self._create_collection(payload)
            return
        if segments == ["admin", "collection", "update"]:
            self._update_collection(payload)
            return
        if segments == ["admin", "collection", "delete"]:
            self._delete_collection(payload)
            return
        if segments == ["admin", "manual"]:
            urls = payload.get("urls") or []
            if isinstance(urls, str):
                urls = urls.splitlines()
            registered = self._register_manual(urls)
            if not registered:
                self._send_json(400, {"ok": False,
                                      "error": "没有识别到有效的公众号文章链接"})
                return
            started = self.manager.run("sync-quick")
            self._send_json(200, {"ok": True, "registered": registered,
                                  "sync_started": started})
            return
        self._not_found()

    def _same_origin(self) -> bool:
        fetch_site = (self.headers.get("Sec-Fetch-Site") or "").lower()
        if fetch_site == "cross-site":
            return False
        origin = self.headers.get("Origin")
        if not origin:
            return True
        host = (urlparse(origin).hostname or "").lower()
        request_host = (self.headers.get("Host") or "").split(":")[0].lower()
        return host in ("127.0.0.1", "localhost", "::1", request_host)


    def _read_form(self, label: str = "问答请求") -> dict[str, list[str]] | None:
        ctype = (self.headers.get("Content-Type") or "").lower()
        if not ctype.startswith("application/x-www-form-urlencoded"):
            self._send_json(415, {"ok": False,
                                  "error": f"{label}只接受表单提交"})
            return None
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length > 8192:
            self._send_json(413, {"ok": False, "error": "请求过大"})
            return None
        raw = self.rfile.read(length) if length > 0 else b""
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            self._send_json(400, {"ok": False, "error": "请求编码不正确"})
            return None
        return parse_qs(text, keep_blank_values=True)

    def _ask(self) -> None:
        stats = self._stats()
        page = self.data.qa_page_data()
        self._send(200, templates.ask_page(stats, page))

    def _ask_usage(self) -> None:
        self._send_json(200, self.data.qa_usage())

    def _ask_post(self) -> None:
        if not self._same_origin():
            self._send_json(403, {"ok": False, "error": "来源不被允许"})
            return
        form = self._read_form()
        if form is None:
            return
        question = _first(form, "q").strip()
        result = self.data.ask(question)
        if self.headers.get("X-Partial") == "1":
            html_doc = templates.ask_result_html(result)
        else:
            page = self.data.qa_page_data()
            html_doc = templates.ask_page(self._stats(), page, question, result)
        self._send(200, html_doc,
                   extra={"X-Ask-Ok": "1" if result.get("ok") else "0"})

    def _ask_test(self) -> None:
        if not self._same_origin():
            self._send_json(403, {"ok": False, "error": "来源不被允许"})
            return
        ctype = (self.headers.get("Content-Type") or "").lower()
        if not ctype.startswith("application/json"):
            self._send_json(415, {"ok": False, "error": "测试接口只接受 JSON"})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length > 4096:
            self._send_json(413, {"ok": False, "error": "请求过大"})
            return
        if length:
            self.rfile.read(length)
        self._send_json(200, self.data.qa_test())

    def _import_paste(self, payload: dict[str, Any]) -> None:
        """把粘贴的正文直接入库，并补做专题扫描、文集归类和研判更新。"""
        if self.manager.busy:
            self._send_json(409, {"ok": False,
                                  "error": "后台任务正在运行，请等它结束后再导入"})
            return
        title = str(payload.get("title") or "").strip()
        content = str(payload.get("content") or "")
        author = str(payload.get("author") or "").strip()
        raw_url = str(payload.get("url") or "").strip()
        if len(title) > 200:
            self._send_json(400, {"ok": False, "error": "标题过长"})
            return
        if not content.strip():
            self._send_json(400, {"ok": False, "error": "请先粘贴文章正文"})
            return
        source_url = normalize_source_url(raw_url) if raw_url else ""
        if raw_url and not source_url:
            self._send_json(400, {"ok": False,
                                  "error": "原文链接必须是公众号文章地址，或留空"})
            return
        raw_pubdate = str(payload.get("pubdate") or "").strip()
        pubdate = parse_pubdate(raw_pubdate)
        if raw_pubdate and pubdate is None:
            self._send_json(400, {"ok": False,
                                  "error": "发布日期格式不正确，请使用 YYYY-MM-DD"})
            return
        if pubdate is None:
            pubdate = int(time.time())
        raw_collection = str(payload.get("collection") or "").strip()

        cfg = self.manager.cfg
        conn = open_content(cfg.content_db)
        try:
            if raw_collection and raw_collection != "auto":
                exists = conn.execute(
                    "SELECT 1 FROM collections WHERE code=?",
                    (raw_collection,)).fetchone()
                if exists is None:
                    self._send_json(
                        400, {"ok": False, "error": "所选文集不存在，请刷新页面"})
                    return
            try:
                result = import_pasted_article(
                    conn, cfg, title=title, content=content,
                    pubdate=pubdate, author=author, source_url=source_url,
                    log=self.manager.log)
            except PasteError as exc:
                self._send_json(400, {"ok": False, "error": str(exc)})
                return

            counts = {"scanned": 0, "mentions": 0, "skipped": 0}
            if result["status"] != "unchanged":
                try:
                    topics = open_topics(cfg.topics_db)
                    try:
                        counts = scan_topics(conn, topics,
                                             log=self.manager.log)
                        classify_all(conn, topics, log=self.manager.log)
                        build_insights(cfg, conn, topics,
                                       log=self.manager.log)
                    finally:
                        topics.close()
                except Exception as exc:  # noqa: BLE001 - 正文已入库
                    self.manager.log(
                        f"正文已入库，但专题/研判更新失败：{exc}")
                    result["warning"] = (
                        "正文已入库，但专题或研判更新失败；"
                        "可稍后在采集管理页点「重建专题」或「更新研判」。")

            current = primary_for_article(conn, result["article_id"])
            if current:
                result["collection"] = current
            if raw_collection:
                extra_topics = None
                try:
                    if raw_collection == "auto":
                        extra_topics = open_topics(cfg.topics_db)
                    result["collection"] = set_article_collection(
                        conn, result["article_id"], raw_collection,
                        topics_conn=extra_topics)
                except CollectionError as exc:
                    note = f"正文已入库，但文集设置失败：{exc}"
                    result["warning"] = (
                        result.get("warning", "") + " " + note).strip()
                finally:
                    if extra_topics is not None:
                        extra_topics.close()

            repo = ContentRepo(conn)
            with conn:
                run_id = repo.start_run("paste")
                repo.finish_run(
                    run_id, found=1,
                    new=1 if result["status"] == "new" else 0,
                    updated=1 if result["status"] == "updated" else 0,
                    skipped=1 if result["status"] == "unchanged" else 0,
                    message=f"粘贴正文《{result['title']}》")
            result["topics"] = counts
        finally:
            conn.close()
        self._send_json(200, {"ok": True, **result})

    def _delete_article(self, payload: dict[str, Any]) -> None:
        """删除单篇文章；文件移入回收站，数据库和专题记录一并清理。"""
        if self.manager.busy:
            self._send_json(409, {"ok": False,
                                  "error": "后台任务正在运行，请等它结束后再删除"})
            return
        try:
            article_id = int(payload.get("article_id") or 0)
        except (TypeError, ValueError):
            article_id = 0
        if article_id <= 0:
            self._send_json(400, {"ok": False, "error": "缺少有效的文章编号"})
            return

        cfg = self.manager.cfg
        conn = open_content(cfg.content_db)
        topics = None
        try:
            topics = open_topics(cfg.topics_db)
            result = delete_article(
                conn, cfg, article_id, topics_conn=topics,
                log=self.manager.log)
        except DeleteError as exc:
            self._send_json(404, {"ok": False, "error": str(exc)})
            return
        except Exception as exc:  # noqa: BLE001 - 删除失败要返回可读信息
            self.manager.log(f"删除文章失败：{exc}")
            self._send_json(500, {"ok": False, "error": f"删除失败：{exc}"})
            return
        finally:
            if topics is not None:
                topics.close()
            conn.close()
        self._send_json(200, {"ok": True, **result})

    def _set_article_collection(self, payload: dict[str, Any]) -> None:
        """人工指定文章文集；选择 auto 时恢复自动归类。"""
        try:
            article_id = int(payload.get("article_id") or 0)
        except (TypeError, ValueError):
            article_id = 0
        if article_id <= 0:
            self._send_json(400, {"ok": False, "error": "缺少有效的文章编号"})
            return
        code = str(payload.get("collection") or "").strip()
        cfg = self.manager.cfg
        conn = open_content(cfg.content_db)
        topics = None
        try:
            if not code or code == "auto":
                topics = open_topics(cfg.topics_db)
            result = set_article_collection(
                conn, article_id, code, topics_conn=topics)
        except CollectionError as exc:
            self._send_json(400, {"ok": False, "error": str(exc)})
            return
        except Exception as exc:  # noqa: BLE001 - 归类失败要返回可读信息
            self.manager.log(f"调整文集失败：{exc}")
            self._send_json(500, {"ok": False, "error": f"调整文集失败：{exc}"})
            return
        finally:
            if topics is not None:
                topics.close()
            conn.close()
        self._send_json(200, {"ok": True, **result})

    def _create_collection(self, payload: dict[str, Any]) -> None:
        conn = open_content(self.cfg_db())
        try:
            item = create_collection(
                conn,
                name=str(payload.get("name") or ""),
                description=str(payload.get("description") or ""),
                color=str(payload.get("color") or ""))
        except CollectionError as exc:
            self._send_json(400, {"ok": False, "error": str(exc)})
            return
        except Exception as exc:  # noqa: BLE001
            self.manager.log(f"新建文集失败：{exc}")
            self._send_json(500, {"ok": False, "error": f"新建文集失败：{exc}"})
            return
        finally:
            conn.close()
        self._send_json(200, {"ok": True, "collection": item})

    def _update_collection(self, payload: dict[str, Any]) -> None:
        conn = open_content(self.cfg_db())
        try:
            item = update_collection(
                conn,
                code=str(payload.get("code") or ""),
                name=str(payload.get("name") or ""),
                description=str(payload.get("description") or ""),
                color=str(payload.get("color") or ""))
        except CollectionError as exc:
            self._send_json(400, {"ok": False, "error": str(exc)})
            return
        except Exception as exc:  # noqa: BLE001
            self.manager.log(f"修改文集失败：{exc}")
            self._send_json(500, {"ok": False, "error": f"修改文集失败：{exc}"})
            return
        finally:
            conn.close()
        self._send_json(200, {"ok": True, "collection": item})

    def _delete_collection(self, payload: dict[str, Any]) -> None:
        conn = open_content(self.cfg_db())
        try:
            result = delete_collection(
                conn, str(payload.get("code") or ""))
        except CollectionError as exc:
            self._send_json(400, {"ok": False, "error": str(exc)})
            return
        except Exception as exc:  # noqa: BLE001
            self.manager.log(f"删除文集失败：{exc}")
            self._send_json(500, {"ok": False, "error": f"删除文集失败：{exc}"})
            return
        finally:
            conn.close()
        self._send_json(200, {"ok": True, **result})

    def _register_manual(self, raw_urls: list[Any]) -> int:
        valid: list[str] = []
        for raw in raw_urls[:50]:
            url = normalize_url(str(raw or ""))
            if url and url not in valid:
                valid.append(url)
        if not valid:
            return 0
        conn = open_content(self.cfg_db())
        try:
            repo = ContentRepo(conn)
            with conn:
                for url in valid:
                    repo.register_manual_link(url)
            self.manager.log(f"已登记 {len(valid)} 个手动链接。")
        finally:
            conn.close()
        return len(valid)

    def cfg_db(self) -> str:
        return self.data.cfg.content_db

    def _is_loopback(self) -> bool:
        host = (self.client_address[0] or "").lower()
        return (host in ("127.0.0.1", "::1", "localhost")
                or host.startswith("127."))

    # ---------- 页面 ----------
    def _stats(self) -> dict:
        try:
            return self.data.stats()
        except Exception:  # noqa: BLE001 - 统计失败不影响错误页
            return dict(ZERO_STATS)

    def _library(self, params: dict[str, list[str]]) -> None:
        stats = self.data.stats()
        month = _first(params, "month").strip() or None
        collection = _first(params, "collection").strip() or None
        keyword = _first(params, "q").strip()
        page = _as_int(_first(params, "page"), 1) or 1
        articles, total = self.data.list_articles(
            month=month, keyword=keyword, page=page, page_size=PAGE_SIZE,
            collection=collection)
        months = self.data.months()
        collections = self.data.collections()
        html_doc = templates.library_page(
            stats, months, articles, total, page, month, keyword, PAGE_SIZE,
            collections=collections, collection=collection)
        self._send(200, html_doc)

    def _search(self, params: dict[str, list[str]]) -> None:
        stats = self.data.stats()
        keyword = _first(params, "q").strip()
        results = self.data.search(keyword, limit=80) if keyword else []
        self._send(200, templates.search_page(stats, keyword, results))

    def _topics(self, params: dict[str, list[str]]) -> None:
        stats = self.data.stats()
        dimension = _first(params, "dim").strip() or None
        entity_id = _as_int(_first(params, "entity"))
        overview = self.data.topics_overview(dimension, entity_id)
        self._send(200, templates.topics_page(stats, overview))

    def _insights(self) -> None:
        stats = self.data.stats()
        overview = self.data.insights_overview()
        self._send(200, templates.insights_page(stats, overview))

    def _collections_page(self) -> None:
        stats = self.data.stats()
        self._send(200, templates.collections_page(
            stats, self.data.collections(), self.data.management_articles()))

    def _briefs(self) -> None:
        stats = self.data.stats()
        briefs = self.data.briefs(limit=60)
        self._send(200, templates.briefs_page(stats, briefs))

    def _brief(self, raw_id: str) -> None:
        article_id = _as_int(raw_id)
        if not article_id:
            self._not_found()
            return
        item = self.data.brief(article_id)
        if not item:
            self._not_found("这篇文章不存在或已被移除。")
            return
        stats = self.data.stats()
        self._send(200, templates.brief_page(stats, item))

    def _brief_md(self, raw_id: str) -> None:
        article_id = _as_int(raw_id)
        text = self.data.brief_markdown(article_id) if article_id else None
        if text is None:
            self._not_found()
            return
        self._send(200, text.encode("utf-8"), "text/plain; charset=utf-8",
                   extra={"Cache-Control": "no-store"})

    # ---------- 周报 / 月报 ----------
    def _reports(self, params: dict[str, list[str]]) -> None:
        kind = _first(params, "kind").strip() or "week"
        if kind not in ("week", "month"):
            kind = "week"
        notice = ("报告已生成并归档。"
                  if _first(params, "saved").strip() else "")
        data = self.data.reports_index(kind)
        self._send(200, report_views.reports_page(
            self._stats(), data, kind, notice=notice))

    def _report(self, raw_id: str) -> None:
        report_id = _as_int(raw_id)
        report = self.data.report_detail(report_id) if report_id else None
        if not report:
            self._not_found("这份报告不存在，可能还没有生成。")
            return
        self._send(200, report_views.report_page(self._stats(), report))

    def _report_pdf(self, raw_id: str) -> None:
        report_id = _as_int(raw_id)
        report = self.data.report_detail(report_id) if report_id else None
        if not report:
            self._not_found("这份报告不存在，可能还没有生成。")
            return
        try:
            path = self.data.report_pdf(report_id)
        except Exception as exc:  # noqa: BLE001 - PDF 引擎失败要给出可读提示
            traceback.print_exc()
            self._error(500, "PDF 生成失败",
                        f"{type(exc).__name__}: {exc}")
            return
        if path is None or not path.is_file():
            self._error(500, "PDF 生成失败", "没有生成可下载的文件。")
            return
        filename = f"{report.get('title') or '知识库报告'}.pdf"
        disposition = (f'attachment; filename="report-{int(report_id)}.pdf"; '
                       f"filename*=UTF-8''{quote(filename)}")
        self._send(200, path.read_bytes(), "application/pdf",
                   extra={"Content-Disposition": disposition,
                          "Cache-Control": "no-store"})

    def _report_generate(self) -> None:
        """生成一期报告并归档；只允许本机浏览器操作。"""
        if not self._is_loopback():
            self._send(403, "只允许在运行服务的电脑上生成报告。\n",
                       "text/plain; charset=utf-8")
            return
        if not self._same_origin():
            self._send(403, "来源不被允许。\n", "text/plain; charset=utf-8")
            return
        if self.headers.get("Transfer-Encoding"):
            self._send(415, "不接受分块请求。\n", "text/plain; charset=utf-8")
            return
        form = self._read_form("报告生成请求")
        if form is None:
            return
        kind = _first(form, "kind").strip()
        key = _first(form, "key").strip()
        result = self.data.generate_report(kind, key)
        if not result.get("ok"):
            data = self.data.reports_index(kind)
            self._send(400, report_views.reports_page(
                self._stats(), data, kind,
                error=str(result.get("error") or "生成失败。")))
            return
        self._send(303, b"", "text/plain; charset=utf-8",
                   extra={"Location": f"/report/{int(result['id'])}"})

    def _people(self, params: dict[str, list[str]]) -> None:
        stats = self._stats()
        until = _first(params, "until").strip()
        graph = self.data.people_graph(until)
        self._send(200, templates.people_page(stats, graph))

    def _api_people(self, params: dict[str, list[str]]) -> None:
        until = _first(params, "until").strip()
        self._send_json(200, self.data.people_graph(until))

    def _knowledge(self, params: dict[str, list[str]],
                   collection: str = "") -> None:
        stats = self._stats()
        scope = collection or _first(params, "collection").strip()
        chapter = _first(params, "chapter").strip()
        show_all = _first(params, "all").strip() in ("1", "true", "yes")
        graph = self.data.knowledge_graph(scope, chapter, show_all=show_all)
        self._send(200, templates.knowledge_page(stats, graph, show_all=show_all))

    def _api_knowledge(self, params: dict[str, list[str]]) -> None:
        collection = _first(params, "collection").strip()
        chapter = _first(params, "chapter").strip()
        show_all = _first(params, "all").strip() in ("1", "true", "yes")
        self._send_json(200, self.data.knowledge_graph(
            collection, chapter, show_all=show_all))

    def _forecast(self, params: dict[str, list[str]]) -> None:
        stats = self._stats()
        data = self.data.forecast_data()
        saved = _first(params, "saved").strip() == "1"
        self._send(200, templates.forecast_page(stats, data, saved=saved))

    def _theme_ai_post(self, card_id: str) -> None:
        if not self._same_origin():
            self._send(403, "来源不被允许。\n", "text/plain; charset=utf-8")
            return
        if self.headers.get("Transfer-Encoding"):
            self._send(415, "不接受分块请求。\n", "text/plain; charset=utf-8")
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length > 8192:
            self._send(413, "请求过大。\n", "text/plain; charset=utf-8")
            return
        if length > 0:
            self.rfile.read(length)
        view, result = self.data.theme_ai_generate(card_id)
        if result.get("ok"):
            self._send(303, "", extra={
                "Location": f"/insights#card-{card_id}"})
            return
        stats = self._stats()
        error = dict(result)
        error["card_id"] = card_id
        self._send(200, templates.insights_page(stats, view, ai_error=error))

    def _forecast_save(self) -> None:
        if not self._is_loopback():
            self._send(403, "只允许在运行服务的电脑上存档。\n",
                       "text/plain; charset=utf-8")
            return
        if not self._same_origin():
            self._send(403, "来源不被允许。\n", "text/plain; charset=utf-8")
            return
        if self.headers.get("Transfer-Encoding"):
            self._send(415, "不接受分块请求。\n", "text/plain; charset=utf-8")
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length > 8192:
            self._send(413, "请求过大。\n", "text/plain; charset=utf-8")
            return
        if length > 0:
            self.rfile.read(length)
        result = self.data.forecast_save()
        if not result.get("ok"):
            stats = self._stats()
            data = self.data.forecast_data()
            self._send(400, templates.forecast_page(
                stats, data, error=str(result.get("error") or "存档失败")))
            return
        self._send(303, "", extra={"Location": "/forecast?saved=1"})

    def _read(self, raw_id: str, params: dict[str, list[str]]) -> None:
        article_id = _as_int(raw_id)
        if not article_id:
            self._not_found()
            return
        reader = self.data.reader(article_id)
        if not reader:
            self._not_found("这篇文章不存在或已被移除。")
            return
        stats = self.data.stats()
        keyword = _first(params, "q").strip()
        self._send(200, templates.reader_page(
            stats, reader, keyword, collections=self.data.collections()))

    def _text(self, raw_id: str) -> None:
        article_id = _as_int(raw_id)
        text = self.data.full_text(article_id) if article_id else None
        if text is None:
            self._not_found()
            return
        self._send(200, text.encode("utf-8"), "text/plain; charset=utf-8",
                   extra={"Cache-Control": "no-store"})

    def _admin(self) -> None:
        if not self._is_loopback():
            self._error(403, "仅限本机访问",
                        "采集管理只允许在运行服务的这台电脑上打开。")
            return
        stats = self.data.stats()
        runs = self.data.recent_runs(10)
        html_doc = templates.admin_page(
            stats, self.data.cfg, self.manager.snapshot(), runs,
            collections=self.data.collections())
        self._send(200, html_doc)

    def _admin_status(self) -> None:
        if not self._is_loopback():
            self._send_json(403, {"ok": False, "error": "仅限本机访问"})
            return
        payload = self.manager.snapshot()
        payload["ok"] = True
        self._send_json(200, payload)

    def _health(self) -> None:
        try:
            stats = self.data.stats()
            qa_config = load_llm_config(self.data.cfg.data_dir)
            payload = {"status": "ok", "articles": stats["articles"],
                       "collections": stats.get("collections", 0),
                       "entities": stats["entities"],
                       "mentions": stats["mentions"],
                       "qa_configured": qa_config.key_configured,
                       "sync_running": self.manager.busy}
        except Exception as exc:  # noqa: BLE001
            payload = {"status": "error", "message": str(exc)}
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send(200, body, "application/json; charset=utf-8",
                   extra={"Cache-Control": "no-store"})

    # ---------- 数字人 ----------
    def _avatar(self, parts: list[str]) -> None:
        if parts == ["api", "scripts"]:
            try:
                scripts = self.data.avatar_scripts()
            except Exception as exc:  # noqa: BLE001 - 讲稿失败要可读
                traceback.print_exc()
                self._send_json(500, {"ok": False,
                                      "error": f"讲稿读取失败：{exc}"})
                return
            self._send_json(200, {"ok": True, "scripts": scripts})
            return

        if not parts:
            parts = ["index.html"]
        if (any(part in ("", ".", "..") or "/" in part or "\\" in part
                for part in parts)):
            self._not_found()
            return
        try:
            base = AVATAR_DIR.resolve()
            path = (base.joinpath(*parts)).resolve()
            path.relative_to(base)
        except (OSError, ValueError):
            self._not_found()
            return
        if not path.is_file():
            self._not_found()
            return
        content_type = AVATAR_TYPES.get(path.suffix.lower())
        if not content_type:
            self._not_found()
            return
        extra = {"Cache-Control": "no-cache"}
        if path.suffix.lower() == ".html":
            extra["Cache-Control"] = "no-store"
        self._send(200, path.read_bytes(), content_type, extra=extra)

    def _avatar_ask(self) -> None:
        if not self._same_origin():
            self._send_json(403, {"ok": False, "error": "来源不被允许"})
            return
        if self.headers.get("Transfer-Encoding"):
            self._send_json(415, {"ok": False, "error": "不接受分块请求"})
            return
        ctype = (self.headers.get("Content-Type") or "").lower()
        if not ctype.startswith("application/json"):
            self._send_json(415, {"ok": False, "error": "只接受 JSON 请求"})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length > 8192:
            self._send_json(413, {"ok": False, "error": "请求过大"})
            return
        try:
            payload = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(payload, dict):
                raise ValueError
        except (ValueError, json.JSONDecodeError):
            self._send_json(400, {"ok": False, "error": "请求格式不正确"})
            return
        try:
            result = self.data.avatar_ask(str(payload.get("question") or ""))
        except Exception as exc:  # noqa: BLE001 - 问答失败要可读
            traceback.print_exc()
            self._send_json(500, {"ok": False,
                                  "error": f"问答失败：{exc}"})
            return
        self._send_json(200, result)

    # ---------- 静态资源 ----------
    def _static(self, name: str) -> None:
        content_type = STATIC_TYPES.get(name)
        if not content_type:
            self._not_found()
            return
        path = STATIC_DIR / name
        if not path.is_file():
            self._not_found()
            return
        self._send(200, path.read_bytes(), content_type,
                   extra={"Cache-Control": "no-cache"})

    def _favicon(self) -> None:
        path = STATIC_DIR / "favicon.svg"
        if not path.is_file():
            self._not_found()
            return
        self._send(200, path.read_bytes(), "image/svg+xml",
                   extra={"Cache-Control": "public, max-age=86400"})

    def _media(self, raw_id: str, filename: str) -> None:
        article_id = _as_int(raw_id)
        if not article_id:
            self._not_found()
            return
        path = self.data.media_file(article_id, filename)
        if not path:
            self._not_found()
            return
        suffix = path.suffix.lower()
        if suffix not in IMAGE_SUFFIXES:
            self._not_found()
            return
        stat = path.stat()
        etag = f'"{int(stat.st_mtime)}-{stat.st_size}"'
        if self.headers.get("If-None-Match") == etag:
            self._send(304, b"", "text/plain; charset=utf-8",
                       extra={"ETag": etag,
                              "Cache-Control": "public, max-age=86400"})
            return
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        self._send(200, path.read_bytes(), content_type,
                   extra={"ETag": etag,
                          "Cache-Control": "public, max-age=86400"})

    # ---------- 响应 ----------
    def _not_found(self, message: str = "这个地址没有对应的内容。") -> None:
        stats = self._stats()
        html_doc = templates.error_page(stats, "页面不存在", message)
        self._send(404, html_doc)

    def _error(self, status: int, title: str, message: str) -> None:
        stats = self._stats()
        html_doc = templates.error_page(stats, title, message)
        self._send(status, html_doc)

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8",
                   extra={"Cache-Control": "no-store"})

    def _send(self, status: int, body: bytes | str,
              content_type: str = "text/html; charset=utf-8",
              extra: dict[str, str] | None = None) -> None:
        if isinstance(body, str):
            body = body.encode("utf-8")

        headers = dict(extra or {})
        if content_type.startswith("text/html"):
            headers.setdefault("Cache-Control", "no-store")

        if status == 304:
            self.send_response(status)
            self._security_headers()
            for key, value in headers.items():
                self.send_header(key, value)
            self.end_headers()
            return

        compressible = (content_type.startswith("text/") or
                        content_type.startswith("application/json") or
                        content_type.startswith("application/javascript"))
        if (compressible and len(body) > 1024
                and "gzip" in self.headers.get("Accept-Encoding", "")):
            body = gzip.compress(body, compresslevel=6)
            gzipped = True
        else:
            gzipped = False

        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        if gzipped:
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Vary", "Accept-Encoding")
        self._security_headers()
        for key, value in headers.items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD" and body:
            self.wfile.write(body)

    def _security_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", CSP)


class LocalServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False


def _handler_factory(data: WebData, manager: AdminManager):
    def factory(*args, **kwargs):
        return WebHandler(*args, data=data, manager=manager, **kwargs)
    return factory


def _lan_addresses() -> list[str]:
    addresses: set[str] = set()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            addresses.add(sock.getsockname()[0])
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None,
                                       socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith("127."):
                addresses.add(ip)
    except OSError:
        pass
    return sorted(addresses)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="广莫知识库 · 本地网页版")
    parser.add_argument("--host", default="127.0.0.1",
                        help="监听地址，默认 127.0.0.1；局域网访问用 0.0.0.0")
    parser.add_argument("--port", type=int, default=8771,
                        help="端口，默认 8771（被占用时自动顺延）")
    parser.add_argument("--data-dir", default="",
                        help="覆盖 config.toml 中的数据目录")
    parser.add_argument("--no-browser", action="store_true",
                        help="启动后不自动打开浏览器")
    parser.add_argument("--no-auto-sync", action="store_true",
                        help="本次启动不启用自动检查")
    args = parser.parse_args(argv)

    cfg = load_config()
    if args.data_dir:
        cfg.data_dir = str(Path(args.data_dir).expanduser().resolve())
    Path(cfg.data_dir).mkdir(parents=True, exist_ok=True)
    content = open_content(cfg.content_db)
    topics = open_topics(cfg.topics_db)
    try:
        classify_all(content, topics, log=print)
    finally:
        topics.close()
        content.close()
    ensure_template(cfg.data_dir)
    qa_config = load_llm_config(cfg.data_dir)
    data = WebData(cfg)

    manager = AdminManager(cfg)
    if not args.no_auto_sync:
        manager.start_auto()

    handler = _handler_factory(data, manager)
    server = None
    last_error: OSError | None = None
    for port in range(max(1, args.port), max(1, args.port) + 20):
        try:
            server = LocalServer((args.host, port), handler)
            break
        except OSError as exc:
            last_error = exc
    if server is None:
        print(f"无法启动服务：{last_error}", file=sys.stderr)
        return 1
    actual_port = server.server_address[1]

    if args.host in ("0.0.0.0", ""):
        local_url = f"http://127.0.0.1:{actual_port}/"
    else:
        local_url = f"http://{args.host}:{actual_port}/"

    print()
    print("  广莫知识库 · 本地网页版")
    print("  " + "-" * 46)
    print(f"  数据目录：{cfg.data_dir}")
    print(f"  本机访问：{local_url}")
    print(f"  智能问答：{local_url}ask")
    print(f"  采集管理：{local_url}admin")
    if qa_config.key_configured:
        print(f"  问答模型：{qa_config.model}（Key 已配置，{qa_config.key_source}）")
    else:
        print(f"  问答模型：未配置 API Key，请在 {qa_config.path} 填写")
    if args.host in ("0.0.0.0", ""):
        for ip in _lan_addresses():
            print(f"  局域网访问：http://{ip}:{actual_port}/")
        print("  提示：采集管理仍只允许本机访问。")
    if actual_port != args.port:
        print(f"  端口 {args.port} 被占用，已改用 {actual_port}。")
    print("  按 Ctrl+C 停止。")
    print(flush=True)

    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(local_url)).start()

    try:
        server.serve_forever(poll_interval=0.3)
    except KeyboardInterrupt:
        print("\n服务已停止。")
    finally:
        manager.stop()
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
