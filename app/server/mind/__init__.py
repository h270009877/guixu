# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟 · 活知识系统（LivingMind）。

旁路于原有条目存储：原文仍在 归墟 data/知识库 中；本包维护可撤销的原子、证据、
机会候选、AI 思想与相处记忆。所有云端推理都经过 MindGateway 的安全闸门与预算表。
"""
from .service import MindService  # noqa: F401
from .store import MindStore  # noqa: F401

__all__ = ["MindService", "MindStore"]
