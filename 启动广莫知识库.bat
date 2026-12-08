@echo off
chcp 65001 >nul
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo 没有找到 python 命令，请先确认 Python 已安装。
  pause
  exit /b 1
)
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
echo 正在启动广莫知识库，首次启动会自动检查合集并收录文章…
python scripts\run_web.py
pause
