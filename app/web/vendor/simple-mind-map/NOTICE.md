# 第三方开源组件说明：simple-mind-map（思绪思维导图）

本目录是归墟 v0.12.0「正文内思维导图块」复用的开源思维导图库，原样引入、未改动源码。

## 基本信息

| 项目 | 内容 |
| --- | --- |
| 组件名称 | simple-mind-map（思绪思维导图 · Web 思维导图库） |
| 源码仓库 | https://github.com/wanglin2/mind-map |
| npm 包 | `simple-mind-map` |
| 使用版本 | `0.14.0-fix.3`（npm 最新版；仓库 tag 见 npm tarball） |
| npm 包下载地址 | https://registry.npmjs.org/simple-mind-map/-/simple-mind-map-0.14.0-fix.3.tgz |
| 开源许可证 | **MIT License**（允许免费商用、修改、再分发，仅需保留版权与许可声明） |
| 许可证原文 | 本目录 `LICENSE`（Copyright (c) 2021-2023 The MindMap Team） |
| 许可证核实方式 | GitHub 仓库 API 返回 `license.spdx_id = MIT`；仓库 `LICENSE` 原文与 npm 包 `package.json` 的 `"license": "MIT"` 一致 |
| 仓库规模 | 约 1.3 万 Star、1,700+ Fork（2026-12-25 查询） |

## 引入的文件

| 文件 | 用途 | SHA-256 |
| --- | --- | --- |
| `simpleMindMap.esm.min.js`（1,605,792 字节） | 思维导图画布与交互内核（ES Module，浏览器内经 `import()` 按需加载；自包含，无外部 `import`） | `411e7070c212801c447158d218b6d073d8fe37944ce08eb6641a18adc3070e32` |
| `simpleMindMap.esm.min.css`（24,470 字节） | 节点文字编辑框样式（Quill 富文本编辑器，`.ql-*`）；导图节点 / 连线等主体样式由库在运行时通过 `<style>` 注入，不在该文件里 | `03b2e175936dc13438fb9cb5c4562d3183ecd090410c6bfdb81d65e07e28ca0e` |
| `LICENSE`（1,088 字节） | MIT 许可证原文 | `8a19b651678a6a644640524d984ed89d0b9a78c662545715218a05130c7329c7` |

> 说明：npm 包里的 ESM 产物由上游打包为单文件，内部已包含其运行时依赖，无需额外安装。

## 上游依赖许可证核查（2026-12-25 查询 npm registry）

| 依赖 | 版本 | 许可证 |
| --- | --- | --- |
| @svgdotjs/svg.js | 3.2.0 | MIT |
| deepmerge | 1.5.2 | MIT |
| eventemitter3 | 4.0.7 | MIT |
| jszip | 3.10.1 | MIT OR GPL-3.0-or-later（双许可，按 MIT 使用） |
| katex | 0.16.8 | MIT |
| mdast-util-from-markdown | 1.3.0 | MIT |
| pdf-lib | 1.17.1 | MIT |
| quill | 2.0.3 | BSD-3-Clause |
| tern | 0.24.3 | MIT |
| uuid | 9.0.0 | MIT |
| ws | 7.5.9 | MIT |
| xml-js | 1.6.11 | MIT |
| y-webrtc | 10.2.5 | MIT |
| yjs | 13.6.8 | MIT |

以上全部为宽松开源许可证（MIT / BSD-3-Clause），均允许免费商用，无 GPL/AGPL 强传染性要求。

## 归墟里的使用边界

- 前端 `app/web/office-mind.js` 通过动态 `import('/vendor/simple-mind-map/simpleMindMap.esm.min.js')` 按需加载，只在打开思维导图块时加载（不拖慢其它页面）。
- simple-mind-map 只负责**画布渲染与编辑交互**；标准 `.xmind` 原件的生成与解析由归墟后端 `app/server/services/office_mind.py` 用 Python 标准库（`zipfile` + `xml.etree` + `json`）独立完成，不依赖本库导出，以便保存时原子重建、外部软件改写后也能读回。
- 本库未修改；升级时替换本目录两个产物文件并更新上表校验和即可。
- 页面安全策略（CSP）为 `script-src 'self'; connect-src 'self'; style-src 'self' 'unsafe-inline'`：库文件走同源 ESM 加载，运行时注入的 `<style>` 样式属于允许的内联样式，不需要放宽脚本策略。
