# -*- coding: utf-8 -*-
"""把完整 HTML 打印成 A4 PDF。

只依赖本机 Edge / Chrome 的无头打印能力，不引入额外 Python 包。
调用方负责提供含 ``@page`` 样式的完整 HTML；本模块只做临时文件、
浏览器调用、结果校验与清理。
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import threading
import uuid
from pathlib import Path

_PDF_LOCK = threading.Lock()
_BROWSER_TIMEOUT_SECONDS = 180

_BROWSER_CANDIDATES = (
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
    Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
)


def _find_browser() -> Path | None:
    for candidate in _BROWSER_CANDIDATES:
        if candidate.is_file():
            return candidate
    return None


def _temp_path(out: Path, suffix: str) -> Path:
    return out.parent / f".guangmo_pdf_{uuid.uuid4().hex}{suffix}"


def _check_pdf(path: Path) -> None:
    try:
        size = path.stat().st_size
        with path.open("rb") as handle:
            head = handle.read(5)
    except OSError as exc:
        raise RuntimeError(f"没有生成 PDF 文件：{path}") from exc
    if size < 512 or head != b"%PDF-":
        raise RuntimeError(
            f"生成的文件不是有效 PDF（{size} 字节）：{path}")


def _remove_file(path: Path | None) -> None:
    if path is None:
        return
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


def _remove_tree(path: Path) -> None:
    try:
        shutil.rmtree(path)
    except FileNotFoundError:
        pass
    except OSError:
        pass


def html_to_pdf(html_text: str, out_path: str | Path) -> Path:
    """用本机无头浏览器把 HTML 打印为 A4 PDF，返回实际文件路径。"""
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    browser = _find_browser()
    if browser is None:
        raise RuntimeError("未找到可用的 Edge 或 Chrome 浏览器。")

    with _PDF_LOCK:
        temp_html = _temp_path(out, ".html")
        temp_pdf = _temp_path(out, ".pdf")
        profile_dir = Path(tempfile.mkdtemp(prefix="guangmo_pdf_profile_"))
        try:
            # 带 BOM 写出，缺少 <meta charset> 时也能按 UTF-8 解析中文。
            temp_html.write_text(html_text, encoding="utf-8-sig")
            command = [
                str(browser),
                "--headless=new",
                "--disable-gpu",
                "--no-first-run",
                "--no-default-browser-check",
                f"--user-data-dir={profile_dir}",
                "--no-pdf-header-footer",
                f"--print-to-pdf={temp_pdf}",
                temp_html.as_uri(),
            ]
            run_kwargs: dict[str, object] = {}
            if os.name == "nt":
                run_kwargs["creationflags"] = getattr(
                    subprocess, "CREATE_NO_WINDOW", 0)
            try:
                result = subprocess.run(
                    command, capture_output=True, text=True,
                    encoding="utf-8", errors="replace",
                    timeout=_BROWSER_TIMEOUT_SECONDS, check=False,
                    **run_kwargs)
            except subprocess.TimeoutExpired as exc:
                raise RuntimeError(
                    f"无头浏览器 {_BROWSER_TIMEOUT_SECONDS} 秒内未完成打印。"
                ) from exc
            except OSError as exc:
                raise RuntimeError(f"无法启动浏览器 {browser}：{exc}") from exc
            if result.returncode != 0:
                detail = (result.stderr or result.stdout or "").strip()
                detail = detail[-500:] if detail else "没有输出"
                raise RuntimeError(
                    f"浏览器退出码 {result.returncode}：{detail}")
            _check_pdf(temp_pdf)
            os.replace(temp_pdf, out)
        finally:
            _remove_file(temp_html)
            _remove_file(temp_pdf)
            _remove_tree(profile_dir)
    return out
