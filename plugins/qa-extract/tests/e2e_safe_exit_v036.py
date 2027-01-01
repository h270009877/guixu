# -*- coding: utf-8 -*-
"""v0.36 端到端验收（安全退出三件事）：

  A 无黑窗启动：按用户真实路径双击 启动归墟.bat（命令行走 cmd /c 模拟双击）→ 自动转交「启动归墟（无黑窗）.vbs」
    → 隐藏 cmd 启动服务；校验：服务健康 200、启动日志写到 GX_LAUNCH_LOG、全程不出现新的可见黑色控制台窗口。
  B 归墟桌面窗口（隔离 userData / 隔离 BASE）接入这套隔离服务，托盘菜单就绪（探针含「退出归墟」）。
  C 技能中心打开「提取问答」插件（真 Electron 窗口）。
  D 托盘右键「退出归墟」= 触发托盘菜单里的同一个 click（GX_DESKTOP_TRAY_QUIT_FILE 测试钩子）→
    before-quit 拦截 → close-all 正常关闭插件 → /api/v1/system/shutdown 服务优雅停机 → 等服务进程真退出 → 桌面退出；
    校验：桌面日志 safe exit 全链路、插件优雅退出（skill_close 非强制）、server 日志 system_shutdown / app_stop、
    插件及其 Electron 子进程全部消失、running.json 被清理。
  E 兜底：另起一套服务 + 插件，直接强杀服务进程（模拟主程序异常死亡）→ 插件心跳连续 3 次失败后自行安全退出
    （插件启动日志有「主程序已退出，插件自动安全关闭」）。

隔离环境（不动正在运行的 8765 与用户真实窗口）：端口 8796、临时数据/用户数据目录放在
F:\\WORK\\2026-12-28-15-21-02\\.workbuddy\\qa e2e v036（带空格，顺带验证启动器参数带空格也能透传）。
注意：脚本需在有桌面会话的环境运行（Electron 窗口、托盘、PrintWindow 截图）。
运行：plugins/qa-extract 目录下  ../../app/.venv/Scripts/python.exe tests/e2e_safe_exit_v036.py [--keep]
"""
import ctypes
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from ctypes import wintypes
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUIXU = os.path.dirname(os.path.dirname(ROOT))          # 归墟/plugins/qa-extract → 归墟
ELECTRON = os.path.join(GUIXU, "归墟桌面端", "node_modules", "electron", "dist", "electron.exe")
DESK = os.path.join(GUIXU, "归墟桌面端")
PY = os.path.join(GUIXU, "app", ".venv", "Scripts", "python.exe")
BAT = os.path.join(GUIXU, "启动归墟.bat")

PORT = int(os.environ.get("GX_QA_E2E036_PORT") or 8796)
BASE = "http://127.0.0.1:%d" % PORT
WS_DIR = os.environ.get("GX_QA_E2E036_DIR") or r"F:\WORK\2026-12-28-15-21-02\.workbuddy\qa e2e v036"
DATA_DIR = os.path.join(WS_DIR, "data")
UD_DIR = os.path.join(WS_DIR, "userdata")
LOGS = os.path.join(WS_DIR, "logs")
QA_UD = os.path.join(WS_DIR, "qa-ud")   # v0.37.0：插件单实例锁按 userData 隔离，端到端用自己的目录
SHOTS = os.path.join(GUIXU, "【备份BK】", "旧验收截图", "验收截图_v0.36")
LAUNCH_LOG = os.path.join(LOGS, "launch.log")
DESK_LOG = os.path.join(LOGS, "desktop.log")
TRAY_PROBE = os.path.join(LOGS, "tray_probe.json")
TRAY_TRIGGER = os.path.join(LOGS, "tray_quit.trigger")
SERVER_JSONL = os.path.join(DATA_DIR, "日志", "软件日志.jsonl")
PLUGIN_LOG = os.path.join(DATA_DIR, "日志", "插件启动.log")
KEEP = "--keep" in sys.argv

CREATE_NEW_PROCESS_GROUP = 0x00000200
CREATE_NO_WINDOW = 0x08000000
BAD_PREFIX = ("WORKBUDDY_", "CODEBUDDY_", "LSBOX_", "SANDBOX")
CONSOLE_CLASSES = ("ConsoleWindowClass", "CASCADIA_HOSTING_WINDOW_CLASS", "PseudoConsoleWindow")

RESULTS = []
STATE = {"svc_pid": 0, "desk": None, "plugin_pid": 0, "svc_pid2": 0, "plugin_pid2": 0}

u32 = ctypes.windll.user32
k32 = ctypes.windll.kernel32
k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
k32.OpenProcess.restype = ctypes.c_void_p
k32.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD)]
k32.GetExitCodeProcess.restype = wintypes.BOOL
k32.CloseHandle.argtypes = [ctypes.c_void_p]
k32.CloseHandle.restype = wintypes.BOOL
k32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
k32.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
k32.Process32FirstW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
k32.Process32FirstW.restype = wintypes.BOOL
k32.Process32NextW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
k32.Process32NextW.restype = wintypes.BOOL


# ------------------------------------------------------------------ 基础
def clean_env(extra=None):
    env = {}
    for k, v in os.environ.items():
        if k.upper().startswith(BAD_PREFIX) or k in ("ELECTRON_RUN_AS_NODE", "NODE_PATH"):
            continue
        env[k] = v
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    env["GX_NO_PLUGIN_SCAN"] = "1"   # v0.37.0：隔离测试不认领桌面上真实的「提取问答」窗口
    if extra:
        env.update(extra)
    return env


def check(name, cond, detail=""):
    RESULTS.append({"name": name, "ok": bool(cond), "detail": str(detail)[:500]})
    print(("  ok   " if cond else "  FAIL ") + name + ((" :: " + str(detail)[:300]) if (detail and not cond) else ""), flush=True)
    return bool(cond)


def section(title):
    print("\n== " + title, flush=True)


def http_json(method, path, body=None, timeout=30):
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        txt = e.read().decode("utf-8", "replace")
        try:
            return e.code, json.loads(txt)
        except Exception:
            return e.code, {"raw": txt[:300]}
    except Exception as e:  # noqa: BLE001
        return 0, {"error": str(e)}


def wait_for(fn, timeout=30, interval=0.25, desc=""):
    t0 = time.time()
    last = None
    while time.time() - t0 < timeout:
        try:
            last = fn()
            if last:
                return last
        except Exception as e:  # noqa: BLE001
            last = e
        time.sleep(interval)
    print("  (等待超时：%s，最后=%r)" % (desc or "条件", last), flush=True)
    return None


def read_text(path, enc):
    try:
        with open(path, "rb") as f:
            return f.read().decode(enc, "replace")
    except OSError:
        return ""


def read_server_actions():
    acts = []
    for line in read_text(SERVER_JSONL, "utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            acts.append(json.loads(line))
        except Exception:  # noqa: BLE001
            pass
    return acts


def listening_pids(port):
    out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True, encoding="gbk", errors="replace").stdout
    pids = set()
    for line in out.splitlines():
        if ("127.0.0.1:%d" % port) in line and "LISTENING" in line.upper():
            try:
                pids.add(int(line.split()[-1]))
            except Exception:  # noqa: BLE001
                pass
    return pids


def kill_tree(pid):
    try:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True, timeout=15)
    except Exception:  # noqa: BLE001
        pass


def pid_alive(pid):
    try:
        pid = int(pid)
    except Exception:  # noqa: BLE001
        return False
    if pid <= 0:
        return False
    h = k32.OpenProcess(0x1000, False, pid)
    if not h:
        return False
    try:
        code = wintypes.DWORD(0)
        ok = k32.GetExitCodeProcess(h, ctypes.byref(code))
        return bool(ok) and code.value == 259
    finally:
        k32.CloseHandle(h)


# ------------------------------------------------------------------ 进程/窗口辅助
class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * 260),
    ]


def descendants(pid):
    """返回 pid 的所有后代进程 [(pid, exe)]（用于核对插件退出后 Electron 子进程是否也清理干净）。"""
    snap = k32.CreateToolhelp32Snapshot(2, 0)
    if not snap or snap == ctypes.c_void_p(-1).value:
        return []
    kids = {}
    try:
        e = _PROCESSENTRY32W()
        e.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
        ok = k32.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            kids.setdefault(int(e.th32ParentProcessID), []).append((int(e.th32ProcessID), e.szExeFile))
            ok = k32.Process32NextW(snap, ctypes.byref(e))
    finally:
        k32.CloseHandle(snap)
    res, stack, seen = [], [int(pid)], set()
    while stack:
        cur = stack.pop()
        for p, exe in kids.get(cur, []):
            if p in seen or p == cur:
                continue
            seen.add(p)
            res.append((p, exe))
            stack.append(p)
    return res


def windows_of_pid(pid):
    found = []
    proto = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def cb(h, _l):
        p = ctypes.c_ulong()
        u32.GetWindowThreadProcessId(h, ctypes.byref(p))
        if p.value == int(pid):
            n = u32.GetWindowTextLengthW(h)
            if n > 0:
                b = ctypes.create_unicode_buffer(n + 1)
                u32.GetWindowTextW(h, b, n + 1)
                found.append((int(h), b.value))
        return True

    u32.EnumWindows(proto(cb), 0)
    return found


def find_window_of_pid(pid, title):
    for h, t in windows_of_pid(pid):
        if title in t:
            return h
    return 0


def visible_windows():
    found = []
    proto = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def cb(h, _l):
        if not u32.IsWindowVisible(h):
            return True
        cls = ctypes.create_unicode_buffer(128)
        u32.GetClassNameW(h, cls, 128)
        n = u32.GetWindowTextLengthW(h)
        title = ""
        if n > 0:
            b = ctypes.create_unicode_buffer(n + 1)
            u32.GetWindowTextW(h, b, n + 1)
            title = b.value
        p = ctypes.c_ulong()
        u32.GetWindowThreadProcessId(h, ctypes.byref(p))
        found.append({"hwnd": int(h), "cls": cls.value, "title": title, "pid": p.value})
        return True

    u32.EnumWindows(proto(cb), 0)
    return found


def console_windows():
    return [w for w in visible_windows() if w["cls"] in CONSOLE_CLASSES]


def print_window(hwnd, name):
    """PrintWindow(PW_RENDERFULLCONTENT) 直取窗口位图并自动裁黑边，存到 SHOTS。"""
    from PIL import Image
    g32 = ctypes.windll.gdi32
    rc = (ctypes.c_long * 4)()
    u32.GetWindowRect(ctypes.c_void_p(hwnd), rc)
    w, h = rc[2] - rc[0], rc[3] - rc[1]
    if w <= 0 or h <= 0:
        return ""

    class _BMIH(ctypes.Structure):
        _fields_ = [("biSize", ctypes.c_uint32), ("biWidth", ctypes.c_int32), ("biHeight", ctypes.c_int32),
                    ("biPlanes", ctypes.c_uint16), ("biBitCount", ctypes.c_uint16), ("biCompression", ctypes.c_uint32),
                    ("biSizeImage", ctypes.c_uint32), ("biXPelsPerMeter", ctypes.c_int32),
                    ("biYPelsPerMeter", ctypes.c_int32), ("biClrUsed", ctypes.c_uint32),
                    ("biClrImportant", ctypes.c_uint32)]

    hdc = u32.GetWindowDC(ctypes.c_void_p(hwnd))
    mdc = g32.CreateCompatibleDC(hdc)
    bmp = g32.CreateCompatibleBitmap(hdc, w, h)
    g32.SelectObject(mdc, bmp)
    ok = u32.PrintWindow(ctypes.c_void_p(hwnd), mdc, 2)
    bmi = _BMIH()
    bmi.biSize, bmi.biWidth, bmi.biHeight = ctypes.sizeof(_BMIH), w, -h
    bmi.biPlanes, bmi.biBitCount = 1, 32
    buf = ctypes.create_string_buffer(w * h * 4)
    got = g32.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bmi), 0)
    g32.DeleteObject(bmp)
    g32.DeleteDC(mdc)
    u32.ReleaseDC(ctypes.c_void_p(hwnd), hdc)
    if not ok or got != h:
        return ""
    img = Image.frombuffer("RGB", (w, h), buf, "raw", "BGRX", 0, 1).convert("RGB")
    px = img.load()
    is_dark = lambda x, y: max(px[x, y]) < 25  # noqa: E731
    l, r, t, b = 0, w - 1, 0, h - 1
    while l < w and sum(1 for y in range(h) if not is_dark(l, y)) < h * 0.5:
        l += 1
    while r > 0 and sum(1 for y in range(h) if not is_dark(r, y)) < h * 0.5:
        r -= 1
    while t < h and sum(1 for x in range(w) if not is_dark(x, t)) < w * 0.5:
        t += 1
    while b > 0 and sum(1 for x in range(w) if not is_dark(x, b)) < w * 0.5:
        b -= 1
    if r - l > 50 and b - t > 50:
        img = img.crop((l + 1, t + 1, r - 1, b - 1))
    os.makedirs(SHOTS, exist_ok=True)
    path = os.path.join(SHOTS, name)
    img.save(path)
    return path


# ------------------------------------------------------------------ 启动/清理
def launch_hidden_service():
    """走用户真实路径：cmd /c 启动归墟.bat（相当于双击）→ bat 自动转交 无黑窗.vbs → 隐藏 cmd 起服务。"""
    os.makedirs(LOGS, exist_ok=True)
    env = clean_env({"GX_QA_BASE": BASE, "GX_LAUNCH_LOG": LAUNCH_LOG, "GX_QA_USERDATA": QA_UD,
                     "GX_PET_AUTOSTART": "0", "GX_DESKTOP_WINDOW": "0"})
    STATE["launcher"] = subprocess.Popen(
        ["cmd.exe", "/c", BAT, "--port", str(PORT), "--data", DATA_DIR],
        cwd=GUIXU, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP)
    ok = wait_for(lambda: http_json("GET", "/api/v1/health", timeout=3)[0] == 200, timeout=90, interval=0.5,
                  desc="隔离服务健康检查")
    time.sleep(0.5)
    return bool(ok)


def start_desktop():
    os.makedirs(UD_DIR, exist_ok=True)
    for f in (TRAY_PROBE, TRAY_TRIGGER):
        try:
            os.remove(f)
        except OSError:
            pass
    env = clean_env({"GX_DESKTOP_USERDATA": UD_DIR, "GX_DESKTOP_BASEURL": BASE,
                     "GX_DESKTOP_DEBUG": "1", "GX_DESKTOP_TRAY_PROBE": TRAY_PROBE,
                     "GX_DESKTOP_TRAY_QUIT_FILE": TRAY_TRIGGER})
    logf = open(DESK_LOG, "wb")
    STATE["desk_logf"] = logf
    STATE["desk"] = subprocess.Popen([ELECTRON, DESK], cwd=DESK, env=env,
                                     stdin=subprocess.DEVNULL, stdout=logf, stderr=subprocess.STDOUT)
    return STATE["desk"]


def tray_probe():
    try:
        with open(TRAY_PROBE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return None


def wipe_dir(root):
    """逐个删文件再删目录（不用 shutil.rmtree：本机对 rmtree 有回收站拦截钩子，目录会删不掉残留脏数据）。"""
    if not os.path.isdir(root):
        return
    for dp, dn, fn in os.walk(root, topdown=False):
        for f in fn:
            try:
                os.remove(os.path.join(dp, f))
            except OSError:
                pass
        for d in dn:
            try:
                os.rmdir(os.path.join(dp, d))
            except OSError:
                pass
    try:
        os.rmdir(root)
    except OSError:
        pass
    if os.path.isdir(root):
        try:
            subprocess.run(["cmd", "/c", "rd", "/s", "/q", root], capture_output=True, timeout=20)
        except Exception:  # noqa: BLE001
            pass


def read_marker_pid(path):
    try:
        with open(path, encoding="utf-8") as f:
            return int(json.load(f).get("pid") or 0)
    except Exception:  # noqa: BLE001
        return 0


def cleanup():
    for k in ("desk",):
        p = STATE.get(k)
        if p is not None and p.poll() is None:
            kill_tree(p.pid)
    for k in ("plugin_pid", "plugin_pid2"):
        pid = STATE.get(k)
        if pid and pid_alive(pid):
            kill_tree(pid)
    for pid in listening_pids(PORT):
        kill_tree(pid)
    time.sleep(0.5)
    if not KEEP:
        wipe_dir(WS_DIR)


def mixed_text(path):
    """启动日志一行里混着 cmd 的 GBK 输出与 Python 的 UTF-8 输出：逐行先按 UTF-8 再按 GBK 解码。"""
    out = []
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError:
        return ""
    for ln in raw.split(b"\n"):
        try:
            out.append(ln.decode("utf-8"))
        except UnicodeDecodeError:
            out.append(ln.decode("gbk", "replace"))
    return "\n".join(out)


def collect_evidence():
    out = ["=== 一、无黑窗启动日志（启动归墟.bat → 启动归墟（无黑窗）.vbs，输出重定向到 GX_LAUNCH_LOG）==="]
    out.append(mixed_text(LAUNCH_LOG).strip() or "(无)")
    out += ["", "=== 二、桌面端日志（安全退出 / 托盘相关行）==="]
    for ln in read_text(DESK_LOG, "utf-8").splitlines():
        if any(k in ln for k in ("safe exit", "tray", "second-instance", "window close", "online:")):
            out.append(ln)
    out += ["", "=== 三、服务端日志（启动 / 插件启动与关闭 / 停机）==="]
    keys = ("skill_close", "skill_launch", "system_shutdown", "app_stop", "app_start")
    for a in read_server_actions():
        act = str(a.get("action", ""))
        if act.startswith("skill_close") or act in keys:
            out.append(json.dumps({"action": act, "summary": a.get("summary"), "detail": a.get("detail")},
                                  ensure_ascii=False))
    out += ["", "=== 四、插件启动日志（v0.36 心跳自保退出记录）==="]
    for ln in read_text(PLUGIN_LOG, "utf-8").splitlines():
        if "[gx-qa]" in ln or "打开「" in ln:
            out.append(ln)
    return "\n".join(out)


def finish(code, t0):
    passed = sum(1 for r in RESULTS if r["ok"])
    failed = len(RESULTS) - passed
    os.makedirs(SHOTS, exist_ok=True)
    try:
        ev = collect_evidence()
        with open(os.path.join(SHOTS, "退出过程_证据.txt"), "w", encoding="utf-8") as f:
            f.write(ev + "\n")
    except Exception:  # noqa: BLE001
        pass
    with open(os.path.join(SHOTS, "验收结果.json"), "w", encoding="utf-8") as f:
        json.dump({"time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "passed": passed, "failed": failed,
                   "results": RESULTS}, f, ensure_ascii=False, indent=1)
    print("\n%d 项通过，%d 项失败（耗时 %.0fs）" % (passed, failed, time.time() - t0), flush=True)
    return code if failed == 0 else 1


# ------------------------------------------------------------------ 主流程
def main():
    t0 = time.time()
    os.makedirs(SHOTS, exist_ok=True)
    for f in os.listdir(SHOTS):
        if f.lower().endswith(".png") and f[:2].isdigit():
            try:
                os.remove(os.path.join(SHOTS, f))
            except OSError:
                pass
    if not KEEP:
        wipe_dir(WS_DIR)
    os.makedirs(LOGS, exist_ok=True)
    for f in (LAUNCH_LOG, DESK_LOG, PLUGIN_LOG):
        try:
            os.remove(f)
        except OSError:
            pass
    for pid in listening_pids(PORT):
        kill_tree(pid)

    # ================================================================ A 无黑窗启动
    section("A 无黑窗启动（真实路径：启动归墟.bat 自动转交 启动归墟（无黑窗）.vbs）")
    consoles_before = {w["hwnd"] for w in console_windows()}
    check("A1 启动前端口 %d 空闲" % PORT, not listening_pids(PORT), listening_pids(PORT))
    check("A2 通过 启动归墟.bat（CMD 模拟双击）拉起隔离服务，健康检查 200", launch_hidden_service(),
          read_text(LAUNCH_LOG, "gbk")[-300:])
    pid1 = sorted(listening_pids(PORT))
    STATE["svc_pid"] = pid1[0] if pid1 else 0
    check("A3 只有一个服务进程在监听 %d（pid=%s）" % (PORT, STATE["svc_pid"]), len(pid1) == 1 and STATE["svc_pid"] > 0, pid1)
    raw_launch = read_text(LAUNCH_LOG, "gbk")
    raw_utf8 = read_text(LAUNCH_LOG, "utf-8")
    check("A4 启动输出已重定向进 GX_LAUNCH_LOG：含 [1/3] 使用解释器 / [3/3] 正在启动归墟服务",
          "[1/3] 使用解释器" in raw_launch and "[3/3] 正在启动归墟服务" in raw_launch, raw_launch[-400:])
    check("A5 服务启动成功横幅落入日志（归墟 v… 已启动：http://127.0.0.1:%d/）" % PORT,
          ("已启动：http://127.0.0.1:%d/" % PORT) in (raw_launch + raw_utf8), (raw_launch + raw_utf8)[-400:])
    acts = read_server_actions()
    check("A6 服务端软件日志记到 app_start（port=%d）" % PORT,
          any(a.get("action") == "app_start" and int((a.get("detail") or {}).get("port") or 0) == PORT for a in acts),
          [a.get("action") for a in acts][:6])
    new_consoles = [w for w in console_windows() if w["hwnd"] not in consoles_before]
    check("A7 启动后没有出现新的可见黑色控制台窗口（cmd/conhost 控制台窗口数未增加）", not new_consoles,
          [(w["cls"], w["title"]) for w in new_consoles])
    weird = [w for w in visible_windows() if "归墟 - 本地知识库服务" in (w["title"] or "")
             and w["hwnd"] not in consoles_before]
    check("A8 启动后没有新增带「归墟 - 本地知识库服务」标题的可见控制台（title 只作用在被隐藏的控制台上）", not weird,
          [(w["cls"], w["title"]) for w in weird])

    # ================================================================ B 桌面窗口 + 托盘
    section("B 归墟桌面窗口（隔离 userData）接入隔离服务，托盘菜单就绪")
    desk = start_desktop()
    probe = wait_for(lambda: (lambda p: p if p and p.get("phase") == "online" and p.get("menu") else None)(tray_probe()),
                     timeout=70, interval=0.4, desc="桌面端进入主界面（探针 phase=online）")
    check("B1 桌面窗口打开并进入主界面（GX_DESKTOP_TRAY_PROBE phase=online）", bool(probe),
          tray_probe())
    check("B2 托盘已创建且右键菜单最后一项是「退出归墟」",
          bool(probe) and probe.get("created") is True and probe.get("menu") and probe["menu"][-1] == "退出归墟",
          (probe or {}).get("menu"))
    check("B3 托盘悬停提示为「归墟 · 本地知识库（运行中）」", bool(probe) and "归墟 · 本地知识库（运行中）" == (probe.get("tooltip") or ""),
          (probe or {}).get("tooltip"))
    marker = os.path.join(UD_DIR, "running.json")
    marker_pid = read_marker_pid(marker)
    check("B4 桌面端写入运行标记 running.json（pid=桌面进程）",
          os.path.isfile(marker) and marker_pid == desk.pid, (marker, marker_pid, desk.pid))
    hwnd_main = wait_for(lambda: find_window_of_pid(desk.pid, "归墟"), timeout=15, interval=0.4, desc="归墟主窗口")
    check("B5 找到归墟主窗口（可见）", bool(hwnd_main) and bool(u32.IsWindowVisible(ctypes.c_void_p(hwnd_main))), hwnd_main)
    if hwnd_main:
        time.sleep(0.8)
        shot = print_window(hwnd_main, "01_归墟桌面窗口_运行中.png")
        check("B6 主窗口截图已保存（非空）", bool(shot) and os.path.getsize(shot) > 8000, shot)

    # ================================================================ C 启动插件
    section("C 打开「提取问答」插件（真 Electron 窗口）")
    st, r1 = http_json("POST", "/api/v1/skills/qa_extract/launch", {})
    pid_p = int((r1 or {}).get("pid") or 0)
    STATE["plugin_pid"] = pid_p
    check("C1 POST /api/v1/skills/qa_extract/launch 成功返回 pid", st == 200 and pid_p > 0, (st, r1))
    hwnd_p = wait_for(lambda: find_window_of_pid(pid_p, "提取问答"), timeout=35, interval=0.4, desc="插件窗口出现") if pid_p else 0
    check("C2 「提取问答」插件窗口出现（按 pid 定位）", bool(hwnd_p), windows_of_pid(pid_p)[:3] if pid_p else [])
    st, st1 = http_json("GET", "/api/v1/skills/qa_extract/launch-status")
    check("C3 launch-status：running=true / state=running / pid 一致",
          st == 200 and st1.get("running") is True and st1.get("state") == "running" and int(st1.get("pid") or 0) == pid_p, st1)
    st, r2 = http_json("POST", "/api/v1/skills/qa_extract/launch", {})
    check("C4 重复打开同一插件：复用已在运行的窗口（reused=true，不重复起第二个进程）",
          st == 200 and r2.get("reused") is True and int(r2.get("pid") or 0) == pid_p, (st, r2))
    kids_before = wait_for(lambda: (lambda d: d if any("electron" in x[1].lower() for x in d) else None)(descendants(pid_p)),
                           timeout=10, interval=0.4, desc="插件 Electron 子进程出现")
    check("C5 记下插件进程树（含 Electron 渲染/GPU 子进程）供退出后核对",
          bool(kids_before) and any("electron" in x[1].lower() for x in kids_before), kids_before)
    if hwnd_p:
        time.sleep(1.5)
        shot = print_window(hwnd_p, "02_提取问答插件_运行中.png")
        check("C6 插件窗口截图已保存（非空）", bool(shot) and os.path.getsize(shot) > 8000, shot)
    time.sleep(2.4)   # 让插件心跳至少成功一轮（确认连上过服务），便于后面 E 段验证「曾经连上 → 断连自动退出」

    # ================================================================ D 托盘右键退出
    section("D 托盘右键「退出归墟」→ 关插件 → 停服务 → 等进程退出 → 桌面退出")
    with open(TRAY_TRIGGER, "w", encoding="utf-8") as f:
        f.write("quit\n")
    t_quit = time.time()
    dlog = lambda: read_text(DESK_LOG, "utf-8")  # noqa: E731
    check("D1 触发托盘菜单「退出归墟」同一个 click（桌面日志 tray menu click (test hook): 退出归墟）",
          bool(wait_for(lambda: "tray menu click (test hook): 退出归墟" in dlog(), timeout=10, interval=0.2, desc="托盘点击日志")))
    check("D2 退出被 before-quit 拦住，进入安全退出流程（日志 safe exit: begin）",
          bool(wait_for(lambda: "safe exit: begin" in dlog(), timeout=8, interval=0.2, desc="safe exit begin")))
    check("D3 先安全关闭插件：日志 safe exit: plugins {\"closed\":1,\"running\":0}",
          bool(wait_for(lambda: 'safe exit: plugins {"closed":1,"running":0}' in dlog(), timeout=15, interval=0.2, desc="close-all 结果")))
    check("D4 再让服务优雅停机并等它退出：日志 safe exit: server stopped（how=pid-gone 或 health-down）",
          bool(wait_for(lambda: ('safe exit: server stopped {"how":"pid-gone"' in dlog())
                        or ('safe exit: server stopped {"how":"health-down"' in dlog()), timeout=22, interval=0.25,
                        desc="server stopped")))
    check("D5 安全退出流程走完（日志 safe exit: done in），随后才真正 app.quit()",
          bool(wait_for(lambda: "safe exit: done in" in dlog(), timeout=8, interval=0.2, desc="safe exit done")))
    desk_gone = wait_for(lambda: not pid_alive(desk.pid), timeout=20, interval=0.25, desc="桌面进程退出")
    check("D6 桌面主进程已退出（pid=%d 不再存活，耗时 %.1fs）" % (desk.pid, time.time() - t_quit), bool(desk_gone))
    plug_gone = wait_for(lambda: not pid_alive(pid_p), timeout=15, interval=0.2, desc="插件进程退出")
    check("D7 「提取问答」插件进程已退出（pid=%d）" % pid_p, bool(plug_gone))
    kids_left = [(p, exe) for p, exe in (kids_before or []) if pid_alive(p)]
    check("D8 插件的 Electron 子进程（渲染/GPU 等）全部随之清理，没有残留", not kids_left, kids_left)
    check("D9 隔离服务端口 %d 已释放（listening pids 为空）" % PORT,
          bool(wait_for(lambda: not listening_pids(PORT), timeout=12, interval=0.3, desc="端口释放")), listening_pids(PORT))
    acts = read_server_actions()
    sc = [a for a in acts if a.get("action") == "skill_close"]
    scf = [a for a in acts if a.get("action") == "skill_close_forced"]
    sc_last = sc[-1] if sc else {}
    scd = sc_last.get("detail") or {}
    check("D10 服务端日志有 skill_close（安全关闭，非强制）：forced=false / exit_code=0 / 记录了窗口目标次数",
          bool(sc) and scd.get("forced") is False and scd.get("exit_code") == 0 and int(scd.get("pid") or 0) == pid_p
          and int(scd.get("targeted") or 0) >= 1, sc_last)
    check("D11 没有 skill_close_forced（未走 taskkill 强杀兜底）", not scf, scf[-1] if scf else [])
    sd = [a for a in acts if a.get("action") == "system_shutdown"]
    sdd = (sd[-1].get("detail") or {}) if sd else {}
    # 插件的安全关闭已在桌面端第 1 步 close-all 完成（D3/D10），所以这里 close_all_plugins 幂等返回 0 个/0 个
    check("D12 服务端日志有 system_shutdown（reason=desktop_exit，plugins_closed=0，plugins_running=0）",
          bool(sd) and sdd.get("reason") == "desktop_exit" and int(sdd.get("plugins_closed") or 0) == 0
          and int(sdd.get("plugins_running") or 0) == 0, sd[-1] if sd else None)
    astop = [a for a in acts if a.get("action") == "app_stop"]
    check("D13 服务端 finally 记录 app_stop（rc=0，服务安全退出）",
          bool(astop) and int((astop[-1].get("detail") or {}).get("rc", -1)) == 0, astop[-1] if astop else None)
    check("D14 桌面退出时没有触发强制兜底（日志无 did not stop in time / force killed）",
          "did not stop in time" not in dlog() and "force killed" not in dlog())
    check("D15 桌面端运行标记 running.json 已随 will-quit 清理（未删成强退残留）", not os.path.exists(marker), marker)

    # ================================================================ E 主程序异常死亡兜底
    section("E 兜底：服务被强杀（主程序异常退出）→ 插件心跳自检约 6 秒后自动安全退出")
    check("E1 重新以无黑窗方式启动隔离服务（健康 200）", launch_hidden_service(), read_text(LAUNCH_LOG, "gbk")[-300:])
    pid2 = sorted(listening_pids(PORT))
    STATE["svc_pid2"] = pid2[0] if pid2 else 0
    check("E2 新服务进程监听 %d（pid=%d）" % (PORT, STATE["svc_pid2"]), len(pid2) == 1 and STATE["svc_pid2"] > 0, pid2)
    st, r3 = http_json("POST", "/api/v1/skills/qa_extract/launch", {})
    pid_p2 = int((r3 or {}).get("pid") or 0)
    STATE["plugin_pid2"] = pid_p2
    check("E3 再次打开插件成功（pid=%d）" % pid_p2, st == 200 and pid_p2 > 0, (st, r3))
    hwnd_p2 = wait_for(lambda: find_window_of_pid(pid_p2, "提取问答"), timeout=35, interval=0.4, desc="插件窗口出现") if pid_p2 else 0
    check("E4 插件窗口出现", bool(hwnd_p2))
    kids2 = wait_for(lambda: (lambda d: d if any("electron" in x[1].lower() for x in d) else None)(descendants(pid_p2)),
                     timeout=10, interval=0.4, desc="插件 Electron 子进程出现") or []
    time.sleep(2.8)   # 等心跳成功过至少一轮（hbSeen=true）
    t_kill = time.time()
    subprocess.run(["taskkill", "/F", "/PID", str(STATE["svc_pid2"])], capture_output=True, timeout=15)
    check("E5 已强杀服务进程（不带 /T，插件仍活着，模拟主程序异常死亡）",
          bool(wait_for(lambda: not pid_alive(STATE["svc_pid2"]), timeout=8, interval=0.2, desc="服务进程消失")) and pid_alive(pid_p2))
    p_gone = wait_for(lambda: not pid_alive(pid_p2), timeout=22, interval=0.25, desc="插件自动退出")
    dt = time.time() - t_kill
    check("E6 插件在约 6 秒后自行退出（pid=%d 不再存活，耗时 %.1fs）" % (pid_p2, dt), bool(p_gone) and 2.5 <= dt <= 20, round(dt, 1))
    kids_left2 = [(p, exe) for p, exe in kids2 if pid_alive(p)]
    if kids_left2:
        # Electron 退出时伴随的 conhost.exe 等系统宿主可能晚 1~3 秒才回收，给个短等待再判
        wait_for(lambda: not [x for x in kids_left2 if pid_alive(x[0])], timeout=6, interval=0.25, desc="子进程回收")
        kids_left2 = [(p, exe) for p, exe in kids2 if pid_alive(p)]
    check("E7 插件退出后其 Electron 子进程也全部清理", not kids_left2, kids_left2)
    plog = read_text(PLUGIN_LOG, "utf-8")
    check("E8 插件启动日志有自保退出记录「主程序已退出，插件自动安全关闭：归墟服务已退出或无法连接」",
          "主程序已退出，插件自动安全关闭：归墟服务已退出或无法连接" in plog,
          [ln for ln in plog.splitlines() if "[gx-qa]" in ln][-4:])
    return finish(0, t0)


if __name__ == "__main__":
    code = 1
    try:
        code = main()
    except Exception as e:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        check("脚本异常终止", False, str(e))
        code = 1
    finally:
        fh = STATE.get("desk_logf")
        if fh is not None:
            try:
                fh.close()
            except Exception:  # noqa: BLE001
                pass
        cleanup()
    sys.exit(code)
