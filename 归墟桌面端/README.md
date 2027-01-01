# 归墟桌面窗口（独立应用窗口）

把归墟主界面（`http://127.0.0.1:8765/`）装进一个**独立的软件窗口**：有正常标题栏、最小化 / 最大化 / 关闭、任务栏图标，
**没有地址栏和标签页，不占用浏览器**——浏览器可以照常开网页、看视频、关掉重开，和归墟互不影响。

> 版本：v0.29.0（v0.28.2 加入；v0.28.3 起加运行标记 `running.json`，与卷灵联动：双击卷灵只打开这一个主窗口，已打开则提到最前并提示「软件已打开」；v0.28.4 起支持卷灵菜单「退出归墟」走 `--gx-quit` 优雅退出；v0.28.7 起在桌面右下角通知栏生成托盘图标 + 右键菜单；v0.28.8 起点窗口 × 只收起界面到托盘，后台服务 / 卷灵 / 定时任务 / 托盘继续运行，只有「退出归墟」才真正退出；v0.28.9 起执行「下载文件设置（全局参数）」：`will-download` 按页面同步的设置决定保存位置 / 重名处理 / 完成后打开文件夹；v0.29.0 起故障处理窗口可把故障交给智能体：「发送给 DEEPSEEK」自动修复并登记解决方法，「发送给 WORKBUDDY」生成任务单并经 `guixuDesktop.openWorkBuddy` 唤起 WorkBuddy 客户端；v0.36.0 起所有退出路径先走安全退出：安全关闭插件（提取问答）→ 停 8765 服务 → 等服务进程真正退出 → 再退出窗口）· 运行环境 Electron 45（已装在 `node_modules/`，开箱即用）

---

## 一、怎么用

| 场景 | 做法 | 结果 |
|---|---|---|
| 平常启动 | 双击归墟根目录的 **`启动归墟.bat`** | 启动服务 → 约 2 秒后自动弹出「归墟」独立窗口（不再打开浏览器） |
| 归墟已经在后台运行 | 再双击 `启动归墟.bat`，或双击 `归墟桌面端\启动归墟窗口（无黑窗）.vbs` | 只弹独立窗口；窗口已开着就把它提到最前 |
| 双击桌面的卷灵 | 卷灵角色双击 / 点气泡 / 点胶囊 / 右键「打开归墟」 | 打开这个唯一的主窗口；已经开着 → 不新开，只把现有窗口提到最前，卷灵气泡提示「软件已打开」 |
| 右键卷灵 → 退出归墟 | 卷灵右键菜单最后一项（v0.28.4） | 优雅关闭本窗口（保存窗口大小位置 + 清理 `running.json`），卷灵提示「已退出归墟」；后台服务与卷灵继续运行，双击卷灵可再次打开。主窗口没开时点它只提示「归墟没有打开」，不会反而打开窗口 |
| 任务栏右下角托盘图标（v0.28.7） | 左键单击通知栏里的归墟螺旋图标 | 主窗口最小化/被挡在后面时，单击即还原并置前；右键图标弹出归墟菜单（显示窗口 / 刷新界面 / 在浏览器中打开 / 打开数据文件夹 / 关于归墟 / 退出归墟，顶部显示服务状态） |
| 关掉独立窗口（点 ×） | 点窗口右上角 ×，或按 `Alt+F4` | **只收起界面到托盘**（v0.28.8）：后台服务、卷灵、定时任务、托盘图标全部继续运行；程序仍在（`running.json` 保留）。左键单击托盘图标、双击卷灵、或再次双击脚本/`启动归墟.bat` 即可把窗口唤回 |
| 彻底退出归墟窗口（含托盘） | 托盘右键 → **退出归墟**；或窗口菜单 `Alt` → 文件 → 退出；或卷灵右键 → 退出归墟 | 真正退出程序：保存窗口大小位置 + 清理 `running.json` + 销毁托盘图标；v0.36.0 起先把技能中心打开的插件（提取问答）安全关掉、再让后台 8765 服务优雅停机并等它退出，最后才结束窗口（详见第七节；卷灵进程不受影响） |
| 下载附件 / 全部下载（v0.28.9） | 附件区点单个下载按钮，或点「附件：」右侧的「全部下载」（打包为一个 ZIP）；点旁边齿轮打开「下载文件设置」 | 默认每次弹系统「另存为」；在下载设置里改成「直接保存到指定文件夹」后不再弹窗（重名自动加 (1)(2)… 或覆盖，可选完成后打开文件夹），单个下载与「全部下载」都按这套全局设置执行 |
| 想用浏览器时 | 窗口菜单（按 `Alt` 显示）→ 文件 → 在浏览器中打开 | 用默认浏览器打开同一个地址（偶尔需要浏览器扩展/插件时用） |
| 退出归墟服务 | 关掉运行服务的那个命令行黑窗（或 Ctrl+C） | 独立窗口会显示「归墟本地服务没有响应」等待页；服务恢复后自动连上 |

> 归墟 8765 的启动方式没变：`启动归墟.bat` 里还是原来的自检、依赖检查、已运行检测；只是最后"打开"的对象从浏览器换成了独立窗口。
> 带 `--port` 自定义端口启动时不会自动弹窗（按日志里的地址访问即可）。

### 关于浏览器

- 独立窗口有**自己的缓存与本地存储**（`%APPDATA%\guixu-desktop\`），不动浏览器的任何数据，也不需要浏览器在跑。
- 知识库的数据都在服务端（`归墟/data/`），浏览器和桌面窗口看到的是同一份数据。
- 唯一不同：**只存在浏览器本地存储里的东西不会带过来**，例如条目的「收藏」、侧栏折叠状态、缩放比例等偏好（换一台浏览器也会丢的那类）。收藏如需迁移，可在浏览器里重新点一下。
- 外链（http/https 的外部网页链接）仍然用系统默认浏览器打开；同源的新窗口（例如阅读室的「预览图文读书卡」）在应用内新开一个子窗口。

---

## 二、窗口功能

- **正常软件窗口**：标题栏「归墟 · 本地知识库」+ 自绘应用图标；**全局单实例**（不会开出两个归墟窗口；脚本、卷灵、`main.py` 谁拉起都只会落到同一个窗口）。
- **运行标记 `running.json`**（v0.28.3）：拿到单实例锁后在 `%APPDATA%\guixu-desktop\running.json` 写入 `{pid, started_at, base, version}`，退出时（`will-quit`）只清自己写的；卷灵读它 + 检查 pid 是否还活着来判断主程序是否已打开（崩溃残留的旧标记会自动视为未打开）。
- **优雅退出 `--gx-quit`**（v0.28.4）：卷灵菜单「退出归墟」会带这个参数再拉起一次桌面端——本进程以 `app.requestSingleInstanceLock({action:'quit'})` 启动，拿不到锁即退；已有实例在 `second-instance` 里收到 `additionalData.action === 'quit'`（或 argv 含 `--gx-quit`）→ `quitByRequest()` 调 `app.quit()`，照常走窗口 `close` 保存大小位置 + `will-quit` 清运行标记。若带 `--gx-quit` 启动时没有任何实例在运行（竞态：窗口刚被手动关掉），直接退出、绝不新开窗口。
- **系统托盘（通知栏）图标**（v0.28.7）：窗口启动时在桌面右下角任务栏通知区生成归墟托盘图标，悬停提示「归墟 · 本地知识库（运行中）」；左键单击 / 双击还原并置前主窗口；右键菜单：
  - 顶部两行（灰显不可点）：`归墟 · 本地知识库`、`服务状态：已连接（127.0.0.1:8765）`（启动中 / 服务断开时显示「服务状态：未连接，正在重连…」或「正在载入界面…」，状态变化自动刷新菜单文字与悬停提示）
  - `显示归墟窗口`（还原最小化 / 提到最前）
  - `刷新界面`（重新载入当前页）
  - `在浏览器中打开`
  - `打开数据文件夹`
  - `关于归墟`
  - `退出归墟`（走 `quitByRequest()` 优雅退出：保存窗口位置 + 清 `running.json` + 销毁托盘图标，与窗口菜单「退出」、卷灵「退出归墟」同一套清理）
  - 图标专用 `tray-icon.png`（32×32，白色圆底 + 黑色螺旋，Logo 反白）：原 `icon.png` 是纯黑螺旋，直接放深色任务栏上几乎看不见；白底黑线在深色、浅色任务栏上都能看清。
  - 点窗口右上角 × 时不会退出程序（v0.28.8）：只把窗口收起到托盘，托盘图标继续留着；要退出请用托盘右键「退出归墟」（或窗口菜单 文件→退出 / 卷灵右键 退出归墟）。托盘随程序启动存在、随程序真正退出销毁。
- **关闭窗口 = 收起界面，不退出程序**（v0.28.8）：点 × / `Alt+F4` 时 `close` 事件被拦下（`event.preventDefault()`）→ 保存窗口状态 → `win.hide()` 隐藏到托盘（不是销毁窗口，也不结束进程）。后台服务、卷灵、定时任务、托盘图标都继续运行；首次收起时弹一次托盘气泡提示「归墟仍在后台运行」（每次运行只弹一次；气泡依赖系统通知开关，系统关了通知时不会弹出，不影响功能）。再次打开：左键单击托盘图标、双击卷灵、双击 `启动归墟.bat` / `.vbs` 都走 `bringToFront()` → `win.show()` 把原来的窗口显示出来（日志 `window created` 仍只有 1 次，不会重建）。只有真正退出流程（`quitting = true`：托盘右键「退出归墟」→ `quitByRequest()`、窗口菜单 文件→退出（`before-quit` 置 `quitting`）、卷灵 `--gx-quit`）才放行关闭 → 保存位置 → `will-quit` 清 `running.json` 并销毁托盘。
- **唤起 WorkBuddy 客户端**（v0.29.0）：故障处理窗口「发送给 WORKBUDDY」生成任务单后，页面调用 preload 暴露的 `guixuDesktop.openWorkBuddy()` → 主进程 IPC `gx:open-workbuddy`：先尝试 `shell.openExternal('workbuddy://home')`（WorkBuddy 注册的 URL 协议），失败时按常见路径（`C://Program Files\WorkBuddy\WorkBuddy.exe` 等，或环境变量 `GX_WORKBUDDY_EXE`）启动客户端。只负责把客户端窗口带到前台，粘贴任务单（已自动复制到剪贴板）发送即可；浏览器打开归墟时没有这个桥，会提示手动打开 WorkBuddy。
- **安全退出（v0.36.0）**：托盘右键「退出归墟」、窗口菜单 文件→退出、卷灵 `--gx-quit` 三条退出路径都先被 `before-quit` 拦下，走 `gracefulShutdown()`：`POST /api/v1/skills/plugins/close-all`（插件走正常关窗退出，5 秒不退才兜底强杀）→ `POST /api/v1/system/shutdown`（服务优雅停机）→ `waitServerExit(pid, 9000)`（等服务进程真退出，超时 9 秒才 `taskkill /F /T` 并写日志）→ 再 `app.quit()` 真正退出。服务不可达 / 旧版接口 / 远程 BASE 不会卡住退出；详见第七节。
- **记住窗口状态**：位置、大小、是否最大化保存在 `%APPDATA%\guixu-desktop\window.json`；换显示器/分辨率后若位置不在可见范围会自动居中。
- **默认大小 1500×920**（屏幕放不下会自动收缩，最小 1024×640）：比 1440 宽，保证左侧导航显示完整文字（小于 1440 时页面会切成图标栏，这是网页自身的窄屏样式）。
- **菜单**（默认隐藏，按 `Alt` 显示；快捷键一直可用）：

  | 菜单 | 内容 |
  |---|---|
  | 文件 | 重新载入首页、在浏览器中打开、打开数据文件夹、退出 |
  | 编辑 | 撤销 / 重做 / 剪切 / 复制 / 粘贴 / 全选（`Ctrl+Z/X/C/V/A`） |
  | 视图 | 刷新 `F5`、强制刷新 `Ctrl+F5`、放大/缩小 `Ctrl+加号/减号`、实际大小 `Ctrl+0`、全屏 `F11` |
  | 帮助 | 关于归墟、说明文档（README） |

- **右键菜单**：输入框里右键有 撤销/重做/剪切/复制/粘贴/全选（网页里没做右键菜单，这里补齐）；选中文字可复制；链接可「在新窗口打开」（同源）或「在浏览器中打开链接」（外链）；空白处可刷新。
- **启动等待 / 离线等待页**：刚启动或服务没起来时，窗口先显示本地等待页（归墟 Logo +「正在打开归墟…」）；4.5 秒还没连上会换成「归墟本地服务没有响应」并提示去启动归墟，带「立即重试」按钮；服务恢复后**自动进入**，不用手动刷新。
- **下载 / 上传**：上传文件走系统文件选择框，和浏览器一致。下载（单个附件、「全部下载」ZIP、导出）由**下载文件设置（全局参数）**统一控制（v0.28.9）：保存在 `data/设置/设置.json` 的 `download_mode`（`ask` 每次弹系统「另存为」/ `folder` 直接保存到 `download_dir`，留空=系统默认「下载」文件夹）/ `download_conflict`（`rename` 同名自动加 (1)(2)… / `overwrite` 覆盖）/ `download_open`（完成后在资源管理器打开所在文件夹）。页面载入与保存设置时通过 preload `guixuDesktop.setDownloadPrefs` 同步给主进程，主进程在 `session.defaultSession.on('will-download')` 里按设置 `setSavePath` 并建目录，`done` 后按 `download_open` 调用 `shell.showItemInFolder`。设置里的「选择文件夹…」经 `guixuDesktop.chooseFolder` → IPC `gx:choose-folder` 弹系统目录选择框。
- **快捷启动软件（v0.39.0）**：设置 → 导航设置里给常用软件的「路径/命令」点「选择…」时经 preload `guixuDesktop.chooseExe` → IPC `gx:choose-exe` 弹系统文件选择框（过滤 .exe / .lnk / .bat / .cmd / .com，也可切「所有文件」）；选完只把路径填回输入框，实际启动由服务端 `POST /api/v1/nav/launch` 负责（不经 shell、不弹黑窗）。
- **剪贴板**：页面的复制按钮用 `navigator.clipboard`，已放行该权限。
- **调试**：环境变量 `GX_DESKTOP_DEBUG=1` 时输出状态日志并允许 `F12` 打开开发者工具。

---

## 三、启动链路（它是怎么被打开的）

```
双击 启动归墟.bat
  ├─ 8765 已被占用且是归墟 → :already_running → call :open_desktop_window
  │      └─ wscript 启动 归墟桌面端\启动归墟窗口（无黑窗）.vbs → Electron 窗口（单实例：已开着就提到前面）
  └─ 正常启动 → python app/server/main.py
         ├─ uvicorn 起服务
         ├─ [v0.28.1] 服务就绪 → 自动拉起「卷灵桌面管家」
         └─ [v0.28.2] 服务就绪 → desktop_launch.open_window_after_ready(8765) → 弹出独立窗口
                （只认 /api/v1/health 返回 {"ok":true,"name":"归墟"} 才算就绪；默认端口 8765 才触发）
```

- 自动弹窗逻辑在 `app/server/services/desktop_launch.py`，由 `app/server/main.py` 在启动时挂一个 daemon 线程调用（不阻塞服务启动）。
- 拉起时清掉 `ELECTRON_RUN_AS_NODE` / `NODE_PATH` 环境变量（否则 Electron 会被当成 Node 跑），并以 `DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP` 独立进程启动——关掉服务黑窗不会连带关窗口。
- 桌面端缺失（目录被删 / 没装 Electron）时：`main.py` 打印 `[桌面窗口] 未自动打开：…`，服务不受影响；`启动归墟.bat` 的已运行分支会退回用浏览器打开。
- 窗口是**单实例**的：脚本、`main.py`、卷灵双击同时各拉起一次也只会有一个窗口（第二个进程立刻退出并把已有窗口提到前台）。
- 卷灵双击走的是 `卷灵桌面管家/desktop-link.js`：先看 `running.json` 判断是否已打开（决定要不要提示「软件已打开」），再拉起一次本窗口；即使判定有偏差（例如标记刚好过期），单实例锁仍保证不会出现第二个主窗口。
- 「退出归墟」也走同一个 `desktop-link.js`（`closeMainWindow`）：带 `--gx-quit` 拉起一次本窗口 → 已有实例经 `second-instance` 优雅 `app.quit()`；卷灵侧每 150ms 检查原 pid 是否消失（最多等 8 秒），超时只提示「归墟没有响应退出请求，请手动关闭窗口」，不做强杀。

### 相关环境变量

| 变量 | 作用 |
|---|---|
| `GX_DESKTOP_WINDOW=0` | 关闭 `main.py` 的自动弹窗（只要后台服务 / 自动化测试时用） |
| `GX_DESKTOP_BASEURL` | 临时改变窗口连接的地址（默认 `http://127.0.0.1:8765`，调试 / 测试用） |
| `GX_DESKTOP_USERDATA` | 临时使用独立的用户数据目录（自动化测试隔离用，不影响正式窗口） |
| `GX_DESKTOP_DEBUG=1` | 状态日志 + `F12` 开发者工具 |
| `GX_DESKTOP_SHOT_DIR` / `GX_DESKTOP_SHOT_MS` | 调试用：定时把窗口画面截图保存到目录 |
| `GX_DESKTOP_TRAY_PROBE` | 测试用：托盘创建 / 状态刷新后把 `{created, tooltip, menu, phase, icon, bounds}` 写成 JSON 文件，供端到端验收读取 |

---

## 四、文件结构

```
归墟桌面端/
├─ main.js                    主进程：窗口、健康检查/等待页、菜单/右键菜单、外链策略、窗口状态记忆、单实例、running.json 运行标记（v0.28.3）、--gx-quit 优雅退出（v0.28.4）、系统托盘图标 + 右键菜单（v0.28.7）、下载文件设置执行 will-download（v0.28.9）、唤起 WorkBuddy 客户端 gx:open-workbuddy（v0.29.0）
├─ preload.js                 预加载：只暴露 guixuDesktop.{isDesktop,getInfo,retry,onRetrying,setDownloadPrefs,chooseFolder,openWorkBuddy}（v0.28.9 加下载设置两个方法；v0.29.0 加 openWorkBuddy）
├─ offline.html               本地等待页（启动等待 / 服务未响应，自动重连 + 立即重试）
├─ icon.png / icon.ico        应用图标（由 app/web/logo.png 生成，多尺寸 ico）
├─ tray-icon.png              托盘专用图标 32×32（Logo 反白：白圆底 + 黑螺旋，深浅任务栏都清晰，v0.28.7）
├─ package.json               guixu-desktop · v0.29.0 · main: main.js
├─ node_modules/              Electron 45.8.2 运行时（与 卷灵桌面管家 同一版本，独立一份）
├─ 启动归墟窗口（无黑窗）.vbs   双击直接打开 / 唤起独立窗口（UTF-16 LE 编码）
└─ README.md
```

- `main.js` 安全设置：`contextIsolation: true`、`nodeIntegration: false`、`sandbox: true`；页面拿不到 Node 能力，只有 preload 暴露的几个方法（页面本身不依赖它们）。
- 空白外链不会在应用内跳走（`will-navigate` 拦截后交给系统浏览器）；`webview` 挂载被禁止。
- 服务地址来源：环境变量 `GX_DESKTOP_BASEURL`，默认 `http://127.0.0.1:8765`。

---

## 五、常见问题

| 现象 | 处理 |
|---|---|
| 启动归墟后没弹出窗口 | 看服务黑窗里有没有 `[桌面窗口] 已自动打开…`；没有的话看下一行 `[桌面窗口] 未自动打开：…` 的原因（通常是 `归墟桌面端\node_modules` 缺失 → 在该目录执行一次 `npm install`，本机已装好）。也可以直接双击 `归墟桌面端\启动归墟窗口（无黑窗）.vbs` |
| 窗口显示「归墟本地服务没有响应」 | 归墟服务没开（或开在别的端口）。启动归墟后窗口会在 1 秒左右自动进入，无需操作 |
| 想临时不用窗口 / 只要后台服务 | 直接点 × 把窗口收起到托盘即可（v0.28.8；后台服务 / 卷灵 / 定时任务 / 托盘都还在）；连窗口进程也不想跑时用托盘右键「退出归墟」 |
| 想回到浏览器使用 | 窗口菜单（`Alt`）→ 文件 → 在浏览器中打开；或直接访问 `http://127.0.0.1:8765/` |
| 窗口位置乱了 / 想恢复默认 | 关掉窗口，删除 `%APPDATA%\guixu-desktop\window.json`，重新打开即回到屏幕居中 1500×920 |
| 想要开机自启 | 归墟本身没有做开机自启；需要的话把 `启动归墟.bat` 的快捷方式放进 `shell:startup` 启动文件夹即可 |
| 任务栏右下角找不到归墟托盘图标 | 展开任务栏右下角的「^」折叠区看看；找到归墟螺旋图标后可用鼠标拖到任务栏上固定显示。若折叠区里也没有：确认窗口是否还开着（关掉窗口会连同托盘图标一起退出），重启归墟即可重新生成 |
| 双击 `.vbs` 报没找到 Electron | 在 `归墟桌面端` 目录执行 `npm install`（或设置 `ELECTRON_MIRROR=https://npmmirror.com/mirrors/electron/` 后再装） |

> 注意：`.vbs` 里的 `sh.Run …, 0, False` 会让 Windows 把 Electron 第一次 `show()` 当成「隐藏」而窗口不出现，所以脚本用的是窗口样式 `1`（GUI 程序不会出黑窗）。改脚本时别改回 `0`。

---

## 六、自动化测试

在 `归墟/` 目录执行：

```bash
./app/.venv/Scripts/python.exe app/tests/test_desktop_shell_v0282.py     # 静态契约 + 启动器单测（约 2 秒，不开窗口）
./app/.venv/Scripts/python.exe app/tests/e2e_desktop_shell_v0282.py     # 真 Electron + 假归墟服务的 E2E（约 15 秒，会短暂弹出一个测试窗口）
```

E2E 覆盖：启动等待页 → 4.5 秒后切离线文案 → 假服务起来后自动进入（标题 / 尺寸 / 可见）→ 单实例第二次启动快速退出 → 收尾清理。

v0.28.3 新增（在 `归墟/` 目录执行）：

```bash
./app/.venv/Scripts/python.exe app/tests/test_single_main_v0283.py     # 16 项：desktop-link 逻辑 + 静态契约（不开窗口，约 2 秒）
./app/.venv/Scripts/python.exe app/tests/e2e_single_main_v0283.py     # 10 项：真 Electron 卷灵双击 → 唯一主窗口 → 再双击提示已打开（约 15 秒，会短暂弹出测试窗口）
```

v0.28.4 新增（在 `归墟/` 目录执行）：

```bash
./app/.venv/Scripts/python.exe app/tests/test_quit_main_v0284.py      # 18 项：静态契约 + desktop-link 逻辑（退出归墟 / 没打开不拉起 / 超时不强杀，约 2 秒）
./app/.venv/Scripts/python.exe app/tests/e2e_quit_main_v0284.py      # 12 项：真 Electron 卷灵 + 假归墟：打开唯一主窗口 → 退出归墟 → 进程/窗口消失、running.json 清理 → 再点提示没打开（约 27 秒，会短暂弹出测试窗口）
```

v0.28.4 验证覆盖：`--gx-quit` 优雅退出后 `running.json` 确实被 `will-quit` 清除（不是强杀）；没有实例在跑时带 `--gx-quit` 启动不会新开窗口。

v0.28.7 新增（在 `归墟/` 目录执行）：

```bash
./app/.venv/Scripts/python.exe app/tests/test_tray_v0287.py           # 18 项：托盘静态契约（Tray 引入 / whenReady 创建 / 双色图标规格 / 菜单七项与顺序 / 状态刷新 / 退出销毁 / 探针钩子，约 1 秒）
./app/.venv/Scripts/python.exe app/tests/e2e_tray_v0287.py           # 7 项：真 Electron + 假归墟：托盘创建日志 → 探针 created=true / 菜单含「服务状态：已连接」/ 悬停「运行中」→ --gx-quit 优雅退出并清理 running.json（约 12 秒，会短暂弹出测试窗口并在通知栏生成测试托盘图标）
```

v0.28.7 验证覆盖：托盘图标在 Windows 通知栏真实可见（白圆底黑色螺旋，深色任务栏不再「隐形」）；右键菜单真实弹出并显示全部条目；左键单击托盘图标后前台窗口切换为「归墟 · 本地知识库」。

v0.28.8 新增（在 `归墟/` 目录执行）：

```bash
./app/.venv/Scripts/python.exe app/tests/test_hide_on_close_v0288.py        # 14 项：关闭只收起到托盘的静态契约（hideToTray / close 拦截 / quitting 放行 / bringToFront 唤回 / 三条真退出路径保留 / will-quit 清理，约 1 秒）
./app/.venv/Scripts/python.exe app/tests/e2e_hide_on_close_v0288.py        # 12 项：真 Electron + 假归墟：WM_CLOSE 后进程存活 / 窗口隐藏 / running.json 保留 / 托盘仍在 → 再次启动唤回原窗口（window created 仅 1 次）→ --gx-quit 才退出并清标记（约 15 秒，会短暂出现测试窗口和托盘图标）
```

v0.28.8 验证覆盖：点 × 后窗口隐藏但进程/运行标记/托盘图标都在；再次启动（等同卷灵双击）显示的是原窗口而不是新建；`--gx-quit` 后进程退出、`running.json` 清理。

v0.28.9 新增（在 `归墟/` 目录执行）：

```bash
./app/.venv/Scripts/python.exe app/tests/test_download_settings_v0289.py  # 39 项：下载文件设置（全局参数）静态契约 + 桌面端预加载/主进程静态 + 后端设置校验/持久化/日志 + 全部下载 ZIP 接口（约 3 秒）
./app/.venv/Scripts/python.exe app/tests/e2e_download_v0289.py            # 6 项：真 Electron + 假归墟：folder+rename 同名两次 → sample.txt / sample (1).txt；folder+overwrite → 覆盖为第二次内容；主进程日志与 --gx-quit 清理（约 15 秒，会短暂出现测试窗口）
```

v0.28.9 验证覆盖：`will-download` 在 `folder` 模式下确实把文件保存到设置目录（不再弹另存为），`rename` 自动加 ` (1)` 保留两份、`overwrite` 覆盖原文件；`ask` 模式（默认）不设置路径，沿用系统另存为对话框。

v0.29.0 新增（在 `归墟/` 目录执行，故障处理窗口增强的桌面端部分）：

```bash
./app/.venv/Scripts/python.exe app/tests/test_fault_ai_v0290.py   # 37 项：故障智能处理（含桌面端 preload/main 的 openWorkBuddy 静态契约、工具安全、设置校验、假 DeepSeek 端到端；约 8 秒，不联网）
```

v0.29.0 验证覆盖：`preload.js` 暴露的 `openWorkBuddy` 桥到 `gx:open-workbuddy`，主进程优先 `workbuddy://home` 协议唤起 WorkBuddy，失败回退可执行文件；桌面端升到 0.29.0 后托盘、收起、退出、下载设置等既有行为回归全过。

---

## 七、安全退出（v0.36.0）

托盘右键「退出归墟」不再只是关窗口：它会把插件技能和 8765 服务一起安全收尾，避免留下看不见的后台进程。

### 退出流程（三条退出路径共用）

`托盘右键「退出归墟」（quitByRequest）` / `窗口菜单 文件→退出` / `卷灵 --gx-quit` → `app.quit()` →
第一个 `before-quit`（置 `quitting = true`，停提取问答轮询与截图定时器）→ 第二个 `before-quit` 发现 `shutdownReady` 还是 false，就 `event.preventDefault()` 并启动 `startGracefulShutdown()`：

| 步骤 | 做什么 | 日志（需 `GX_DESKTOP_DEBUG=1`） |
|---|---|---|
| 1 | `POST /api/v1/skills/plugins/close-all`：给技能中心打开的插件（提取问答）发正常关闭请求（`WM_CLOSE`，超时 5 秒才兜底强杀），连同它的 Electron 子进程与读取助手一起收干净 | `safe exit: plugins {"closed":1,"running":0}` |
| 2 | 若 8765 在**本机**（`127.0.0.1` / `localhost` / `::1`）：`POST /api/v1/system/shutdown {reason:'desktop_exit', close_plugins:true}`，服务优雅停机并写 `system_shutdown` / `app_stop` 日志 | （服务端日志） |
| 3 | `waitServerExit(pid, 9000)`：轮询 `/api/v1/health` 与进程是否还在，等服务真的退出；**只有 9 秒超时**才 `taskkill /F /T` 兜底并记 `safe exit: server did not stop in time, force killed pid …` | `safe exit: server stopped {"how":"pid-gone"或"health-down","pid":…}` |
| 4 | `shutdownReady = true` → 再次 `app.quit()` → `will-quit` 清 `running.json`、销毁托盘图标，进程退出 | `safe exit: done in 2649 ms` |

- 服务连接不上、接口是旧版本（404）、或 BASE 指向远程机器（`GX_DESKTOP_BASEURL`）：跳过对应步骤直接继续退出，**不会卡住**；退出过程约 3 秒（有插件时插件正常关闭约 2 秒 + 服务收尾不到 1 秒）。
- 保存窗口位置/大小、清理 `running.json`、销毁托盘这些原有收尾逻辑不变。
- 主程序即使被**异常强杀**（任务管理器结束 / 进程崩溃）：提取问答插件每 2 秒心跳一次，连不上归墟服务约 6 秒后会自己安全退出（`app.quit()` → 清理读取助手子进程），不会变成孤儿窗口。

### 自动化验收钩子

| 环境变量 | 作用 |
|---|---|
| `GX_DESKTOP_TRAY_QUIT_FILE=<文件>` | 文件一出现，就调用托盘右键菜单里「退出归墟」的**同一个 click**（不弹真实菜单，等价于鼠标点了那一项）；仅供自动化验收，平时不设不生效 |
| `GX_DESKTOP_TRAY_PROBE=<文件>` | 把托盘状态写成 JSON（`created / tooltip / menu / phase …`），可核对菜单最后一项是「退出归墟」 |
| `GX_DESKTOP_DEBUG=1` | 输出 `safe exit:` 等日志（自动化脚本靠它断言流程） |

### 测试

在 `归墟/` 目录执行：

```bash
./app/.venv/Scripts/python.exe app/tests/test_safe_exit_v036.py            # 13 项：启动器 / 关闭插件 / 停机接口 / 桌面端退出顺序静态契约（约 10 秒，不开窗口）
cd plugins/qa-extract
../../app/.venv/Scripts/python.exe tests/e2e_safe_exit_v036.py            # 43 项：真 Electron 桌面 + 真插件 + 隔离服务（端口 8796，约 75~100 秒）
```

回归（改动后仍应全过）：`test_hide_on_close_v0288.py` 14/14、`test_quit_main_v0284.py` 18/0、`test_tray_v0287.py` 18/18。

E2E 覆盖：无黑窗启动（`启动归墟.bat` → `启动归墟（无黑窗）.vbs` → 隐藏启动命令 → 服务健康 200、日志落入 `GX_LAUNCH_LOG`、无新增可见控制台窗口）→ 桌面端接入隔离服务、托盘探针菜单末项「退出归墟」→ 拉起提取问答插件 → 触发托盘菜单「退出归墟」→ `safe exit: plugins {"closed":1,"running":0}` → `server stopped` → `done in … ms` → 桌面进程 / 插件进程 / Electron 子进程全部退出、端口释放、服务日志 `skill_close`（`forced:false`）/ `system_shutdown` / `app_stop`、无 `skill_close_forced`、`running.json` 清零 → 另起一套并强杀服务进程，插件约 5.5 秒后自动退出。截图与证据：`验收截图_v0.36/`（2 张 + `退出过程_证据.txt` + `验收结果.json`）。
