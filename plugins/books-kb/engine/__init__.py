# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""plugins/books-kb/engine —— 归墟阅读室插件引擎（书 → 可检索知识）。

引擎本体在 books_kb.py；主程序（app/server/services/reader.py 的 books_kb_module()）按文件路径
直接加载它，不必把本目录加进 sys.path。
"""
