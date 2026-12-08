# -*- coding: utf-8 -*-
"""估算智能问答的 token 消耗与费用（不连网、不调用 API）。

用法：
    python -I scripts/qa_cost_estimate.py
    python -I scripts/qa_cost_estimate.py --questions 100
    python -I scripts/qa_cost_estimate.py --json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from guangmo.core.config import load_config  # noqa: E402
from guangmo.qa import usage as qa_usage  # noqa: E402
from guangmo.qa.config import load_llm_config  # noqa: E402
from guangmo.qa.service import SYSTEM_PROMPT, estimate_tokens  # noqa: E402
from guangmo.storage.db import connect  # noqa: E402

# 一次问答的上下文构成（按上限估算，实际会略低）
QUESTION_CHARS = 30
OVERVIEW_CHARS = 350
OUTPUT_TOKENS_TYPICAL = 600


def _corpus_stats(content_conn) -> dict:
    row = content_conn.execute(
        "SELECT COUNT(*) AS docs, COALESCE(SUM(char_count), 0) AS chars, "
        "COALESCE(SUM(paragraph_count), 0) AS paragraphs FROM articles").fetchone()
    return {"docs": int(row["docs"]), "chars": int(row["chars"]),
            "paragraphs": int(row["paragraphs"])}


def build_estimate(cfg, content_conn, questions: int) -> dict:
    corpus = _corpus_stats(content_conn)
    whole_tokens = estimate_tokens("中" * corpus["chars"])
    system_tokens = estimate_tokens(SYSTEM_PROMPT)
    question_tokens = estimate_tokens("中" * QUESTION_CHARS)
    overview_tokens = estimate_tokens("中" * OVERVIEW_CHARS)
    context_tokens = estimate_tokens("中" * cfg.max_context_chars)
    input_tokens = system_tokens + question_tokens + overview_tokens + context_tokens
    output_tokens = min(cfg.max_output_tokens, OUTPUT_TOKENS_TYPICAL)

    miss_cost = input_tokens / 1_000_000 * cfg.price_cache_miss
    hit_cost = input_tokens / 1_000_000 * cfg.price_cache_hit
    out_cost = output_tokens / 1_000_000 * cfg.price_output
    peak = cfg.peak_multiplier
    typical = miss_cost + out_cost
    typical_peak = typical * peak

    actual = qa_usage.summary(str(Path(cfg.path).parent) if cfg.path else "")
    runs = int(actual.get("total_runs") or 0)
    actual_cost = float(actual.get("total_cost") or 0)
    actual_avg = actual_cost / runs if runs else 0.0

    return {
        "corpus": corpus,
        "whole_corpus_tokens": whole_tokens,
        "per_query": {
            "system_tokens": system_tokens,
            "question_tokens": question_tokens,
            "overview_tokens": overview_tokens,
            "context_tokens": context_tokens,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "cost_miss": round(typical, 6),
            "cost_hit": round(hit_cost + out_cost, 6),
            "cost_miss_peak": round(typical_peak, 6),
            "cost_hit_peak": round((hit_cost + out_cost) * peak, 6),
            "cost_input_only": round(miss_cost, 6),
            "cost_output_only": round(out_cost, 6),
        },
        "prices": {
            "cache_hit": cfg.price_cache_hit,
            "cache_miss": cfg.price_cache_miss,
            "output": cfg.price_output,
            "peak_multiplier": peak,
        },
        "budget": {
            "daily_budget_cny": cfg.daily_budget_cny,
            "max_questions_per_day": cfg.max_questions_per_day,
            "questions": questions,
            "estimated_cost": round(typical * questions, 4),
            "estimated_cost_peak": round(typical_peak * questions, 4),
        },
        "actual": {
            "runs": runs,
            "cost": round(actual_cost, 6),
            "avg_cost": round(actual_avg, 6),
            "today_runs": int(actual.get("today_runs") or 0),
            "today_cost": round(float(actual.get("today_cost") or 0), 6),
        },
    }


def _print_report(data: dict) -> None:
    corpus = data["corpus"]
    query = data["per_query"]
    budget = data["budget"]
    prices = data["prices"]
    print("广莫知识库 · 智能问答费用估算（离线）")
    print(f"语料：{corpus['docs']} 篇 / {corpus['chars']:,} 字 / "
          f"{corpus['paragraphs']:,} 段")
    print(f"整库约 {data['whole_corpus_tokens']:,} token（不会整库发送）")
    print()
    print("单次问答上下文（按上限）：")
    print(f"  系统提示 {query['system_tokens']:,} + 问题 {query['question_tokens']:,} "
          f"+ 概览 {query['overview_tokens']:,} + 语料 {query['context_tokens']:,} "
          f"= 输入 {query['input_tokens']:,} token")
    print(f"  输出按 {query['output_tokens']:,} token 估算")
    print(f"  单价：缓存命中 ¥{prices['cache_hit']}/百万，"
          f"未命中 ¥{prices['cache_miss']}/百万，输出 ¥{prices['output']}/百万")
    print()
    print("单次费用：")
    print(f"  全部未命中：¥{query['cost_miss']:.4f}"
          f"（高峰 ¥{query['cost_miss_peak']:.4f}）")
    print(f"  全部命中：  ¥{query['cost_hit']:.4f}"
          f"（高峰 ¥{query['cost_hit_peak']:.4f}）")
    print()
    print(f"{budget['questions']} 次问答约 ¥{budget['estimated_cost']:.2f}"
          f"（高峰 ¥{budget['estimated_cost_peak']:.2f}）")
    print(f"每日预算 ¥{budget['daily_budget_cny']:.2f}，"
          f"每日上限 {budget['max_questions_per_day']} 次")
    actual = data["actual"]
    if actual["runs"]:
        print()
        print(f"账本实际：累计 {actual['runs']} 次 / ¥{actual['cost']:.4f}，"
              f"均价 ¥{actual['avg_cost']:.4f}/次；"
              f"今日 {actual['today_runs']} 次 / ¥{actual['today_cost']:.4f}")
    else:
        print()
        print("账本尚无问答记录。")


def main() -> int:
    parser = argparse.ArgumentParser(description="估算问答 token 与费用")
    parser.add_argument("--questions", type=int, default=100,
                        help="要估算的问答次数（默认 100）")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    args = parser.parse_args()

    app_cfg = load_config()
    cfg = load_llm_config(app_cfg.data_dir)
    content = connect(app_cfg.content_db, read_only=True)
    try:
        data = build_estimate(cfg, content, max(1, args.questions))
    finally:
        content.close()
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        _print_report(data)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
