# 归墟（Guixu）第三方开源组件清单与版权声明

本文件列出归墟使用的第三方开源组件、其许可证与版权归属，供开源分发与合规审查使用。

- 归墟原创代码的版权归 **jimmy-白石**（<https://github.com/h270009877/>）所有，按仓库根目录 [`LICENSE`](LICENSE) 授权；
- 下列第三方组件仍按各自的开源许可证使用，其版权归各自作者所有；
- 所有列出的许可证均为允许免费商用的宽松许可证（MIT / BSD / Apache-2.0 / MIT-CMU / ISC 等），**不包含 GPL / AGPL 强传染性组件**；
- 核查方式：Python 包许可证取自 `app/.venv` 中 `importlib.metadata` 元数据（`License-Expression` / Trove 分类器）；JS 组件取自上游仓库 `LICENSE` 原文与 npm 包元数据。

> 如果你认为某项署名有遗漏或需要更正，请通过 <https://github.com/h270009877/guixu/issues> 联系。

## 一、直接引入或改编自 GitHub 的代码（已在代码中保留版权声明）

这些是从 GitHub 开源项目**直接引入或按其思路改编**、并随仓库分发源码的组件，代码文件内已写明来源与版权，许可证原文随仓库保留。

### 1. 原样引入（vendored）

| 组件 | 版本 | 许可证 | 版权声明 | 上游仓库 | 位置 / 许可证原文 |
| --- | --- | --- | --- | --- | --- |
| simple-mind-map（思绪思维导图） | `0.14.0-fix.3` | MIT | Copyright (c) 2021-2023 The MindMap Team | <https://github.com/wanglin2/mind-map> | `app/web/vendor/simple-mind-map/`（`LICENSE`、`NOTICE.md`） |

- 使用方式：`app/web/office-mind.js` 通过动态 `import()` 加载 `simpleMindMap.esm.min.js` 作为思维导图画布与交互内核，文件未作修改；
- 上游 ESM 产物内部打包的运行时依赖均为 MIT / BSD-3-Clause（@svgdotjs/svg.js、deepmerge、eventemitter3、jszip（按 MIT 使用）、katex、mdast-util-from-markdown、pdf-lib、quill（BSD-3-Clause）、tern、uuid、ws、xml-js、y-webrtc、yjs），明细见 `app/web/vendor/simple-mind-map/NOTICE.md`。

### 2. 改编实现（adapted）

阅读室插件 `plugins/books-kb/` 的四份技能与引擎实现改编自以下四个 MIT 项目（按归墟阅读室的数据结构改写，不是上游源码的逐字拷贝）：

| 本仓库位置 | 上游项目 | 许可证 | 版权声明 | 上游仓库 | 许可证原文 |
| --- | --- | --- | --- | --- | --- |
| `plugins/books-kb/skills/book-to-skill/` | book-to-skill | MIT | Copyright (c) 2025 virgiliojr94 | <https://github.com/virgiliojr94/book-to-skill> | `plugins/books-kb/LICENSES/MIT-book-to-skill.txt` |
| `plugins/books-kb/skills/page-reader/` | AI-reads-books-page-by-page | MIT | Copyright (c) 2025 echohive | <https://github.com/echohive42/AI-reads-books-page-by-page> | `plugins/books-kb/LICENSES/MIT-AI-reads-books-page-by-page.txt` |
| `plugins/books-kb/skills/faithful-verify/` | bookleme（读了么） | MIT | Copyright (c) 2026 BookLeme contributors | <https://github.com/bookleme/bookleme> | `plugins/books-kb/LICENSES/MIT-bookleme.txt` |
| `plugins/books-kb/skills/cited-qa/` | LORE | MIT | Copyright (c) 2026 Jatin Roopchandani | <https://github.com/Jatin-Roopchandani/LORE> | `plugins/books-kb/LICENSES/MIT-LORE.txt` |

- 适配实现：`plugins/books-kb/engine/books_kb.py`（纯 Python 标准库，未拷贝上游代码）；
- 各 `SKILL.md` 的 frontmatter 中标注了 `upstream`、`license` 与 `copyright` 字段，说明文字为面向归墟的中文改写；
- 上游对照与核查记录见 `plugins/books-kb/LICENSES/UPSTREAM.md`；
- 明确**未收录** AGPL-3.0 的同类项目（readest、read-aware），以满足「仅使用可免费商用的宽松许可」的要求；
- 未打包上游模型 / 权重；语言生成由用户自行配置的云端或本机模型完成。

## 二、后端 Python 依赖（`app/requirements.txt`）

以下为直接声明的依赖，均通过 pip 安装，不随仓库拷贝源码：

| 包 | 固定版本 | 许可证 | 版权 / 作者 | 上游仓库 | 在归墟中的用途 |
| --- | --- | --- | --- | --- | --- |
| fastapi | 0.168.4 | MIT | Copyright (c) 2018 Sebastián Ramírez | <https://github.com/fastapi/fastapi> | 本地 HTTP API 框架 |
| uvicorn | 0.58.0 | BSD-3-Clause | Copyright (c) 2017-present Encode OSS Ltd. | <https://github.com/encode/uvicorn> | ASGI 服务器 |
| httpx | 0.29.0 | BSD-3-Clause | Copyright (c) 2019 Encode OSS Ltd. | <https://github.com/encode/httpx> | HTTP 客户端（网页抓取 / AI 请求 / 连接测试） |
| trafilatura | 2.4.0 | Apache-2.0 | Copyright (c) 2019-2025 Adrien Barbaresi | <https://github.com/adbar/trafilatura> | 网页正文抽取 |
| pypdf | 5.1.0 | BSD-3-Clause | Copyright (c) pypdf contributors（原 Mathieu Fenniak） | <https://github.com/py-pdf/pypdf> | PDF 文字抽取与书签解析 |
| lxml | 6.2.1 | BSD-3-Clause | Copyright (c) 2005-2025 lxml contributors / Infrae | <https://github.com/lxml/lxml> | HTML / XML 解析 |
| python-docx | 1.2.0 | MIT | Copyright (c) 2013 Steve Canny | <https://github.com/python-openxml/python-docx> | 读写 Word `.docx` |
| openpyxl | 3.1.5 | MIT | Copyright (c) 2010-2025 openpyxl contributors | <https://foss.heptapod.net/openpyxl/openpyxl> | 读写 Excel `.xlsx` |
| python-pptx | 1.0.2 | MIT | Copyright (c) 2013 Steve Canny | <https://github.com/scanny/python-pptx> | 读写 PowerPoint `.pptx` |
| pillow | 11.3.0 | MIT-CMU（HPND） | Copyright (c) 1997-2011 Secret Labs AB · 1995-2011 Fredrik Lundh · Pillow contributors | <https://github.com/python-pillow/Pillow> | 图片处理（含 python-pptx 依赖） |
| rapidocr | 3.10.1 | Apache-2.0 | Copyright (c) 2022-2025 RapidOCR contributors（SWHL） | <https://github.com/RapidAI/RapidOCR> | 本地离线 OCR（含 PP-OCR 模型，Apache-2.0，PaddlePaddle 版权） |
| onnxruntime | 1.32.0 | MIT | Copyright (c) Microsoft Corporation | <https://github.com/microsoft/onnxruntime> | OCR 模型 CPU 推理 |
| pypdfium2 | 5.16.1 | BSD-3-Clause / Apache-2.0 | Copyright (c) pypdfium2-team；内嵌 PDFium（Copyright 2014-2025 PDFium Authors，BSD-3-Clause） | <https://github.com/pypdfium2-team/pypdfium2> | PDF 逐页渲染（扫描版 OCR） |
| python-multipart | 0.0.37 | Apache-2.0 | Copyright (c) 2011 Andrew Dunham | <https://github.com/Kludex/python-multipart> | 上传表单（multipart）解析 |
| comtypes | 1.5.1 | MIT | Copyright (c) 2006-2025 comtypes contributors（Thomas Heller 等） | <https://github.com/enthought/comtypes> | Windows UI Automation 直连（提取问答） |
| mcp | 2.4.1 | MIT | Copyright (c) 2024-2025 Model Context Protocol contributors | <https://github.com/modelcontextprotocol/python-sdk> | MCP 协议、stdio / Streamable HTTP 与授权 |

### 传递依赖

pip 还会安装上述包的传递依赖（如 starlette、pydantic / pydantic-core、anyio、h11、httpcore、h2、click、certifi、idna、sniffio、typing-extensions、annotated-types、charset-normalizer、urllib3、courlan、htmldate、justext、flatbuffers、numpy、opencv-python-headless、shapely、pyclipper、PyYAML、tqdm、rich、jsonschema 等）。它们各自携带许可证文件（以 MIT / BSD / Apache-2.0 / MPL-2.0 / PSF 为主），完整文本见 `app/.venv/Lib/site-packages/<包名>*.dist-info/licenses/` 或各包发行版；不同版本的传递依赖可能略有差异，以实际安装包元数据为准。

## 三、桌面端、前端构建与开发工具

| 组件 | 版本 | 许可证 | 版权声明 | 上游仓库 | 说明 |
| --- | --- | --- | --- | --- | --- |
| Electron | 45.8.2 | MIT | Copyright (c) Electron contributors · Copyright (c) 2013-2020 GitHub Inc. | <https://github.com/electron/electron> | 桌面窗口与卷灵运行环境（npm 安装，未入库） |
| esbuild | 0.25.0 | MIT | Copyright (c) 2020 Evan Wallace | <https://github.com/evanw/esbuild> | 前端打包 / 压缩（仅构建期） |
| Node.js | 22 | MIT | Copyright Node.js contributors | <https://github.com/nodejs/node> | 构建与语法检查（仅开发期） |
| Python | 3.11+ | PSF-2.0 | Copyright (c) Python Software Foundation | <https://www.python.org/psf/license/> | 运行时 |
| ruff | 0.9.10 | MIT | Copyright (c) 2022 Charles Marsh / Astral Software Inc. | <https://github.com/astral-sh/ruff> | Python 代码检查（仅开发期） |
| rcedit | 4.0.1 | MIT | Copyright (c) 2015 GitHub Inc. | <https://github.com/electron/node-rcedit> | 打包期写 EXE 版本资源的回退工具（`tools/set_exe_version.py`；仅开发期，未入库） |
| pywin32 | 随环境 | PSF-2.0 | Copyright (c) 1994-2008 Mark Hammond 等 | <https://github.com/mhammond/pywin32> | 打包期以 Win32 API 写 UTF-16 版本资源（仅开发期，未入库） |

说明：

- Electron 运行时自带 Chromium、Node.js、V8 等组件，各组件按其自身许可证分发（安装后的 `LICENSE` / `LICENSES.chromium.html` 位于 Electron 发行目录）；
- 本仓库**不包含** `node_modules/`、`app/.venv/`、`app/web/dist/`、`发布/` 或 `第三方工具/`（`.gitignore` 已排除）；`第三方工具/PromptVault` 是独立的第三方软件，不属于本仓库开源代码。

## 四、MIT / BSD 许可证文本

- simple-mind-map 的 MIT 许可证原文：`app/web/vendor/simple-mind-map/LICENSE`（Copyright (c) 2021-2023 The MindMap Team）；
- books-kb 四个上游的 MIT 许可证原文：`plugins/books-kb/LICENSES/MIT-*.txt`；
- 其他依赖的许可证原文随对应安装包分发（如 `*.dist-info/licenses/`、Electron 目录下的 `LICENSE`）。

以 MIT 许可证为例，其核心义务是：在软件的所有副本或重要部分中保留上述版权声明与许可声明。本仓库已在对应源码文件、`LICENSES` 目录与本文件中履行该义务。

## 五、按软件功能归纳的第三方代码使用情况

| 功能 | 用到的第三方代码 / 组件 | 方式 |
| --- | --- | --- |
| 思维导图编辑（正文办公块 / 新建思维导图） | simple-mind-map（MIT） | 前端原样引入（`app/web/vendor/simple-mind-map/`） |
| 阅读室「书 → 可检索知识」插件引擎 | book-to-skill、AI-reads-books-page-by-page、bookleme、LORE（均 MIT） | 按归墟数据结构改写并保留许可证与版权声明 |
| 图片文字识别 OCR | RapidOCR、ONNX Runtime（Apache-2.0 / MIT） | pip 依赖，本地离线推理 |
| 电子书解析（PDF / EPUB / DOCX 等） | pypdf、pypdfium2、python-docx、lxml（BSD / Apache-2.0 / MIT） | pip 依赖 |
| Office 文档读写（Word / Excel / PPT） | python-docx、openpyxl、python-pptx、Pillow（MIT / MIT-CMU） | pip 依赖 |
| 网页抓取与正文提取 | trafilatura、httpx、lxml（Apache-2.0 / BSD-3-Clause） | pip 依赖 |
| 服务端与 API | FastAPI、Uvicorn、python-multipart（MIT / BSD-3-Clause / Apache-2.0） | pip 依赖 |
| 提取问答（Windows UI Automation） | comtypes（MIT） | pip 依赖 |
| MCP 桥接与外部智能体接入 | MCP Python SDK（MIT） | pip 依赖 |
| 桌面窗口 / 桌宠 | Electron（MIT）；Chromium / Node.js 随 Electron 分发 | npm 安装 |
| 前端构建 | esbuild（MIT） | 仅构建期 |
| EXE 版权栏写入 | rcedit（MIT）/ pywin32（PSF-2.0） | 仅打包期 |
