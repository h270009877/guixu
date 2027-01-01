---
name: page-reader
description: "逐章（超长章自动分块）提取要点，每读完一段就把进度写进 reading-checkpoint.json；中途停止或失败后「继续读」从断点接着跑，已读段落直接用缓存不重复调用模型。归墟阅读室插件引擎 books-kb 的第 2 步。"
upstream: https://github.com/echohive42/AI-reads-books-page-by-page
license: MIT（原文见 LICENSES/MIT-AI-reads-books-page-by-page.txt，改编实现见 engine/books_kb.py）
copyright: "Copyright (c) 2025 echohive · MIT License"
---

# 逐章提取 + 断点续跑（page-reader）

## 这一步解决什么

整本书一次塞给模型既贵又容易超上下文；中途断网 / 手动停止 / 某章失败，重头再读一遍更浪费。
这一步把阅读变成 **可中断、可续跑的逐段作业**：

- 阅读室先把书拆成「单元」（一章一个单元；一章太长就按 ~9000 字切成几节）；
- 每读完一个单元，就把这一段的完成情况写进断点文件；
- 全书读完 = 断点 `stage` 变成 `done`；中途停掉 = 断点停在最后读完的那一段。

## 断点文件长什么样（reading-checkpoint.json）

```json
{
  "schema": "guixu.books-kb.checkpoint@1",
  "engine": "books_kb",
  "version": "0.1.0",
  "book_id": "bk_20261230_001",
  "chapters_total": 8,
  "chapters_sel": [1, 2, 3],
  "stage": "cards",
  "units_total": 5,
  "units_done": 3,
  "units": {
    "1:0": {"chapter": 1, "part": 0, "parts": 1, "status": "done", "chars": 3120, "at": "..."},
    "2:0": {"chapter": 2, "part": 0, "parts": 1, "status": "failed", "error": "超时", "at": "..."}
  },
  "read_until": 1
}
```

- `status`：`done` 读完 / `failed` 没读成（继续读时只补失败段）。
- `read_until`：已读完的最大章号 —— 第 4 步「防剧透」用它决定哪些章还没读到、要上锁。

## 在归墟里怎么被调用

| 时机 | 调用 | 作用 |
|---|---|---|
| 开始跑一本书 | `reader.py` → `_plugin_begin` → `checkpoint_load / checkpoint_write` | 读旧断点（没有就新建），记下选读章与深度；有已完成段则写一条 `reader_plugin_resume` 日志 |
| 每读完 / 跳过一段 | `reader.py` → `_plugin_unit` → `checkpoint_mark / checkpoint_write` | 记 `done / failed`、推进 `units_done` 与 `read_until` |
| 全书收尾 | `reader.py` → `_plugin_finish` → `checkpoint_done` | `stage = done`，写 `finished_at` |

缓存配合：除断点外，阅读室本身把每段章节卡存在 `cards/NNN.json` 并按原文指纹（`text_sig`）命中，
所以「继续读」时失败段 / 新段才会真正再调用模型 —— 断点负责记录进度与阅读位置，缓存负责省调用。

## 边界

- 断点只记进度，不存章节卡正文（正文在 `cards/` 里，两者各管一摊，避免同一份内容存两次）。
- 「重读（fresh）」会清掉断点与 `cards/`，从头开始。

## 版权与许可

- 上游：https://github.com/echohive42/AI-reads-books-page-by-page（MIT License）
- 版权声明：Copyright (c) 2025 echohive
- 许可证原文：`plugins/books-kb/LICENSES/`；本文件为面向归墟阅读室的改编说明，改编部分版权归 jimmy-白石（https://github.com/h270009877/）所有。
