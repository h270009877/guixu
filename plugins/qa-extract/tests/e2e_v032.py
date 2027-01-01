# -*- coding: utf-8 -*-
"""「提取问答」插件端到端验收（v0.32.0）。

真实环境：真实 Electron 插件窗口 + 真实鼠标拖拽（ctypes 注入）+ 真实归墟 8765 服务 + 一个真实的聊天窗口（默认找 DeepSeek）。

流程：
  A. 启动前记录：目标库已有条目 / 回收站 / 账本 / 目录.json 备份
  B. 启动插件（独立 userData，--remote-debugging-port=9333），等主窗口连上归墟 → 截图
  C. 点「开始捕捉」→ 出现透明覆盖层（capture.html）→ 鼠标在 (340,300) 按下 → 拖到目标窗口中心 → 悬停截图（整屏）→ 松开
  D. 断言主窗口锁定成功、读出问答；截图；校验方法/耗时/条数
  E. 分类 / 标签 / 关键词 / 状态 四种检索筛选逐一验证
  F. 勾选 2 条 → 截图 → 「收集所选」→ 断言托盘「已收集 2 条」+ 知识库文件正文与界面问题/答案一致（完整、未截断）
  G. 「重新读取」→ 预检把已入库的 2 条标为「知识库已有」（不可再选）
  H. 停掉归墟服务 → 「重新读取」（预检失败，出连接提醒）→ 选 已入库的 D + 新的 E → 「收集所选」→ 失败托盘 + 卡片「保存失败」+「重试失败项（2）」
  I. 重启归墟 → 点「重试失败项（2）」→ 断言 1 条重复跳过 + 1 条保存成功；重试只重发失败项
  J. 清理：关闭插件 → 删除测试条目（回收站彻底清除）→ 还原账本 / 目录.json / 空分类目录

用法（在 提取问答插件 目录下，且不要在沙箱内运行，否则子进程会被回收）：
  ..\\app\\.venv\\Scripts\\python.exe tests\\e2e_v032.py [--keep] [--hwnd 12345]

退出码 0 = 全部断言通过。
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

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUIXU = os.path.dirname(os.path.dirname(ROOT))  # 归墟/plugins/qa-extract → 归墟
ELECTRON = os.path.join(GUIXU, "归墟桌面端", "node_modules", "electron", "dist", "electron.exe")
PY = os.path.join(GUIXU, "app", ".venv", "Scripts", "python.exe")
BASE = os.environ.get("GX_QA_BASE") or "http://127.0.0.1:8765"
CDP_PORT = int(os.environ.get("GX_QA_E2E_CDP") or 9333)
WS_DIR = os.environ.get("GX_QA_E2E_DIR") or r"F:\WORK\2026-12-28-15-21-02\.workbuddy\qa_plugin_e2e"
USERDATA = os.path.join(WS_DIR, "userdata")
LOGS = os.path.join(WS_DIR, "logs")
BACKUP = os.path.join(WS_DIR, "backup")
SHOTS = os.path.join(GUIXU, "【备份BK】", "旧验收截图", "验收截图_v0.32")
TARGET_LIB_NAME = "全部知识"
KEEP = "--keep" in sys.argv

DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200
CREATE_NO_WINDOW = 0x08000000
BAD_PREFIX = ("WORKBUDDY_", "CODEBUDDY_", "LSBOX_", "SANDBOX")

RESULTS = []
SHOT_SEQ = []
STATE = {"electron": None, "service_stopped": False, "lib_id": "", "lib_dir": "", "ledger_backup": None,
         "ledger_existed": False, "dir_json_backup": None, "top_dirs_before": set(), "trash_before": set(),
         "items_before": set()}


# ------------------------------------------------------------------ 基础
def clean_env(extra=None):
    env = {}
    for k, v in os.environ.items():
        if k.upper().startswith(BAD_PREFIX) or k in ("ELECTRON_RUN_AS_NODE", "NODE_PATH"):
            continue
        env[k] = v
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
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


def service_up():
    try:
        urllib.request.urlopen(BASE + "/api/v1/health", timeout=2).read()
        return True
    except Exception:
        return False


def listening_pids(port=8765):
    out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True, encoding="gbk", errors="replace").stdout
    pids = set()
    for line in out.splitlines():
        if ("127.0.0.1:%d" % port) in line and "LISTENING" in line.upper():
            pids.add(line.split()[-1])
    return pids


def stop_service():
    pids = listening_pids()
    for pid in pids:
        subprocess.run(["taskkill", "/F", "/PID", pid], capture_output=True)
    t0 = time.time()
    while time.time() - t0 < 12:
        if not listening_pids():
            break
        time.sleep(0.3)
    STATE["service_stopped"] = True
    return not listening_pids()


def start_service():
    if service_up():
        return True
    os.makedirs(LOGS, exist_ok=True)
    logf = open(os.path.join(LOGS, "service.log"), "ab")
    subprocess.Popen([PY, os.path.join("app", "server", "main.py"), "--port", "8765"], cwd=GUIXU, env=clean_env(),
                     stdin=subprocess.DEVNULL, stdout=logf, stderr=subprocess.STDOUT,
                     creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW)
    t0 = time.time()
    while time.time() - t0 < 90:
        if service_up():
            STATE["service_stopped"] = False
            time.sleep(0.6)
            return True
        time.sleep(0.6)
    return False


def wait_for(fn, timeout=30, interval=0.25, desc=""):
    t0 = time.time()
    last = None
    while time.time() - t0 < timeout:
        try:
            last = fn()
            if last:
                return last
        except Exception as e:  # noqa: BLE001
            last = "%s: %s" % (type(e).__name__, e)
        time.sleep(interval)
    raise TimeoutError("等待超时（%s），最后一次：%r" % (desc, last))


# ------------------------------------------------------------------ 截图
def snapshot_screen(name):
    """真实整屏截图（含透明覆盖层）。"""
    from PIL import ImageGrab
    os.makedirs(SHOTS, exist_ok=True)
    img = ImageGrab.grab(include_layered_windows=True, all_screens=True)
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

    def shot(self, path):
        r = self.send("Page.captureScreenshot", {"format": "png"})
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(base64.b64decode(r["data"]))
        return path


def cdp_targets():
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d/json/list" % CDP_PORT, timeout=3) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:
        return []


def find_page(suffix):
    for t in cdp_targets():
        if t.get("type") == "page" and (t.get("url") or "").endswith(suffix):
            return t
    return None


# ------------------------------------------------------------------ 助手（读窗口列表 / 激活窗口）
def helper_call(payload, timeout=45):
    p = subprocess.run([PY, os.path.join(ROOT, "helper", "qa_helper.py")], input=json.dumps(payload) + "\n",
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    for line in reversed((p.stdout or "").splitlines()):
        line = line.strip()
        if line.startswith("{"):
            return json.loads(line)
    raise RuntimeError("助手无输出：" + (p.stderr or "")[-300:])


def pick_target_window():
    if "--hwnd" in sys.argv:
        hwnd = int(sys.argv[sys.argv.index("--hwnd") + 1])
        r = helper_call({"id": 1, "cmd": "list_windows", "exclude_pids": [], "exclude_hwnds": []})
        w = next((x for x in r.get("windows", []) if int(x["hwnd"]) == hwnd), None)
        if not w:
            raise RuntimeError("指定的窗口句柄不在可见窗口里：%s" % hwnd)
        return w
    r = helper_call({"id": 1, "cmd": "list_windows", "exclude_pids": [], "exclude_hwnds": []})
    wins = r.get("windows", [])
    for w in wins:
        hay = (w.get("title") or "") + " " + (w.get("app") or "")
        if "DeepSeek" in hay:
            return w
    raise RuntimeError("没找到 DeepSeek 聊天窗口；请先打开它，或用 --hwnd 指定目标窗口")


def mouse_move(x, y):
    ctypes.windll.user32.SetCursorPos(int(x), int(y))


def mouse_button(down):
    ctypes.windll.user32.mouse_event(0x0002 if down else 0x0004, 0, 0, 0, 0)


# ------------------------------------------------------------------ 页面脚本
JS_INSTALL = r"""
(function () {
  var g = function (id) { return document.getElementById(id); };
  var txt = function (el) { return el ? el.textContent.replace(/\s+/g, ' ').trim() : ''; };
  var arr = function (sel) { return Array.prototype.map.call(document.querySelectorAll(sel), txt); };
  window.__e2e = {
    snap: function () {
      return {
        conn: txt(g('connText')),
        view: g('viewLocked').hidden ? 'empty' : 'locked',
        winTitle: g('winTitle').textContent,
        winApp: g('winApp').textContent,
        winStats: txt(g('winStats')),
        cards: document.querySelectorAll('#list .card').length,
        archived: document.querySelectorAll('#list .card.archived').length,
        failed: document.querySelectorAll('#list .card.failed').length,
        selected: document.querySelectorAll('#list .card.selected').length,
        dupPill: document.querySelectorAll('#list .pill.dup').length,
        okPill: document.querySelectorAll('#list .pill.ok').length,
        badPill: document.querySelectorAll('#list .pill.bad').length,
        summary: txt(g('listSummary')),
        emptyShown: !g('listEmpty').hidden,
        emptyTitle: g('emptyTitle').textContent,
        listShown: !g('list').hidden && !g('listWrap').hidden,
        collectText: txt(g('collectText')),
        collectDisabled: g('btnCollect').disabled,
        selSub: txt(g('selSub')),
        selNum: txt(g('selNum')),
        trayShown: !g('resultTray').hidden,
        trayTitle: g('trayTitle').textContent,
        traySub: g('traySub').textContent,
        trayChips: txt(g('trayChips')),
        trayRows: document.querySelectorAll('#trayList .tray-row').length,
        retryHidden: g('btnRetryFailed').hidden,
        retryText: txt(g('btnRetryFailed')),
        noticeShown: !g('connNotice').hidden,
        loadingShown: !g('loadingBox').hidden,
        errorShown: !g('errorBox').hidden,
        busyShown: !g('busy').hidden,
        checking: !g('checkState').hidden,
        statusTabs: arr('#statusSeg button'),
        catChips: arr('#catChips .chip'),
        tagChips: arr('#tagChips .chip'),
        catText: g('catText').textContent,
        libOptions: arr('#libSelect option'),
        title: document.title
      };
    },
    cards: function () {
      return Array.prototype.map.call(document.querySelectorAll('#list .card'), function (c) {
        var inp = c.querySelector('input');
        return {
          qid: c.getAttribute('data-qid'),
          q: c.querySelector('.qtext').textContent,
          a: c.querySelector('.atext').textContent,
          cat: txt(c.querySelector('.pill.cat')),
          tags: Array.prototype.map.call(c.querySelectorAll('.pill.tag'), txt),
          meta: txt(c.querySelector('.card-meta')),
          cls: c.className,
          disabled: !!(inp && inp.disabled),
          checked: !!(inp && inp.checked),
          pills: Array.prototype.map.call(c.querySelectorAll('.pill'), txt),
          marks: c.querySelectorAll('mark').length
        };
      });
    }
  };
  return 'installed';
})()
"""


def main():
    os.makedirs(WS_DIR, exist_ok=True)
    os.makedirs(LOGS, exist_ok=True)
    os.makedirs(BACKUP, exist_ok=True)
    os.makedirs(SHOTS, exist_ok=True)
    for f in os.listdir(SHOTS):
        if f.endswith(".png") or f == "验收结果.json":
            os.remove(os.path.join(SHOTS, f))

    # ---------------------------------------------------------- A. 记录现场
    section("A. 记录归档前现场（库、条目、回收站、备份）")
    if not service_up():
        if not start_service():
            print("归墟服务起不来，请先手动启动归墟（127.0.0.1:8765）")
            return 2
    st, tg = http_json("GET", "/api/v1/qa/targets")
    libs = (tg or {}).get("libraries") or []
    lib = next((x for x in libs if x.get("name") == TARGET_LIB_NAME), None) or (libs[0] if libs else None)
    if not lib:
        print("没有可归档的知识库")
        return 2
    STATE["lib_id"] = lib["library_id"]
    st, items_resp = http_json("GET", "/api/v1/items?library_id=" + STATE["lib_id"])
    STATE["items_before"] = set(i["id"] for i in items_resp.get("items", []))
    st, trash_resp = http_json("GET", "/api/v1/trash?library_id=" + STATE["lib_id"])
    STATE["trash_before"] = set(e.get("name") for e in trash_resp.get("entries", []))
    # 磁盘位置：<data>/知识库/<库名>
    lib_dir = os.path.join(GUIXU, "data", "知识库", lib["name"])
    STATE["lib_dir"] = lib_dir
    STATE["top_dirs_before"] = set(d for d in os.listdir(lib_dir) if os.path.isdir(os.path.join(lib_dir, d))) if os.path.isdir(lib_dir) else set()
    ledger = os.path.join(GUIXU, "data", "问答归档", "已收录.json")
    STATE["ledger_existed"] = os.path.isfile(ledger)
    STATE["ledger_backup"] = os.path.join(BACKUP, "已收录.json")
    if STATE["ledger_existed"]:
        shutil.copy2(ledger, STATE["ledger_backup"])
    cat_json = os.path.join(lib_dir, "目录.json")
    STATE["dir_json_backup"] = os.path.join(BACKUP, "目录.json")
    if os.path.isfile(cat_json):
        shutil.copy2(cat_json, STATE["dir_json_backup"])
    print("  目标库：%s（%s）现有条目 %d 个；回收站 %d 条；账本%s" % (
        lib["name"], STATE["lib_id"], len(STATE["items_before"]), len(STATE["trash_before"]),
        "已备份" if STATE["ledger_existed"] else "不存在"))

    target = pick_target_window()
    print("  目标窗口：hwnd=%s app=%s title=%s rect=(%s,%s,%sx%s)" % (
        target["hwnd"], target["app"], target["title"], target["x"], target["y"], target["w"], target["h"]))
    helper_call({"id": 2, "cmd": "activate", "hwnd": int(target["hwnd"])})
    time.sleep(0.5)
    drop_x = int(target["x"] + target["w"] * 0.5)
    drop_y = int(target["y"] + target["h"] * 0.5)
    start_x, start_y = 340, 300

    # ---------------------------------------------------------- B. 启动插件
    section("B. 启动插件（独立 userData + CDP）并等待连接归墟")
    if os.path.isdir(USERDATA):
        shutil.rmtree(USERDATA, ignore_errors=True)
    os.makedirs(USERDATA, exist_ok=True)
    logf = open(os.path.join(LOGS, "electron.log"), "ab")
    env = clean_env({"GX_QA_USERDATA": USERDATA, "GX_QA_BASE": BASE})
    proc = subprocess.Popen([ELECTRON, "--remote-debugging-port=%d" % CDP_PORT, ROOT], cwd=ROOT, env=env,
                            stdin=subprocess.DEVNULL, stdout=logf, stderr=subprocess.STDOUT)
    STATE["electron"] = proc
    page = wait_for(lambda: find_page("/renderer/index.html"), timeout=40, interval=0.4, desc="插件主窗口")
    cdp = CDP(page["webSocketDebuggerUrl"])
    cdp.send("Runtime.enable")
    cdp.send("Page.enable")
    wait_for(lambda: cdp.eval("document.readyState === 'complete' && document.getElementById('connText').textContent.indexOf('已连接') >= 0"), timeout=25, desc="界面就绪并连接归墟")
    cdp.eval(JS_INSTALL)
    s = wait_for(lambda: (lambda x: x if "已连接" in x["conn"] else None)(snap(cdp)), timeout=15, desc="归墟已连接")
    check("主窗口启动并连上归墟（顶部显示「归墟已连接」）", "已连接" in s["conn"], s["conn"])
    check("默认停留在未锁定引导页", s["view"] == "empty", s["view"])
    check("标题栏/标题正确", s["title"] == "提取问答", s["title"])
    check("默认归档位置为 问答归档", s["catText"] == "问答归档", s["catText"])
    cdp.shot(os.path.join(SHOTS, "01_空态_引导页.png"))

    # 窗口选择对话框（备用入口）
    cdp.eval("document.getElementById('btnPickWin').click()")
    wait_for(lambda: cdp.eval("document.querySelectorAll('#winList .win-row').length > 0"), timeout=12, desc="窗口列表")
    modal_n = cdp.eval("document.querySelectorAll('#winList .win-row').length")
    check("「从窗口列表选择」能列出可锁定窗口（≥5 个）", modal_n >= 5, modal_n)
    cdp.shot(os.path.join(SHOTS, "02_窗口选择对话框.png"))
    cdp.eval("document.getElementById('btnModalClose').click()")
    time.sleep(0.2)
    check("关闭对话框后回到引导页", cdp.eval("document.getElementById('winModal').hidden === true"))

    # ---------------------------------------------------------- C. 拖拽捕捉
    section("C. 真鼠标拖拽捕捉：点「开始捕捉」→ 拖到目标窗口 → 松开")
    mouse_move(start_x, start_y)
    time.sleep(0.25)
    cdp.eval("document.getElementById('btnCapture').click()")
    ov = wait_for(lambda: find_page("/renderer/capture.html"), timeout=15, interval=0.2, desc="透明覆盖层")
    check("覆盖层窗口已出现（capture.html）", bool(ov), ov.get("url") if ov else "")
    ov_cdp = CDP(ov["webSocketDebuggerUrl"])
    time.sleep(0.9)
    mouse_button(True)
    time.sleep(0.2)
    steps = 10
    for i in range(1, steps + 1):
        mouse_move(start_x + (drop_x - start_x) * i / steps, start_y + (drop_y - start_y) * i / steps)
        time.sleep(0.04)
    time.sleep(0.7)   # 等轮询把 hover 推给覆盖层
    hover = json.loads(ov_cdp.eval("JSON.stringify({on: document.getElementById('focus').classList.contains('on'), over: document.getElementById('mark').classList.contains('over'), tag: document.getElementById('focusTag').textContent, w: document.getElementById('focus').style.width, h: document.getElementById('focus').style.height})"))
    check("拖到目标窗口上方时：覆盖层高亮框生效、捕捉标记变为「松开即锁定」", hover["on"] and hover["over"], hover)
    check("高亮框的目标是 DeepSeek 窗口（名牌=应用+窗口标题）", "DeepSeek" in hover["tag"] and target["title"][:10] in hover["tag"], hover["tag"])
    wf = helper_call({"id": 9, "cmd": "list_windows", "exclude_pids": [], "exclude_hwnds": []})
    ovw = next((w for w in wf.get("windows", []) if "捕捉窗口" in (w.get("title") or "")), None)
    check("捕捉覆盖层是真实的置顶透明窗口（铺满虚拟桌面）", bool(ovw) and ovw["w"] >= 3000 and ovw["h"] >= 1000, ovw)
    try:
        ov_cdp.shot(os.path.join(SHOTS, "03_捕捉中_覆盖层.png"))
    except Exception as e:  # noqa: BLE001
        print("  （覆盖层截图略过：%s）" % e)
    try:
        snapshot_screen("03b_捕捉中_整屏.png")
    except Exception as e:  # noqa: BLE001
        print("  （整屏截图略过：%s）" % e)
    mouse_button(False)   # 松开 → 锁定
    time.sleep(0.25)
    try:
        cdp.shot(os.path.join(SHOTS, "04_读取中.png"))
    except Exception as e:  # noqa: BLE001
        print("  （读取中截图略过：%s）" % e)

    s = wait_for(lambda: (lambda x: x if (x["view"] == "locked" and not x["loadingShown"] and not x["errorShown"] and x["cards"] > 0 and not x["checking"]) else None)(snap(cdp)),
                 timeout=40, interval=0.4, desc="锁定并读取完成")
    check("拖到目标窗口后成功锁定（窗口条标题 = 目标窗口标题）", target["title"][:12] in s["winTitle"], s["winTitle"])
    check("顶部统计：已读出 N 组问答 + 识别方式 + 耗时", ("已读出" in s["winStats"] and "秒" in s["winStats"] and ("对话气泡" in s["winStats"] or "问答标记" in s["winStats"])), s["winStats"])
    check("列表出现问答卡片（≥5 条）", s["cards"] >= 5, s["cards"])
    check("卡片默认全部未收录、可勾选", s["archived"] == 0 and s["okPill"] == 0, s)
    check("底部收集栏出现且「收集所选」在未选时禁用", s["collectDisabled"] is True and "0" in s["selNum"], s["collectText"])
    check("归档目标库下拉已载入（2 个普通库，敏感库被排除）", len(s["libOptions"]) == 2 and any("全部知识" in o for o in s["libOptions"]), s["libOptions"])
    cards0 = get_cards(cdp)
    print("  读出 %d 条；首条问题：%s" % (len(cards0), cards0[0]["q"][:36].replace("\n", " ")))
    cdp.shot(os.path.join(SHOTS, "05_锁定后_问答列表.png"))

    # ---------------------------------------------------------- E. 检索与筛选
    section("E. 检索：分类 / 标签 / 关键词 / 状态筛选")
    total = len(cards0)
    cats = sorted(set(c["cat"] for c in cards0))
    check("每条问答都带自动分类", len(cats) >= 2, cats)
    tags = sorted(set(t for c in cards0 for t in c["tags"]))
    check("每条问答带自动标签", len(tags) >= 2, tags[:8])

    # 分类 chip
    target_cat = cats[0]
    cdp.eval("Array.prototype.find.call(document.querySelectorAll('#catChips .chip'), function (b) { return b.getAttribute('data-cat') === %s; }).click()" % json.dumps(target_cat, ensure_ascii=False))
    time.sleep(0.2)
    s = snap(cdp)
    cs = get_cards(cdp)
    check("点分类「%s」后只剩该分类的问答" % target_cat, len(cs) == sum(1 for c in cards0 if c["cat"] == target_cat) and all(c["cat"] == target_cat for c in cs), [c["cat"] for c in cs])
    check("分类筛选时列表摘要显示「共 N 条」", ("共 %d 条" % total) in s["summary"], s["summary"])
    cdp.shot(os.path.join(SHOTS, "06_分类筛选.png"))
    cdp.eval("document.querySelector('#catChips .chip[data-cat=\"全部\"]').click()")
    time.sleep(0.15)
    check("点「全部」恢复全部问答", len(get_cards(cdp)) == total, len(get_cards(cdp)))

    # 标签 chip（多选交集）
    t1 = tags[0]
    cdp.eval("Array.prototype.find.call(document.querySelectorAll('#tagChips .chip'), function (b) { return b.getAttribute('data-tag') === %s; }).click()" % json.dumps(t1, ensure_ascii=False))
    time.sleep(0.2)
    cs = get_cards(cdp)
    expect_t1 = [c for c in cards0 if t1 in c["tags"]]
    check("点标签「%s」后只剩含该标签的问答（%d 条）" % (t1, len(expect_t1)), len(cs) == len(expect_t1) and all(t1 in c["tags"] for c in cs), len(cs))
    check("标签 chip 进入选中态且出现「清除标签」", cdp.eval("!!document.querySelector('#tagChips .chip.on') && !document.getElementById('btnClearTags').hidden"))
    cdp.eval("document.getElementById('btnClearTags').click()")
    time.sleep(0.15)
    check("清除标签后恢复全部", len(get_cards(cdp)) == total)

    # 关键词（空格分词 + 高亮）
    sample = cards0[0]
    kw = pick_kw(sample["q"]) or pick_kw(sample["a"])
    cdp.eval("var i = document.getElementById('searchInput'); i.value = %s; i.dispatchEvent(new Event('input', { bubbles: true }));" % json.dumps(kw, ensure_ascii=False))
    time.sleep(0.25)
    cs = get_cards(cdp)
    s = snap(cdp)
    exp_kw = [c for c in cards0 if kw.lower() in (c["q"] + "\n" + c["a"] + "\n" + c["cat"] + "\n" + " ".join(c["tags"]) + "\n" + c["meta"]).lower()
              or kw.lower() in c["q"].lower() or kw.lower() in c["a"].lower() or kw.lower() in c["cat"].lower() or any(kw.lower() in x.lower() for x in c["tags"])]
    check("关键词「%s」能筛出相关问答（%d / %d 条）" % (kw, len(cs), total), 1 <= len(cs) <= total and len(cs) == len(exp_kw), [len(cs), len(exp_kw)])
    check("命中词以高亮（<mark>）标出", any(c["marks"] > 0 for c in cs), [c["marks"] for c in cs])
    cdp.shot(os.path.join(SHOTS, "07_关键词搜索高亮.png"))
    cdp.eval("var i = document.getElementById('searchInput'); i.value = '不可能出现的关键词zzqq'; i.dispatchEvent(new Event('input', { bubbles: true }));")
    time.sleep(0.2)
    s = snap(cdp)
    check("搜不到时给出空态提示与「清除全部筛选」", s["emptyShown"] and s["emptyTitle"] == "没有匹配的问答" and s["cards"] == 0, [s["emptyShown"], s["emptyTitle"], s["cards"]])
    cdp.eval("document.querySelector('#emptyActions button[data-act=\"clearfilters\"]').click()")
    time.sleep(0.2)
    s = snap(cdp)
    check("清除全部筛选后恢复（搜索框清空、列表复原）", len(get_cards(cdp)) == total and cdp.eval("document.getElementById('searchInput').value") == "", s["summary"])

    # 状态分段
    cdp.eval("document.querySelector('#statusSeg button[data-status=\"archived\"]').click()")
    time.sleep(0.2)
    s = snap(cdp)
    check("「已收录」筛选在未收集时为空态", s["emptyShown"] and s["cards"] == 0, [s["emptyShown"], s["cards"]])
    cdp.eval("document.querySelector('#statusSeg button[data-status=\"all\"]').click()")
    time.sleep(0.15)
    check("切回「全部」恢复列表", len(get_cards(cdp)) == total)

    # ---------------------------------------------------------- F. 勾选与收集
    section("F. 勾选 2 条 → 一键收集进归墟 → 校验正文完整")
    cdp.eval("document.querySelectorAll('#list .check input')[0].click()")
    time.sleep(0.15)
    cdp.eval("document.querySelectorAll('#list .check input')[1].click()")
    time.sleep(0.2)
    s = snap(cdp)
    check("勾选 2 条后收集栏显示「2 条已选」「收集所选 2 条」且按钮可用", s["selected"] == 2 and s["collectText"] == "收集所选 2 条" and s["collectDisabled"] is False, [s["selected"], s["collectText"], s["collectDisabled"]])
    check("收集栏说明里带字数与目标位置", ("字" in s["selSub"] and "全部知识" in s["selSub"] and "问答归档" in s["selSub"]), s["selSub"])
    cdp.shot(os.path.join(SHOTS, "08_已选2条_收集栏.png"))

    # 归档位置浮层（看一下再取消）
    cdp.eval("document.getElementById('btnCatEdit').click()")
    time.sleep(0.25)
    check("「归档位置」浮层可打开并带出当前分类/主题", cdp.eval("!document.getElementById('catPop').hidden && document.getElementById('inpCat').value === '问答归档'"))
    cdp.shot(os.path.join(SHOTS, "09_归档位置浮层.png"))
    cdp.eval("document.getElementById('btnCatCancel').click()")
    time.sleep(0.15)

    picked = [get_cards(cdp)[0], get_cards(cdp)[1]]
    cdp.eval("document.getElementById('btnCollect').click()")
    s = wait_for(lambda: (lambda x: x if (x["trayShown"] and not x["busyShown"]) else None)(snap(cdp)), timeout=60, interval=0.3, desc="收集结果托盘")
    check("收集成功：托盘标题「已收集 2 条，已写入知识库」", s["trayTitle"].startswith("已收集 2 条"), s["trayTitle"])
    check("结果明细：已保存 2 条（含写入位置与字数）", "已保存 2 条" in s["trayChips"] and s["trayRows"] == 2 and "写入位置" in s["traySub"], [s["trayChips"], s["trayRows"], s["traySub"]])
    check("已收集的卡片变为「已收录」并从选中里移除", s["archived"] == 2 and s["okPill"] == 2 and s["selected"] == 0, [s["archived"], s["okPill"], s["selected"]])
    check("收集后按钮回到禁用（没有可收集项）", s["collectDisabled"] is True, s["collectText"])
    cdp.shot(os.path.join(SHOTS, "10_收集成功_结果托盘.png"))

    # 校验知识库写入
    st, items_after = http_json("GET", "/api/v1/items?library_id=" + STATE["lib_id"])
    new_ids = [i["id"] for i in items_after.get("items", []) if i["id"] not in STATE["items_before"]]
    check("知识库确实新增 2 个条目", len(new_ids) == 2, new_ids)
    saved_items = []
    for iid in new_ids:
        st, it = http_json("GET", "/api/v1/items/" + iid)
        saved_items.append(it.get("item") or {})
    matched = 0
    for it in saved_items:
        body = it.get("body") or ""
        q_saved, a_saved = split_body(body)
        pk = next((c for c in picked if c["q"].strip() == q_saved.strip()), None)
        if not pk:
            check("条目「%s」能与界面勾选的问答对上" % (it.get("title") or "")[:18], False, q_saved[:40])
            continue
        matched += 1
        meta = pk["meta"]
        q_chars = int(meta.split("问")[1].split("字")[0].strip())
        a_chars = int(meta.split("答")[1].split("字")[0].strip())
        check("条目「%s」：问题全文完整写入（%d 字）" % ((it.get("title") or "")[:18], q_chars), len(q_saved.strip()) == q_chars, [len(q_saved.strip()), q_chars])
        check("条目「%s」：答案全文完整写入（%d 字，未截断）" % ((it.get("title") or "")[:18], a_chars), len(a_saved.strip()) == a_chars and a_saved.strip().startswith(pk["a"].replace("…", "").strip()[:40]), [len(a_saved.strip()), a_chars])
        check("正文含「## 问题 / ## 答案」、来源与指纹", all(k in body for k in ("## 问题", "## 答案", "由「提取问答」归档", "指纹")) and target["title"][:10] in body, body[:100])
        check("分类归入 问答归档/<类别>，带「问答归档」标签，安全级 internal", (it.get("category") or "").startswith("问答归档/") and "问答归档" in (it.get("tags") or []) and it.get("security_level") == "internal", [it.get("category"), it.get("tags"), it.get("security_level")])
        fp_file = find_fp_file(lib_dir, it.get("id") or "")
        check("条目目录含 扩展/问答指纹.json", bool(fp_file), fp_file)
    check("2 条已保存条目与界面勾选的 2 条一一对应", matched == 2, matched)
    check("归档账本已生成（问答归档/已收录.json）", os.path.isfile(os.path.join(GUIXU, "data", "问答归档", "已收录.json")))

    # ---------------------------------------------------------- G. 重新读取 + 预检
    section("G. 「重新读取」→ 重复预检把已入库条目标为「知识库已有」")
    cdp.eval("document.getElementById('btnRefresh').click()")
    s = wait_for(lambda: (lambda x: x if (len(x["winStats"]) > 0 and not x["checking"] and x["cards"] > 0 and ("已读出" in x["winStats"])) else None)(snap(cdp)), timeout=40, interval=0.4, desc="重新读取")
    time.sleep(0.5)
    s = wait_for(lambda: (lambda x: x if (not x["checking"] and x["archived"] == 2) else None)(snap(cdp)), timeout=15, interval=0.3, desc="预检标记")
    cards_g = get_cards(cdp)
    check("重新读取后仍读出同样条数", len(cards_g) == total, len(cards_g))
    check("预检把已入库的 2 条标成「知识库已有」（duplicate 徽标 2 个），其余仍可勾选", s["archived"] == 2 and s["dupPill"] == 2 and sum(1 for c in cards_g if c["disabled"]) == 2, [s["archived"], s["dupPill"]])
    check("已收录的卡片禁用勾选", all(c["disabled"] for c in cards_g if "archived" in c["cls"]))
    check("「已收录」状态计数为 2", any(t.startswith("已收录") and "2" in t for t in s["statusTabs"]), s["statusTabs"])
    cdp.shot(os.path.join(SHOTS, "11_重新读取_已收录标记.png"))

    # ---------------------------------------------------------- H. 离线失败 + 重试 + 重复跳过
    section("H. 停掉归墟 → 重新读取（预检失败）→ 选 已入库D + 新E → 收集失败可重试")
    check("归墟服务已停止（模拟服务未启动）", stop_service())
    cdp.eval("document.getElementById('btnRefresh').click()")
    s = wait_for(lambda: (lambda x: x if (x["noticeShown"] and not x["checking"] and x["archived"] == 0 and x["cards"] > 0) else None)(snap(cdp)), timeout=45, interval=0.4, desc="离线刷新")
    check("归墟离线时：顶部显示「归墟未连接」+ 页内连接提醒", ("未连接" in s["conn"] and s["noticeShown"]), [s["conn"], s["noticeShown"]])
    check("离线时仍能读出问答并检索（10 条全部可勾选）", s["cards"] == total and sum(1 for c in get_cards(cdp) if c["disabled"]) == 0, s["cards"])
    cdp.shot(os.path.join(SHOTS, "12_归墟离线提醒.png"))

    cdp.eval("document.querySelectorAll('#list .check input')[0].click()")
    time.sleep(0.12)
    cdp.eval("document.querySelectorAll('#list .check input')[2].click()")
    time.sleep(0.2)
    selected_before = snap(cdp)["selected"]
    check("离线勾选 2 条（1 条已入库的 D + 1 条新的 E）", selected_before == 2, selected_before)
    cdp.eval("document.getElementById('btnCollect').click()")
    s = wait_for(lambda: (lambda x: x if (x["trayShown"] and not x["busyShown"] and x["failed"] == 2) else None)(snap(cdp)), timeout=30, interval=0.3, desc="离线收集失败托盘")
    check("收集失败给出明确提示：托盘标题「收集失败：2 条未能写入」", s["trayTitle"] == "收集失败：2 条未能写入", s["trayTitle"])
    check("失败原因写清（连不上归墟，可启动后重试）", ("归墟" in s["traySub"] and "连不上" in s["traySub"]), s["traySub"])
    check("卡片标出「保存失败」并保留勾选", s["badPill"] == 2 and s["failed"] == 2 and s["selected"] == 2, [s["badPill"], s["failed"], s["selected"]])
    check("托盘提供「重试失败项（2）」与逐条重试", s["retryHidden"] is False and "2" in s["retryText"] and cdp.eval("document.querySelectorAll('#trayList .retry-row').length") == 2, s["retryText"])
    cdp.shot(os.path.join(SHOTS, "13_离线收集失败_可重试.png"))

    section("I. 重启归墟 → 点「重试失败项（2）」→ 1 条重复跳过 + 1 条保存成功")
    check("归墟服务已重启", start_service())
    cdp.eval("document.getElementById('btnRetryFailed').click()")
    s = wait_for(lambda: (lambda x: x if (x["trayShown"] and not x["busyShown"] and x["trayTitle"].startswith("已收集 1 条")) else None)(snap(cdp)), timeout=60, interval=0.3, desc="重试结果")
    check("重试结果：1 条保存成功、1 条重复跳过（不重复写入）", s["trayTitle"] == "已收集 1 条，跳过重复 1 条", s["trayTitle"])
    check("结果明细：已保存 1 条 + 重复跳过 1 条，逐条说明原因", ("已保存 1 条" in s["trayChips"] and "重复跳过 1 条" in s["trayChips"] and s["trayRows"] == 2), [s["trayChips"], s["trayRows"]])
    cards_i = get_cards(cdp)
    check("D 卡片变为「知识库已有」（未新增条目），E 卡片变为「已收录」", s["dupPill"] == 1 and s["okPill"] == 1 and s["archived"] == 2 and s["failed"] == 0, [s["dupPill"], s["okPill"], s["archived"], s["failed"]])
    check("重试成功后连接状态恢复「归墟已连接」且页内提醒消失", ("已连接" in s["conn"] and not s["noticeShown"]), [s["conn"], s["noticeShown"]])
    cdp.shot(os.path.join(SHOTS, "14_重试成功_重复跳过.png"))

    st, items_final = http_json("GET", "/api/v1/items?library_id=" + STATE["lib_id"])
    new_final = [i["id"] for i in items_final.get("items", []) if i["id"] not in STATE["items_before"]]
    check("最终知识库只多了 3 个条目（D 没有重复写入）", len(new_final) == 3, new_final)

    # 收起托盘
    cdp.eval("document.getElementById('btnTrayClose').click()")
    time.sleep(0.15)
    check("点「收起」关闭结果托盘", cdp.eval("document.getElementById('resultTray').hidden === true"))

    # 错误路径：切到「换一个窗口」再取消
    section("J. 取消捕捉路径")
    cdp.eval("document.getElementById('btnRecapture').click()")
    ov2 = wait_for(lambda: find_page("/renderer/capture.html"), timeout=15, interval=0.2, desc="第二次覆盖层")
    time.sleep(0.7)
    # 通过覆盖层页面发 Esc（等价于在覆盖层按 Esc）
    ov_cdp = CDP(ov2["webSocketDebuggerUrl"])
    ov_cdp.send("Runtime.evaluate", {"expression": "window.qa.overlayCancel()"})
    s = wait_for(lambda: (lambda x: x if ("已连接" in x["conn"] and find_page("/renderer/capture.html") is None) else None)(snap(cdp)), timeout=15, interval=0.25, desc="取消捕捉")
    time.sleep(0.4)
    s2 = snap(cdp)
    check("覆盖层取消后关闭，主窗口保持锁定原窗口", find_page("/renderer/capture.html") is None and s2["view"] == "locked" and s2["winTitle"] == s["winTitle"], [s2["view"], s2["winTitle"]])
    return 0


def snap(cdp):
    return json.loads(cdp.eval("JSON.stringify(window.__e2e.snap())"))


def get_cards(cdp):
    return json.loads(cdp.eval("JSON.stringify(window.__e2e.cards())"))


def pick_kw(text):
    import re
    for m in re.finditer(r"[\u4e00-\u9fa5]{2,4}", text or ""):
        return m.group(0)
    return ""


def split_body(body):
    """从归档正文里切出 问题 / 答案 两段。"""
    q = a = ""
    try:
        after = body.split("## 问题", 1)[1]
        q_part, a_part = after.split("## 答案", 1)
        q = q_part.strip("\n").strip()
        a = a_part.strip("\n").strip()
    except Exception:
        pass
    return q, a


def lib_dir_of(item, lib_dir):
    return lib_dir


def find_fp_file(lib_dir, item_id):
    """按条目 ID 在库目录里找 `*__<id>/扩展/问答指纹.json`。"""
    if not item_id or not os.path.isdir(lib_dir):
        return ""
    for root, dirs, files in os.walk(lib_dir):
        if root.endswith("__" + item_id):
            p = os.path.join(root, "扩展", "问答指纹.json")
            if os.path.isfile(p):
                return p
    return ""


def cleanup():
    section("清理测试痕迹")
    proc = STATE.get("electron")
    if proc and proc.poll() is None:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True)

    # 服务若被测试停掉，务必拉起
    if not service_up():
        ok = start_service()
        print("  归墟服务拉起：%s" % ok)

    lib_id, lib_dir = STATE.get("lib_id"), STATE.get("lib_dir")
    if not lib_id or not lib_dir or not service_up():
        print("  （跳过数据清理：缺少库信息或服务不可用）")
        return

    if KEEP:
        print("  --keep：保留测试写入的条目")
        return

    try:
        st, items_now = http_json("GET", "/api/v1/items?library_id=" + lib_id)
        new_ids = [i["id"] for i in items_now.get("items", []) if i["id"] not in STATE["items_before"]]
        for iid in new_ids:
            http_json("DELETE", "/api/v1/items/" + iid)
        st, trash_now = http_json("GET", "/api/v1/trash?library_id=" + lib_id)
        new_trash = [e for e in trash_now.get("entries", []) if e.get("name") not in STATE["trash_before"]]
        for e in new_trash:
            http_json("POST", "/api/v1/trash/purge", {"library_id": lib_id, "name": e.get("name")})
        # 还原账本
        ledger_dir = os.path.join(GUIXU, "data", "问答归档")
        ledger = os.path.join(ledger_dir, "已收录.json")
        if STATE.get("ledger_existed") and os.path.isfile(STATE.get("ledger_backup") or ""):
            shutil.copy2(STATE["ledger_backup"], ledger)
        elif not STATE.get("ledger_existed"):
            if os.path.isfile(ledger):
                os.remove(ledger)
            # 账本目录里只有测试生成的账本 → 删空目录（若还有账本备份文件则保留）
            if os.path.isdir(ledger_dir) and not os.listdir(ledger_dir):
                os.rmdir(ledger_dir)
        # 还原目录.json
        if os.path.isfile(STATE.get("dir_json_backup") or ""):
            shutil.copy2(STATE["dir_json_backup"], os.path.join(lib_dir, "目录.json"))
        # 清理新增的空分类目录
        if os.path.isdir(lib_dir):
            for root, dirs, files in os.walk(lib_dir, topdown=False):
                if root == lib_dir:
                    continue
                rel_top = os.path.relpath(root, lib_dir).split(os.sep)[0]
                if rel_top in STATE.get("top_dirs_before", set()):
                    continue
                if not os.listdir(root):
                    os.rmdir(root)
        print("  已删除测试条目 %d 个、彻底清除回收站 %d 条、还原账本与目录.json、清理空分类目录" % (len(new_ids), len(new_trash)))
    except Exception as e:  # noqa: BLE001
        print("  清理出错：%s: %s" % (type(e).__name__, e))


def finish(code):
    passed = sum(1 for r in RESULTS if r["ok"])
    failed = [r for r in RESULTS if not r["ok"]]
    print("\n================ 验收结果：%d 项通过，%d 项失败 ================" % (passed, len(failed)))
    for r in failed:
        print("  FAIL %s :: %s" % (r["name"], r["detail"]))
    try:
        os.makedirs(SHOTS, exist_ok=True)
        with open(os.path.join(SHOTS, "验收结果.json"), "w", encoding="utf-8") as f:
            json.dump({"time": time.strftime("%Y-%m-%d %H:%M:%S"), "passed": passed, "failed": len(failed), "results": RESULTS}, f, ensure_ascii=False, indent=2)
    except Exception:
        pass
    return 0 if (code == 0 and not failed) else 1


if __name__ == "__main__":
    ctypes.windll.user32.SetProcessDPIAware()
    rc = 2
    try:
        rc = main()
    except Exception as e:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        check("脚本无异常完成", False, "%s: %s" % (type(e).__name__, e))
        rc = 1
    finally:
        try:
            cleanup()
        except Exception as e:  # noqa: BLE001
            print("cleanup 异常：", e)
    sys.exit(finish(rc))
