# -*- coding: utf-8 -*-
"""采集编排：合集发现 → 按起始日期过滤 → 单篇抓取 → 增量专题扫描。"""
from __future__ import annotations

import time
from dataclasses import asdict, dataclass
from typing import Any, Callable

from guangmo.collector.album import fetch_all, fetch_entries
from guangmo.collector.weixin import (
    RateLimited, article_key, fetch_article, normalize_url, save_article,
)
from guangmo.core.config import Config
from guangmo.storage.db import now, open_content, today
from guangmo.storage.repositories import ContentRepo


@dataclass
class SyncResult:
    found: int = 0
    new: int = 0
    updated: int = 0
    unchanged: int = 0
    failed: int = 0
    album_total: int = 0
    in_scope: int = 0
    message: str = ""

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _fetch_with_backoff(url: str, log: Callable[[str], None],
                        wait_seconds: int = 60) -> dict[str, Any]:
    try:
        return fetch_article(url)
    except RateLimited as exc:
        log(f"  命中微信验证（{exc}），等待 {wait_seconds} 秒后重试一次…")
        time.sleep(wait_seconds)
        return fetch_article(url)


def run_sync(cfg: Config, log: Callable[[str], None] = print,
             since_ts: int | None = None, refresh_days: int | None = None,
             force: bool = False, limit: int | None = None,
             quick: bool = False, dry_run: bool = False,
             retry_wait: int = 60) -> dict[str, Any]:
    """执行一次采集。

    quick=True 只拉合集第一页判断有没有新文章，适合手动快速检查；
    quick=False 会完整读取合集，用于首次建立索引、每周自动采集和启动补采。
    """
    since_ts = cfg.since_ts if since_ts is None else int(since_ts)
    refresh_days = cfg.refresh_days if refresh_days is None else int(refresh_days)
    result = SyncResult()
    conn = open_content(cfg.content_db)
    repo = ContentRepo(conn)
    with conn:
        run_id = repo.start_run("sync")
    processed_keys: set[str] = set()

    try:
        log(f"检查合集（起点 {cfg.since[:10]}，模式：{'快速' if quick else '完整'}）…")
        if quick:
            entries = fetch_entries(
                cfg.biz, cfg.album_id, reverse=True, count=20, max_pages=1,
                stop_before_ts=since_ts, delay=1.2, log=log)
        else:
            entries = fetch_all(cfg.biz, cfg.album_id, count=10,
                                delay=1.2, log=log)
        with conn:
            repo.upsert_album_entries(entries, since_ts)
            if not quick:
                repo.meta_set("album_full_synced", "1")
            repo.meta_set("last_album_check_at", now())
        stats = repo.album_stats()
        result.album_total = int(stats["total"])
        result.in_scope = int(stats["in_scope"])
        max_ct = max((int(e.get("create_time") or 0) for e in entries), default=0)
        last_seen = int(repo.meta_get("album_last_seen_ts") or 0)

        manual = [dict(r) for r in repo.pending_manual_links(limit or 50)]
        if quick and max_ct <= last_seen and not manual:
            with conn:
                repo.meta_set("last_album_check_at", now())
            result.message = "没有新文章"
            with conn:
                repo.finish_run(run_id, found=0, skipped=1,
                                message=result.message)
            log("没有新文章。")
            return result.as_dict()

        queue: list[dict[str, Any]] = []
        seen_urls: set[str] = set()
        for item in repo.album_missing():
            url = normalize_url(item.get("url") or "")
            if not url or url in seen_urls:
                continue
            seen_urls.add(url)
            queue.append({"url": url, "key": item["article_key"],
                          "title": item.get("title") or "", "source": "album"})
        for item in manual:
            raw_url = str(item.get("url") or "")
            url = normalize_url(raw_url)
            if not url:
                with conn:
                    repo.mark_manual_link(raw_url, "failed",
                                          error="不是公众号文章链接")
                result.failed += 1
                continue
            if url in seen_urls:
                continue
            seen_urls.add(url)
            queue.append({"url": url, "key": "", "title": "", "source": "manual"})
        if limit:
            queue = queue[:max(1, int(limit))]
        result.found = len(queue)
        log(f"发现 {result.in_scope} 篇在收录范围内，待抓取 {len(queue)} 篇。")

        if dry_run:
            for item in queue:
                log(f"  [预演] {item['title'] or item['url']}")
            result.message = "预演完成，未写入"
            with conn:
                repo.finish_run(run_id, found=result.found,
                                message=result.message)
            return result.as_dict()

        aborted = False
        for index, item in enumerate(queue, 1):
            log(f"[{index}/{len(queue)}] {item['title'] or item['url']}")
            if item["source"] == "manual":
                with conn:
                    repo.mark_manual_link(item["url"], "pending")
            try:
                art = _fetch_with_backoff(item["url"], log,
                                          wait_seconds=retry_wait)
                status = save_article(conn, cfg, art, item["url"], force=force,
                                      log=log)
                processed_keys.add(article_key(art, item["url"]))
                if status == "new":
                    result.new += 1
                elif status == "updated":
                    result.updated += 1
                else:
                    result.unchanged += 1
                if item["source"] == "manual":
                    with conn:
                        repo.mark_manual_link(item["url"], "imported",
                                              title=art["title"])
            except Exception as exc:  # 单篇失败不阻断整批
                result.failed += 1
                message = str(exc)[:300]
                log(f"  失败：{message}")
                if item["source"] == "manual":
                    with conn:
                        repo.mark_manual_link(
                            item["url"],
                            "pending" if isinstance(exc, RateLimited)
                            else "failed",
                            error=message)
                if isinstance(exc, RateLimited):
                    log("  为避免持续触发验证，本轮剩余文章留待下次。")
                    aborted = True
                    break
            if index < len(queue):
                time.sleep(max(1.0, cfg.article_delay))

        # 每天复查最近入库的文章，发现作者修改
        if refresh_days > 0:
            checked_today = repo.meta_get("last_refresh_date") == today()
            if not checked_today:
                rows = repo.recent_for_refresh(refresh_days,
                                               today() + " 00:00:00")
                log(f"复查最近 {refresh_days} 天的文章（{len(rows)} 篇）…")
                for row in rows:
                    if row.get("article_key") in processed_keys:
                        continue
                    url = normalize_url(row.get("source_url") or "")
                    if not url:
                        continue
                    try:
                        art = _fetch_with_backoff(url, log,
                                                  wait_seconds=retry_wait)
                        status = save_article(conn, cfg, art, url, force=False,
                                              log=log)
                        if status == "updated":
                            result.updated += 1
                        elif status == "unchanged":
                            result.unchanged += 1
                    except Exception as exc:
                        log(f"  复查失败：{exc}")
                        if isinstance(exc, RateLimited):
                            aborted = True
                            break
                    time.sleep(max(1.0, cfg.article_delay))
                if not aborted:
                    with conn:
                        repo.meta_set("last_refresh_date", today())

        if result.new or result.updated:
            classified = False
            try:
                from guangmo.topics.extractor import scan_topics
                from guangmo.topics.store import open_topics
                topics_conn = open_topics(cfg.topics_db)
                try:
                    counts = scan_topics(conn, topics_conn, log=log)
                    log(f"专题扫描：{counts['scanned']} 篇，"
                        f"{counts['mentions']} 条提及。")
                    try:
                        from guangmo.collections import classify_all
                        classify_all(conn, topics_conn, log=log)
                        classified = True
                    except Exception as exc:  # 分类失败不影响采集
                        log(f"文集归类失败：{exc}")
                    try:
                        from guangmo.topics.insights import refresh_insights
                        refresh_insights(cfg, conn, topics_conn, log=log)
                    except Exception as exc:  # 研判失败不影响采集
                        log(f"研判更新失败：{exc}")
                finally:
                    topics_conn.close()
            except Exception as exc:  # 专题失败不影响采集
                log(f"专题扫描失败：{exc}")
            if not classified:
                try:
                    from guangmo.collections import classify_all
                    classify_all(conn, None, log=log)
                except Exception as exc:
                    log(f"文集归类失败：{exc}")

        with conn:
            repo.meta_set("last_album_check_at", now())
            if max_ct > last_seen:
                repo.meta_set("album_last_seen_ts", str(max_ct))
        result.message = ("本轮中止，剩余文章下次继续" if aborted
                          else "采集完成")
        with conn:
            repo.finish_run(
                run_id, found=result.found, new=result.new,
                updated=result.updated, skipped=result.unchanged,
                failed=result.failed, message=result.message,
                status="partial" if aborted else "finished")
        log(f"[完成：新增 {result.new}，更新 {result.updated}，"
            f"未变化 {result.unchanged}，失败 {result.failed}]")
        return result.as_dict()
    except Exception as exc:
        result.message = f"采集失败：{exc}"
        log(result.message)
        try:
            with conn:
                repo.finish_run(run_id, found=result.found, new=result.new,
                                updated=result.updated,
                                skipped=result.unchanged,
                                failed=result.failed + 1,
                                message=result.message, status="failed")
        except Exception:
            pass
        return result.as_dict()
    finally:
        conn.close()
