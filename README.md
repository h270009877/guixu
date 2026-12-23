# 归墟 · 本地知识库

> 个人本地知识库软件。策划阶段已收口（全部 162 条决策已定，见 `00_策划与规范/归墟知识库_决策记录_v1.0.md`），本目录起进入开发阶段。
> 当前：**v0.1.0 起步版**（可运行；本地内核 + 灰白界面；零外部依赖、零外部网络调用）。

## 目录

```
归墟/
├─ 00_策划与规范/          策划阶段全部方案/规范 + 汇总表(已填) + 决策记录 v1.0
├─ 01_原型/                界面原型 v1.0 / v2.0 / v3.0（v4.0 合并原型为下一步）
├─ 02_样例/                导入合规报告与条目样例（开发对照用）
├─ app/
│  ├─ server/              Python 3 标准库本地服务（127.0.0.1:8765）
│  │  ├─ main.py           路由 / 静态 / 启动与示例数据
│  │  └─ core.py           库 / 条目 / 白名单 / 出站判定 / FTS5 / 哈希链日志
│  ├─ web/                 前端（index.html + app.css + app.js，原生 JS 无构建）
│  └─ tests/smoke_test.py  冒烟测试（45 项断言，真实起服务跑全链路）
├─ data/                   运行数据（不纳入源码备份；首次启动自动建示例库）
└─ README.md
```

## 启动

需要 Python 3.11+（已测 3.13），无第三方依赖。

```bash
python 归墟/app/server/main.py            # 默认 127.0.0.1:8765，数据在 归墟/data
python 归墟/app/server/main.py --port 9000 --data D:/my_guxu_data
```

浏览器打开 http://127.0.0.1:8765/ 。首次启动会建两个示例库：`电商视觉知识库`（通用，3 条）与 `客户合同库`（敏感，1 条）。

冒烟测试：`python 归墟/app/tests/smoke_test.py`（临时数据目录，不污染 `data/`）。

## v0.1.0 已实现（按决策基线）

| 域 | 已实现 | 对应决策 |
|---|---|---|
| 库 | 多库 + 顶栏切换器；建库；库策略 `库信息.json` + `库清单.json` 双源（`policy_hash` / `generation`）；不一致或损坏**一律按敏感库** | 46/161、42–47、150 |
| 库级出站 | 敏感库：出站判定一律拒绝（含已挂白名单的条目）；切回通用须输入库名；策略变更 `generation+1`、`change_id`、写日志 | 150–158 |
| 条目 | 四层目录 `知识库/<库>/<NN_类别>/<主题>/<YYYYMMDD>_<短名>__<id>`；`正文.md`(YAML 头)+`清单.json`+`版本/`+`操作日志.jsonl`+`附件/`+`扩展/`；新建/编辑/移动目录/乐观锁版本冲突 | 10/42–45/47 |
| 白名单 | 条目级；随 `正文.md` frontmatter 持久；绑定 `content_hash`（标题/分类/主题/标签/正文）；**不升版本、不写快照**；镜像 + 事件链校验；外改/只改清单判 `pending`；改内容转 `stale`；范围 `ai_analysis` / `summary_external` | 145–149、159 |
| 出站判定 | 本地判定接口：库策略 → 白名单生效 → 用途匹配；每次拒绝/通过都写软件日志；**v0.1.0 没有任何真实外部调用（network: none）** | 150–153、162（P1–P3 起步） |
| 检索 | SQLite FTS5 trigram（≥3 字）+ LIKE 回退（<3 字）；命中摘要 | 15 |
| 日志 | 软件日志与条目日志均为哈希链（`prev_hash`/`event_hash`/`seq`）；`/api/v1/logs/verify` 校验 | 12、16 |
| 界面 | 高级灰白浅色；主按钮近黑 `#1B1B19`；四档缩放；库徽标（通用/敏感）；白名单五态徽标；设置弹窗（策略/建库/缩放）；日志弹窗 | 48–53 |

## 尚未实现（按决策 162 的顺序推进）

1. **原型 v4.0**：合并 v3.1 标签/图谱、v3.2 总结页、v3.3 智能分析、v3.4 白名单/库策略界面（共约 57 项改动；仍在 `01_原型/`）。
2. **P2/P3 后端**：标签实体与索引、总结页（E0/E1）、DeepSeek `egress.gateway`（唯一出站口、确认卡、五道校验、台账）、外部采集、相似推荐、备份/迁移脚本。
3. 既有规范的联动改版（数据格式 v1.1、存储 v3.0、合规 v2.2、命名 v3.1、外部采集 v1.1 等）在实现对应模块时同步落文档。

## 接口（v0.1.0）

`GET /api/v1/health`、`GET|POST /api/v1/libraries`、`POST /api/v1/libraries/current`、`POST /api/v1/libraries/{id}/egress`、
`GET|POST /api/v1/items`、`GET|PATCH /api/v1/items/{id}`、`POST|DELETE /api/v1/items/{id}/whitelist`、
`GET /api/v1/search`、`POST /api/v1/egress/check`、`GET /api/v1/logs`、`GET /api/v1/logs/verify`。

安全：仅监听 `127.0.0.1`；静态资源 CSP；写接口拒绝跨站 `Origin`；路径穿越防护。

## 约定

- 源码/文档在 `归墟/` 下；`归墟/data/` 是运行数据，不进源码备份（`.gitignore` 同）。
- 每次定稿照例备份到 `K:\databack001\归墟知识库\`（`python .workbuddy/_do_backup.py release "<说明>"`）并做 12 项复验。
