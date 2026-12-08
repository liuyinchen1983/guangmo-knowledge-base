# -*- coding: utf-8 -*-
"""数据库备份：使用 SQLite 在线备份 API，避免直接复制 WAL 文件。"""
from __future__ import annotations

import datetime
import os
import sqlite3

from guangmo.core.config import Config


def create_backup(cfg: Config, connections: dict[str, sqlite3.Connection]) -> str:
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    folder = os.path.join(cfg.backup_dir, f"backup_{stamp}")
    os.makedirs(folder, exist_ok=True)

    lines = [f"备份时间：{stamp}", f"数据目录：{cfg.data_dir}", ""]
    for name, conn in connections.items():
        target_path = os.path.join(folder, f"{name}.db")
        target = sqlite3.connect(target_path)
        try:
            conn.backup(target)
        finally:
            target.close()
        size = os.path.getsize(target_path)
        lines.append(f"{name}.db\t{size / 1024 / 1024:.1f} MB")

    with open(os.path.join(folder, "备份说明.txt"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))
    return folder
