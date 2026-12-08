# -*- coding: utf-8 -*-
"""应用配置：数据目录、采集参数、数据库路径。

数据目录默认为项目内的 知识库数据/（已在 .gitignore 中排除）；
可以在 config.toml 中改到仓库之外，便于备份和迁移。
"""
from __future__ import annotations

import datetime
import os
import sys
import tomllib
from dataclasses import dataclass


def _detect_root() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))


PROJECT_ROOT = _detect_root()
DEFAULT_DATA_DIR = os.path.join(PROJECT_ROOT, "知识库数据")
CONFIG_FILE = os.path.join(PROJECT_ROOT, "config.toml")


def resource_path(relative: str) -> str:
    base = getattr(sys, "_MEIPASS", PROJECT_ROOT)
    return os.path.join(base, relative)


@dataclass
class Config:
    app_name: str = "广莫知识库"
    account_name: str = "广莫曰"
    data_dir: str = DEFAULT_DATA_DIR
    raw_dir: str = ""  # 留空时正文与图片存放在 data_dir/weixin
    host: str = "127.0.0.1"
    port: int = 8771
    # 采集；首次使用请在 config.toml 中填入自己的公众号 __biz 与合集 id
    biz: str = ""
    album_id: str = ""
    since: str = "2026-11-05"
    auto_sync: bool = True
    sync_weekday: int = 0          # 0=周一 … 6=周日
    sync_time: str = "10:00"       # 每周自动采集的本地时间
    refresh_days: int = 7
    article_delay: float = 4.0

    @property
    def sync_clock(self) -> tuple[int, int]:
        """返回自动采集时刻（时、分）；配置不合法时回退到 10:00。"""
        try:
            hour_text, minute_text = str(self.sync_time).split(":", 1)
            hour, minute = int(hour_text), int(minute_text)
            if 0 <= hour <= 23 and 0 <= minute <= 59:
                return hour, minute
        except (TypeError, ValueError):
            pass
        return 10, 0

    @property
    def sync_schedule_label(self) -> str:
        names = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")
        weekday = min(6, max(0, int(self.sync_weekday)))
        hour, minute = self.sync_clock
        return f"每{names[weekday]} {hour:02d}:{minute:02d}"

    def scheduled_sync_slot(self, now: datetime.datetime | None = None
                            ) -> datetime.datetime:
        """返回不晚于 now 的最近一个计划采集时刻。"""
        now = now or datetime.datetime.now()
        hour, minute = self.sync_clock
        weekday = min(6, max(0, int(self.sync_weekday)))
        offset = (now.weekday() - weekday) % 7
        slot = (now.replace(hour=hour, minute=minute, second=0, microsecond=0)
                - datetime.timedelta(days=offset))
        if slot > now:
            slot -= datetime.timedelta(days=7)
        return slot

    def next_sync_slot(self, now: datetime.datetime | None = None
                       ) -> datetime.datetime:
        """返回下一次计划采集时刻；用来在管理页提示。"""
        now = now or datetime.datetime.now()
        return self.scheduled_sync_slot(now) + datetime.timedelta(days=7)

    @property
    def content_db(self) -> str:
        return os.path.join(self.data_dir, "content", "knowledge.db")

    @property
    def topics_db(self) -> str:
        return os.path.join(self.data_dir, "topics", "topics.db")

    @property
    def llm_config_path(self) -> str:
        return os.path.join(self.data_dir, "llm.toml")

    @property
    def qa_dir(self) -> str:
        return os.path.join(self.data_dir, "qa")

    @property
    def qa_usage_db(self) -> str:
        return os.path.join(self.qa_dir, "usage.db")

    @property
    def log_dir(self) -> str:
        return os.path.join(self.data_dir, "logs")

    @property
    def backup_dir(self) -> str:
        return os.path.join(self.data_dir, "backups")

    @property
    def export_dir(self) -> str:
        return os.path.join(self.data_dir, "exports")

    @property
    def research_dir(self) -> str:
        return os.path.join(self.data_dir, "research")

    @property
    def weixin_raw_dir(self) -> str:
        return os.path.join(self.raw_dir or self.data_dir, "weixin")

    @property
    def since_ts(self) -> int:
        return parse_date_ts(self.since)

    def ensure_dirs(self) -> None:
        for path in (os.path.dirname(self.content_db),
                     os.path.dirname(self.topics_db), self.qa_dir,
                     self.log_dir, self.backup_dir, self.export_dir,
                     self.research_dir, self.weixin_raw_dir):
            os.makedirs(path, exist_ok=True)


def parse_date_ts(value: str) -> int:
    """把 YYYY-MM-DD 解析为本地时区当天 00:00 的时间戳。"""
    try:
        day = datetime.datetime.strptime(str(value).strip(), "%Y-%m-%d")
    except (TypeError, ValueError):
        return 0
    return int(day.timestamp())


def _resolve(path: str) -> str:
    if not path or os.path.isabs(path):
        return path
    return os.path.normpath(os.path.join(PROJECT_ROOT, path))


def load_config() -> Config:
    cfg = Config()
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, "rb") as fh:
            data = tomllib.load(fh)
        app = data.get("app", {})
        weixin = data.get("weixin", {})
        cfg.app_name = app.get("name", cfg.app_name)
        cfg.account_name = app.get("account_name", cfg.account_name)
        cfg.data_dir = _resolve(app.get("data_dir", cfg.data_dir))
        cfg.host = str(app.get("host", cfg.host))
        cfg.port = int(app.get("port", cfg.port))
        cfg.biz = str(weixin.get("biz", cfg.biz))
        cfg.album_id = str(weixin.get("album_id", cfg.album_id))
        cfg.since = str(weixin.get("since", cfg.since))
        cfg.auto_sync = bool(weixin.get("auto_sync", cfg.auto_sync))
        cfg.sync_weekday = min(6, max(0, int(weixin.get(
            "sync_weekday", cfg.sync_weekday))))
        raw_time = str(weixin.get("sync_time", cfg.sync_time)).strip()
        try:
            hour_text, minute_text = raw_time.split(":", 1)
            hour, minute = int(hour_text), int(minute_text)
            if 0 <= hour <= 23 and 0 <= minute <= 59:
                cfg.sync_time = f"{hour:02d}:{minute:02d}"
        except (TypeError, ValueError):
            pass
        cfg.refresh_days = max(0, int(weixin.get("refresh_days",
                                                 cfg.refresh_days)))
        cfg.article_delay = max(1.0, float(weixin.get("article_delay",
                                                      cfg.article_delay)))
    cfg.ensure_dirs()
    return cfg
