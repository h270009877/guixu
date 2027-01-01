# -*- coding: utf-8 -*-
"""plugins/books-kb/engine —— 归墟阅读室插件引擎（书 → 可检索知识）。

引擎本体在 books_kb.py；主程序（app/server/services/reader.py 的 books_kb_module()）按文件路径
直接加载它，不必把本目录加进 sys.path。
"""
