# -*- coding: utf-8 -*-
"""智能问答的本机配置。

密钥只从本机数据目录下的 ``llm.toml`` 或环境变量读取，不写进源码、
不进入日志，也不会通过网页接口返回。配置文件不存在时会生成一个空模板。
"""
from __future__ import annotations

import datetime
import os
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_BASE_URL = "https://api.deepseek.com"
DEFAULT_MODEL = "deepseek-flash"
DEFAULT_CONFIG_NAME = "llm.toml"

CONFIG_TEMPLATE = """# 广莫知识库 · 智能问答配置
# 本文件只保存在本机，不要提交到 Git，也不要发给别人。
# 把 api_key 填成你自己的 DeepSeek（或其他 OpenAI 兼容服务）密钥。
[llm]
api_key = ""
base_url = "https://api.deepseek.com"
model = "deepseek-flash"

# 单次问答的上下文与输出上限
max_context_chars = 9000
max_output_tokens = 1500
temperature = 0.2
timeout_seconds = 90

# 费用控制（人民币，单位：元 / 百万 token）
price_cache_hit = 0.02
price_cache_miss = 1.00
price_output = 4.00
peak_multiplier = 2.0
daily_budget_cny = 2.0
max_questions_per_day = 100
"""


def config_path(data_dir: str) -> Path:
    return Path(data_dir) / DEFAULT_CONFIG_NAME


def ensure_template(data_dir: str) -> tuple[Path, bool]:
    """确保配置文件存在；只创建空模板，不覆盖已有文件。"""
    path = config_path(data_dir)
    if path.is_file():
        return path, False
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "x", encoding="utf-8") as fh:
        fh.write(CONFIG_TEMPLATE)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return path, True


def _as_float(section: dict[str, Any], key: str, default: float,
              minimum: float, maximum: float) -> float:
    try:
        value = float(section.get(key, default))
    except (TypeError, ValueError):
        value = default
    return max(minimum, min(maximum, value))


def _as_int(section: dict[str, Any], key: str, default: int,
            minimum: int, maximum: int) -> int:
    try:
        value = int(section.get(key, default))
    except (TypeError, ValueError):
        value = default
    return max(minimum, min(maximum, value))


@dataclass
class LLMConfig:
    api_key: str = ""
    base_url: str = DEFAULT_BASE_URL
    model: str = DEFAULT_MODEL
    timeout_seconds: int = 90
    max_context_chars: int = 9000
    max_output_tokens: int = 1500
    temperature: float = 0.2
    price_cache_hit: float = 0.02
    price_cache_miss: float = 1.00
    price_output: float = 4.00
    peak_multiplier: float = 2.0
    daily_budget_cny: float = 2.0
    max_questions_per_day: int = 100
    store_questions: bool = True
    path: Path | None = None
    key_source: str = "none"

    @property
    def key_configured(self) -> bool:
        return bool(self.api_key.strip())

    @property
    def key_hint(self) -> str:
        key = self.api_key.strip()
        if not key:
            return ""
        if len(key) <= 8:
            return "已配置（长度过短）"
        return f"{key[:4]}…{key[-4:]}"

    def public(self) -> dict[str, Any]:
        prices = self.effective_prices()
        return {
            "configured": self.key_configured,
            "key_hint": self.key_hint,
            "key_source": self.key_source,
            "base_url": self.base_url,
            "model": self.model,
            "config_path": str(self.path) if self.path else "",
            "usage_path": str(self.path.parent / "qa" / "usage.db")
            if self.path else "",
            "max_context_chars": self.max_context_chars,
            "max_output_tokens": self.max_output_tokens,
            "daily_budget_cny": self.daily_budget_cny,
            "max_questions_per_day": self.max_questions_per_day,
            "price_cache_hit": prices["cache_hit"],
            "price_cache_miss": prices["cache_miss"],
            "price_output": prices["output"],
            "peak": prices["peak"],
            "peak_label": "高峰时段（工作日 09:00–12:00 / 14:00–18:00，单价 ×2）"
            if prices["peak"] else "非高峰时段",
        }

    def is_peak(self, at: datetime.datetime | None = None) -> bool:
        moment = at or datetime.datetime.now()
        if moment.weekday() >= 5:
            return False
        minutes = moment.hour * 60 + moment.minute
        return (9 * 60 <= minutes < 12 * 60) or (14 * 60 <= minutes < 18 * 60)

    def effective_prices(self) -> dict[str, float]:
        peak = self.is_peak()
        factor = self.peak_multiplier if peak else 1.0
        return {
            "cache_hit": self.price_cache_hit * factor,
            "cache_miss": self.price_cache_miss * factor,
            "output": self.price_output * factor,
            "peak": peak,
            "factor": factor,
        }


def load_llm_config(data_dir: str) -> LLMConfig:
    path = config_path(data_dir)
    section: dict[str, Any] = {}
    if path.is_file():
        try:
            with open(path, "rb") as fh:
                raw = tomllib.load(fh)
            value = raw.get("llm")
            if isinstance(value, dict):
                section = value
        except (OSError, tomllib.TOMLDecodeError, ValueError):
            section = {}

    api_key = str(section.get("api_key") or "").strip()
    source = "llm.toml" if api_key else "none"
    if not api_key:
        env_key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
        if env_key:
            api_key = env_key
            source = "DEEPSEEK_API_KEY"

    return LLMConfig(
        api_key=api_key,
        base_url=str(section.get("base_url") or DEFAULT_BASE_URL).rstrip("/"),
        model=str(section.get("model") or DEFAULT_MODEL),
        timeout_seconds=_as_int(section, "timeout_seconds", 90, 10, 300),
        max_context_chars=_as_int(section, "max_context_chars", 9000,
                                 2000, 30000),
        max_output_tokens=_as_int(section, "max_output_tokens", 1500,
                                  300, 8000),
        temperature=_as_float(section, "temperature", 0.2, 0.0, 1.0),
        price_cache_hit=_as_float(section, "price_cache_hit", 0.02, 0.0, 100.0),
        price_cache_miss=_as_float(section, "price_cache_miss", 1.0, 0.0, 100.0),
        price_output=_as_float(section, "price_output", 4.0, 0.0, 100.0),
        peak_multiplier=_as_float(section, "peak_multiplier", 2.0, 1.0, 5.0),
        daily_budget_cny=_as_float(section, "daily_budget_cny", 2.0, 0.0, 1000.0),
        max_questions_per_day=_as_int(section, "max_questions_per_day", 100,
                                      1, 5000),
        store_questions=True,
        path=path,
        key_source=source,
    )
