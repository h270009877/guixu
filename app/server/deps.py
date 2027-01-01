# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟 · 路由依赖与公共小工具。"""
from fastapi import Query, Request

from config import RuntimeConfig
from core import Core, ApiError


def get_core(request: Request) -> Core:
    return request.app.state.core


def get_cfg(request: Request) -> RuntimeConfig:
    return request.app.state.cfg


def parse_limit(raw, default=200, lo=1, hi=1000):
    """与 v0.1 一致的 limit 校验：非整数 / 小于 lo → 400；大于 hi 钳制。"""
    if raw is None or raw == "":
        return default
    try:
        val = int(raw)
    except (TypeError, ValueError):
        raise ApiError("bad_request", "limit 必须为整数", 400)
    if val < lo:
        raise ApiError("bad_request", "limit 必须大于 0", 400)
    return min(val, hi)


def query_limit(limit: str | None = Query(default=None, description="返回条数上限（1–1000）")):
    return parse_limit(limit)
