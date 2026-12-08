# -*- coding: utf-8 -*-
"""把知识库导出为可直接阅读、可迁移的 Markdown 文件与图片。"""
from __future__ import annotations

import datetime
import glob
import os
import shutil
from typing import Callable

from guangmo.core.config import Config
from guangmo.core.textutil import fmt_datetime, sanitize_filename
from guangmo.topics import store


def _article_markdown(article: dict, blocks: list[dict],
                      image_prefix: str, collection: str = "") -> str:
    lines = [
        f"# {article['title']}",
        "",
        f"- 公众号：{article.get('account') or '广莫曰'}",
    ]
    if collection:
        lines.append(f"- 文集：{collection}")
    if article.get("author"):
        lines.append(f"- 作者：{article['author']}")
    if article.get("pubdate"):
        lines.append(f"- 发布时间：{fmt_datetime(article['pubdate'])}")
    if article.get("source_url"):
        lines.append(f"- 原文链接：{article['source_url']}")
    lines += ["", "---", ""]
    for block in blocks:
        if block.get("kind") == "text":
            lines += [block.get("text") or "", ""]
            continue
        filename = block.get("image_file")
        if filename and image_prefix:
            lines += [f"![]({image_prefix}/{filename})", ""]
        elif block.get("image_url"):
            lines += [f"![]({block['image_url']})", ""]
    return "\n".join(lines)


def export_all(repo, topics_conn, cfg: Config,
               log: Callable[[str], None] = print) -> dict:
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    folder = os.path.join(cfg.export_dir, f"文稿导出_{stamp}")
    os.makedirs(folder, exist_ok=True)

    articles = repo.all_articles()
    titles = {int(a["id"]): a["title"] for a in articles}
    from guangmo.collections import collection_map
    collections_by_article = collection_map(repo.conn)
    source_root = os.path.join(cfg.weixin_raw_dir, "articles")
    combined = ["# 广莫知识库 · 文稿全集", "",
                f"导出时间：{fmt_datetime(int(datetime.datetime.now().timestamp()))}",
                f"共 {len(articles)} 篇", ""]
    file_by_id: dict[int, str] = {}
    for index, article in enumerate(articles, 1):
        key = article["article_key"]
        image_prefix = f"images/{key}"
        source_dir = os.path.join(source_root, key)
        if os.path.isdir(source_dir):
            target_dir = os.path.join(folder, "images", key)
            os.makedirs(target_dir, exist_ok=True)
            for image_path in glob.glob(os.path.join(source_dir, "img_*")):
                shutil.copy2(image_path, target_dir)
        blocks = [dict(b) for b in repo.get_blocks(int(article["id"]))]
        collection = collections_by_article.get(
            int(article["id"]), {}).get("name", "")
        markdown = _article_markdown(article, blocks, image_prefix,
                                     str(collection or ""))
        filename = (f"{index:03d}_{sanitize_filename(article['title'])}"
                    f"_{key}.md")
        file_by_id[int(article["id"])] = filename
        with open(os.path.join(folder, filename), "w", encoding="utf-8") as fh:
            fh.write(markdown)
        combined.append(f"\n\n---\n\n## {index:03d} {article['title']}\n")
        combined.append(markdown.split("---", 1)[-1])
        log(f"  导出 {filename}")
    with open(os.path.join(folder, "全部文稿.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(combined))

    collection_lines = ["# 文集索引", ""]
    stats = repo.collection_stats()
    for item in stats:
        count = int(item.get("article_count") or 0)
        if count == 0:
            continue
        collection_lines.append(f"\n## {item['name']}（{count} 篇）\n")
        if item.get("description"):
            collection_lines.append(f"{item['description']}\n")
        for article in articles:
            mapped = collections_by_article.get(int(article["id"]), {})
            if mapped.get("code") != item["code"]:
                continue
            filename = file_by_id.get(int(article["id"]), "")
            collection_lines.append(
                f"- [{article['title']}]({filename})")
    unassigned = [a for a in articles
                  if int(a["id"]) not in collections_by_article]
    if unassigned:
        collection_lines.append(f"\n## 未归类（{len(unassigned)} 篇）\n")
        for article in unassigned:
            collection_lines.append(
                f"- [{article['title']}]({file_by_id.get(int(article['id']), '')})")
    with open(os.path.join(folder, "文集索引.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(collection_lines))

    topic_lines = ["# 专题索引", ""]
    for dim in store.dimension_stats(topics_conn):
        topic_lines.append(f"\n## {dim['name']}（{dim['mention_count']} 条提及）\n")
        for entity in store.entity_stats(topics_conn, dim["code"]):
            if entity["mention_count"] == 0:
                continue
            topic_lines.append(
                f"\n### {entity['name']}（{entity['mention_count']} 条 · "
                f"{entity['article_count']} 篇）\n")
            if entity.get("summary"):
                topic_lines.append(f"{entity['summary']}\n")
            for mention in store.mentions(topics_conn, entity["id"], limit=30):
                title = titles.get(int(mention["article_id"]), "（已移除）")
                quote = (mention.get("quote") or "").replace("\n", " ")
                topic_lines.append(f"- 《{title}》：{quote}")
    with open(os.path.join(folder, "专题索引.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(topic_lines))

    with open(os.path.join(folder, "导出说明.txt"), "w", encoding="utf-8") as fh:
        fh.write(f"导出时间：{stamp}\n文章数量：{len(articles)}\n"
                 f"内容库：{cfg.content_db}\n专题库：{cfg.topics_db}\n")
    return {"folder": folder, "articles": len(articles)}
