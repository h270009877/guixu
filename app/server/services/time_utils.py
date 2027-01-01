# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""自动化与定时巡检共用的本地时间归一化（无 I/O）。"""
from datetime import datetime


def local_now(now=None):
    """把 None / ISO 字符串 / datetime 归一成本地时区、秒精度的时间。"""
    if now is None:
        return datetime.now().astimezone().replace(microsecond=0)
    if isinstance(now, str):
        try:
            now = datetime.fromisoformat(now)
        except ValueError:
            now = datetime.now().astimezone()
    if now.tzinfo is None:
        now = now.astimezone()
    return now.replace(microsecond=0)


def parse_iso_local(s):
    """严格解析 ISO 时间串；失败返回 None，不回落为当前时间。"""
    try:
        dt = datetime.fromisoformat(str(s))
    except (TypeError, ValueError):
        return None
    if dt.tzinfo is None:
        dt = dt.astimezone()
    return dt.replace(microsecond=0)
