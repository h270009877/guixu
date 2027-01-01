# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟 · 本机密钥保险箱（Windows DPAPI 加密存储）。

为什么要有它：设置里的 AI API Key（`ai_api_key` / `steward_ai_api_key`）原先明文写在
`data/设置/设置.json`，同一台电脑上的任意程序都能直接读走。现在统一经这里加密后再落盘：

  · Windows（默认）：调用系统 DPAPI（CryptProtectData / CryptUnprotectData，当前用户作用域 +
    固定附加熵），密文只有「同一台电脑 + 同一个 Windows 账户」解得开；换电脑 / 换账户解不开，
    界面会表现为「未配置密钥」，重新填一次即可。
  · 非 Windows 或显式降级（环境变量 GX_SECRET_STORE=plain）：base64 包装并标注 plain:，
    只用于自动化测试 / 跨平台开发，不提供真正保护。

落盘格式（字符串）：
  · "dpapi:" + base64(DPAPI 密文字节)
  · "plain:" + base64(UTF-8 明文)
  · 读取时若没有上述前缀，按历史明文原样返回（兼容旧文件，下次保存自动迁移为密文）。

本模块只依赖标准库；任何异常都由调用方兜底（解不开按空密钥处理，不让服务起不来）。
"""
from __future__ import annotations

import base64
import os
import sys

DPAPI_PREFIX = "dpapi:"
PLAIN_PREFIX = "plain:"
_ENTROPY = b"guixu.settings.secret.v1"


def _force_plain() -> bool:
    return (os.environ.get("GX_SECRET_STORE") or "").strip().lower() == "plain"


def dpapi_available() -> bool:
    """当前环境是否真正可用 Windows DPAPI（Windows 且未强制降级）。"""
    if _force_plain():
        return False
    if sys.platform != "win32":
        return False
    try:
        import ctypes  # noqa: F401
        return hasattr(ctypes, "WinDLL")
    except Exception:
        return False


def _dpapi(data: bytes, decrypt: bool) -> bytes:
    """调用 Windows DPAPI。失败抛 OSError（含系统错误码）。"""
    import ctypes
    from ctypes import wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    blob_in = DATA_BLOB()
    blob_ent = DATA_BLOB()
    blob_out = DATA_BLOB()

    buf_in = ctypes.create_string_buffer(data, len(data))
    buf_ent = ctypes.create_string_buffer(_ENTROPY, len(_ENTROPY))
    blob_in.cbData = len(data)
    blob_in.pbData = ctypes.cast(buf_in, ctypes.POINTER(ctypes.c_char))
    blob_ent.cbData = len(_ENTROPY)
    blob_ent.pbData = ctypes.cast(buf_ent, ctypes.POINTER(ctypes.c_char))

    CRYPTPROTECT_UI_FORBIDDEN = 0x1
    if decrypt:
        fn = crypt32.CryptUnprotectData
        fn.argtypes = [ctypes.POINTER(DATA_BLOB), ctypes.POINTER(ctypes.c_void_p),
                       ctypes.POINTER(DATA_BLOB), ctypes.c_void_p, ctypes.c_void_p,
                       wintypes.DWORD, ctypes.POINTER(DATA_BLOB)]
        fn.restype = wintypes.BOOL
        ok = fn(ctypes.byref(blob_in), None, ctypes.byref(blob_ent), None, None,
                CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(blob_out))
    else:
        fn = crypt32.CryptProtectData
        fn.argtypes = [ctypes.POINTER(DATA_BLOB), wintypes.LPCWSTR,
                       ctypes.POINTER(DATA_BLOB), ctypes.c_void_p, ctypes.c_void_p,
                       wintypes.DWORD, ctypes.POINTER(DATA_BLOB)]
        fn.restype = wintypes.BOOL
        ok = fn(ctypes.byref(blob_in), None, ctypes.byref(blob_ent), None, None,
                CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(blob_out))
    if not ok:
        err = ctypes.get_last_error() or ctypes.GetLastError()
        raise OSError("DPAPI %s 失败（错误码 %s）" % ("解密" if decrypt else "加密", err))
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        if blob_out.pbData:
            kernel32.LocalFree.argtypes = [ctypes.c_void_p]
            kernel32.LocalFree.restype = ctypes.c_void_p
            kernel32.LocalFree(ctypes.cast(blob_out.pbData, ctypes.c_void_p))


def protect(plain: str) -> str:
    """明文 → 可落盘的密文串；空串原样返回空串。"""
    text = "" if plain is None else str(plain)
    if not text:
        return ""
    raw = text.encode("utf-8")
    if dpapi_available():
        try:
            return DPAPI_PREFIX + base64.b64encode(_dpapi(raw, decrypt=False)).decode("ascii")
        except Exception:
            pass  # DPAPI 临时不可用：降级（下面），不阻断设置保存
    return PLAIN_PREFIX + base64.b64encode(raw).decode("ascii")


def unprotect(stored: str) -> str:
    """落盘串 → 明文。解不开返回空串（调用方按未配置处理）。"""
    s = "" if stored is None else str(stored)
    if not s:
        return ""
    try:
        if s.startswith(DPAPI_PREFIX):
            return _dpapi(base64.b64decode(s[len(DPAPI_PREFIX):]), decrypt=True).decode("utf-8")
        if s.startswith(PLAIN_PREFIX):
            return base64.b64decode(s[len(PLAIN_PREFIX):]).decode("utf-8")
    except Exception:
        return ""
    return s   # 历史明文（旧版本写入），下次保存时迁移为密文


def is_protected(stored: str) -> bool:
    """是否为 DPAPI 密文（用于提示 / 自检）。"""
    return isinstance(stored, str) and stored.startswith(DPAPI_PREFIX)


def backend() -> str:
    """当前实际使用的后端：'dpapi' 或 'plain'（日志 / 自检用）。"""
    return "dpapi" if dpapi_available() else "plain"
