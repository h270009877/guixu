# 归墟 · 本地知识库

> 个人本地知识库软件。策划阶段已收口（全部 162 条决策已定，见 `00_策划与规范/归墟知识库_决策记录_v1.0.md`）。
> 当前：**v0.8.0（M1–M6 + 页面结构嗅探器 + 页面模块清单 / 站点规则库）** —— FastAPI 本地服务 + 原生 JS 界面；覆盖「结构嗅探 → 模块勾选 → 采集 → 合规 → 密级/保护 → 检索 → 展示（工作台/总结页/标签/关系谱/相似推荐）→ AI 智能分析 → 图文笔记导出 → 本地备份与 `.kbpack` 迁移」完整闭环。
> 路线、差异盘点与验收记录见 `00_策划与规范/归墟知识库_开发计划与v0.2迭代清单_v1.0.md`。

## 里程碑

| 里程碑 | 版本 | 提交 | 内容 |
|---|---|---|---|
| M0 | v0.1.0 | `83df868` | 内核：多库 / 条目 / 白名单 / 出站判定 / FTS5 / 哈希链日志 / 灰白界面 |
| M1 | v0.2.0 | — | FastAPI 骨架（旧接口 100% 兼容）、设置（出站总开关）、`POST /capture/web` 真实网页抓取入库 |
| M2 | v0.3.0 | `b36ec18` | 白名单反转为「受软件保护」、条目四档密级、导出拦截、16 项合规规则引擎 + 重构器 + 预览确认 |
| M3 | v0.4.0 | `9038018` | 多类型采集（HTML/PDF/Office/TXT）、图片本地化、同 URL 去重、批量队列、混合内容按章节拆为元素 |
| M4 | v0.5.0 | `51e93df` | AI 智能分析网关：候选筛选 / 上下文包 / 确认卡 / 唯一出站口 / 台账哈希链 / mock 离线模拟 |
| M5 | v0.6.0 | `c140b5c` | 工作台、总结页（E0 规则抽取 + 历史/确认/勾选/过期/移除）、标签索引与筛选、关键词关系谱、相似推荐（TF-IDF） |
| M6 | v0.7.0 | `57da8ba` | 剪贴板 / AI 问答入库、外链图文知识笔记导出（自包含 HTML）、备份中心、`.kbpack` 导出/导入、启动脚本 |
| M6.5 | v0.8.0 | `29b6bac` | 页面结构嗅探器（采集前置）：页面类型 / 布局 / 内容区块 / 导航结构 / 图片文本分布 / 结构预览 SVG / 采集范围建议 / 可复用接口 |
| M6.6 | v0.8.0 | `9d46703` | 页面模块清单（分组 / 默认采用排除 / 逐项可勾 / 内嵌 PDF·Markdown 默认采用 / 结构指纹）· 按勾选抓取（`module_ids`）· 站点嗅探规则库（`POST /sniff/rules`，`设置/嗅探规则库.json`）· 导入弹窗「检测到新页面结构」+ 取消 / 仅本次跳过 / 录入规则库并抓取 |

## 目录

```
归墟/
├─ 00_策划与规范/          策划阶段全部方案/规范 + 决策记录 v1.0 + 开发计划与迭代清单
├─ 01_原型/                界面原型 v1.0–v5.0（v5.0 为设计基线）
├─ 02_样例/ 02_设计稿/     开发对照样例与设计稿
├─ app/
│  ├─ requirements.txt     后端依赖（fastapi / uvicorn / httpx / trafilatura / pypdf / lxml）
│  ├─ server/              FastAPI 本地服务（仅监听 127.0.0.1:8765）
│  │  ├─ main.py           入口：参数解析 + Core 初始化 + uvicorn 启动
│  │  ├─ app.py            应用装配：Host/Origin/CSP 中间件、异常处理、静态资源
│  │  ├─ core.py           库 / 条目 / 密级 / 保护白名单 / 出站判定 / 设置 / FTS5 / 哈希链日志
│  │  ├─ routers/          health / libraries / items / search / egress / logs / settings /
│  │  │                    capture / compliance / ai / presentation / backup / kbpack / sniffer
│  │  └─ services/         web_capture（采集）· sniffer（结构嗅探）· page_modules（页面模块化）·
│  │                       sniff_rules（站点嗅探规则库）· compliance（合规）· ai_gateway（AI 网关）·
│  │                       presentation（总结/标签/关系谱/相似/工作台）· notes（文本入库/图文笔记）·
│  │                       backup（备份中心）· kbpack（知识包）
│  ├─ web/                 前端（index.html + app.css + app.js，原生 JS 无构建）
│  └─ tests/               9 套自动化测试（共 731 项断言）+ real_web_check.py（可选联网抽查）
├─ run.bat / run.sh        启动脚本（Windows / Linux·macOS）
├─ data/                   默认运行数据（不纳入源码备份；首次启动自动建示例库；`嗅探/` 存嗅探结果，`设置/嗅探规则库.json` 存站点规则）
└─ README.md
```

## 安装与启动

需要 Python 3.11+（已测 3.13）。

```bash
# 首次：安装依赖（建议项目虚拟环境）
python -m pip install -r 归墟/app/requirements.txt

# 方式一：启动脚本
run.bat                    # Windows：优先 app\.venv\Scripts\python.exe，否则 python
./run.sh                   # Linux / macOS：优先 app/.venv/bin/python，否则 python3

# 方式二：直接运行
python 归墟/app/server/main.py
python 归墟/app/server/main.py --port 9000 --data D:/my_guxu_data
```

浏览器打开 http://127.0.0.1:8765/ 。首次启动会建两个示例库：`电商视觉知识库`（通用，3 条）与 `客户合同库`（敏感，1 条）。默认进入工作台；顶栏可切换「文本入库 / 智能分析 / 日志 / 设置」。

**常用入口**
- **文本入库**（顶栏）：粘贴剪贴板摘录或 AI 问答结果 → 来源 `clipboard` / `ai` → 可选按 `##` 拆章节元素 → 原文存 `扩展/`。
- **导入网页**（列表顶部）：链接 →（可选）**先「嗅探页面结构」→ 弹出「检测到新页面结构」模块清单**，按「页头 / 资料主体 / 互动与推荐 / 侧栏 / 页脚」逐项勾选（每个模块可单独勾；内嵌 PDF / Markdown 内容块默认勾上；结构预览图与区块明细收在「技术详情」折叠里）→ 按勾选抓取（`module_ids`，只入库勾中的模块）→ 抽成 Markdown → 入库（需开启出站总开关；敏感库始终禁止）。嗅探后可改规则名并选择：**取消**（不抓取）、**仅本次跳过**（按当前勾选抓取、不存规则）、**✓ 录入规则库并抓取**（先存/更新站点规则再抓取；同结构页面下次嗅探自动套用）。
- **智能分析**（顶栏）：从当前库选候选（排除受保护/敏感）→ 上下文包 → 确认卡 → 确认发送 → 台账。
- **导出图文笔记**（条目详情）：自包含单文件 HTML（图片本地化内嵌 data URI、无脚本）；受保护/敏感库条目禁用。
- **设置 → 备份中心 / 知识包**：运行备份、校验备份版本、列出历史；导出 `.kbpack`、选择文件导入（skip / rename / overwrite，可仅预览）。

## 测试

在 `归墟/app` 下运行（均使用临时数据目录，不污染 `data/`）：

```bash
./.venv/Scripts/python.exe tests/smoke_test.py          # 76 项：v0.1/v0.2 内核与接口冒烟
./.venv/Scripts/python.exe tests/test_protect.py        # 86 项：M2 密级 / 受保护 / 导出拦截 / 合规
./.venv/Scripts/python.exe tests/test_web_capture.py    # 73 项：M1 网页抓取（夹具站点 + 安全/失败路径）
./.venv/Scripts/python.exe tests/test_capture_ext.py    # 67 项：M3 多类型采集 / 图片本地化 / 批量 / 元素
./.venv/Scripts/python.exe tests/test_ai.py             # 60 项：M4 AI 网关 / 确认卡 / 台账 / mock
./.venv/Scripts/python.exe tests/test_presentation.py   # 78 项：M5 总结页 / 标签 / 关系谱 / 相似 / 工作台
./.venv/Scripts/python.exe tests/test_m6.py             # 130 项：M6 文本入库 / 图文笔记 / 备份 / kbpack / 脚本
./.venv/Scripts/python.exe tests/test_sniffer.py        # 112 项：v0.8 结构嗅探 / 预览 SVG / 复用接口 / 异常与出站策略
./.venv/Scripts/python.exe tests/test_page_modules.py   # 49 项：M6.6 模块清单（含内嵌 PDF·Markdown 默认采用）/ 按勾选抓取 / 站点规则库
```

## 页面结构嗅探器（v0.8.0，采集前置）

在正式采集前对目标页面做一次只读探测，帮助先看清页面内容再决定采集范围。**不写入知识库**，只把结果落盘到 `<数据目录>/嗅探/<sniff_id>.json`（`sniff_id` 形如 `sn_YYYYMMDD_HHMMSS_xxxxxx`，不自动清理；**不纳入备份**）。

- **输入**：一个网址（`url`）+ 可选 `library_id`（受所选库的出站策略约束）。
- **输出**（schema `guixu.sniff/1.0`）：页面类型（文章/图集/商品/列表/视频/表单/首页/其他 + 置信度 + 判定依据）、整体布局（单栏/两栏、语义标签、区域摘要）、有序内容区块（标题/段落/图片/图片组/视频/列表/卡片/表格/表单/代码/引用/评论/嵌入…）、导航结构（顶部 / 面包屑 / 页脚，含内外部链接标记）、资料分布（文字/段落/标题/图片/媒体/链接/附件/表单/脚本/JSON-LD）、采集建议与采集范围三项（文字 / 图片本地化 / 章节拆分）及提示（动态渲染、图片较多、版权声明、登录墙）。
- **结构预览数据**：`preview`（schema `guixu.sniff.preview/1.0`）含 `svg`（680 宽的示意线框图，带 `viewBox` / `role="img"` / 标题与描述）、`groups`（按区域分组的行摘要）与 `truncated`；主体最多画前 12 块，其余以「另有 N 块未画出」标注。纯函数 `analyze_html(html, final_url)` / `build_preview(result)` 可脱离网络与 Core 单独复用。
- **复用接口**：`POST /api/v1/sniff` 返回完整结果（含 `modules` 模块清单与 `rule` 规则命中信息）；`GET /api/v1/sniff/{sniff_id}` 读历史结果；`GET /api/v1/sniff/history?limit=10` 读最近列表（不含 SVG）；`POST /api/v1/sniff/rules` 录入 / 更新站点规则；`POST /api/v1/capture/web` 接受 `sniff_id`（写入 `扩展/抓取信息.json` 与采集日志）与 `module_ids`（按勾选模块抽取），便于追溯与复用。
- **异常与错误码**：`bad_url 400`、`library_not_found 404`、`sniff_not_found 404`、`library_sensitive 403`、`outbound_disabled 403`、`private_address 403`、`robots_disallowed 403`、`page_too_large 413`、`unsupported_content 415`（图片等不支持类型）、`not_html 415`（PDF/Office/TXT 等非网页，提示改用文档导入或文本入库）、`antibot_challenge 422`（WAF / 人机验证挑战页）、`extract_failed 422`（空内容 / 无有效结构，提示动态渲染页可改用浏览器复制正文）、`fetch_timeout 504`、`fetch_http_error 502`、`too_many_redirects 502`、`fetch_failed 502`、`extractor_missing 500`。所有失败路径均不落盘新结果，并记 `sniff_failed` 日志（含错误码）。
- **边界**：仅静态 HTML 分析（不执行 JS）；纯脚本渲染的空壳页会被识别为 `extract_failed` 或提示 `dynamic_shell`；WAF / 登录墙不会绕过。

## 页面模块清单与站点规则库（M6.6，v0.8.0）

嗅探结果新增可逐项勾选的「资料模块」清单（schema `guixu.modules/1.0`），抓取按勾选执行，并把勾选结果按站点 + 结构指纹记成规则。

- **分组与默认值**：① 页头 / ② 资料主体 / ③ 互动与推荐 / ④ 侧栏 / ⑤ 页脚。资料主体类（标题、正文、图片、图集、视频、音频、表格、代码块、引用、卡片列表）**默认采用**；页头、页脚、侧栏、评论区、表单、导航类**默认排除**（界面灰显）。
- **每个模块可单独勾**（含子块）；**内嵌 PDF / Markdown 内容块默认采用**：`<a href="*.pdf">`、`*.md` 链接、`<iframe>/<embed>/<object>` 指向的文档、Markdown 语法的 `<pre>` 各自成模块并带「内嵌 PDF / Markdown」标记。上限 40 个模块（超出合并为「其余内容（N 块）」）；无模块时兜底「整页文字」。
- **结构指纹 `structure_key`**：由模块分组 + 类型 + 标签序列哈希而来（16 位）；页面改版导致指纹变化时旧规则不命中，回退到默认勾选。
- **按勾选抓取**：`POST /api/v1/capture/web` 传 `module_ids` 时只抽取所选模块拼 Markdown（未勾内容不入库）；含附件模块最多再下载 5 个内嵌 PDF / Markdown / Office 附件并追加为「## 附件：xxx」小节（失败只记报告不阻断）；空选 400、非数组 400、编号与当前页面不一致 409 `modules_mismatch`、抽取内容过少 422 `extract_failed`。批量抓取（`/capture/web/batch`）不套用单页模块勾选。
- **站点规则库**：`<数据目录>/设置/嗅探规则库.json`（随备份保留，不落 `嗅探/`）；按「站点 + 结构指纹」记录 `adopted`（采用集；排除=补集），上限 100 条、规则名 80 字；`POST /api/v1/sniff/rules` 自动命名（如「归墟测试站-图文正文提取」），同站点同结构覆盖更新（`replaced: true`），日志 `sniff_rule_save`。嗅探命中规则时返回 `rule.matched=true` 并套用其勾选集。当前未提供规则列表 / 删除的接口与管理界面。
- **已知边界**：只对静态 HTML 生效；规则列表 / 删除接口、嗅探记录自动清理、批量抓取套用规则均留给后续里程碑（见 `00_策划与规范/归墟知识库_后续里程碑候选清单_v1.0.md`）。

## 接口（v0.8.0，前缀 `/api/v1`）

- 基础：`GET /health`、`GET|POST /libraries`、`POST /libraries/current`、`POST /libraries/{id}/egress`
- 条目：`GET|POST /items`（支持 `library_id`、`tag`、`security_level`）、`GET|PATCH /items/{id}`、`POST|DELETE /items/{id}/whitelist`、`POST /items/{id}/security`、`GET /items/{id}/export?format=md|txt`
- 保护与治理：`GET /logs`、`GET /logs/verify`、`GET|PATCH /settings`
- 采集：`POST /capture/web`（支持 `sniff_id`、`module_ids`）、`POST /capture/web/batch`、**`POST /capture/note`**（M6，剪贴板/AI 问答入库）
- 结构嗅探（v0.8）：**`POST /sniff`**（返回 `modules` / `rule`）、**`GET /sniff/history`**、**`GET /sniff/{sniff_id}`**、**`POST /sniff/rules`**（M6.6，录入 / 更新站点规则：`sniff_id` + `name` + `adopted` / `excluded`，自动命名「[网站名]-[提取模块]」，同站点同结构覆盖更新）
- 合规：`POST /compliance/check`、`POST /compliance/refactor`（M2）
- AI：`GET /ai/status`、`GET /ai/candidates`、`POST /ai/context`、`POST /ai/confirm`、`POST /ai/send`、`GET /ai/ledger`（M4）
- 展示：`GET /workbench`、`GET /tags`、`GET /graph`、`GET /items/{id}/summary`、`POST /items/{id}/summary`、`DELETE /items/{id}/summary`、`GET /items/{id}/similar`（M5）
- 交付：**`GET /items/{id}/note?format=html`**（M6 图文知识笔记）
- 备份：**`POST /backup/run`**、**`POST /backup/verify`**、**`GET /backup/list`**（M6）
- 知识包：**`POST /kbpack/export`**、**`POST /kbpack/import`**（M6）
- 错误体统一为 `{"error": {"code": "...", "message": "..."}}`。

## 数据与安全要点

- **密级与保护**：`public / internal / private / confidential` 四档；私密/机密确认后自动归入敏感库（禁止导出与出网）；机密自动加入受保护白名单。受保护（白名单）条目禁止导出、不出现在 AI 候选中；移出须选新密级。
- **出站约束**：仅监听 `127.0.0.1`；Host 白名单；写接口拒绝跨站 `Origin`；静态资源 CSP + `nosniff`；抓取出站受总开关 + 库策略 + SSRF / robots / 限长 / 超时约束；AI 出站只走 `services/ai_gateway.py`，关闭总开关或敏感库时零请求。
- **日志**：软件日志、条目 `操作日志.jsonl`、AI 台账、备份台账均为哈希链（`seq / prev_hash / event_hash`），可校验。

## 备份中心与 `.kbpack`

**本地备份**（`POST /backup/run`，写入 `<数据目录>/备份/<YYYY-MM-DD>_vNNNN/`）：
- `项目文件/`：知识库、设置（含 `设置/嗅探规则库.json`）、日志、`库清单.json` 等（排除 `备份/`、`临时/`、`索引/`、`嗅探/`）；
- `备份清单.json`（schema `guixu.backup/1.0`）：逐文件 `path / bytes / mtime / sha256`、`fingerprint`、`manifest_sha256`、`parent_version`、`excluded`；
- `校验清单.sha256`（`<sha256>  <相对路径>`，首行为清单自身哈希）；
- `已校验.ok`（通过三级校验后写入：L1 单文件回读、L2 清单与指纹、L3 校验清单）。
- 辅助文件：`最新.json` 指针、`备份记录.jsonl` 台账。校验（`POST /backup/verify`）会回读复算；发现篡改 / 缺失 / 未登记文件时写 `校验失败.txt` 并移除 `已校验.ok`。

**知识包 `.kbpack`**（zip，schema `guixu.kbpack/1.0`）：
- 内含 `manifest.json`（库表、条目索引 `entry_sha256`、`items_root` 哈希链、排除清单）、`README.txt`、`data/items/<id>.json`（标题/正文/分类/主题/标签/来源/附属文件 base64/元素/密级与保护标记）。
- 导出默认跳过受保护 / 敏感库 / 私密·机密条目（记入 `excluded`）；显式 `include_sensitive=true` + `confirm_sensitive=true` 才打包；含敏感条目的包导入时也需 `confirm_sensitive=true`。
- 导入校验每个条目文件 sha256 与 `items_root`，不一致一律 400 `kbpack_corrupt` 且不写入半成品；缺失知识库自动创建；冲突策略 `skip`（默认）/ `rename`（追加「（导入 N）」）/ `overwrite`；支持 `dry_run=true` 预览。导入后自动重建索引，并恢复密级、受保护白名单、元素与 `扩展/`·`附件/` 文件。

## 约定

- 源码/文档在 `归墟/` 下；`归墟/data/` 是运行数据、`app/.venv/` 是虚拟环境，均不进源码备份（`.gitignore` 同）。
- 每次定稿照例备份到 `K:\databack001\归墟知识库\`（`python .workbuddy/_do_backup.py release "<说明>"`）并做 12 项复验。
