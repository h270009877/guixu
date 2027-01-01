# 归墟 · 代码结构与运行原理

> 面向开源阅读者与贡献者的架构速览。更偏使用说明请见 [`manual/使用手册.md`](manual/使用手册.md)。

## 1. 总体架构

```
浏览器 / Electron 桌面窗口
        │  HTTP（仅 127.0.0.1:8765）
        ▼
app/server/main.py            启动入口：参数解析 → 自检/自愈 → uvicorn 启动
        │
app/server/app.py             应用工厂：Host/Origin 防护 → 路由 → 静态资源 → 统一错误
        ├─ routers/           各业务接口（items / search / reader / ai / ask / tasks / cron / skills / mcp / ...）
        ├─ services/          业务服务（阅读室、OCR、办公文档、备份、任务、技能、自愈、AI 网关、...）
        ├─ core.py            数据核心（知识库目录、SQLite 全文索引、条目读写、日志、设置）
        ├─ data/              运行时数据（不入库）：知识库、设置、日志、阅读室、备份、技能 ...
        └─ web/               前端静态资源（可读源码，构建后从 web/dist 提供指纹化产物）
```

- 应用是**单进程、本机使用**：服务只绑定 `127.0.0.1`，校验 `Host` 防 DNS Rebinding、校验 `Origin` 防跨站写请求；
- 存储采用「**文件即真源**」：每个条目是 `data/知识库/<库>/...` 下的文件夹，内含 `正文.md`、`清单.json`、`操作日志.jsonl`、`版本/`、`附件/` 等；SQLite（`data/索引.sqlite` 等）只是可重建的检索索引；
- 错误与故障：运行期未捕获异常写入 `故障记录/`，启动前由 `fault_heal.py` 参考历史记录自愈；运行期由看门狗监视健康状态。

## 2. 后端模块

| 目录 / 文件 | 职责 |
| --- | --- |
| `app/server/main.py` | 命令行入口：`--port` / `--data` / `--no-seed` / `--reindex` |
| `app/server/config.py` | 路径、端口、版本（`APP_VERSION` 读根目录 `VERSION`）与默认配置 |
| `app/server/core.py` | `Core` 类：知识库、条目、版本、标签、目录、回收站、全文索引、日志、设置 |
| `app/server/app.py` | FastAPI 工厂：安全中间件、路由注册、静态资源（`StaticDelivery`）、错误格式 |
| `app/server/routers/` | REST API，前缀 `/api/v1`：条目、搜索、采集、阅读室、AI、总归墟、任务、定时、技能、MCP、故障、设置等 |
| `app/server/services/` | 领域服务：`reader*`（电子书解析与领读）、`ocr.py`、`office_*.py`（Word/Excel/PPT/思维导图/画板/图表）、`ask.py`、`ai_gateway.py`、`secret_store.py`（DPAPI）、`fault_*.py`、`skills.py`、`pet*.py`、`scheduler.py`、`backup.py`、`kbpack.py` 等 |
| `app/server/mind/` | 活知识（知识原子）存储、提取与网关 |
| `app/server/mcp_runtime/` | MCP 服务端 / 客户端运行时 |
| `app/server/static_delivery.py` | 发布产物指纹缓存、br/gzip 协商与 ETag |

## 3. 前端结构

- **可读源码**位于 `app/web/`，浏览器实际加载的是 `app/tools/build_frontend.py` 用 esbuild 生成的 `app/web/dist/` 指纹化压缩产物；
- `app/web/app.js` 为 ES Module 入口，引入 `app/web/modules/` 下的四个模块：`detail.js`（条目详情与 Markdown 渲染）、`settings.js`（设置中心）、`attachments.js`（附件与下载设置）、`faults.js`（故障面板桥接）；
- 其余脚本（`office-*.js`、`body-edit.js`、`reader.js`、`mind.js`、`ask.js`、`tasks.js`、`cron.js`、`skills.js`、`fault-panel.js`、`assist.js` 等）为经典脚本，通过 `window` 全局名与入口协作；`app.js` 末尾把入口与模块导出统一挂回 `window`；
- 样式位于 `app/web/*.css`；图标使用 `index.html` 内联 SVG sprite；
- 离线使用手册是独立静态页 `app/web/help.html`，由 `tools/build_manual.py` 从 `docs/manual/使用手册.md` 生成，顶栏「?」按钮以独立窗口打开；
- 安全策略 CSP：`default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'`。

## 4. 桌面端与桌宠

| 目录 | 说明 |
| --- | --- |
| `归墟桌面端/` | Electron 主进程：独立窗口、单实例锁、托盘与右键菜单、关窗收进托盘、下载设置、等待/离线页、关于对话框、帮助窗口；通过 preload 仅暴露最小 IPC 能力 |
| `卷灵桌面管家/` | Electron 桌宠：绿幕视频实时抠像、气泡与动作、与归墟服务联动的右键菜单（启动服务 / 重新启动 / 全部退出 / 退出归墟） |
| `卷灵管家/` | 桌宠素材（绿幕视频） |

## 5. 插件

| 目录 | 说明 |
| --- | --- |
| `plugins/qa-extract/` | 「提取问答」插件：Electron 窗口 + Python UI Automation 辅助进程 |
| `plugins/books-kb/` | 阅读室「书 → 可检索知识」插件引擎（改编自四个 MIT 开源项目，见 `THIRD_PARTY_NOTICES.md`） |

## 6. 工程化工具（`tools/` 与 `app/tools/`）

| 工具 | 作用 |
| --- | --- |
| `tools/bump_version.py` | 校验 / 更新版本号落点（`VERSION` 为唯一来源） |
| `tools/run_tests.py` | 统一运行全部测试（unit / e2e，并行、超时、报告 `reports/test-report.md/.json`） |
| `tools/check_js.py` | 用 `node --check` 检查全部前端 JS 语法 |
| `tools/build_manual.py` | 由手册 Markdown 生成离线 `app/web/help.html`（`--check` 校验同步） |
| `tools/check_headers.py` | 校验 / 补齐自有源码的版权与 SPDX 头 |
| `tools/sign_release.py` | 发布包 Authenticode 签名与校验（需证书与 signtool） |
| `app/tools/build_frontend.py` | 构建 `app/web/dist` 指纹化静态产物 |

## 7. 测试与 CI

- 测试位于 `app/tests/`（约 120 个文件）与 `plugins/*/tests/`，使用自研 `check()` 风格，无需 pytest；部分测试依赖 Electron 运行时会自动跳过或用占位运行时；
- 每个测试文件可单独运行：`app\.venv\Scripts\python app\tests\test_xxx.py`；
- 统一入口：`app\.venv\Scripts\python tools\run_tests.py -j 4 --report reports`；
- CI 位于 `.github/workflows/ci.yml`（GitHub Actions，windows-latest）：版本检查 → ruff → 手册同步 → 版权头检查 → JS 语法 → 构建前端 → 全量测试 → 上传报告。
