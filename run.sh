#!/usr/bin/env bash
# 归墟 v0.7.0 启动脚本（Linux / macOS）
set -e
cd "$(dirname "$0")"
PY="app/.venv/bin/python"
if [ ! -x "$PY" ]; then
  if [ -x "app/.venv/Scripts/python.exe" ]; then
    PY="app/.venv/Scripts/python.exe"
  else
    PY="python3"
  fi
fi
exec "$PY" app/server/main.py "$@"
