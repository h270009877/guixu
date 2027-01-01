# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""「提取问答」桌面助手（常驻子进程，stdin/stdout 按行 JSON 收发）。

为什么用 Python 助手：
  · 枚举顶层窗口（z 序 / 位置 / 标题 / 进程 / 是否可点选）需要 Win32 API；
  · 读取目标窗口文字需要 Windows UI Automation（UIA），在 64 位 Python 里走 pythonnet 加载系统的
    UIAutomationClient（.NET Framework 自带），不需要额外安装包；
  · UIA 遇到超大窗口可能长时间不返回，所以抽取放在一次性子进程 uia_worker.py 里，带超时强杀。

命令（每行一个 JSON，带 id 原样回传）：
  {"id":1,"cmd":"ping"}
  {"id":2,"cmd":"list_windows","exclude_pids":[1234]}      → 可见顶层窗口（z 序，顶层在前）
  {"id":3,"cmd":"extract","hwnd":123,"timeout":15}        → UIA 文本块（原样返回 worker 的 JSON）
  {"id":4,"cmd":"activate","hwnd":123}                    → 把目标窗口提到前台
  {"id":5,"cmd":"detect_files","pairs":[…],"window":{…}}  → 同步检测问答过程中生成的文件（MD/HTML/PDF/TXT/JSON/BAT 等）并归属到对应问答
"""
import ctypes
import ctypes.wintypes as wt
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
WORKER = os.path.join(HERE, "uia_worker.py")
WORKER_TIMEOUT = 65.0       # v0.37.0：长会话读取放宽（原 18 秒）

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
dwmapi = ctypes.windll.dwmapi

GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
DWMWA_CLOAKED = 14
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
SW_RESTORE = 9

SKIP_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd",
                "ForegroundStaging", "MultitaskingViewFrame", "Windows.UI.Core.CoreWindow",
                "ApplicationManager_DesktopShellWindow"}
SKIP_TITLES = {"Program Manager", "Windows Input Experience", "Microsoft Text Input Application",
               "Search", "开始", "任务视图", "Widgets"}


def _init_dpi():
    """让进程按物理像素读取窗口坐标（与 Electron 覆盖层换算一致）。"""
    try:
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))   # PER_MONITOR_AWARE_V2
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            try:
                user32.SetProcessDPIAware()
            except Exception:
                pass


def _exe_of(pid):
    if not pid:
        return ""
    h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        n = wt.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
            return buf.value
        return ""
    finally:
        kernel32.CloseHandle(h)


def list_windows(exclude_pids=None, exclude_hwnds=None):
    exclude_pids = {int(x) for x in (exclude_pids or [])}
    exclude_hwnds = {int(x) for x in (exclude_hwnds or [])}
    out = []
    EnumProc = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)

    def cb(hwnd, lparam):  # noqa: ARG001
        try:
            h = int(hwnd)
            if h in exclude_hwnds:
                return True
            if not user32.IsWindowVisible(h):
                return True
            if user32.IsIconic(h):
                return True
            buf = ctypes.create_unicode_buffer(512)
            user32.GetWindowTextW(h, buf, 512)
            title = (buf.value or "").strip()
            if not title or title in SKIP_TITLES:
                return True
            cls = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(h, cls, 256)
            cname = cls.value or ""
            if cname in SKIP_CLASSES:
                return True
            style = user32.GetWindowLongW(h, GWL_EXSTYLE)
            if (style & WS_EX_TRANSPARENT) or (style & WS_EX_TOOLWINDOW):
                return True
            cloaked = wt.DWORD(0)
            try:
                hr = dwmapi.DwmGetWindowAttribute(wt.HWND(h), DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
                if hr == 0 and cloaked.value:
                    return True
            except Exception:
                pass
            r = wt.RECT()
            if not user32.GetWindowRect(wt.HWND(h), ctypes.byref(r)):
                return True
            w, hh = r.right - r.left, r.bottom - r.top
            if w < 80 or hh < 50:
                return True
            pid = wt.DWORD(0)
            user32.GetWindowThreadProcessId(wt.HWND(h), ctypes.byref(pid))
            if int(pid.value) in exclude_pids:
                return True
            exe = _exe_of(pid.value)
            app = os.path.splitext(os.path.basename(exe))[0] if exe else ""
            out.append({"hwnd": h, "title": title, "cls": cname, "x": r.left, "y": r.top,
                        "w": w, "h": hh, "pid": int(pid.value), "exe": exe, "app": app})
        except Exception:
            pass
        return True

    user32.EnumWindows(EnumProc(cb), 0)
    return out


def _ensure_not_iconic(hwnd):
    # v0.37.0：最小化的窗口读不出内容（Chromium 的辅助功能树只剩空壳），读取前先把它还原出来。
    try:
        h = int(hwnd)
        if user32.IsIconic(h):
            user32.ShowWindow(h, SW_RESTORE)
            time.sleep(0.6)
            return True
    except Exception:  # noqa: BLE001
        pass
    return False


def _bring_to_foreground(hwnd):
    """v0.37.1：把目标窗口带到前台。

    实测（WorkBuddy 这类 Chromium/Electron 窗口）：窗口被别的窗口挡住（例如刚捕捉完、插件窗口在最前面）时，
    辅助功能树只剩个位数空壳节点，读不到正文；带到前台后才给出完整的数百个控件。
    """
    try:
        h = int(hwnd)
        if user32.IsIconic(h):
            user32.ShowWindow(h, SW_RESTORE)
        if user32.GetForegroundWindow() == h:
            return True
        user32.SetForegroundWindow(h)
        time.sleep(0.08)
        if user32.GetForegroundWindow() != h:
            try:
                user32.SwitchToThisWindow(h, True)   # 前台锁较严时的兜底
            except Exception:  # noqa: BLE001
                pass
            time.sleep(0.08)
        return user32.GetForegroundWindow() == h
    except Exception:  # noqa: BLE001
        return False


def _hidden_worker_kwargs(to):
    # v0.37.0：uia_worker 子进程绝不弹黑色控制台窗口。
    # 助手自己是被 Electron 用 windowsHide 隐藏启动的（没有控制台），此时再用 subprocess.run 起
    # python 子进程，Windows 会给新进程新建一个可见的控制台窗口 —— 之前读窗口时闪出的黑窗就是它。
    # 加 CREATE_NO_WINDOW（+ STARTF_USESHOWWINDOW/SW_HIDE 兜底）后彻底不弹。
    kw = {"capture_output": True, "timeout": to, "stdin": subprocess.DEVNULL}
    if os.name == "nt":
        kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        try:
            si = subprocess.STARTUPINFO()
            si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            si.wShowWindow = 0   # SW_HIDE
            kw["startupinfo"] = si
        except Exception:  # noqa: BLE001
            pass
    return kw


def _run_worker(hwnd, to):
    """跑一次 uia_worker 子进程并解析它输出的一行 JSON。"""
    try:
        p = subprocess.run([sys.executable, WORKER, str(int(hwnd))], **_hidden_worker_kwargs(to))
    except subprocess.TimeoutExpired:
        return {"ok": False, "hwnd": int(hwnd), "error": "extract_timeout",
                "message": f"读取这个窗口超时（{int(to)} 秒）：长会话内容较多时首次读取会慢一些，请再点一次「重新读取」",
                "elapsed_ms": int(to * 1000)}
    raw = (p.stdout or b"").decode("utf-8", "replace").strip().splitlines()
    data = None
    for ln in reversed(raw):
        ln = ln.strip()
        if ln.startswith("{"):
            try:
                data = json.loads(ln)
                break
            except Exception:
                continue
    if data is None:
        err = (p.stderr or b"").decode("utf-8", "replace")[-300:]
        data = {"ok": False, "hwnd": int(hwnd), "error": "worker_failed", "message": "读取窗口内容失败：" + (err or "无输出")}
    return data


LOW_BLOCKS = 3          # 少于这么多个文本块 → 视为没读到正文（窗口被挡住 / 辅助功能树还没建好）
ACTIVATE_WAIT_S = 0.9   # 带到前台后等目标窗口把辅助功能树建起来


def extract(hwnd, timeout=None):
    to = float(timeout or WORKER_TIMEOUT)
    t0 = time.time()
    restored = _ensure_not_iconic(hwnd)
    data = _run_worker(hwnd, to)
    data["restored"] = restored
    data["attempts"] = 1
    # v0.37.1：没读到正文（块数极少）且窗口还在 → 把目标窗口带到前台、稍等片刻再读一次
    if data.get("ok") and len(data.get("blocks") or []) < LOW_BLOCKS:
        before = time.time()
        activated = _bring_to_foreground(hwnd)
        time.sleep(ACTIVATE_WAIT_S)
        data2 = _run_worker(hwnd, to)
        data["attempts"] = 2
        data["activated"] = activated
        data["wait_ms"] = int((time.time() - before) * 1000)
        if data2.get("ok") and len(data2.get("blocks") or []) >= len(data.get("blocks") or []):
            data = data2
            data["restored"] = restored
            data["attempts"] = 2
            data["activated"] = activated
            data["wait_ms"] = int((time.time() - before) * 1000)
    data["elapsed_ms"] = int((time.time() - t0) * 1000)
    return data


def activate(hwnd):
    h = int(hwnd)
    try:
        if user32.IsIconic(h):
            user32.ShowWindow(h, SW_RESTORE)
        user32.SetForegroundWindow(h)
        return {"ok": True}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": "activate_failed", "message": str(e)}


def drag_probe(req):
    """拖拽捕捉期间的高频探测：光标位置（物理像素）+ 左键是否仍按下 + 当前顶层窗口（z 序）。"""
    pt = wt.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    down = bool(user32.GetAsyncKeyState(0x01) & 0x8000)
    return {"ok": True, "cursor": [int(pt.x), int(pt.y)], "button_down": down,
            "windows": list_windows(req.get("exclude_pids"), req.get("exclude_hwnds"))}


def extract_qa(req):
    """读取目标窗口并解析成问答对（worker 子进程 + 超时保护）。"""
    hwnd = req.get("hwnd")
    if hwnd is None:
        return {"ok": False, "error": "bad_args", "message": "缺少 hwnd"}
    w = extract(hwnd, req.get("timeout"))
    if not w.get("ok"):
        return w
    try:
        import qa_parse
        parsed = qa_parse.parse_blocks(w.get("blocks") or [])
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "hwnd": int(hwnd), "error": "parse_failed", "message": f"解析问答失败：{type(e).__name__}: {e}"}
    return {"ok": True, "hwnd": int(hwnd), "title": w.get("title") or "", "class": w.get("class") or "",
            "rect": w.get("rect"), "method": parsed["method"], "pairs": parsed["pairs"],
            "blocks": w.get("count") or 0, "elapsed_ms": w.get("elapsed_ms") or 0}


def _handle(req):
    cmd = (req or {}).get("cmd")
    if cmd == "ping":
        return {"ok": True, "pong": True, "pid": os.getpid()}
    if cmd == "list_windows":
        return {"ok": True, "windows": list_windows(req.get("exclude_pids"), req.get("exclude_hwnds"))}
    if cmd == "drag_probe":
        return drag_probe(req)
    if cmd == "extract":
        if "hwnd" not in req:
            return {"ok": False, "error": "bad_args", "message": "缺少 hwnd"}
        return extract(req.get("hwnd"), req.get("timeout"))
    if cmd == "extract_qa":
        return extract_qa(req)
    if cmd == "activate":
        if "hwnd" not in req:
            return {"ok": False, "error": "bad_args", "message": "缺少 hwnd"}
        return activate(req.get("hwnd"))
    if cmd == "detect_files":
        try:
            import qa_files
            return qa_files.detect({"pairs": req.get("pairs") or [], "window": req.get("window") or {}})
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": "detect_failed", "message": f"检测生成文件失败：{type(e).__name__}: {e}"}
    return {"ok": False, "error": "unknown_cmd", "message": f"未知命令：{cmd}"}


def main():
    _init_dpi()
    for stream in (sys.stdin, sys.stdout):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        rid = None
        try:
            req = json.loads(line)
            rid = req.get("id")
            res = _handle(req)
        except Exception as e:  # noqa: BLE001
            res = {"ok": False, "error": "helper_error", "message": f"{type(e).__name__}: {e}"}
        if rid is not None:
            res["id"] = rid
        sys.stdout.write(json.dumps(res, ensure_ascii=False) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
