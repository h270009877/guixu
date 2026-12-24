@echo off
rem Guixu v0.7.0 launcher (Windows)
rem Runs the local server: http://127.0.0.1:8765/  (data dir: app\data)
chcp 65001 >nul
cd /d "%~dp0"
set "PY=app\.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" app\server\main.py %*
if errorlevel 1 pause
