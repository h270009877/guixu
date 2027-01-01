# 归墟（Guixu）· 本地优先的个人知识库

> 一个跑在自己电脑上的「个人知识库 + 阅读室 + 桌面宠物」桌面软件：浏览器采集 / 电子书阅读 / 思维导图 / 办公文档 / AI 问答与总结 / 定时巡检 / 故障自愈，全部本地存储、离线可用。

- 当前版本：**v0.31.0**（见 [`VERSION`](VERSION)，单一版本来源；改版本只走 `tools/bump_version.py`）
- 开发者：**jimmy-白石** · <https://github.com/h270009877/>
- 仓库：<https://github.com/h270009877/guixu>
- 使用手册：[`docs/manual/使用手册.md`](docs/manual/使用手册.md)（自动生成离线页面 `app/web/help.html`，软件内顶栏「?」打开）
- 许可证：**离线个人使用许可**，详见 [`LICENSE`](LICENSE)（商业分发 / 二次售卖需作者书面许可）
- 第三方组件：[`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)、[`NOTICE`](NOTICE)

## 它是什么

归墟是一个**单机运行**的本地知识库系统：后端是 FastAPI（只监听 `127.0.0.1`，不暴露到局域网），前端是原生 JavaScript 页面（无框架，可读源码直接运行），外加深色/浅色一致的 Electron 独立桌面窗口、系统托盘与桌宠「卷灵」。知识、附件、日志、设置全部以「文件即真源」的方式保存在 `data/` 目录，备份与迁移只需复制文件夹。

### 主要能力

| 模块 | 说明 |
|---|---|
| 知识库 | 条目 / 目录树 / 标签 / 五档页签（总结 · 正文 · 结构化数据 · 版本 · 操作日志）/ 全文检索 / 回收站 |
| 采集入库 | 浏览器扩展采集（结构嗅探 → 模块勾选 → 入库）、网页 / PDF / 文档抓取、图片本地化、章节拆分、批量队列 |
| 阅读室 | 上传 PDF / EPUB / DOCX / TXT / MD 电子书 → 本地解析切章 → AI 领读 → 审阅 → 确认入库「阅读心得」 |
| 编辑与创作 | 正文 Markdown 工作台、思维导图、画板、办公文档（Word / Excel / PPT 嵌入块）、图文笔记导出 |
| AI 能力 | AI 智能分析、总结页、总归墟（整库问答）、活知识（原子提取与代管）、智能管家、技能中心、MCP 与外部协助 |
| 自动化 | 定时巡检任务、备份与校验、`.kbpack` 知识包导入导出、任务看板 |
| 桌面体验 | Electron 独立窗口、系统托盘与右键菜单、关窗只收进托盘、全局下载设置、桌宠卷灵联动 |
| 稳定性 | 故障记录库、启动自愈、看门狗、AI 自动修复（DeepSeek 工具循环）/ WorkBuddy 任务单 |

### 帮助手册

- **软件内**：顶栏右侧「?」按钮在独立窗口中打开离线使用手册（`app/web/help.html`，不联网）；设置面板底部的「使用手册」链接、桌面窗口「帮助 → 使用手册」、托盘菜单「使用手册」同样可达；
- **源文件**：`docs/manual/使用手册.md`；
- **自动生成**：修改源文件后运行 `app\.venv\Scripts\python tools\build_manual.py`，CI 会用 `--check` 校验手册与源文件一致。

### 关键安全设计

- 服务只绑定 `127.0.0.1`，并校验 `Host`；写操作校验 `Origin`；插件走配对令牌。
- 出站网络请求默认**关闭**，需手动打开总开关；AI 调用受敏感库 / 白名单保护约束。
- **API Key 采用 Windows DPAPI 加密落盘**（`ai_api_key_enc` / `steward_ai_api_key_enc`，当前 Windows 用户作用域），设置文件中不再出现明文密钥；接口只返回「是否已配置 + 脱敏串」。
- 故障自动修复的写文件工具只允许项目内源码路径，禁止改写 `data/`、`故障记录/`、`.git/` 等目录，并自动备份原文件。

## 快速开始

### 方式一：便携版（推荐给最终用户）

从 `发布/` 下载便携压缩包解压后，双击 `启动归墟.bat`（或 `启动归墟（无黑窗）.vbs`）。内置 Python 运行时，无需另装依赖。

### 方式二：源码运行（开发 / 贡献）

环境：Windows 10/11、Python 3.11+（3.13 已验证）、Node.js 22（仅前端构建与语法检查需要）。

```bat
python -m venv app\.venv
app\.venv\Scripts\python -m pip install -r app\requirements.txt
app\.venv\Scripts\python app\server\main.py --port 8765
```

打开 <http://127.0.0.1:8765/> 即可使用；桌面窗口与桌宠在 `归墟桌面端/`、`卷灵桌面管家/`（需各自安装 Electron 依赖）。

## 目录速览

```
.
├─ VERSION                 产品版本（唯一来源）
├─ LICENSE                 离线个人使用许可（版权归 jimmy-白石）
├─ NOTICE                  版权与第三方组件声明摘要
├─ THIRD_PARTY_NOTICES.md  第三方开源组件清单、许可证与使用位置
├─ CHANGELOG.md            版本更新日志
├─ CONTRIBUTING.md         贡献指南与提交前检查
├─ app/
│  ├─ server/              FastAPI 后端（routers / services / mind / mcp_runtime）
│  ├─ web/                 前端可读源码
│  │  ├─ app.js            入口：状态、列表、工作台、图谱、引导启动、帮助入口
│  │  ├─ modules/          ES Module：detail / settings / attachments / faults
│  │  ├─ help.html         离线使用手册（由 tools/build_manual.py 生成）
│  │  ├─ body-edit.js 等   经典脚本（按 window 全局名与入口协作）
│  │  ├─ vendor/           原样引入的第三方前端库（simple-mind-map，含 LICENSE / NOTICE）
│  │  └─ dist/             构建产物（不入库，由 tools 生成）
│  ├─ tools/               build_frontend.py 等构建脚本
│  ├─ tests/               单元与静态契约测试（自研 check() 风格）
│  └─ requirements.txt     后端依赖（全部为可商用开源许可证）
├─ 归墟桌面端/             Electron 独立窗口（托盘、下载设置、关于、帮助窗口、故障面板桥）
├─ 卷灵桌面管家/           桌面宠物与联动
├─ plugins/                官方插件（提取问答 qa-extract、书→知识 books-kb）
├─ tools/                  版本 / 测试 / 语法 / 手册 / 版权头 / 签名工具
├─ docs/                   文档索引、使用手册源文件、架构说明
├─ 说明文档/ 设计资料/     历史开发记录与设计档案
├─ .github/workflows/      CI 流水线
└─ data/ 故障记录/         运行数据（不入库）
```

## 开源与第三方组件

归墟在实现中使用了以下开源组件，均为允许免费商用的宽松许可证（MIT / BSD / Apache-2.0 等），不包含 GPL / AGPL 组件；完整清单、版权声明与许可证原文位置见 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)。

**直接引入或改编自 GitHub 的代码（已在源码中保留版权声明）**

| 组件 | 许可证 | 版权 | 使用位置 |
|---|---|---|---|
| [simple-mind-map](https://github.com/wanglin2/mind-map) | MIT | Copyright (c) 2021-2023 The MindMap Team | `app/web/vendor/simple-mind-map/`（原样引入） |
| [book-to-skill](https://github.com/virgiliojr94/book-to-skill) | MIT | Copyright (c) 2025 virgiliojr94 | `plugins/books-kb/skills/book-to-skill/`（改编） |
| [AI-reads-books-page-by-page](https://github.com/echohive42/AI-reads-books-page-by-page) | MIT | Copyright (c) 2025 echohive | `plugins/books-kb/skills/page-reader/`（改编） |
| [bookleme](https://github.com/bookleme/bookleme) | MIT | Copyright (c) 2026 BookLeme contributors | `plugins/books-kb/skills/faithful-verify/`（改编） |
| [LORE](https://github.com/Jatin-Roopchandani/LORE) | MIT | Copyright (c) 2026 Jatin Roopchandani | `plugins/books-kb/skills/cited-qa/`（改编） |

**运行时依赖**：FastAPI、Uvicorn、httpx、trafilatura、pypdf、lxml、python-docx、openpyxl、python-pptx、Pillow、RapidOCR、ONNX Runtime、pypdfium2、python-multipart、comtypes、MCP SDK、Electron 等（详见 `app/requirements.txt` 与 `THIRD_PARTY_NOTICES.md`）。

开发约定：新增依赖前请确认许可证允许免费商用；引入或改编外部代码须在代码内写明来源与版权，并同步更新 `THIRD_PARTY_NOTICES.md` 与 `NOTICE`。详见 [`CONTRIBUTING.md`](CONTRIBUTING.md)。

## 版本号规则

- 采用**语义化版本** `主.次.修`（如 `0.31.0`），唯一来源是仓库根目录的 `VERSION`。
- 同步落点：`app/web/index.html` 核心资源 `?v=`、`app/server/config.py` 兜底常量、`归墟桌面端/package.json`。
- 命令：

```bat
app\.venv\Scripts\python tools\bump_version.py --check     :: 只校验
app\.venv\Scripts\python tools\bump_version.py 0.32.0      :: 改版本并同步所有落点
```

> 历史说明文档里的 `v0.xx` 是早期开发迭代批次号（如 v0.29.0 故障面板增强），与产品版本不是同一套编号，不再混用。

## 开发与测试

```bat
:: 代码风格（ruff，固定版本 0.9.10）
app\.venv\Scripts\python -m pip install ruff==0.9.10
app\.venv\Scripts\python -m ruff check .

:: JS 语法检查（需要 node 在 PATH，或 --node 指定路径）
app\.venv\Scripts\python tools\check_js.py

:: 使用手册同步校验（改了 docs/manual/使用手册.md 后运行 tools/build_manual.py 重新生成）
app\.venv\Scripts\python tools\build_manual.py --check

:: 源码版权头校验（新增源文件后可加 --fix 自动补齐）
app\.venv\Scripts\python tools\check_headers.py --check

:: 前端构建（需要 esbuild；产物进 app/web/dist）
npm install --no-save --no-package-lock esbuild@0.25.0
app\.venv\Scripts\python app\tools\build_frontend.py --esbuild node_modules\.bin\esbuild.cmd --node node

:: 运行全部单元 / 契约测试并生成汇总报告（reports/test-report.md + .json）
app\.venv\Scripts\python tools\run_tests.py -j 4

:: 打包期：把开发者 / 许可信息写进 EXE 版本资源（Windows 文件属性「详细信息」）
app\.venv\Scripts\python tools\set_exe_version.py --dir 发布\归墟便携版
app\.venv\Scripts\python tools\set_exe_version.py --check --dir 发布\归墟便携版

:: 端到端测试（需要 Electron 与桌面环境）
app\.venv\Scripts\python tools\run_tests.py --e2e
```

CI（GitHub Actions，`windows-latest`）会依次执行：版本一致性检查 → ruff → 使用手册同步检查 → 源码版权头检查 → JS 语法检查 → 构建前端 → 全量测试 → 上传 `reports/`；测试失败时会把 `reports/test-report.md` 的失败明细直接打印到日志。仓库根目录的 `.gitattributes` 固定了换行（文本 LF、bat/cmd/ps1 CRLF、vbs 与二进制原样），Windows 上也不要把源码转成 CRLF。

### 前端模块化约定（v0.30.0 起）

- 浏览器以 `<script type="module" src="/app.js">` 加载入口；`app.js` 通过原生 `import` 引入 `app/web/modules/` 下的四个模块：`detail.js`（条目详情）、`settings.js`（设置中心）、`attachments.js`（附件与下载设置）、`faults.js`（故障面板接入）。
- 其余仍按经典脚本加载的文件（`office-*.js`、`body-edit.js`、`fault-panel.js`、`reader.js` 等）继续通过 `window` 上的原名访问入口能力：`app.js` 末尾的统一桥接会把入口与模块的导出名挂回 `window`。
- 浏览器实际拿到的是 `app/tools/build_frontend.py` 用 esbuild 打包、压缩、指纹化的 `dist/` 产物；直接访问 `/app.js` 等可读源码仅用于测试与调试。

更多文档：[`docs/README.md`](docs/README.md)（文档索引）、[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)（代码结构与运行原理）、[`docs/manual/使用手册.md`](docs/manual/使用手册.md)（使用手册）。

## 开发者信息

- 开发者：**jimmy-白石**
- 主页 / 联系方式：<https://github.com/h270009877/>
- 项目仓库：<https://github.com/h270009877/guixu>

开发者信息在软件中的位置：设置面板底部、桌面端托盘「关于归墟」与应用菜单、使用手册与便携版使用说明、EXE 版权栏（`归墟桌面端/package.json` 的 `author` / `copyright` / `homepage` / `productName` 与 `build.win.legalCopyright` / `companyName`；打包后执行 `tools/set_exe_version.py` 把 CompanyName / LegalCopyright / ProductName 等以 UTF-16 写入 Windows 版本资源，随后再做代码签名）、本 README 与 [`LICENSE`](LICENSE)。

## 许可证摘要

你可以免费在本人设备上离线安装、运行、修改本软件用于个人学习与工作；**不得**商业销售、付费分发、SaaS 托管或作为自有产品对外发布。第三方开源依赖（FastAPI、Uvicorn、Electron、python-docx、openpyxl、python-pptx、pypdf、RapidOCR 等）仍按其各自开源许可证使用。完整条款以 [`LICENSE`](LICENSE) 为准。
