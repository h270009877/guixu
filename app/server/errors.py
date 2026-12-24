# -*- coding: utf-8 -*-
"""归墟 · 统一业务异常（由 FastAPI 异常处理器转成 {"error": {"code", "message"}}）。"""


class ApiError(Exception):
    def __init__(self, code, message, status=400):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status
