---
name: book-to-skill
description: "把读完的一本书写成可检索知识包：SKILL.md 索引 + chapters/ 每章一个文件 + glossary.md 术语表 + patterns.md 做法清单 + cheatsheet.md 速查表。归墟阅读室插件引擎 books-kb 的第 1 步。"
upstream: https://github.com/virgiliojr94/book-to-skill
license: MIT（原文见 LICENSES/MIT-book-to-skill.txt，改编实现见 engine/books_kb.py）
copyright: "Copyright (c) 2025 virgiliojr94 · MIT License"
---

# 书 → 可检索知识（book-to-skill）

## 这一步解决什么

传统的「AI 读书」只产出一篇长报告，写完就沉底；要查的时候还得整篇读一遍。
这一步把书改写成 **按需加载的知识包** —— 更像一本「会自己拆好目录的活手册」：

```
阅读室/草稿/<book_id>/
├── SKILL.md          # 总索引：讲什么 / 怎么用 / 章节索引 / 防剧透 / 回验摘要 / 文件清单
├── chapters/
│   ├── 001-主图的第一秒.md
│   └── 002-详情页的节奏.md
├── glossary.md       # 术语表 + 关键词索引（标明出现在哪几章）
├── patterns.md       # 做法与模式清单（一条一行，带原文依据）
├── cheatsheet.md     # 一页速查：一句话 / 必记要点 / 金句 / 马上能做
└── reading-checkpoint.json   # 第 2 步的断点文件
```

## 怎么用（写给使用者）

1. 先看 `SKILL.md` 的「章节索引」，只打开用得上的那一章，不用整本读。
2. 查术语去 `glossary.md`；找能照做的做法去 `patterns.md`；要一页速览看 `cheatsheet.md`。
3. 每条结论后面的 **（第N章·第P段）** 是引用锚点，可回原书逐字核对。

## 在归墟里怎么被调用

- 入口：`plugins/books-kb/engine/books_kb.py` → `build_pack(...)`
- 时机：阅读室流水线跑完「章节卡 → 成稿 → 引文核验」之后，由
  `app/server/services/reader.py` 的 `_plugin_finish(...)` 调用。
- 输入：解析后的章节原文（`parsed.json`）、全书骨架（`skeleton.json`）、章节卡（`cards/*.json`）、
  读后稿段落（`sections`）、回验结果（第 3 步 `verify_cards`）、断点（第 2 步 `checkpoint`）。
- 输出：上面那套文件 + `books.json` 里的 `plugin.pack` 清单（文件列表、章节索引、回验计数）。
- 不额外调用模型：内容全部来自已经读出来的章节卡、骨架与成稿，所以不花钱、可重复生成。

## 边界

- 只做「整理与索引」，不产生书里没有的内容；引文逐字取自章节卡，核不上的会标「（未核验）」。
- 不做版权文件再分发：知识包只存在你这台电脑的阅读室草稿目录里，跟着「确认入库」走你的知识库。
- 上游 MIT 只覆盖转换器的代码与思路，不覆盖你喂进去的书本身（书的版权归原作者 / 出版社）。

## 版权与许可

- 上游：https://github.com/virgiliojr94/book-to-skill（MIT License）
- 版权声明：Copyright (c) 2025 virgiliojr94
- 许可证原文：`plugins/books-kb/LICENSES/`；本文件为面向归墟阅读室的改编说明，改编部分版权归 jimmy-白石（https://github.com/h270009877/）所有。
