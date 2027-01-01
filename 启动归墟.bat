@echo off
chcp 936 >nul
setlocal EnableExtensions

rem ---------- 0. 无黑窗启动（v0.36.0）----------
rem  双击本 bat 时自动交给同目录的「启动归墟（无黑窗）.vbs」隐藏运行（不再常驻黑色命令窗口）；
rem  VBS 会设 GX_HIDDEN_LAUNCH=1 隐藏调起本脚本，输出写到 data\日志\服务启动.log。
if not defined GX_HIDDEN_LAUNCH (
  if exist "%~dp0启动归墟（无黑窗）.vbs" (
    start "" WScript.exe "%~dp0启动归墟（无黑窗）.vbs" %*
    exit /b 0
  )
)
title 归墟 - 本地知识库服务

rem ============================================================
rem  归墟一键启动（Windows）
rem  - 优先使用项目虚拟环境 app\.venv，其次系统 python / py -3
rem  - 首次缺依赖时自动安装 app\requirements.txt
rem  - 服务就绪后自动弹出「归墟」独立桌面窗口（不占用浏览器；窗口程序见 归墟桌面端\）
rem  - 支持透传参数：--port 9000 / --data D:\my_data / --no-seed / --reindex
rem    带 --port 时不自动打开独立窗口，也不做 8765 端口占用检查
rem ============================================================

cd /d "%~dp0"

set "APP_ENTRY=app\server\main.py"
if not exist "%APP_ENTRY%" (
  echo [错误] 未找到 %APP_ENTRY%，请确认本脚本放在归墟项目根目录。
  call :maybe_pause
  exit /b 1
)

rem ---------- 1. 选择 Python ----------
set "PY="
if exist "app\.venv\Scripts\python.exe" set "PY=app\.venv\Scripts\python.exe"
if not defined PY (
  python --version >nul 2>nul && set "PY=python"
)
if not defined PY (
  py -3 --version >nul 2>nul && set "PY=py -3"
)
if not defined PY (
  echo [错误] 未找到 Python（需 3.11+）。
  echo        请先安装 Python 并勾选 "Add python.exe to PATH"，或创建 app\.venv 虚拟环境：
  echo        python -m venv app\.venv ^&^& app\.venv\Scripts\python -m pip install -r app\requirements.txt
  call :maybe_pause
  exit /b 1
)
echo [1/3] 使用解释器：%PY%

rem ---------- 2. 检查依赖（缺失则自动安装） ----------
%PY% -c "import fastapi, uvicorn, httpx, trafilatura, pypdf, lxml, docx, openpyxl, pptx, PIL" >nul 2>nul
if errorlevel 1 (
  echo [2/3] 检测到依赖缺失，正在安装 app\requirements.txt ...
  %PY% -m pip install -r app\requirements.txt
  if errorlevel 1 (
    echo [错误] 依赖安装失败，请检查网络或手动执行：%PY% -m pip install -r app\requirements.txt
    call :maybe_pause
    exit /b 1
  )
) else (
  echo [2/3] 依赖检查通过
)

rem ---------- 3. 参数解析：是否自定义端口 ----------
set "AUTOOPEN=1"
set "PORT=8765"
echo %*| findstr /C:"--port" >nul 2>nul
if not errorlevel 1 set "AUTOOPEN=0"

rem ---------- 4. 启动前自检与自愈（仅默认 8765 且未带 --port） ----------
rem  调用 app\server\fault_heal.py：依赖检查 + 端口探测 + 检索 故障记录\ 历史案例
rem  退出码：0 空闲可启动 / 10 归墟已在运行 / 11 自愈成功 / 1 无法自动处理（已写入故障记录）
if not "%AUTOOPEN%"=="1" goto :skip_preflight
%PY% app\server\fault_heal.py preflight --port 8765
set "HEALRC=%ERRORLEVEL%"
if "%HEALRC%"=="10" goto :already_running
if "%HEALRC%"=="11" goto :skip_preflight
if "%HEALRC%"=="0" goto :skip_preflight
if "%HEALRC%"=="1" goto :preflight_blocked
echo [错误] 启动前自检异常退出（代码 %HEALRC%），请查看上方输出。
call :maybe_pause
exit /b 1

:already_running
echo [提示] 检测到归墟服务已在 8765 端口运行，正在打开「归墟」独立窗口。
call :open_desktop_window
exit /b 0

:preflight_blocked
echo [错误] 启动前自检未通过，故障与处理建议已写入 故障记录 文件夹（见上方 [自愈] 开头的信息与编号）。
echo        或改用其他端口启动：启动归墟.bat --port 9000
call :maybe_pause
exit /b 1

:skip_preflight

rem ---------- 5. 启动服务（就绪后主程序自动弹出独立桌面窗口，不再打开浏览器） ----------
echo [3/3] 正在启动归墟服务（按 Ctrl+C 停止）
if "%AUTOOPEN%"=="1" (
  echo       地址：http://127.0.0.1:8765/    数据目录：app\data（首次启动自动创建示例库）
  echo       窗口：服务就绪后自动弹出「归墟」独立窗口，不占用浏览器。
  echo       若窗口没有弹出：双击 归墟桌面端\启动归墟窗口（无黑窗）.vbs 即可。
) else (
  echo       使用自定义参数启动，实际地址与数据目录见下方日志
)
echo.
if not "%AUTOOPEN%"=="1" echo [提示] 使用了自定义参数，未自动打开独立窗口；请按日志中的地址访问。

%PY% %APP_ENTRY% %*
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" (
  echo.
  echo [错误] 服务异常退出（退出码 %RC%），请查看上方日志。
  call :maybe_pause
)
endlocal & exit /b %RC%

rem ---------- 打开独立桌面窗口（桌面端缺失时退回浏览器） ----------
:open_desktop_window
set "GX_DESKTOP_VBS=%~dp0归墟桌面端\启动归墟窗口（无黑窗）.vbs"
if exist "%GX_DESKTOP_VBS%" (
  start "" wscript.exe "%GX_DESKTOP_VBS%"
  exit /b 0
)
if exist "%~dp0归墟桌面端\node_modules\electron\dist\electron.exe" (
  start "" "%~dp0归墟桌面端\node_modules\electron\dist\electron.exe" "%~dp0归墟桌面端"
  exit /b 0
)
start "" "http://127.0.0.1:8765/"
exit /b 0

rem ---------- 只有可见窗口模式才暂停等待按任意键 ----------
:maybe_pause
if not defined GX_HIDDEN_LAUNCH pause
exit /b 0
