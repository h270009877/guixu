@echo off
chcp 65001 >nul
rem 卷灵桌面管家 · 启动脚本（双击即可，黑窗会自动最小化，关闭请用托盘图标右键退出）
set ELECTRON_RUN_AS_NODE=
set NODE_PATH=
cd /d "%~dp0"
if not exist "node_modules\electron\dist\electron.exe" (
  echo 没找到 Electron 运行环境：node_modules\electron\dist\electron.exe
  echo 请先在“卷灵桌面管家”文件夹里执行：npm install
  pause
  exit /b 1
)
start "" "node_modules\electron\dist\electron.exe" .
exit /b 0
