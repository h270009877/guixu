# 上游项目与许可证（UPSTREAM）

`plugins/books-kb/` 的四份技能改编自下面四个开源项目。四个仓库在 GitHub 上均为 **MIT** 许可
（2026-12-30 通过 GitHub API 核对，许可证原文逐字收录在本目录）。

| 本插件里的技能 | 上游项目 | 星数（核对时） | 许可证 | 许可证原文 |
|---|---|---:|---|---|
| `skills/book-to-skill/` | [virgiliojr94/book-to-skill](https://github.com/virgiliojr94/book-to-skill) | 41,250★ | MIT | `MIT-book-to-skill.txt` |
| `skills/page-reader/` | [echohive42/AI-reads-books-page-by-page](https://github.com/echohive42/AI-reads-books-page-by-page) | 3,564★ | MIT | `MIT-AI-reads-books-page-by-page.txt` |
| `skills/faithful-verify/` | [bookleme/bookleme](https://github.com/bookleme/bookleme)（读了么） | 1,013★ | MIT | `MIT-bookleme.txt` |
| `skills/cited-qa/` | [Jatin-Roopchandani/LORE](https://github.com/Jatin-Roopchandani/LORE) | 338★ | MIT | `MIT-LORE.txt` |

MIT 许可要求：保留版权声明与许可声明即可商用、修改、再分发（本目录原样保留了四份许可证原文）。
本插件是**按归墟阅读室的数据结构改写的适配实现**（`engine/books_kb.py`，纯 Python 标准库），
不是上游源码的逐字拷贝；`skills/*/SKILL.md` 是写给归墟用的中文步骤说明，不是上游文件。

## 不包含什么

- **没有打包上游的模型 / 权重**：语言生成仍由你在归墟里配置的云端模型或本机 Ollama 完成。
- **不覆盖书本身的版权**：MIT 只覆盖转换器代码；把受版权保护的书转成知识包 / 摘要对外分发，
  是另一回事，需要你自己取得授权。
- **没有收录 readest（AGPL-3.0）与 read-aware（AGPL-3.0）**：它们做闭源产品或收费服务时有
  「网络使用也要开源修改」的约束，本插件按「可免费商用」的要求排除了它们。
