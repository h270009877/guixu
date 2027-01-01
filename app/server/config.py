# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟 · 服务端常量与运行时配置。

版本号唯一来源 = 仓库根目录的 VERSION 文件（改版本只走 tools/bump_version.py）。
历史文档里的 v0.xx 是开发迭代批次号，不再代表产品版本。
"""
import os
from dataclasses import dataclass

APP_NAME = "归墟"

HERE = os.path.dirname(os.path.abspath(__file__))
WEB_DIR = os.path.normpath(os.path.join(HERE, "..", "web"))
REPO_DIR = os.path.normpath(os.path.join(HERE, "..", ".."))
DATA_DIR = os.path.join(REPO_DIR, "data")

_FALLBACK_VERSION = "0.31.0"   # 仅在 VERSION 文件缺失时兜底（便携版打包须带上 VERSION）


def _read_version():
    try:
        with open(os.path.join(REPO_DIR, "VERSION"), "r", encoding="utf-8") as f:
            v = f.read().strip()
        if v:
            return v
    except OSError:
        pass
    return _FALLBACK_VERSION


APP_VERSION = _read_version()
SERVER_VERSION = "Guixu/" + APP_VERSION

MAX_BODY = 8 * 1024 * 1024
ALLOWED_HOSTS = ("127.0.0.1", "localhost", "::1")


@dataclass
class RuntimeConfig:
    """进程级运行配置（不是用户设置；用户设置存 data/设置/设置.json）。"""
    allow_private_fetch: bool = False   # 仅自动化测试用：允许抓取 127.0.0.1 夹具站点；生产恒为 False
    web_dir: str = WEB_DIR
