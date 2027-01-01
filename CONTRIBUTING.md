# 参与贡献（Contributing）

感谢你愿意改进归墟！提交代码前请先阅读以下约定。

## 开发环境

- Windows 10 / 11
- Python 3.11+（3.13 已验证）
- Node.js 22（仅前端构建与 JS 语法检查需要）

```bat
python -m venv app\.venv
app\.venv\Scripts\python -m pip install -r app\requirements.txt
app\.venv\Scripts\python -m pip install ruff==0.9.10
app\.venv\Scripts\python app\server\main.py --port 8765
```

## 提交前必须通过

```bat
:: 1. 版本号一致（改版本只走 tools\bump_version.py）
app\.venv\Scripts\python tools\bump_version.py --check

:: 2. Python 代码风格（固定 ruff 0.9.10）
app\.venv\Scripts\python -m ruff check .

:: 3. JS 语法检查
app\.venv\Scripts\python tools\check_js.py

:: 4. 使用手册与源文件同步
app\.venv\Scripts\python tools\build_manual.py --check

:: 5. 文件头版权声明齐全
app\.venv\Scripts\python tools\check_headers.py --check

:: 6. 全量测试（unit + e2e，输出 reports/test-report.md）
app\.venv\Scripts\python tools\run_tests.py -j 4
```

## 改动约定

- **功能改动请附带测试**：测试位于 `app/tests/` 或 `plugins/*/tests/`，采用仓库自研的 `check()` 风格（无 pytest 依赖），新文件命名为 `test_<主题>_v<版本>.py`；
- **不要破坏既有契约**：很多测试会读取源码字符串做静态契约校验；拆分、改名或移动文件时，请同步更新受影响的测试；
- **前端**：入口 `app/web/app.js` 与 `app/web/modules/` 使用浏览器原生 ES Module，不引入前端框架；其余经典脚本通过 `window` 全局协作；`app/web/dist/` 是构建产物，不入库；
- **版本号**：唯一来源是仓库根目录 `VERSION`，只通过 `tools/bump_version.py <x.y.z>` 修改，不要手改各落点；
- **文本换行**：仓库通过 `.gitattributes` 约定文本文件使用 LF，`*.bat` / `*.cmd` / `*.ps1` 使用 CRLF，`*.vbs` 与二进制文件保持原样；请勿把源码改成 CRLF；
- **版权头**：新增自有源码文件请带 `Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>` 与 `SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0`，可运行 `tools/check_headers.py --fix` 自动补齐；
- **第三方代码**：引入或改编任何开源代码前，请确认其许可证允许免费商用（MIT / BSD / Apache-2.0 等），在代码与 `THIRD_PARTY_NOTICES.md`、`NOTICE` 中保留原版权与许可证声明，并把许可证原文放入相应目录；不要引入 GPL / AGPL 代码；
- **打包顺序**：构建前端 → 打包便携版 → `tools/set_exe_version.py --dir <便携版目录>` 写入 EXE 版权栏 → `tools/sign_release.py --sign` 代码签名（改写版本资源会让旧签名失效）；
- **敏感信息**：不要提交 `data/`、`故障记录/`、API Key、个人路径或构建产物。

## 提交信息

建议使用 `type(scope): 摘要` 形式，例如：

```
feat(reader): 阅读室支持扫描版 PDF 自动 OCR
fix(api): 修正 8.3 短名路径下写保护判定
docs(manual): 补充使用手册「阅读室」章节
```

## 许可证

提交贡献即表示你同意以仓库根目录 [`LICENSE`](LICENSE) 的条款授权你的贡献，并确认你的贡献不侵犯第三方权利。
