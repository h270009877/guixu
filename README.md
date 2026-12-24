# 归墟 · 本地知识库

> 个人本地知识库软件。策划阶段已收口（全部 162 条决策已定，见 `00_策划与规范/归墟知识库_决策记录_v1.0.md`），当前处于开发阶段。
> 当前：**v0.2.0（骨架换代 + M1 最小流程）** —— FastAPI 本地服务 + 原生 JS 界面；新增「网页抓取入库」（真实抓取一个网页 → 抽取正文转 Markdown → 入库，含原始页面快照）；出站受「出站网络请求」总开关（默认关闭）与库级策略双重约束。
> 路线与差距盘点见 `00_策划与规范/归墟知识库_开发计划与v0.2迭代清单_v1.0.md`。

## 目录

```
归墟/
├─ 00_策划与规范/          策划阶段全部方案/规范 + 决策记录 v1.0 + 开发计划与 v0.2 迭代清单
├─ 01_原型/                界面原型 v1.0 / v2.0 / v3.0 / v4.0 / v5.0（v5.0 为当前设计基线）
├─ 02_样例/                导入合规报告与条目样例（开发对照用）
├─ app/
│  ├─ requirements.txt     后端依赖（fastapi / uvicorn / httpx / trafilatura）
│  ├─ server/              FastAPI 本地服务（仅监听 127.0.0.1:8765）
│  │  ├─ main.py           入口：参数解析 + Core 初始化 + uvicorn 启动
│  │  ├─ app.py            应用装配：Host/Origin/CSP 中间件、异常处理、静态资源
│  │  ├─ core.py           库 / 条目 / 白名单(旧口径) / 出站判定 / 设置 / FTS5 / 哈希链日志
│  │  ├─ routers/          health / libraries / items / search / egress / logs / settings / capture
│  │  └─ services/web_capture.py   网页抓取：URL 规范化、SSRF 防护、robots、限速、抽取、入库
│  ├─ web/                 前端（index.html + app.css + app.js，原生 JS 无构建）
│  └─ tests/
│     ├─ smoke_test.py        v0.1 冒烟测试（57 项断言，子进程真起服务）
│     ├─ test_web_capture.py  网页抓取测试（72 项断言，含夹具站点）
│     └─ real_web_check.py    真实联网抽查脚本（可选）
├─ data/                   运行数据（不纳入源码备份；首次启动自动建示例库）
└─ README.md
```

## 安装与启动

需要 Python 3.11+（已测 3.13）。

```bash
# 首次：安装依赖（建议项目虚拟环境）
python -m pip install -r 归墟/app/requirements.txt

# 启动（默认 127.0.0.1:8765，数据在 归墟/data）
python 归墟/app/server/main.py
python 归墟/app/server/main.py --port 9000 --data D:/my_guxu_data
```

浏览器打开 http://127.0.0.1:8765/ 。首次启动会建两个示例库：`电商视觉知识库`（通用，3 条）与 `客户合同库`（敏感，1 条）。

**使用网页导入**：列表顶部「导入网页」→ 填链接 → 若总开关未开，按钮为「开启出站并抓取」（一步开启并抓取，写 `ai_switch_on` 日志）；也可先在「设置 → 出站网络请求（总开关）」开启。敏感库始终禁止抓取。

测试（在 `归墟/app` 下，使用临时数据目录，不污染 `data/`）：

```bash
./.venv/Scripts/python.exe tests/smoke_test.py          # 57 项
./.venv/Scripts/python.exe tests/test_web_capture.py    # 72 项
./.venv/Scripts/python.exe tests/real_web_check.py [URL] [数据目录]   # 真实联网（可选）
```

## v0.2.0 本轮新增（M1）

| 项 | 说明 |
|---|---|
| 后端骨架 | 由 `ThreadingHTTPServer` 手写路由迁到 **FastAPI + uvicorn**；v0.1 接口路径/形状/错误体保持兼容（原 57 项冒烟零改动通过）；`/docs`、`/openapi.json` 关闭 |
| 设置接口 | `GET/PATCH /api/v1/settings`：出站总开关 `outbound_enabled`（默认 `false`；落盘 `设置/设置.json`；变更写 `ai_switch_on/off`；类型错 400；跨站 Origin 403） |
| 网页抓取 M1 | `POST /api/v1/capture/web`：URL 规范化 → 出站闸门（总开关 + 库策略，任一不通过则**零请求**并写 `egress_blocked`）→ robots.txt → 抓取（手动重定向 ≤5 次、每跳 SSRF 校验、5 MB 流式限长、15 s 超时、GBK 等编码回退）→ trafilatura 抽正文转 Markdown → 入库（`type: web`、`source` 块、`扩展/原始页面.html`、`扩展/抓取信息.json`）→ 写 `web_fetch_start/done`、`import_commit` 与条目事件 `capture` |
| 安全约束 | 仅 `http/https`；禁 userinfo；拒绝内网/本机/链路本地/保留地址（含 `169.254.169.254`、IPv4 映射 IPv6）；同域串行且间隔 ≥1 s；不递归；只收 HTML（PDF/图片等 415）；不登录、不绕付费墙 |
| 界面 | 列表顶部「导入网页」按钮与弹窗（类别/主题/标签、出站提示）；详情页来源行（链接/站点/作者/发布/抓取时间）与「网页剪藏 · 已存档原始页面」chip；设置弹窗新增出站总开关；日志弹窗新增动作中文名 |
| 依赖 | `app/requirements.txt` 锁定 4 个直接依赖（共 35 个包）；`.venv/` 不入 git |

## v0.1.0 已实现（按决策基线）

| 域 | 已实现 | 对应决策 |
|---|---|---|
| 库 | 多库 + 顶栏切换器；建库；库策略 `库信息.json` + `库清单.json` 双源（`policy_hash` / `generation`）；不一致或损坏**一律按敏感库** | 46/161、42–47、150 |
| 库级出站 | 敏感库：出站判定一律拒绝（含已挂白名单的条目）；切回通用须输入库名；策略变更 `generation+1`、`change_id`、写日志 | 150–158 |
| 条目 | 四层目录 `知识库/<库>/<NN_类别>/<主题>/<YYYYMMDD>_<短名>__<id>`；`正文.md`(YAML 头)+`清单.json`+`版本/`+`操作日志.jsonl`+`附件/`+`扩展/`；新建/编辑/乐观锁版本冲突 | 10/42–45/47 |
| 白名单 | 条目级；随 `正文.md` frontmatter 持久；绑定 `content_hash`；不升版本、不写快照；镜像 + 事件链校验；外改/只改清单判 `pending`；改内容转 `stale`。**注意：当前仍是 v0.1「出站白名单」旧口径，M2 将反转为「受软件保护」** | 145–149、159 |
| 出站判定 | 本地判定接口：库策略 → 白名单生效 → 用途匹配；每次拒绝/通过都写软件日志 | 150–153、162 |
| 检索 | SQLite FTS5 trigram（≥3 字）+ LIKE 回退（<3 字）；命中摘要 | 15 |
| 日志 | 软件日志与条目日志均为哈希链（`prev_hash`/`event_hash`/`seq`）；`/api/v1/logs/verify` 校验 | 12、16 |
| 界面 | 高级灰白浅色；主按钮近黑 `#1B1B19`；四档缩放；库徽标（通用/敏感）；白名单五态徽标；设置弹窗；日志弹窗 | 48–53 |

## 尚未实现（按《开发计划与 v0.2 迭代清单》推进）

1. **M2（下一步）**：白名单=受软件保护 + 条目保密级别（四档）+ 导出拦截 + 16 项合规（规则引擎 / 重构器 / 预览确认）。
2. **M3**：采集面扩展——页面类型识别、PDF/Office、图片本地化、混合体拆分、批量队列、占位池、同 URL 去重。
3. **M4**：AI 智能分析（`egress.gateway` 唯一出站口、确认卡、上下文包、台账）。
4. **M5**：总结页 / 标签 / 关系谱 / 相似推荐 / 工作台 / v5 皮肤（Vue 迁移评估点）。
5. **M6**：剪贴板/邮箱/AI 渠道、备份中心、`.kbpack` 迁移、打包发布。
6. 既有规范联动改版（数据格式 v1.1、存储 v3.0、合规 v2.2、命名 v3.1、外部采集 v1.1）随对应里程碑同步落文档。

## 接口（v0.2.0）

- v0.1 全部保留：`GET /api/v1/health`、`GET|POST /api/v1/libraries`、`POST /api/v1/libraries/current`、`POST /api/v1/libraries/{id}/egress`、`GET|POST /api/v1/items`、`GET|PATCH /api/v1/items/{id}`、`POST|DELETE /api/v1/items/{id}/whitelist`、`GET /api/v1/search`、`POST /api/v1/egress/check`、`GET /api/v1/logs`、`GET /api/v1/logs/verify`。
- 新增：`GET|PATCH /api/v1/settings`、`POST /api/v1/capture/web`。
- 错误体统一为 `{"error": {"code": "...", "message": "..."}}`；抓取错误码见开发计划 §5.2。

安全：仅监听 `127.0.0.1`；Host 头白名单；写接口拒绝跨站 `Origin`；静态资源 CSP + `nosniff`；路径穿越防护；抓取侧 SSRF / robots / 限长 / 超时约束。

## 约定

- 源码/文档在 `归墟/` 下；`归墟/data/` 是运行数据、`app/.venv/` 是虚拟环境，均不进源码备份（`.gitignore` 同）。
- 每次定稿照例备份到 `K:\databack001\归墟知识库\`（`python .workbuddy/_do_backup.py release "<说明>"`）并做 12 项复验。
