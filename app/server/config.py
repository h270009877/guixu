# -*- coding: utf-8 -*-
"""归墟 · 服务端常量与运行时配置（v0.9：M1–M6.7 + 结构嗅探器 + 页面模块 / 站点规则库 + 浏览器采集插件）。"""
import os
from dataclasses import dataclass

APP_NAME = "归墟"
APP_VERSION = "0.9.0"
SERVER_VERSION = "Guixu/0.9"

HERE = os.path.dirname(os.path.abspath(__file__))
WEB_DIR = os.path.normpath(os.path.join(HERE, "..", "web"))
REPO_DIR = os.path.normpath(os.path.join(HERE, "..", ".."))
DATA_DIR = os.path.join(REPO_DIR, "data")

MAX_BODY = 8 * 1024 * 1024
ALLOWED_HOSTS = ("127.0.0.1", "localhost", "::1")


@dataclass
class RuntimeConfig:
    """进程级运行配置（不是用户设置；用户设置存 data/设置/设置.json）。"""
    allow_private_fetch: bool = False   # 仅自动化测试用：允许抓取 127.0.0.1 夹具站点；生产恒为 False
    web_dir: str = WEB_DIR
