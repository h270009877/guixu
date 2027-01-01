# 归墟 · 文档索引

| 位置 | 内容 |
| --- | --- |
| [`../README.md`](../README.md) | 项目总览、快速开始、目录速览、开发与测试 |
| [`../CONTRIBUTING.md`](../CONTRIBUTING.md) | 贡献指南、提交前检查、编码与许可约定 |
| [`../CHANGELOG.md`](../CHANGELOG.md) | 版本更新日志 |
| [`../LICENSE`](../LICENSE) | 离线个人使用许可（版权归 jimmy-白石） |
| [`../NOTICE`](../NOTICE) | 版权与第三方组件声明摘要 |
| [`../THIRD_PARTY_NOTICES.md`](../THIRD_PARTY_NOTICES.md) | 第三方开源组件清单、许可证与使用位置 |
| [`manual/使用手册.md`](manual/使用手册.md) | **使用手册源文件**（由 `tools/build_manual.py` 生成离线页面 `app/web/help.html`） |
| [`ARCHITECTURE.md`](ARCHITECTURE.md) | 代码结构与运行原理说明 |
| [`归墟MCP接入与运维指南_20261230.md`](归墟MCP接入与运维指南_20261230.md) | MCP 接入与运维指南 |
| [`../说明文档/`](../说明文档/) | 历史开发记录、修复说明与验收报告（按日期归档）；v0.31.0 开源准备说明见 `开源准备与使用手册说明_v0.31.0.md` |
| [`../设计资料/`](../设计资料/) | 早期策划、规范与设计素材（历史资料） |
| [`../发布/`](../发布/) | 本地打包产物与便携版使用说明（不入库） |

## 如何更新使用手册

1. 编辑 `docs/manual/使用手册.md`（Markdown）；
2. 运行 `app\.venv\Scripts\python tools\build_manual.py` 重新生成 `app/web/help.html`；
3. 运行 `app\.venv\Scripts\python tools\build_manual.py --check` 确认已同步（CI 也会检查）。

手册页面为单文件离线 HTML，不引用任何外部网络资源，内容自动带版本号与开发者信息。
