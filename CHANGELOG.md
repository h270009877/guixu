# 更新日志（Changelog）

本项目采用语义化版本（`主.次.修`），版本号唯一来源为仓库根目录 [`VERSION`](VERSION)。

## v0.31.0（2027-01-01）

### 新增

- **离线使用手册与帮助入口**：`docs/manual/使用手册.md` 作为唯一源文件，`tools/build_manual.py` 自动生成单文件离线页面 `app/web/help.html`（内联样式、无外链、无脚本）；顶栏新增「? 帮助」按钮，在独立窗口打开手册（桌面端复用同一子窗口）；设置面板底部、桌面窗口「帮助 → 使用手册」、托盘菜单均可打开。
- **开发者信息**：在设置面板底部、桌面端关于对话框与托盘关于、桌面窗口应用菜单、使用说明、EXE 版权栏（`package.json` 的 `author` / `copyright` / `homepage` / `productName` 与 `build.win.legalCopyright`，以及 `tools/set_exe_version.py` 写入 Windows 版本资源）、`README.md` 与 `LICENSE` 中统一标注开发者 **jimmy-白石** 与主页 <https://github.com/h270009877/>。
- **开源合规文件**：新增 `NOTICE`、`THIRD_PARTY_NOTICES.md`（逐项列出来源、许可证、版权与使用位置）、`CONTRIBUTING.md`、`.editorconfig`、`docs/ARCHITECTURE.md`、`docs/README.md`。
- **源码版权头**：自有 Python / JS 源码统一添加版权与 SPDX 标识，由 `tools/check_headers.py` 维护。
- **EXE 版权栏工具**：`tools/set_exe_version.py` 用 pywin32 写 UTF-16LE 版本资源（CompanyName / LegalCopyright / ProductName 等 7 项），支持 `--check` 回读核对；无 pywin32 时回退 rcedit（MIT）。

### 改进

- 思维导图 `office-mind.js`、`plugins/books-kb` 技能与引擎补充上游版权声明（simple-mind-map、book-to-skill、AI-reads-books-page-by-page、bookleme、LORE，均为 MIT）。
- 仓库整理：根目录零散说明移入 `说明文档/`；`故障记录/` 移出版本库（运行时自动生成）；清理临时目录。
- CI 新增使用手册同步校验与源码版权头校验；`bump_version.py` 落点由 7 个增至 9 个（含 `build.win` 版本字段）。
- 全量测试 119 / 119 文件、3751 / 3751 断言通过；新增 `app/tests/test_open_source_v0310.py`（52 项）。

### 修复

- `app/server/services/fault_store.py` 的原子写入在 Windows 上遇到杀软瞬时占用目标文件（`WinError 5`）时短重试，避免并行测试偶发失败。
- `app/server/services/fault_heal.py`：CI 上 PowerShell 冷启动偶发取不到进程命令行，会把 `python -m http.server` 误判成非白名单进程从而放弃自愈；`process_cmdline` 重试 2→4 次，`heal_startup` 对 `unknown` 分类再做两轮重新识别（仍不误杀非白名单进程）。
- `test_nav_text_v0286` 的 A10 断言改为跟随 `VERSION`，不再写死 0.28/0.29/0.30 版本串。

## v0.30.0（2027-01-01）

- 工程化改造：版本号统一到 `VERSION` 与 `tools/bump_version.py`；`tools/run_tests.py` 统一测试入口与报告；`ruff.toml` 固定规则；GitHub Actions CI（windows-latest）；前端拆为 ES Module（`app/web/modules/{detail,settings,attachments,faults}.js`）；API Key 改用 Windows DPAPI 加密落盘；补充 `LICENSE`（离线个人使用许可）、`tools/sign_release.py` 与 `.gitattributes`。

## 更早版本

v0.1 ~ v0.29 为开发迭代批次，主要功能见 `README.md` 与 `说明文档/` 中的历史说明。
