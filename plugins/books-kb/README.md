# plugins/books-kb · 书 → 可检索知识（阅读室插件引擎）

归墟阅读室「电子书分析引擎」的一个可选插件（与 `plugins/qa-extract` 同级）。
装上它之后，阅读室的上传弹窗 / 编辑弹窗的「阅读引擎」和顶部「阅读模型」下拉里会多一项：

> **插件 · 书→可检索知识（Book-Skill 知识化）**（值 `plugin:books_kb`）

## 它做什么（四步）

| 步骤 | 技能（skills/） | 上游（MIT） | 产出 |
|---|---|---|---|
| 1 | `book-to-skill` 书 → 可检索知识 | virgiliojr94/book-to-skill | `SKILL.md`、`chapters/*.md`、`glossary.md`、`patterns.md`、`cheatsheet.md` |
| 2 | `page-reader` 逐章提取 + 断点续跑 | echohive42/AI-reads-books-page-by-page | `reading-checkpoint.json` |
| 3 | `faithful-verify` 结论回查原文，核不上就降级 | bookleme/bookleme | `books.json → plugin.faithful` |
| 4 | `cited-qa` 引用锚定（第N章·第P段）+ 按阅读进度防剧透 | Jatin-Roopchandani/LORE | 每条结论的锚点标签；`plugin.pack.locked` |

**引擎 ≠ 模型**：插件只接管「怎么读、读成什么」；写总结的语言仍由阅读室顶部选的「阅读模型」
（云端 / 本机）完成，所以不新增 API Key、不重复计费。

## 目录结构

```
plugins/books-kb/
├── plugin.json                 # 清单：id=books_kb、version、engine.value=plugin:books_kb、steps[]
├── README.md
├── engine/
│   ├── __init__.py
│   └── books_kb.py             # 引擎本体（断点 / 回验 / 锚点 / 知识包），只用标准库
├── skills/
│   ├── book-to-skill/SKILL.md
│   ├── page-reader/SKILL.md
│   ├── faithful-verify/SKILL.md
│   └── cited-qa/SKILL.md
├── LICENSES/
│   ├── UPSTREAM.md             # 上游仓库、星数、许可对照
│   ├── MIT-book-to-skill.txt
│   ├── MIT-AI-reads-books-page-by-page.txt
│   ├── MIT-bookleme.txt
│   └── MIT-LORE.txt
└── tests/
    └── test_books_kb_engine.py # 引擎单测（不依赖归墟服务）
```

## 归墟主程序怎么接的

| 文件 | 改动 |
|---|---|
| `app/server/services/reader.py` | `books_kb_info()` 自检、`books_kb_module()` 按路径加载；`resolve_engine` 接受 `plugin:books_kb`（不可用时自动回退云端/本机并写 warning）；`_mk_state` 记 `plugin` 字段与候选链；`process_book` 里 `_plugin_begin / _plugin_unit / _plugin_finish` 三步挂钩；`plugin_choices()` 把插件放进 `/reader/models` 的 `plugins`；`get_pack()` 供 `GET /api/v1/reader/books/<id>/pack` |
| `app/server/routers/reader.py` | 新增 `GET /books/{book_id}/pack`（知识包清单 + SKILL.md 预览） |
| `app/web/reader.js` | 上传弹窗 / 编辑弹窗两处「阅读引擎」下拉加插件选项；顶部「阅读模型」下拉加插件选项；`upHint` 插件说明；`ctxChips` 顶部「插件就绪：books-kb v0.1.0」胶囊；审阅台 `pluginHtml` 知识包条 + `openPack` 预览 |
| `app/web/v027.css` | `.rd-chip.plugin` / `.rd-plugin` / `.rd-pack-pre` 样式 |
| `app/server/services/skills.py` | 技能中心 4 张能力卡（`book_to_skill` / `page_reader` / `faithful_verify` / `cited_qa`）＋ `_deps` 自检 ＋ `_TRIALS` 试跑 |

## 产出文件（跟着书走，不额外落库）

插件写的文件都在 `data/阅读室/草稿/<book_id>/` 下，与原有 `parsed.json`、`cards/`、`draft.md`、
`card.html` 同级；原书 / 全文 / 阅读记录 / 图文读书卡等旧产出不受影响。
「重读（fresh）」会清掉这些文件与断点；「继续读」保留断点接着跑。

## 回退规则

- 插件目录缺失、`plugin.json` 损坏、必需文件不全、引擎模块加载失败 → 不报死错，
  该本书的 `warnings` 会写「插件引擎不可用（原因），已自动回退到云端/本机引擎」，照原流程读完。
- 顶部「阅读模型」选了插件但插件被移除 → 自动回退 `auto`（与停用云端 / 本机配置的处理一致）。

## 怎么跑自测

```bash
# 引擎单测（只依赖标准库）
app/.venv/Scripts/python.exe plugins/books-kb/tests/test_books_kb_engine.py

# 阅读室接入回归（服务端 + 前端静态契约）
app/.venv/Scripts/python.exe app/tests/test_reader_plugin_engine_v057.py
```

## 许可

四份技能改编自四个 MIT 项目，许可证原文与仓库对照见 `LICENSES/UPSTREAM.md`。
本插件自身同样按 MIT 提供；上游版权声明保留在 `LICENSES/` 里。
