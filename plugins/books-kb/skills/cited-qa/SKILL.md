---
name: cited-qa
description: "引用锚定 + 防剧透：每条结论后面带（第N章·第P段）锚点，能回到原书该段逐字核对；按阅读进度把还没读到的章节上锁，问答与检索不提前剧透。归墟阅读室插件引擎 books-kb 的第 4 步。"
upstream: https://github.com/Jatin-Roopchandani/LORE
license: MIT（原文见 LICENSES/MIT-LORE.txt，改编实现见 engine/books_kb.py）
copyright: "Copyright (c) 2026 Jatin Roopchandani · MIT License"
---

# 引用锚定 + 防剧透（cited-qa）

## 这一步解决什么

1. **引用锚定**：答案里每一句来自书的话，都要能追溯回原书的某个位置。
   光写「第 1 章」还不够 —— 一章可能有几十段。这一步把锚点细化到 **段**：

   ```
   - **白底图的第一秒决定点击率** —— 原文「白底图的第一秒决定点击率」✓ 原文依据（第1章·第3段）
   ```

   - 段号怎么来的：把章节原文按空行 / 换行切成段落，数出引文落在第几段（`find_anchor`）；
   - 引文被换行拆开、定位不到具体段时，只写章号（`（第1章）`），仍标「✓ 原文依据」；
   - 核不上的引文不写锚点，只标「（未核验）」。

2. **防剧透**：只读了前三章，就不该在问答 / 检索里被塞进第八章的结局。
   这一步按阅读进度给章节上锁：

   - `read_until` = 断点里已读完的最大章号；
   - 第 `read_until + 1` 章到最后一章 = **上锁章节**（`locked_chapters`），写进：
     - `reading-checkpoint.json` 的 `read_until`（程序判定用）
     - `SKILL.md` 的「防剧透（按阅读进度）」：`已读至：第 1 章（共 8 章）` / `已上锁：第 2–8 章`
     - `plugin.pack.locked`（清单接口 `GET /api/v1/reader/books/<id>/pack` 会返回）
   - 章节索引里没读到的章也标成「🔒 未读到，防剧透已上锁」，提醒后续问答不要越界引用。

## 在归墟里怎么被调用

| 函数 | 作用 |
|---|---|
| `quote_anchor(quote, chapter_text)` | 返回 `(是否核得上, 第几段)` |
| `find_anchor(quote, text)` | 只算段锚点（引文核得上时用） |
| `anchor_label(chapter, para, verified)` | 生成「✓ 原文依据（第N章·第P段）」/「（第N章）」 |
| `locked_chapters(ck, total)` | 按断点算上锁章节列表 |

以上都在 `plugins/books-kb/engine/books_kb.py`，由 `build_pack` 与 `verify_cards` 使用。

## 边界

- 「锚定」只保证位置可追溯，不保证读者的解读对 —— 判断留给你。
- 「防剧透」按**章**粒度，不按段：同一章里后面的段落不会额外屏蔽。
- 这套机制目前作用于插件生成的知识包与速查表；阅读室通用问答（问归墟）是否引用上锁章节，由问答侧自己决定，插件只把锁的信息写出来。

## 版权与许可

- 上游：https://github.com/Jatin-Roopchandani/LORE（MIT License）
- 版权声明：Copyright (c) 2026 Jatin Roopchandani
- 许可证原文：`plugins/books-kb/LICENSES/`；本文件为面向归墟阅读室的改编说明，改编部分版权归 jimmy-白石（https://github.com/h270009877/）所有。
