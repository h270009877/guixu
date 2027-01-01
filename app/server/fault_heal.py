# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""兼容入口：启动脚本调用 app/server/fault_heal.py，实际实现在 services/fault_heal.py。"""
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from services.fault_heal import main  # noqa: E402


if __name__ == "__main__":
    raise SystemExit(main())
