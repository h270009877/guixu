# 归墟（Guixu）· 本地优先的个人知识库

> 一个跑在自己电脑上的「个人知识库 + 阅读室 + 桌面宠物」桌面软件：浏览器采集 / 电子书阅读 / 思维导图 / 办公文档 / AI 问答与总结 / 定时巡检 / 故障自愈，全部本地存储、离线可用。

- 当前版本：**v0.30.0**（见 [`VERSION`](VERSION)，单一版本来源；改版本只走 `tools/bump_version.py`）
- 仓库：<https://github.com/h270009877/guixu>
- 许可证：**离线个人使用许可**，详见 [`LICENSE`](LICENSE)（商业分发 / 二次售卖需作者书面许可）

## 它是什么

归墟是一个**单机运行**的本地知识库系统：后端是 FastAPI（只监听 `127.0.0.1`，不暴露到局域网），前端是原生 JavaScript 页面（无框架，可读源码直接运行），外加深色/浅色一致的 Electron 独立桌面窗口、系统托盘与桌宠「卷灵」。知识、附件、日志、设置全部以「文件即真源」的方式保存在 `data/` 目录，备份与迁移只需复制文件夹。

### 主要能力

| 模块 | 说明 |
|---|---|
| 知识库 | 条目 / 目录树 / 标签 / 五档页签（总结 · 正文 · 结构化数据 · 版本 · 操作日志）/ 全文检索 / 回收站 |
| 采集入库 | 浏览器扩展采集（结构嗅探 → 模块勾选 → 入库）、网页 / PDF / 文档抓取、图片本地化、章节拆分、批量队列 |
| 阅读室 | 上传 PDF / EPUB / DOCX / TXT / MD 电子书 → 本地解析切章 → AI 领读 → 审阅 → 确认入库「阅读心得」 |
| 编辑与创作 | 正文 Markdown 工作台、思维导图、画板、办公文档（Word / Excel / PPT 嵌入块）、图文笔记导出 |
| AI 能力 | AI 智能分析、总结页、问归墟、活知识提取与夜读、智能管家代管；密钥默认只在本机 |
| 自动化 | 定时巡检任务、备份与校验、`.kbpack` 知识包导入导出、技能中心、MCP（模型上下文协议）桥接 |
| 桌面体验 | Electron 独立窗口、系统托盘与右键菜单、关窗只收进托盘、全局下载设置、桌宠卷灵联动 |
| 稳定性 | 故障记录库、启动自愈、看门狗、AI 自动修复（DeepSeek 工具循环）/ WorkBuddy 任务单 |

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
├─ LICENSE                 离线个人使用许可
├─ app/
│  ├─ server/              FastAPI 后端（routers / services / mind / mcp_runtime）
│  ├─ web/                 前端可读源码
│  │  ├─ app.js            入口：状态、列表、工作台、图谱、引导启动
│  │  ├─ modules/          ES Module：detail / settings / attachments / faults
│  │  ├─ body-edit.js 等   经典脚本（按 window 全局名与入口协作）
│  │  └─ dist/             构建产物（默认不入库，由 tools 生成）
│  ├─ tools/               build_frontend.py 等构建脚本
│  ├─ tests/               单元与静态契约测试（自研 check() 风格）
│  └─ requirements.txt     后端依赖（全部为可商用开源许可证）
├─ 归墟桌面端/             Electron 独立窗口（托盘、下载设置、故障面板桥）
├─ 卷灵桌面管家/           桌面宠物与联动
├─ plugins/                官方插件（提取问答等）
├─ tools/                  版本号工具、统一测试入口、JS 语法检查
├─ .github/workflows/      CI 流水线
├─ 说明文档/               开发记录与验收说明
└─ data/                   运行数据（不入库）
```

## 版本号规则

- 采用**语义化版本** `主.次.修`（如 `0.30.0`），唯一来源是仓库根目录的 `VERSION`。
- 同步落点：`app/web/index.html` 四个核心资源 `?v=`、`app/server/config.py` 兜底常量、`归墟桌面端/package.json`。
- 命令：

```bat
app\.venv\Scripts\python tools\bump_version.py --check     :: 只校验
app\.venv\Scripts\python tools\bump_version.py 0.31.0      :: 改版本并同步所有落点
```

> 历史说明文档里的 `v0.xx` 是早期开发迭代批次号（如 v0.29.0 故障面板增强），与产品版本不是同一套编号，不再混用。

## 开发与测试

```bat
:: 代码风格（ruff，固定版本 0.9.10）
app\.venv\Scripts\python -m pip install ruff==0.9.10
app\.venv\Scripts\python -m ruff check .

:: JS 语法检查（需要 node 在 PATH，或 --node 指定路径）
app\.venv\Scripts\python tools\check_js.py

:: 前端构建（需要 esbuild；产物进 app/web/dist）
npm install --no-save --no-package-lock esbuild@0.25.0
app\.venv\Scripts\python app\tools\build_frontend.py --esbuild node_modules\.bin\esbuild.cmd --node node

:: 运行全部单元 / 契约测试并生成汇总报告（reports/test-report.md + .json）
app\.venv\Scripts\python tools\run_tests.py -j 4

:: 端到端测试（需要 Electron 与桌面环境）
app\.venv\Scripts\python tools\run_tests.py --e2e
```

CI（GitHub Actions，`windows-latest`）会依次执行：版本一致性检查 → ruff → JS 语法检查 → 构建前端 → 全量测试 → 上传 `reports/`；测试失败时会把 `reports/test-report.md` 的失败明细直接打印到日志（最近一次结果：118/118 文件、3697/3697 断言通过）。仓库根目录的 `.gitattributes` 固定了换行（文本 LF、bat/cmd/ps1 CRLF、vbs 与二进制原样），Windows 上也不要把源码转成 CRLF。

### 前端模块化约定（v0.30.0 起）

- 浏览器以 `<script type="module" src="/app.js">` 加载入口；`app.js` 通过原生 `import` 引入 `app/web/modules/` 下的四个模块：`detail.js`（条目详情）、`settings.js`（设置中心）、`attachments.js`（附件与下载设置）、`faults.js`（故障面板接入）。
- 其余仍按经典脚本加载的文件（`office-*.js`、`body-edit.js`、`fault-panel.js`、`reader.js` 等）继续通过 `window` 上的原名访问入口能力：`app.js` 末尾的统一桥接会把入口与模块的导出名挂回 `window`。
- 浏览器实际拿到的是 `app/tools/build_frontend.py` 用 esbuild 打包、压缩、指纹化的 `dist/` 产物；直接访问 `/app.js` 等可读源码仅用于测试与调试。

## 许可证摘要

你可以免费在本人设备上离线安装、运行、修改本软件用于个人学习与工作；**不得**商业销售、付费分发、SaaS 托管或作为自有产品对外发布。第三方开源依赖（FastAPI、Uvicorn、Electron、python-docx、openpyxl、python-pptx、pypdf、RapidOCR 等）仍按其各自开源许可证使用。完整条款以 [`LICENSE`](LICENSE) 为准。
