---
name: faithful-verify
description: "结论回查原文：每条论点引文与金句都必须能在所属章节的原文里逐字找到；找不到就降级措辞并标「（未核验）」，不冒充原文。归墟阅读室插件引擎 books-kb 的第 3 步。"
upstream: https://github.com/bookleme/bookleme
license: MIT（原文见 LICENSES/MIT-bookleme.txt，改编实现见 engine/books_kb.py）
copyright: "Copyright (c) 2026 BookLeme contributors · MIT License"
---

# 结论回查原文（faithful-verify）

## 这一步解决什么

模型写读书笔记时最容易出的问题是「引文不是原文」：把意思改写了还打引号，或者把两句话拼成一句。
这一步不靠模型自觉，而是**逐字回查**：

1. 模型在章节卡里给出的每一条引文（`points[].quote` 与 `quotes[]`），都拿回它所属那一章的原文去比对；
2. 比对前做归一化（去空白、去常见标点、转小写），避免因为空格和标点误判；
3. **核得上** → 记为 `verified: true`，并算出一个段锚点（第几段）；
4. **核不上** → 记为 `verified: false`，在知识包与速查表里：
   - 引文后面标 **（未核验）**；
   - 论点从「可照着做的模式」挪到「待核对的说法」，并写明「已降级，用前请回原文确认」；
   - 不再以「原文「…」」的口吻出现，避免把改写当成原话。

## 回验结果记在哪

`data/阅读室/books.json` → 每本书的 `plugin.faithful`：

```json
{
  "total": 12,
  "ok": 10,
  "unverified_count": 2,
  "rate": 0.833,
  "items": [{"chapter": 1, "kind": "point", "quote": "白底图的第一秒决定点击率", "verified": true, "para": 3}],
  "unverified": [{"chapter": 2, "kind": "quote", "quote": "……", "verified": false, "para": 0}],
  "checked_at": "2026-12-30T..."
}
```

审阅台顶部的插件条会显示「引文回验：10/12 处可在原文逐字核对；2 处未核验（已降级标注）」，
与成稿里原有的「引文核验」（`quote_check`）是两套互补的口径：
- `quote_check` 核的是**读后稿正文**里用「」括起来的引用；
- `faithful` 核的是**章节卡**里的引文，直接影响知识包与速查表的内容。

## 在归墟里怎么被调用

- `reader.py` → `_plugin_finish` → `mod.verify_cards(cards, chapters, norm_fn=RP.norm_for_quote)`
- 归一化与 `reader_parse.norm_for_quote` 同一口径，保证两套核验结论一致。

## 边界

- 只核「引文是不是原文」，不判断「观点对不对」—— 观点是否正确仍由读者自己判断。
- 核不上不等于模型胡编：也可能是原文换了行、加了注、OCR 认错字，所以措辞是「未核验」而不是「错误」。

## 版权与许可

- 上游：https://github.com/bookleme/bookleme（MIT License）
- 版权声明：Copyright (c) 2026 BookLeme contributors
- 许可证原文：`plugins/books-kb/LICENSES/`；本文件为面向归墟阅读室的改编说明，改编部分版权归 jimmy-白石（https://github.com/h270009877/）所有。
