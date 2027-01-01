# -*- coding: utf-8 -*-
"""v0.35 端到端验收：正文工具栏「提取问答」入口 + 打开插件窗口（v0.40.0 起不隐藏主界面）+ 提取完成（插件关闭）后刷新主界面。

注（v0.40.0）：用户要求「启动提取问答，不用隐藏主程序」——本脚本 C/D 段断言由「主窗口隐藏 / 自动返回」
改为「主窗口始终保持显示、页面 visibilityState=visible，关闭插件窗口后提示并刷新列表与当前条目」。

用隔离环境（不动正在运行的 8765 服务与用户的归墟桌面窗口）：
  - 服务：app/server/main.py --port 8785 --data <临时数据目录>（自动种子示例库/条目）
  - 桌面端：归墟桌面端 Electron，GX_DESKTOP_BASEURL=http://127.0.0.1:8785、独立 GX_DESKTOP_USERDATA、CDP 9335
  - 真插件：POST /api/v1/skills/qa_extract/launch 拉起 plugins/qa-extract 的 Electron 窗口

断言（4 段）：
  A 隔离服务 + 桌面窗口 + 打开条目正文页签（正文编辑器挂载）
  B 工具栏入口：按钮在「＋ 插入」之后、文案「提取问答」、带强调圆点样式
  C 点击后：未保存正文先自动保存 → 插件窗口真的出现 → 归墟主窗口保持显示（IsWindowVisible=true / visibilityState=visible，v0.40.0）
  D 关闭插件窗口：服务端 running=false → toast 提示、列表/条目已刷新、主窗口始终可见、正文仍含自动保存内容

截图存 <归墟>/【备份BK】/旧验收截图/验收截图_v0.35/，结果写 验收结果.json。
运行：plugins/qa-extract 目录下  ../../app/.venv/Scripts/python.exe tests/e2e_v035.py [--keep]
"""
import base64
import ctypes
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUIXU = os.path.dirname(os.path.dirname(ROOT))  # 归墟/plugins/qa-extract → 归墟
ELECTRON = os.path.join(GUIXU, "归墟桌面端", "node_modules", "electron", "dist", "electron.exe")
DESK = os.path.join(GUIXU, "归墟桌面端")
PY = os.path.join(GUIXU, "app", ".venv", "Scripts", "python.exe")
PORT = int(os.environ.get("GX_QA_E2E035_PORT") or 8785)
BASE = "http://127.0.0.1:%d" % PORT
CDP_PORT = int(os.environ.get("GX_QA_E2E035_CDP") or 9335)
WS_DIR = os.environ.get("GX_QA_E2E035_DIR") or r"F:\WORK\2026-12-28-15-21-02\.workbuddy\qa_plugin_e2e_v035"
DATA_DIR = os.path.join(WS_DIR, "data")
UD_DIR = os.path.join(WS_DIR, "userdata")
LOGS = os.path.join(WS_DIR, "logs")
QA_UD = os.path.join(WS_DIR, "qa-ud")   # v0.37.0：插件单实例锁按 userData 隔离，端到端用自己的目录
SHOTS = os.path.join(GUIXU, "【备份BK】", "旧验收截图", "验收截图_v0.35")
KEEP = "--keep" in sys.argv
MARKER = "E2E-v035 自动保存标记"

DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200
CREATE_NO_WINDOW = 0x08000000
BAD_PREFIX = ("WORKBUDDY_", "CODEBUDDY_", "LSBOX_", "SANDBOX")

RESULTS = []
STATE = {"svc": None, "desk": None, "item_id": "", "item_ver0": 0, "main_hwnd": 0, "plugin_pid": 0}

u32 = ctypes.windll.user32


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


def listening_pids(port):
    out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True, encoding="gbk", errors="replace").stdout
    pids = set()
    for line in out.splitlines():
        if ("127.0.0.1:%d" % port) in line and "LISTENING" in line.upper():
            pids.add(int(line.split()[-1]))
    return pids


def kill_tree(pid):
    subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True)


# ------------------------------------------------------------------ 窗口辅助
def windows_of_pid(pid):
    """返回该进程的顶层可见/隐藏窗口 [(hwnd, title)]。"""
    found = []
    proto = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def cb(h, _l):
        p = ctypes.c_ulong()
        u32.GetWindowThreadProcessId(h, ctypes.byref(p))
        if p.value == pid:
            n = u32.GetWindowTextLengthW(h)
            if n > 0:
                b = ctypes.create_unicode_buffer(n + 1)
                u32.GetWindowTextW(h, b, n + 1)
                found.append((int(h), b.value))
        return True

    u32.EnumWindows(proto(cb), 0)
    return found


def find_main_hwnd(pid, title="归墟"):
    for h, t in windows_of_pid(pid):
        if title in t:
            return h
    return 0


def find_window_of_pid(pid, title):
    for h, t in windows_of_pid(pid):
        if title in t:
            return h
    return 0


def is_visible(hwnd):
    return bool(u32.IsWindowVisible(ctypes.c_void_p(hwnd)))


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


# ------------------------------------------------------------------ CDP
class CDP:
    def __init__(self, ws_url):
        from websockets.sync.client import connect
        self.ws = connect(ws_url, max_size=None, open_timeout=15, legacy=True)
        self.seq = 0

    def send(self, method, params=None, timeout=40):
        self.seq += 1
        mid = self.seq
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        t0 = time.time()
        while time.time() - t0 < timeout:
            msg = json.loads(self.ws.recv(timeout=max(0.5, timeout - (time.time() - t0))))
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError("%s 失败：%s" % (method, msg["error"]))
                return msg.get("result") or {}
        raise TimeoutError("CDP 超时：" + method)

    def eval(self, expr):
        r = self.send("Runtime.evaluate", {"expression": expr, "awaitPromise": True, "returnByValue": True})
        if r.get("exceptionDetails"):
            raise RuntimeError("JS 异常：" + json.dumps(r["exceptionDetails"], ensure_ascii=False)[:600])
        return (r.get("result") or {}).get("value")

    def shot(self, name):
        r = self.send("Page.captureScreenshot", {"format": "png"})
        os.makedirs(SHOTS, exist_ok=True)
        path = os.path.join(SHOTS, name)
        with open(path, "wb") as f:
            f.write(base64.b64decode(r["data"]))
        return path


def cdp_targets():
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d/json/list" % CDP_PORT, timeout=3) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:
        return []


def launch_status():
    st, d = http_json("GET", "/api/v1/skills/qa_extract/launch-status", timeout=5)
    return d if st == 200 else {}


# ------------------------------------------------------------------ 启动/清理
def start_service():
    os.makedirs(LOGS, exist_ok=True)
    logf = open(os.path.join(LOGS, "service.log"), "ab")
    STATE["svc"] = subprocess.Popen(
        [PY, os.path.join("app", "server", "main.py"), "--port", str(PORT), "--data", DATA_DIR],
        cwd=GUIXU, env=clean_env({"GX_QA_USERDATA": QA_UD}), stdin=subprocess.DEVNULL, stdout=logf, stderr=subprocess.STDOUT,
        creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW)
    ok = wait_for(lambda: http_json("GET", "/api/v1/health", timeout=3)[0] == 200, timeout=90, interval=0.5, desc="隔离服务健康检查")
    time.sleep(0.5)
    return bool(ok)


def start_desktop():
    os.makedirs(UD_DIR, exist_ok=True)
    env = clean_env({"GX_DESKTOP_USERDATA": UD_DIR, "GX_DESKTOP_BASEURL": BASE})
    logf = open(os.path.join(LOGS, "desktop.log"), "ab")
    STATE["desk"] = subprocess.Popen([ELECTRON, "--remote-debugging-port=%d" % CDP_PORT, DESK], cwd=DESK, env=env,
                                     stdin=subprocess.DEVNULL, stdout=logf, stderr=subprocess.STDOUT)
    tgt = wait_for(lambda: next((t for t in cdp_targets() if t.get("type") == "page" and (t.get("url") or "").startswith(BASE)), None),
                   timeout=60, interval=0.5, desc="桌面端页面出现")
    return tgt


def cleanup():
    for k in ("desk",):
        p = STATE.get(k)
        if p is not None and p.poll() is None:
            kill_tree(p.pid)
    plugin_pid = STATE.get("plugin_pid")
    if plugin_pid:
        kill_tree(plugin_pid)
    p = STATE.get("svc")
    if p is not None and p.poll() is None:
        kill_tree(p.pid)
    for pid in listening_pids(PORT):
        try:
            kill_tree(pid)
        except Exception:
            pass
    time.sleep(0.6)
    if not KEEP:
        shutil.rmtree(WS_DIR, ignore_errors=True)


def finish(code, t0):
    passed = sum(1 for r in RESULTS if r["ok"])
    failed = len(RESULTS) - passed
    os.makedirs(SHOTS, exist_ok=True)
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
        if f.lower().endswith(".png"):
            try:
                os.remove(os.path.join(SHOTS, f))
            except OSError:
                pass
    if not KEEP:
        shutil.rmtree(WS_DIR, ignore_errors=True)
    os.makedirs(WS_DIR, exist_ok=True)
    for pid in listening_pids(PORT):
        kill_tree(pid)

    section("A 隔离服务 + 桌面窗口 + 打开条目正文页签")
    check("A1 隔离服务（%d）启动成功" % PORT, start_service())
    st, libs = http_json("GET", "/api/v1/libraries")
    cur_lib = (libs or {}).get("current_library_id") or ""
    check("A2 取得当前知识库", st == 200 and bool(cur_lib), (st, cur_lib))
    st, items_d = http_json("GET", "/api/v1/items?library_id=" + urllib.request.quote(cur_lib))
    items = (items_d or {}).get("items") or []
    pick = next((it for it in items if not it.get("locked")), None)
    if not pick:
        st2, made = http_json("POST", "/api/v1/items", {"title": "E2E-v035 提取问答入口测试", "type": "note",
                                                        "category": "未分类", "body": "初始正文\n"})
        pick = (made or {}).get("item") or {}
    STATE["item_id"] = pick.get("id") or ""
    check("A3 选定可编辑条目", bool(STATE["item_id"]), pick.get("title"))
    st, det = http_json("GET", "/api/v1/items/" + urllib.request.quote(STATE["item_id"]))
    STATE["item_ver0"] = int(((det or {}).get("item") or {}).get("version") or 0)

    tgt = start_desktop()
    check("A4 归墟桌面窗口（隔离 userData）打开并进入主界面", bool(tgt), BASE)
    if not tgt:
        return finish(1, t0)
    main_pid = STATE["desk"].pid
    cdp = CDP(tgt["webSocketDebuggerUrl"])
    cdp.send("Page.enable")
    cdp.send("Runtime.enable")
    ready = wait_for(lambda: cdp.eval("document.readyState==='complete' && !!document.getElementById('btnAll') && !!document.getElementById('btnSkills')"),
                     timeout=40, desc="主界面按钮就绪")
    check("A5 主界面加载完成", bool(ready))
    STATE["main_hwnd"] = find_main_hwnd(main_pid)
    check("A6 找到主窗口句柄且可见（标题含「归墟」）", bool(STATE["main_hwnd"]) and is_visible(STATE["main_hwnd"]),
          (STATE["main_hwnd"], windows_of_pid(main_pid)[:3]))

    cdp.eval("document.getElementById('btnAll').click()")
    wait_for(lambda: cdp.eval("document.querySelectorAll('.list-row').length") > 0, timeout=15, desc="条目列表渲染")
    opened = cdp.eval("(function(){var b=document.querySelector('.list-row .list-item[data-id=\"%s\"]') || document.querySelector('.list-row .list-item');"
                      "if(!b) return ''; b.click(); return b.getAttribute('data-id')||'1';})()" % STATE["item_id"])
    check("A7 打开条目", bool(opened), opened)
    wait_for(lambda: cdp.eval("!!document.querySelector('#detailTabs .dtab[data-tab=\"body\"]')"), timeout=15, desc="详情页签出现")
    cdp.eval("document.querySelector('#detailTabs .dtab[data-tab=\"body\"]').click()")
    has_bar = wait_for(lambda: cdp.eval("!!document.getElementById('beQaExtract') && !!document.getElementById('beAddDd') && !!document.getElementById('mdArticle')"),
                       timeout=15, desc="正文工具栏出现")
    check("A8 正文编辑器就绪（含「＋ 插入」与「提取问答」）", bool(has_bar))

    section("B 工具栏入口（＋ 插入后面）")
    info = cdp.eval("""(function(){
      var a=document.getElementById('beAddDd'), b=document.getElementById('beQaExtract');
      if(!a||!b) return null;
      var r=b.getBoundingClientRect(), ra=a.getBoundingClientRect();
      return {next:a.nextElementSibling===b, text:b.textContent.trim(), cls:b.className,
              title:b.getAttribute('title')||'', dot:!!b.querySelector('.be-qa-dot'),
              x:Math.round(r.left), y:Math.round(r.top), w:Math.round(r.width), ax:Math.round(ra.right),
              inToolbar: !!b.closest('.body-tb'), disabled: !!b.disabled};
    })()""")
    check("B1 「提取问答」按钮存在且未被禁用", bool(info) and not info["disabled"], info)
    check("B2 按钮紧跟在「＋ 插入」之后（DOM 相邻 + 视觉在右侧）", bool(info) and info["next"] is True and info["x"] >= info["ax"] - 2, info)
    check("B3 文案为「提取问答」并带强调圆点", bool(info) and info["text"] == "提取问答" and info["dot"] is True, info)
    check("B4 title 说明插件与「不隐藏 / 关闭后刷新」行为", bool(info) and "提取问答" in info["title"] and "不隐藏" in info["title"] and "刷新" in info["title"], info["title"] if info else "")
    css = open(os.path.join(GUIXU, "app", "web", "app.css"), encoding="utf-8").read()
    check("B5 app.css 有 .body-tb .tb-btn.be-qa 样式（含圆点）", ".body-tb .tb-btn.be-qa" in css and ".be-qa-dot" in css)
    js = open(os.path.join(GUIXU, "app", "web", "body-edit.js"), encoding="utf-8").read()
    check("B6 body-edit.js 含入口标记与导出，且不再隐藏主界面（无 hideForExtract 调用）",
          "beQaExtract" in js and "hideForExtract" not in js and "qa: { start: qaExtractStart" in js)

    section("B' v0.40.0：启动提取问答不隐藏主界面（静态契约）")
    check("B'1 body-edit.js 不再有 qaAwaiting / 隐藏失败提示，改为启动后提示主界面不会隐藏",
          "qaAwaiting" not in js and "隐藏主界面失败" not in js and "主界面不会隐藏" in js and "No handler registered" not in js)
    app_js = open(os.path.join(GUIXU, "app", "web", "app.js"), encoding="utf-8").read()
    check("B'2 app.js 完成提示改为「已刷新列表与当前正文」（不再说已返回主界面）",
          "提取问答已完成，已刷新列表与当前正文" in app_js and "已返回归墟主界面" not in app_js)
    desk_js = open(os.path.join(DESK, "main.js"), encoding="utf-8").read()
    pre_js = open(os.path.join(DESK, "preload.js"), encoding="utf-8").read()
    check("B7 桌面端已接入 gx:hide-for-extract / gx:extract-done",
          "gx:hide-for-extract" in desk_js and "gx:extract-done" in desk_js and "hideForExtract" in pre_js and "onExtractDone" in pre_js)
    cdp.shot("01_正文工具栏_提取问答入口.png")

    section("C 点击后：自动保存 → 插件窗口打开 → 主界面保持显示（v0.40.0 不隐藏）")
    # 先在正文里制造未保存修改
    dirty = cdp.eval("""(function(){
      var a=document.getElementById('mdArticle'); if(!a) return null;
      a.focus();
      var p=document.createElement('p'); p.textContent=%s; a.appendChild(p);
      try{ a.dispatchEvent(new InputEvent('input',{bubbles:true,inputType:'insertText',data:'x'})); }catch(e){ a.dispatchEvent(new Event('input',{bubbles:true})); }
      var st=document.getElementById('beState');
      return {state: st?st.textContent.trim():'', dirty: !!(window.BodyEdit && BodyEdit.isDirty())};
    })()""" % json.dumps(MARKER, ensure_ascii=False))
    check("C1 制造未保存正文（状态变「未保存」）", bool(dirty) and dirty["dirty"], dirty)
    cdp.eval("""(function(){ window.__gxFetch=[]; if(!window.__gxFetched){ window.__gxFetched=1; var f=window.fetch;
      window.fetch=function(u,o){ try{ window.__gxFetch.push(String(u)); }catch(e){} return f.apply(this,arguments); }; } return 1; })()""")
    cdp.eval("document.getElementById('beQaExtract').click()")

    st_l = wait_for(lambda: (lambda d: d if d.get("running") is True and d.get("pid") else None)(launch_status()), timeout=25, interval=0.3, desc="插件进入 running")
    check("C2 点击后插件真实启动（launch-status running=true，有 pid）", bool(st_l), st_l)
    plugin_pid = int((st_l or {}).get("pid") or 0)
    STATE["plugin_pid"] = plugin_pid
    check("C3 launch-status 记录 pid 与服务端状态一致", bool(plugin_pid) and (st_l or {}).get("state") == "running", st_l)

    ph = wait_for(lambda: find_window_of_pid(plugin_pid, "提取问答"), timeout=30, interval=0.4, desc="插件窗口出现") if plugin_pid else None
    check("C4 「提取问答」插件窗口出现（按 pid 定位，同标题也不混淆）", bool(ph), ph)
    # v0.40.0：不再隐藏主界面 —— 等 2.5 秒（旧行为在这段时间内早该把主窗口藏起来），确认主窗口一直可见
    time.sleep(2.5)
    still_vis = bool(STATE["main_hwnd"]) and is_visible(STATE["main_hwnd"])
    check("C5 主界面保持显示（IsWindowVisible=true，未隐藏）", still_vis, "hwnd=%s visible=%s" % (STATE["main_hwnd"], still_vis))
    vis_state = cdp.eval("document.visibilityState")
    check("C6 主界面页面 visibilityState=visible（未隐藏）", vis_state == "visible", vis_state)

    # 自动保存：服务端条目正文应已包含标记（启动插件前 BodyEdit.save 已 PATCH）
    saved = wait_for(lambda: MARKER in (((http_json("GET", "/api/v1/items/" + urllib.request.quote(STATE["item_id"]))[1] or {}).get("item") or {}).get("body") or ""),
                     timeout=8, interval=0.4, desc="正文已保存")
    det2 = http_json("GET", "/api/v1/items/" + urllib.request.quote(STATE["item_id"]))[1] or {}
    ver2 = int((det2.get("item") or {}).get("version") or 0)
    check("C7 未保存正文在启动插件前已自动保存进条目（marker 落库 + 版本 +1）", bool(saved) and ver2 > STATE["item_ver0"], (STATE["item_ver0"], ver2))
    st_after_save = cdp.eval("!!(window.BodyEdit && !BodyEdit.isDirty())")
    check("C8 编辑器脏标记已清除（不再提示未保存）", st_after_save is True, st_after_save)

    if ph:
        time.sleep(1.6)   # 等插件窗口完成首屏渲染
        shot_plugin = print_window(ph, "02_提取问答插件窗口_已打开.png")
        check("C9 插件窗口截图已保存（PrintWindow，非空）", bool(shot_plugin) and os.path.getsize(shot_plugin) > 8000, shot_plugin)
    else:
        check("C9 插件窗口截图已保存（PrintWindow，非空）", False, "无插件窗口句柄")

    section("D 提取完成：关闭插件窗口 → 主界面给出完成提示并刷新（始终保持可见）")
    kill_tree(plugin_pid)
    exited = wait_for(lambda: (lambda d: d if d.get("running") is False and d.get("state") == "exited" else None)(launch_status()),
                      timeout=12, interval=0.3, desc="插件退出")
    check("D1 关闭插件后 launch-status running=false / state=exited（pid 仍可对应）", bool(exited) and int((exited or {}).get("pid") or 0) == plugin_pid, exited)
    back = bool(STATE["main_hwnd"]) and is_visible(STATE["main_hwnd"])
    check("D2 主界面仍保持可见（IsWindowVisible=true，全程未隐藏）", back)
    vis_back = cdp.eval("document.visibilityState")
    check("D3 页面 visibilityState=visible", vis_back == "visible", vis_back)
    toast_txt = wait_for(lambda: (lambda t: t if "提取问答已完成" in t else None)(cdp.eval("document.getElementById('toast').textContent")), timeout=10, interval=0.2, desc="完成提示")
    check("D4 出现完成提示「提取问答已完成，已刷新列表与当前正文」", bool(toast_txt), toast_txt)
    fetches = cdp.eval("(window.__gxFetch||[]).join('\\n')") or ""
    check("D5 返回后已刷新条目列表（GET /api/v1/items?library_id=…）", "/api/v1/items?library_id=" in fetches, fetches[:300])
    check("D6 返回后已刷新当前条目（GET /api/v1/items/<id>）", ("/api/v1/items/" + STATE["item_id"]) in fetches, fetches[:300])
    body_now = cdp.eval("(document.getElementById('mdArticle')||{}).textContent||''")
    check("D7 返回后正文编辑器仍显示自动保存的内容（重载自服务端）", MARKER in body_now, body_now[:120])
    check("D8 正文编辑器仍处于编辑态且入口按钮还在", cdp.eval("!!(window.BodyEdit && BodyEdit.isActive() && document.getElementById('beQaExtract'))") is True)
    cdp.shot("03_提取完成后主界面仍可见.png")
    if STATE["main_hwnd"]:
        shot_desk = print_window(STATE["main_hwnd"], "04_提取完成后的归墟主窗口.png")
        check("D9 提取完成后的主窗口截图已保存（非空）", bool(shot_desk) and os.path.getsize(shot_desk) > 8000, shot_desk)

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
        cleanup()
    sys.exit(code)
