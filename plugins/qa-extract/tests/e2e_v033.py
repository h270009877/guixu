# -*- coding: utf-8 -*-
"""「提取问答」插件端到端验收 v0.33.0：生成文件（HTML / PDF / MD）自动检测 + 附件归属 + 随问答入库。

在 v0.32 验收流程（真实 Electron + 真鼠标拖拽 + 真实归墟 8765 + 真实聊天窗口）基础上，增加：
  D2. 锁定后窗口条统计「生成文件 N 个（归属 M 条问答）」、卡片内附件区（格式徽标 / 名称 / 大小 / 归属依据）、
      tooltip 写清扫描目录、索引文件数、耗时；截图
  E.  按附件文件名也能搜到对应问答
  F.  取消勾选一个附件 → 勾选 2 条（含附件）→ 收集 → 校验知识库：
      附件/ 文件字节一致、扩展/问答附件.json、扩展/问答指纹.json 的 attachments、正文「## 附件」、
      API item.attachments；未勾选的附件没有写入；托盘与卡片标注「含 N 个附件」
  G.  重新读取：已收录卡片附件区变锁定、提示「已收录，本次不会重复保存附件」，备注含「原条目含 N 个附件」
  H/I.离线收集失败 → 重试：重复项跳过并回传原条目附件（原条目已有的标 ✓、未保存过的标 ·）、
      新条目带附件保存；校验新条目附件与元数据
  K.  HTML / PDF / MD 受控样例：助手 detect_files 识别与归属 + 归档接口保存（字节一致、元数据）

用法（在 提取问答插件 目录下，且不要在沙箱内运行，否则子进程会被回收）：
  ..\\app\\.venv\\Scripts\\python.exe tests\\e2e_v033.py [--keep] [--hwnd 12345]

退出码 0 = 全部断言通过。
"""
import base64
import ctypes
import hashlib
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
PY = os.path.join(GUIXU, "app", ".venv", "Scripts", "python.exe")
BASE = os.environ.get("GX_QA_BASE") or "http://127.0.0.1:8765"
CDP_PORT = int(os.environ.get("GX_QA_E2E_CDP") or 9333)
WS_DIR = os.environ.get("GX_QA_E2E_DIR") or r"F:\WORK\2026-12-28-15-21-02\.workbuddy\qa_plugin_e2e"
USERDATA = os.path.join(WS_DIR, "userdata")
LOGS = os.path.join(WS_DIR, "logs")
BACKUP = os.path.join(WS_DIR, "backup")
SAMPLE = os.path.join(WS_DIR, "sample_attach")
SHOTS = os.path.join(GUIXU, "【备份BK】", "旧验收截图", "验收截图_v0.33")
TARGET_LIB_NAME = "全部知识"
KEEP = "--keep" in sys.argv

DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200
CREATE_NO_WINDOW = 0x08000000
BAD_PREFIX = ("WORKBUDDY_", "CODEBUDDY_", "LSBOX_", "SANDBOX")
ATT_LABELS = ("路径命中", "答案提及", "主题提及", "标题提及", "内容吻合", "名称相似", "时间吻合", "同目录归组")

RESULTS = []
STATE = {"electron": None, "service_stopped": False, "lib_id": "", "lib_dir": "", "ledger_backup": None,
         "ledger_existed": False, "dir_json_backup": None, "top_dirs_before": set(), "trash_before": set(),
         "items_before": set(), "sample_dir": ""}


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


# ------------------------------------------------------------------ 助手
def helper_call(payload, timeout=45, env_extra=None):
    env = clean_env(env_extra) if env_extra else None
    p = subprocess.run([PY, os.path.join(ROOT, "helper", "qa_helper.py")], input=json.dumps(payload) + "\n",
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, env=env)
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


# ------------------------------------------------------------------ 样例文件
def _mini_pdf(text):
    """生成一个能被 pypdf 读出文字的最小单页 PDF（Helvetica，仅 ASCII）。"""
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        None,
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    stream = ("BT /F1 12 Tf 72 720 Td (" + text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") + ") Tj ET").encode("latin-1")
    objs[3] = b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream"
    out = b"%PDF-1.4\n"
    offs = [0]
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += str(i).encode() + b" 0 obj\n" + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 " + str(len(objs) + 1).encode() + b"\n0000000000 65535 f \n"
    for off in offs[1:]:
        out += ("%010d 00000 n \n" % off).encode()
    out += b"trailer\n<< /Size " + str(len(objs) + 1).encode() + b" /Root 1 0 R >>\nstartxref\n" + str(xref).encode() + b"\n%%EOF\n"
    return out


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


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
        statsTitle: g('winStats').title || '',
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
        trayText: txt(g('trayList')),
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
        var inp = c.querySelector('.check input');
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
    },
    atts: function () {
      return Array.prototype.map.call(document.querySelectorAll('#list .card'), function (c) {
        var box = c.querySelector('.filebox');
        return {
          qid: c.getAttribute('data-qid'),
          q: c.querySelector('.qtext').textContent.trim(),
          box: !!box,
          archived: box ? box.classList.contains('archived') : false,
          hint: box ? txt(box.querySelector('.fhead-hint')) : '',
          note: txt(c.querySelector('.archmsg')),
          items: box ? Array.prototype.map.call(box.querySelectorAll('.fitem'), function (li) {
            var inp = li.querySelector('input[data-att]');
            return {
              aid: inp ? inp.getAttribute('data-att') : '',
              tag: txt(li.querySelector('.ftag')),
              name: txt(li.querySelector('.fname')),
              size: txt(li.querySelector('.fsize')),
              why: txt(li.querySelector('.fwhy')),
              lock: txt(li.querySelector('.flock')),
              checked: !!(inp && inp.checked),
              off: li.classList.contains('off'),
              locked: li.classList.contains('locked'),
              hasLock: !!li.querySelector('.flock'),
              title: li.getAttribute('title') || ''
            };
          }) : []
        };
      });
    }
  };
  return 'installed';
})()
"""


# ------------------------------------------------------------------ 小工具
def snap(cdp):
    return json.loads(cdp.eval("JSON.stringify(window.__e2e.snap())"))


def get_cards(cdp):
    return json.loads(cdp.eval("JSON.stringify(window.__e2e.cards())"))


def get_atts(cdp):
    return json.loads(cdp.eval("JSON.stringify(window.__e2e.atts())"))


def pick_kw(text):
    import re
    for m in re.finditer(r"[\u4e00-\u9fa5]{2,4}", text or ""):
        return m.group(0)
    return ""


def meta_chars(meta):
    """从卡片右上角「问 N 字 · 答 M 字」里取出 (N, M)。"""
    try:
        return (int(meta.split("问")[1].split("字")[0].strip()), int(meta.split("答")[1].split("字")[0].strip()))
    except Exception:
        return (0, 0)


def split_body(body):
    """从归档正文里切出 问题 / 答案 两段（答案不含后面的「## 附件」小节）。"""
    q = a = ""
    try:
        after = body.split("## 问题", 1)[1]
        q_part, a_part = after.split("## 答案", 1)
        a_part = a_part.split("\n## 附件\n", 1)[0]
        q = q_part.strip("\n").strip()
        a = a_part.strip("\n").strip()
    except Exception:
        pass
    return q, a


def hay_of(card, att):
    names = " ".join(f["name"] + " " + f["tag"] + " " + f["why"] for f in att["items"])
    return (card["q"] + "\n" + card["a"] + "\n" + card["cat"] + "\n" + " ".join(card["tags"]) + "\n" + card["meta"] + "\n" + names).lower()


def find_item_dir(lib_dir, item_id):
    """按条目 ID 在库目录里找 `*__<id>` 文件夹。"""
    if not item_id or not os.path.isdir(lib_dir):
        return ""
    for root, dirs, files in os.walk(lib_dir):
        if root.endswith("__" + item_id):
            return root
    return ""


def find_fp_file(lib_dir, item_id):
    d = find_item_dir(lib_dir, item_id)
    p = os.path.join(d, "扩展", "问答指纹.json") if d else ""
    return p if p and os.path.isfile(p) else ""


def read_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def verify_item_attachments(tag, it, expected_names, lib_dir):
    """校验一个已保存条目的附件：接口字段、附件/ 文件字节、问答附件.json、正文「## 附件」、指纹文件。"""
    folder = find_item_dir(lib_dir, it.get("id") or "")
    body = it.get("body") or ""
    api_names = [a.get("name") for a in (it.get("attachments") or [])]
    check("%s：接口 attachments 与预期一致（%d 个）" % (tag, len(expected_names)), sorted(api_names) == sorted(expected_names), [api_names, expected_names])
    if not expected_names:
        check("%s：没有附件时不出现「## 附件」小节" % tag, "## 附件" not in body and not os.path.isfile(os.path.join(folder, "扩展", "问答附件.json")), body[-120:])
        return
    att_dir = os.path.join(folder, "附件")
    disk = sorted(f for f in os.listdir(att_dir) if os.path.isfile(os.path.join(att_dir, f))) if os.path.isdir(att_dir) else []
    check("%s：附件/ 目录里的文件与预期完全一致" % tag, disk == sorted(expected_names), disk)
    meta_p = os.path.join(folder, "扩展", "问答附件.json")
    meta = read_json(meta_p)
    ok_meta = isinstance(meta, dict) and meta.get("schema") == "guixu.qa_attachments@1.0" and isinstance(meta.get("attachments"), list) and len(meta.get("attachments") or []) == len(expected_names)
    check("%s：扩展/问答附件.json 记录了 %d 个附件的归属信息" % (tag, len(expected_names)), ok_meta, meta_p)
    if ok_meta:
        keys = ("name", "rel", "format", "ext", "size", "sha256", "original_path", "mtime", "matched_by", "evidence", "score")
        check("%s：附件元数据字段齐全（名称/相对路径/格式/大小/哈希/原始路径/时间/归属依据/分）" % tag,
              all(all(k in a for k in keys) for a in meta["attachments"]),
              [sorted(a.keys()) for a in meta["attachments"]][:1])
        ok_hash = True
        for a in meta["attachments"]:
            saved = os.path.join(folder, "附件", a["name"])
            src = a.get("original_path") or ""
            if not (os.path.isfile(saved) and os.path.isfile(src) and sha256_file(saved) == sha256_file(src)):
                ok_hash = False
        check("%s：落盘附件与原文件字节一致（sha256 相同）" % tag, ok_hash, [a.get("original_path") for a in meta["attachments"]])
    lines_ok = all(("**%s**" % n) in body for n in expected_names) and "## 附件" in body and "归属依据：" in body
    check("%s：正文含「## 附件」小节，逐个列出文件名与归属依据" % tag, lines_ok, body[-200:])
    fp = read_json(find_fp_file(lib_dir, it.get("id") or ""))
    check("%s：扩展/问答指纹.json 的 attachments 与附件一致" % tag, isinstance(fp, dict) and sorted(fp.get("attachments") or []) == sorted(expected_names), (fp or {}).get("attachments"))


# ------------------------------------------------------------------ 主流程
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
                 timeout=50, interval=0.4, desc="锁定并读取完成（含生成文件检测）")
    check("拖到目标窗口后成功锁定（窗口条标题 = 目标窗口标题）", target["title"][:12] in s["winTitle"], s["winTitle"])
    check("顶部统计：已读出 N 组问答 + 识别方式 + 耗时", ("已读出" in s["winStats"] and "秒" in s["winStats"] and ("对话气泡" in s["winStats"] or "问答标记" in s["winStats"])), s["winStats"])
    check("列表出现问答卡片（≥5 条）", s["cards"] >= 5, s["cards"])
    check("卡片默认全部未收录、可勾选", s["archived"] == 0 and s["okPill"] == 0, s)
    check("底部收集栏出现且「收集所选」在未选时禁用", s["collectDisabled"] is True and "0" in s["selNum"], s["collectText"])
    check("归档目标库下拉已载入（2 个普通库，敏感库被排除）", len(s["libOptions"]) == 2 and any("全部知识" in o for o in s["libOptions"]), s["libOptions"])
    cards0 = get_cards(cdp)
    att0 = get_atts(cdp)
    print("  读出 %d 条；首条问题：%s" % (len(cards0), cards0[0]["q"][:36].replace("\n", " ")))
    cdp.shot(os.path.join(SHOTS, "05_锁定后_问答列表.png"))

    # ---------------------------------------------------------- D2. 生成文件检测与归属
    section("D2. 生成文件（HTML / PDF / MD）检测与附件归属展示")
    with_files = [i for i, a in enumerate(att0) if a["items"]]
    files_total = sum(len(a["items"]) for a in att0)
    multi_idx = next((i for i in with_files if len(att0[i]["items"]) >= 2), None)
    check("窗口条统计含「生成文件 N 个（归属 M 条问答）」", ("生成文件" in s["winStats"] and "归属" in s["winStats"]) or ("生成文件" in s["winStats"] and "条问答" in s["winStats"]), s["winStats"])
    check("统计提示（悬停 title）写清扫描目录数、索引文件数、耗时与归属数", all(k in s["statsTitle"] for k in ("生成文件检测", "扫描", "已归属", "耗时")), s["statsTitle"][:200])
    check("检测到并归属了生成文件（每条问答的附件只挂在自己的卡片里）", files_total >= 1 and len(with_files) >= 1, [files_total, len(with_files)])
    all_items = [f for a in att0 for f in a["items"]]
    check("附件区：每个文件都有 MD / HTML / PDF 徽标、文件名、大小与归属依据标签",
          bool(all_items) and all(f["tag"] in ("MD", "HTML", "PDF") and f["name"] and f["why"] in ATT_LABELS and f["size"] and f["checked"] for f in all_items),
          [(f["tag"], f["name"], f["why"]) for f in all_items][:6])
    check("附件行悬停提示写清「归属依据 / 原文件 / 大小 / 置信分」", all(all(k in f["title"] for k in ("归属依据：", "原文件：", "大小：", "置信分：")) for f in all_items), (all_items[0]["title"] if all_items else "")[:120])
    check("有附件的卡片在右上角标注「附件 N 个」，无附件的卡片没有附件区",
          all(("附件 %d 个" % len(att0[i]["items"])) in cards0[i]["meta"] for i in with_files)
          and all(not att0[i]["box"] for i in range(len(att0)) if i not in with_files),
          [(i, cards0[i]["meta"], att0[i]["box"]) for i in range(len(att0)) if i not in with_files][:4])
    check("至少有一张卡片归属了 2 个以上生成文件（便于验证逐个勾选与保存）", multi_idx is not None, [(i, len(att0[i]["items"])) for i in with_files])
    print("  归属明细：")
    for i in with_files:
        for f in att0[i]["items"]:
            print("    卡片#%d  %-10s %s  (%s)  %s" % (i + 1, f["tag"], f["name"], f["size"], f["why"]))

    shot_idx = multi_idx if multi_idx is not None else with_files[0]
    cdp.eval("document.querySelectorAll('#list .card')[%d].scrollIntoView({block:'center'})" % shot_idx)
    time.sleep(0.35)
    cdp.shot(os.path.join(SHOTS, "06_生成文件归属_卡片.png"))
    cdp.eval("document.querySelectorAll('#list .card')[%d].scrollIntoView({block:'start'})" % 0)
    time.sleep(0.2)

    # ---------------------------------------------------------- E. 检索与筛选
    section("E. 检索：分类 / 标签 / 关键词 / 附件名 / 状态筛选")
    total = len(cards0)
    cats = sorted(set(c["cat"] for c in cards0))
    check("每条问答都带自动分类", len(cats) >= 2, cats)
    tags = sorted(set(t for c in cards0 for t in c["tags"]))
    check("每条问答带自动标签", len(tags) >= 2, tags[:8])

    target_cat = cats[0]
    cdp.eval("Array.prototype.find.call(document.querySelectorAll('#catChips .chip'), function (b) { return b.getAttribute('data-cat') === %s; }).click()" % json.dumps(target_cat, ensure_ascii=False))
    time.sleep(0.2)
    s = snap(cdp)
    cs = get_cards(cdp)
    check("点分类「%s」后只剩该分类的问答" % target_cat, len(cs) == sum(1 for c in cards0 if c["cat"] == target_cat) and all(c["cat"] == target_cat for c in cs), [c["cat"] for c in cs])
    check("分类筛选时列表摘要显示「共 N 条」", ("共 %d 条" % total) in s["summary"], s["summary"])
    cdp.shot(os.path.join(SHOTS, "07_分类筛选.png"))
    cdp.eval("document.querySelector('#catChips .chip[data-cat=\"全部\"]').click()")
    time.sleep(0.15)
    check("点「全部」恢复全部问答", len(get_cards(cdp)) == total, len(get_cards(cdp)))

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

    # 关键词（空格分词 + 高亮）——期望集合按「正文 + 分类 + 标签 + 附件名」估算（卡片上的答案可能被折叠，故只要求期望集合被包含）
    sample = cards0[0]
    kw = pick_kw(sample["q"]) or pick_kw(sample["a"])
    cdp.eval("var i = document.getElementById('searchInput'); i.value = %s; i.dispatchEvent(new Event('input', { bubbles: true }));" % json.dumps(kw, ensure_ascii=False))
    time.sleep(0.25)
    cs = get_cards(cdp)
    s = snap(cdp)
    exp_ids = set(c["qid"] for c in cards0 if kw.lower() in hay_of(c, att0[cards0.index(c)]))
    got_ids = set(c["qid"] for c in cs)
    check("关键词「%s」能筛出相关问答（%d / %d 条）" % (kw, len(cs), total), 1 <= len(cs) <= total and exp_ids <= got_ids, [len(cs), len(exp_ids), len(exp_ids - got_ids)])
    check("命中词以高亮（<mark>）标出", any(c["marks"] > 0 for c in cs), [c["marks"] for c in cs])
    cdp.shot(os.path.join(SHOTS, "08_关键词搜索高亮.png"))
    cdp.eval("var i = document.getElementById('searchInput'); i.value = '不可能出现的关键词zzqq'; i.dispatchEvent(new Event('input', { bubbles: true }));")
    time.sleep(0.2)
    s = snap(cdp)
    check("搜不到时给出空态提示与「清除全部筛选」", s["emptyShown"] and s["emptyTitle"] == "没有匹配的问答" and s["cards"] == 0, [s["emptyShown"], s["emptyTitle"], s["cards"]])
    cdp.eval("document.querySelector('#emptyActions button[data-act=\"clearfilters\"]').click()")
    time.sleep(0.2)
    s = snap(cdp)
    check("清除全部筛选后恢复（搜索框清空、列表复原）", len(get_cards(cdp)) == total and cdp.eval("document.getElementById('searchInput').value") == "", s["summary"])

    # 按附件文件名搜索
    fname = att0[shot_idx]["items"][0]["name"]
    cdp.eval("var i = document.getElementById('searchInput'); i.value = %s; i.dispatchEvent(new Event('input', { bubbles: true }));" % json.dumps(fname, ensure_ascii=False))
    time.sleep(0.25)
    cs = get_cards(cdp)
    owner_q = att0[shot_idx]["q"]
    check("按附件文件名「%s」也能搜到对应问答" % fname, any(c["q"].strip() == owner_q.strip() for c in cs) and 1 <= len(cs) <= total, [len(cs), [c["q"][:16] for c in cs][:5]])
    cdp.shot(os.path.join(SHOTS, "08b_按附件名搜索.png"))
    cdp.eval("var i = document.getElementById('searchInput'); i.value = ''; i.dispatchEvent(new Event('input', { bubbles: true }));")
    time.sleep(0.2)

    cdp.eval("document.querySelector('#statusSeg button[data-status=\"archived\"]').click()")
    time.sleep(0.2)
    s = snap(cdp)
    check("「已收录」筛选在未收集时为空态", s["emptyShown"] and s["cards"] == 0, [s["emptyShown"], s["cards"]])
    cdp.eval("document.querySelector('#statusSeg button[data-status=\"all\"]').click()")
    time.sleep(0.15)
    check("切回「全部」恢复列表", len(get_cards(cdp)) == total)

    # ---------------------------------------------------------- F. 勾选附件与收集
    section("F. 取消勾选一个附件 → 勾选 2 条 → 一键收集 → 校验附件与关联关系入库")
    A = multi_idx if multi_idx is not None else with_files[0]
    others = [i for i in range(len(att0)) if i != A]
    B = next((i for i in others if att0[i]["items"]), others[0])
    unchecked_name = None
    if len(att0[A]["items"]) >= 2:
        un_idx = len(att0[A]["items"]) - 1
        cdp.eval("(function(){var c=document.querySelectorAll('#list .card')[%d];var li=c.querySelectorAll('.filebox .fitem')[%d];li.querySelector('input[data-att]').click();})()" % (A, un_idx))
        time.sleep(0.25)
        a1 = get_atts(cdp)
        s = snap(cdp)
        unchecked_name = att0[A]["items"][un_idx]["name"]
        it_un = a1[A]["items"][un_idx]
        check("取消勾选一个附件（%s）：该行变淡划掉、勾选框取消，卡片选择不受影响" % unchecked_name,
              it_un["checked"] is False and it_un["off"] is True and s["selected"] == 0, [it_un["checked"], it_un["off"], s["selected"]])
        check("附件区提示同步显示已选数量（已选 %d / %d）" % (len(att0[A]["items"]) - 1, len(att0[A]["items"])),
              ("已选 %d / %d" % (len(att0[A]["items"]) - 1, len(att0[A]["items"]))) in a1[A]["hint"], a1[A]["hint"])
    else:
        print("  （卡片#%d 只有 1 个附件，跳过取消勾选验证）" % (A + 1))

    cdp.eval("document.querySelectorAll('#list .card')[%d].querySelector('.check input').click()" % A)
    time.sleep(0.12)
    cdp.eval("document.querySelectorAll('#list .card')[%d].querySelector('.check input').click()" % B)
    time.sleep(0.25)
    s = snap(cdp)
    check("勾选 2 条后收集栏显示「2 条已选」「收集所选 2 条」且按钮可用", s["selected"] == 2 and s["collectText"] == "收集所选 2 条" and s["collectDisabled"] is False, [s["selected"], s["collectText"], s["collectDisabled"]])

    att_sel = get_atts(cdp)
    picked = {}
    for key, idx in (("A", A), ("B", B)):
        picked[key] = {
            "idx": idx,
            "q": cards0[idx]["q"].strip(),
            "q_raw": cards0[idx]["q"],
            "atts": [f["name"] for f in att_sel[idx]["items"] if f["checked"]],
            "all": [f["name"] for f in att0[idx]["items"]],
        }
    picked["A"]["unchecked"] = unchecked_name
    picked["B"]["unchecked"] = None
    att_total_sel = len(picked["A"]["atts"]) + len(picked["B"]["atts"])
    check("收集栏说明：字数 + 随行附件数 + 写入位置", ("字" in s["selSub"] and ("附件 %d 个" % att_total_sel) in s["selSub"] and "全部知识" in s["selSub"] and "问答归档" in s["selSub"]), s["selSub"])
    cdp.shot(os.path.join(SHOTS, "09_已选2条_附件随行.png"))

    cdp.eval("document.getElementById('btnCatEdit').click()")
    time.sleep(0.25)
    check("「归档位置」浮层可打开并带出当前分类/主题", cdp.eval("!document.getElementById('catPop').hidden && document.getElementById('inpCat').value === '问答归档'"))
    cdp.shot(os.path.join(SHOTS, "10_归档位置浮层.png"))
    cdp.eval("document.getElementById('btnCatCancel').click()")
    time.sleep(0.15)

    cdp.eval("document.getElementById('btnCollect').click()")
    s = wait_for(lambda: (lambda x: x if (x["trayShown"] and not x["busyShown"]) else None)(snap(cdp)), timeout=60, interval=0.3, desc="收集结果托盘")
    check("收集成功：托盘标题「已收集 2 条，已写入知识库」", s["trayTitle"].startswith("已收集 2 条"), s["trayTitle"])
    tray_text = s["trayText"]
    expect_in_tray = picked["A"]["atts"] + picked["B"]["atts"]
    check("结果明细：已保存 2 条，逐条列出随行的附件名", "已保存 2 条" in s["trayChips"] and s["trayRows"] == 2 and "附件：" in tray_text and all(n in tray_text for n in expect_in_tray), [s["trayChips"], tray_text[:260]])
    check("已收集的卡片变为「已收录」并从选中里移除", s["archived"] == 2 and s["okPill"] == 2 and s["selected"] == 0, [s["archived"], s["okPill"], s["selected"]])
    check("收集后按钮回到禁用（没有可收集项）", s["collectDisabled"] is True, s["collectText"])
    att_after_f = get_atts(cdp)
    for key in ("A", "B"):
        idx = picked[key]["idx"]
        n = len(picked[key]["atts"])
        info = att_after_f[idx]
        if picked[key]["unchecked"]:
            un_row = next((f for f in info["items"] if f["name"] == picked[key]["unchecked"]), None)
            check("卡片#%d：已收录后，未勾选的「%s」标为 – 且变淡（没有随条目保存）" % (idx + 1, picked[key]["unchecked"]),
                  bool(un_row) and un_row["lock"] == "–" and un_row["off"] is True and un_row["hasLock"] is True, un_row)
        if n:
            lock_rows = [f for f in info["items"] if f["name"] in picked[key]["atts"]]
            check("卡片#%d：已保存的 %d 个附件标 ✓、附件区锁定，备注「含 %d 个附件」" % (idx + 1, n, n),
                  all(f["lock"] == "✓" and f["hasLock"] for f in lock_rows) and ("含 %d 个附件" % n) in info["note"] and info["archived"],
                  [info["note"], [f["lock"] for f in info["items"]]])
            check("卡片#%d：附件区提示写明已随条目保存" % (idx + 1), ("已随条目保存在知识库「附件」里" in info["hint"]) or ("已保存 %d 个附件" % n) in info["hint"], info["hint"])
    cdp.shot(os.path.join(SHOTS, "11_收集成功_结果托盘_含附件.png"))

    # 校验知识库写入（问答 + 附件）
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
        pk = next((p for p in (picked["A"], picked["B"]) if p["q"] == q_saved.strip()), None)
        if not pk:
            check("条目「%s」能与界面勾选的问答对上" % (it.get("title") or "")[:18], False, q_saved[:40])
            continue
        matched += 1
        title_short = (it.get("title") or "")[:18]
        meta = cards0[pk["idx"]]["meta"]
        q_chars = int(meta.split("问")[1].split("字")[0].strip())
        a_chars = int(meta.split("答")[1].split("字")[0].strip())
        check("条目「%s」：问题全文完整写入（%d 字）" % (title_short, q_chars), len(q_saved) == q_chars, [len(q_saved), q_chars])
        check("条目「%s」：答案全文完整写入（%d 字，未截断）" % (title_short, a_chars), len(a_saved) == a_chars, [len(a_saved), a_chars])
        check("条目「%s」：正文含「## 问题 / ## 答案」、来源与指纹" % title_short, all(k in body for k in ("## 问题", "## 答案", "由「提取问答」归档", "指纹")) and target["title"][:10] in body, body[:100])
        check("条目「%s」：分类归入 问答归档/<类别>，带「问答归档」标签，安全级 internal" % title_short, (it.get("category") or "").startswith("问答归档/") and "问答归档" in (it.get("tags") or []) and it.get("security_level") == "internal", [it.get("category"), it.get("tags"), it.get("security_level")])
        needs = "## 附件" in body
        check("条目「%s」：%s" % (title_short, "正文有「## 附件」小节与归属依据" if pk["atts"] else "没有附件时正文不出现「## 附件」"), needs == bool(pk["atts"]) and (not needs or ("**%s**" % pk["atts"][0]) in body), [needs, pk["atts"]])
        verify_item_attachments("条目「%s」" % title_short, it, pk["atts"], lib_dir)
        if pk.get("unchecked"):
            check("条目「%s」：未勾选的「%s」没有写入（接口、目录、正文、指纹里都没有）" % (title_short, pk["unchecked"]),
                  pk["unchecked"] not in [a.get("name") for a in (it.get("attachments") or [])] and ("**%s**" % pk["unchecked"]) not in body,
                  [a.get("name") for a in (it.get("attachments") or [])])
        fp_file = find_fp_file(lib_dir, it.get("id") or "")
        check("条目「%s」：条目目录含 扩展/问答指纹.json" % title_short, bool(fp_file), fp_file)
    check("2 条已保存条目与界面勾选的 2 条一一对应", matched == 2, matched)
    check("归档账本已生成（问答归档/已收录.json）", os.path.isfile(os.path.join(GUIXU, "data", "问答归档", "已收录.json")))

    # ---------------------------------------------------------- G. 重新读取 + 预检
    section("G. 「重新读取」→ 重新检测附件 + 重复预检把已入库条目标为「知识库已有」")
    cdp.eval("document.getElementById('btnRefresh').click()")
    s = wait_for(lambda: (lambda x: x if (len(x["winStats"]) > 0 and not x["checking"] and x["cards"] > 0 and ("已读出" in x["winStats"])) else None)(snap(cdp)), timeout=50, interval=0.4, desc="重新读取")
    time.sleep(0.4)
    s = wait_for(lambda: (lambda x: x if (not x["checking"] and x["archived"] == 2) else None)(snap(cdp)), timeout=15, interval=0.3, desc="预检标记")
    cards_g = get_cards(cdp)
    att_g = get_atts(cdp)
    check("重新读取后仍读出同样条数（重新检测附件后统计仍在）", len(cards_g) == total and "生成文件" in s["winStats"], [len(cards_g), s["winStats"]])
    check("预检把已入库的 2 条标成「知识库已有」（duplicate 徽标 2 个），其余仍可勾选", s["archived"] == 2 and s["dupPill"] == 2 and sum(1 for c in cards_g if c["disabled"]) == 2, [s["archived"], s["dupPill"]])
    check("已收录的卡片禁用勾选", all(c["disabled"] for c in cards_g if "archived" in c["cls"]))
    check("「已收录」状态计数为 2", any(t.startswith("已收录") and "2" in t for t in s["statusTabs"]), s["statusTabs"])
    g_ok = True
    g_detail = []
    for key in ("A", "B"):
        idx = picked[key]["idx"]
        info = att_g[idx]
        n = len(picked[key]["atts"])
        # 重新读取会重新检测附件（全部恢复勾选），已入库卡片显示为锁定态
        cond = info["archived"] and info["hint"] == "已收录，本次不会重复保存附件" and ("原条目含 %d 个附件" % n) in info["note"]
        cond = cond and len(info["items"]) == len(att0[idx]["items"]) and all(f["hasLock"] for f in info["items"])
        if not cond:
            g_ok = False
            g_detail.append([key, info["archived"], info["hint"], info["note"], [f["lock"] for f in info["items"]]])
    check("已收录卡片：附件区变锁定、提示「已收录，本次不会重复保存附件」、备注写「原条目含 N 个附件」", g_ok, g_detail)
    cdp.shot(os.path.join(SHOTS, "12_重新读取_已收录且带附件.png"))

    # ---------------------------------------------------------- H. 离线失败 + 重试 + 重复跳过
    section("H. 停掉归墟 → 重新读取（预检失败）→ 选 已入库 A + 新 E → 收集失败可重试")
    check("归墟服务已停止（模拟服务未启动）", stop_service())
    cdp.eval("document.getElementById('btnRefresh').click()")
    s = wait_for(lambda: (lambda x: x if (x["noticeShown"] and not x["checking"] and x["archived"] == 0 and x["cards"] > 0) else None)(snap(cdp)), timeout=50, interval=0.4, desc="离线刷新")
    check("归墟离线时：顶部显示「归墟未连接」+ 页内连接提醒", ("未连接" in s["conn"] and s["noticeShown"]), [s["conn"], s["noticeShown"]])
    cards_h = get_cards(cdp)
    att_h = get_atts(cdp)
    check("离线时仍能读出问答并检索；离线也能检测生成文件", s["cards"] == total and sum(1 for c in cards_h if c["disabled"]) == 0 and "生成文件" in s["winStats"] and sum(len(a["items"]) for a in att_h) >= 1, [s["cards"], s["winStats"]])
    cdp.shot(os.path.join(SHOTS, "13_归墟离线提醒.png"))

    qA = picked["A"]["q"]
    charsA = meta_chars(cards0[picked["A"]["idx"]]["meta"])   # 同一问题可能问过两次（答案不同），用字数消歧
    dup_idx = next(i for i, c in enumerate(cards_h) if c["q"].strip() == qA and meta_chars(c["meta"]) == charsA)
    cand = [i for i, c in enumerate(cards_h) if c["q"].strip() != qA and c["q"].strip() != picked["B"]["q"]]
    new_idx = next((i for i in cand if att_h[i]["items"]), cand[0])
    new_q = cards_h[new_idx]["q"].strip()
    new_expected = [f["name"] for f in att_h[new_idx]["items"] if f["checked"]]
    cdp.eval("document.querySelectorAll('#list .card')[%d].querySelector('.check input').click()" % dup_idx)
    time.sleep(0.12)
    cdp.eval("document.querySelectorAll('#list .card')[%d].querySelector('.check input').click()" % new_idx)
    time.sleep(0.2)
    selected_before = snap(cdp)["selected"]
    check("离线勾选 2 条（1 条已入库的 + 1 条新的）", selected_before == 2, selected_before)
    cdp.eval("document.getElementById('btnCollect').click()")
    s = wait_for(lambda: (lambda x: x if (x["trayShown"] and not x["busyShown"] and x["failed"] == 2) else None)(snap(cdp)), timeout=30, interval=0.3, desc="离线收集失败托盘")
    check("收集失败给出明确提示：托盘标题「收集失败：2 条未能写入」", s["trayTitle"] == "收集失败：2 条未能写入", s["trayTitle"])
    check("失败原因写清（连不上归墟，可启动后重试）", ("归墟" in s["traySub"] and "连不上" in s["traySub"]), s["traySub"])
    check("卡片标出「保存失败」并保留勾选", s["badPill"] == 2 and s["failed"] == 2 and s["selected"] == 2, [s["badPill"], s["failed"], s["selected"]])
    check("失败后附件区仍可调整勾选（没有因为失败被锁死）", all(not f["hasLock"] for i in (dup_idx, new_idx) for f in get_atts(cdp)[i]["items"]), "")
    check("托盘提供「重试失败项（2）」与逐条重试", s["retryHidden"] is False and "2" in s["retryText"] and cdp.eval("document.querySelectorAll('#trayList .retry-row').length") == 2, s["retryText"])
    cdp.shot(os.path.join(SHOTS, "14_离线收集失败_可重试.png"))

    section("I. 重启归墟 → 点「重试失败项（2）」→ 1 条重复跳过（附件不重存）+ 1 条带附件保存")
    check("归墟服务已重启", start_service())
    cdp.eval("document.getElementById('btnRetryFailed').click()")
    s = wait_for(lambda: (lambda x: x if (x["trayShown"] and not x["busyShown"] and x["trayTitle"].startswith("已收集 1 条")) else None)(snap(cdp)), timeout=60, interval=0.3, desc="重试结果")
    check("重试结果：1 条保存成功、1 条重复跳过（不重复写入）", s["trayTitle"] == "已收集 1 条，跳过重复 1 条", s["trayTitle"])
    check("结果明细：已保存 1 条 + 重复跳过 1 条，逐条说明原因", ("已保存 1 条" in s["trayChips"] and "重复跳过 1 条" in s["trayChips"] and s["trayRows"] == 2), [s["trayChips"], s["trayRows"]])
    cards_i = get_cards(cdp)
    att_i = get_atts(cdp)
    check("已入库卡片变为「知识库已有」（未新增条目），新卡片变为「已收录」", s["dupPill"] == 1 and s["okPill"] == 1 and s["archived"] == 2 and s["failed"] == 0, [s["dupPill"], s["okPill"], s["archived"], s["failed"]])
    check("重试成功后连接状态恢复「归墟已连接」且页内提醒消失", ("已连接" in s["conn"] and not s["noticeShown"]), [s["conn"], s["noticeShown"]])

    dup_info = att_i[dup_idx]
    check("重复卡片备注写清「原条目已有 N 个附件（附件不重复保存）」", ("原条目已有 %d 个附件（附件不重复保存）" % len(picked["A"]["atts"])) in dup_info["note"], dup_info["note"])
    dup_rows = {f["name"]: f for f in dup_info["items"]}
    check("重复卡片附件行：原条目已有的标 ✓，没保存过的标 · 且变淡（不重复保存也不误标）",
          all((f["name"] in picked["A"]["atts"]) == (f["lock"] == "✓" and not f["off"]) for f in dup_rows.values())
          and all((f["lock"] == "·" and f["off"]) for f in dup_rows.values() if f["name"] not in picked["A"]["atts"]),
          [(n, f["lock"], f["off"]) for n, f in dup_rows.items()])
    new_info = att_i[new_idx]
    if new_expected:
        check("新卡片：附件全部标 ✓ 并锁定，备注「含 %d 个附件」，提示已保存" % len(new_expected),
              all(f["lock"] == "✓" and not f["off"] for f in new_info["items"]) and ("含 %d 个附件" % len(new_expected)) in new_info["note"] and "已随条目保存在知识库「附件」里" in new_info["hint"],
              [new_info["note"], new_info["hint"], [f["lock"] for f in new_info["items"]]])
        check("重试成功托盘明细列出新条目随行的附件名", ("附件：" in s["trayText"] and all(n in s["trayText"] for n in new_expected)), s["trayText"][:300])
    cdp.shot(os.path.join(SHOTS, "15_重试成功_跳过重复_附件不重存.png"))

    st, items_final = http_json("GET", "/api/v1/items?library_id=" + STATE["lib_id"])
    new_final = [i["id"] for i in items_final.get("items", []) if i["id"] not in STATE["items_before"]]
    check("最终知识库只多了 3 个条目（重复项没有重复写入）", len(new_final) == 3, new_final)
    final_items = []
    for iid in new_final:
        st, itf = http_json("GET", "/api/v1/items/" + iid)
        final_items.append(itf.get("item") or {})
    new_item = next((x for x in final_items if split_body(x.get("body") or "")[0].strip() == new_q), None)
    check("重试成功的新条目能在知识库里找到", new_item is not None, new_q[:40])
    if new_item is not None:
        verify_item_attachments("重试保存的新条目", new_item, new_expected, lib_dir)

    # 收起托盘
    cdp.eval("document.getElementById('btnTrayClose').click()")
    time.sleep(0.15)
    check("点「收起」关闭结果托盘", cdp.eval("document.getElementById('resultTray').hidden === true"))

    # ---------------------------------------------------------- J. 取消捕捉
    section("J. 取消捕捉路径")
    cdp.eval("document.getElementById('btnRecapture').click()")
    ov2 = wait_for(lambda: find_page("/renderer/capture.html"), timeout=15, interval=0.2, desc="第二次覆盖层")
    time.sleep(0.7)
    ov_cdp = CDP(ov2["webSocketDebuggerUrl"])
    ov_cdp.send("Runtime.evaluate", {"expression": "window.qa.overlayCancel()"})
    s = wait_for(lambda: (lambda x: x if ("已连接" in x["conn"] and find_page("/renderer/capture.html") is None) else None)(snap(cdp)), timeout=15, interval=0.25, desc="取消捕捉")
    time.sleep(0.4)
    s2 = snap(cdp)
    check("覆盖层取消后关闭，主窗口保持锁定原窗口", find_page("/renderer/capture.html") is None and s2["view"] == "locked" and s2["winTitle"] == s["winTitle"], [s2["view"], s2["winTitle"]])

    # ---------------------------------------------------------- K. HTML / PDF / MD 受控样例
    section("K. HTML / PDF / MD 受控样例：助手 detect_files + 归档接口（受控目录，避免依赖真实窗口恰好生成三种格式）")
    if os.path.isdir(SAMPLE):
        shutil.rmtree(SAMPLE, ignore_errors=True)
    os.makedirs(SAMPLE)
    STATE["sample_dir"] = SAMPLE
    md_p = os.path.join(SAMPLE, "季度汇报.md")
    html_p = os.path.join(SAMPLE, "增长看板.html")
    pdf_p = os.path.join(SAMPLE, "操作手册.pdf")
    txt_p = os.path.join(SAMPLE, "草稿.txt")
    with open(md_p, "w", encoding="utf-8") as f:
        f.write("# 第四季度汇报\n\n营收环比增长 18%，主要由企业客户续约带动。\n")
    with open(html_p, "w", encoding="utf-8") as f:
        f.write("<!doctype html><html lang=\"zh\"><head><meta charset=\"utf-8\"><title>增长看板</title></head><body><h1>第四季度增长看板</h1><p>营收环比增长 18%</p></body></html>\n")
    with open(pdf_p, "wb") as f:
        f.write(_mini_pdf("Q4 growth dashboard manual: revenue up 18 percent quarter over quarter"))
    with open(txt_p, "w", encoding="utf-8") as f:
        f.write("营收环比增长 18% 的草稿，不应作为附件\n")
    for p in (md_p, html_p, pdf_p, txt_p):
        os.utime(p, None)
    now_iso = datetime.now().astimezone().isoformat(timespec="seconds")
    k_pairs = [
        {"question": "把第四季度汇报整理成 MD、增长看板 HTML 和操作手册 PDF",
         "answer": "三个文件已生成：季度汇报.md、增长看板.html、操作手册.pdf，看板可以直接在浏览器打开。", "time": now_iso},
        {"question": "今天天气怎么样", "answer": "今天多云，气温 18 度。", "time": now_iso},
    ]
    r = helper_call({"id": 31, "cmd": "detect_files", "pairs": k_pairs, "window": {"title": "E2E 样例窗口", "app": "e2e", "hwnd": 0}},
                    env_extra={"GX_QA_SCAN_ROOTS": SAMPLE, "GX_QA_SCAN_ONLY": "1"})
    found = (r.get("by_index") or [[]])[0] if isinstance(r, dict) and r.get("ok") else []
    names_found = sorted(a.get("name") for a in found)
    fmts_found = sorted(a.get("format") for a in found)
    expect_k_names = sorted(["季度汇报.md", "增长看板.html", "操作手册.pdf"])
    check("助手 detect_files 识别出 MD / HTML / PDF 三个文件（txt 被忽略）",
          bool(r.get("ok")) and names_found == expect_k_names and fmts_found == ["HTML", "MD", "PDF"],
          [r.get("ok"), names_found, fmts_found, r.get("error")])
    check("三个文件都按「答案提及」归属到生成它们的那轮问答，证据里写出原因",
          len(found) == 3 and all(a.get("matched_by") == "filename" and a.get("name") in (a.get("evidence") or "") and a.get("path") and a.get("aid") for a in found),
          [(a.get("name"), a.get("matched_by"), a.get("evidence")) for a in found])
    check("txt 草稿既没被归属也没出现在未归属列表",
          "草稿.txt" not in names_found and "草稿.txt" not in [u.get("name") for u in (r.get("unmatched") or [])],
          [u.get("name") for u in (r.get("unmatched") or [])])
    check("没有文件的第二组问答没有分到任何附件", len((r.get("by_index") or [[], []])[1]) == 0, (r.get("by_index") or [[], []])[1])

    atts_payload = [{"path": a["path"], "name": a["name"], "matched_by": a["matched_by"], "evidence": a["evidence"], "score": a.get("score")} for a in found]
    kq = k_pairs[0]["question"]
    st, res = http_json("POST", "/api/v1/qa/archive", {
        "library_id": STATE["lib_id"],
        "items": [{"question": kq, "answer": k_pairs[0]["answer"], "category": "问答归档/附件验收", "tags": ["问答归档", "附件验收"],
                   "source": {"window_title": "E2E 样例窗口", "app": "e2e", "hwnd": 0}, "attachments": atts_payload}]})
    s0 = (res.get("saved") or [{}])[0] if isinstance(res, dict) else {}
    check("归档接口保存样例问答：返回 3 个附件（HTML / MD / PDF）",
          st == 200 and (res.get("summary") or {}).get("saved") == 1 and s0.get("attachment_count") == 3
          and sorted(x.get("format") for x in (s0.get("attachments") or [])) == ["HTML", "MD", "PDF"],
          [st, (res or {}).get("summary"), s0.get("attachment_count"), s0.get("attachments")])
    if s0.get("item_id"):
        st2, it2 = http_json("GET", "/api/v1/items/" + s0["item_id"])
        item2 = it2.get("item") or {}
        verify_item_attachments("样例条目（MD+HTML+PDF）", item2, [a["name"] for a in found], lib_dir)
        folder2 = find_item_dir(lib_dir, s0["item_id"])
        ok_bytes = True
        for src in (md_p, html_p, pdf_p):
            saved_p = os.path.join(folder2, "附件", os.path.basename(src))
            if not (os.path.isfile(saved_p) and sha256_file(saved_p) == sha256_file(src)):
                ok_bytes = False
        check("三种格式的样例附件落盘后与原文件字节一致", ok_bytes, folder2)
        meta2 = read_json(os.path.join(folder2, "扩展", "问答附件.json"), {})
        check("样例条目的元数据记录格式 MD / HTML / PDF 与原始路径",
              sorted(a.get("format") for a in (meta2.get("attachments") or [])) == ["HTML", "MD", "PDF"]
              and all(os.path.isfile(a.get("original_path") or "") for a in (meta2.get("attachments") or [])),
              [(a.get("format"), a.get("original_path")) for a in (meta2.get("attachments") or [])])
    return 0


# ------------------------------------------------------------------ 清理
def cleanup():
    section("清理测试痕迹")
    proc = STATE.get("electron")
    if proc and proc.poll() is None:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True)

    if not service_up():
        ok = start_service()
        print("  归墟服务拉起：%s" % ok)

    sd = STATE.get("sample_dir")
    if sd and os.path.isdir(sd):
        shutil.rmtree(sd, ignore_errors=True)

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
        ledger_dir = os.path.join(GUIXU, "data", "问答归档")
        ledger = os.path.join(ledger_dir, "已收录.json")
        if STATE.get("ledger_existed") and os.path.isfile(STATE.get("ledger_backup") or ""):
            shutil.copy2(STATE["ledger_backup"], ledger)
        elif not STATE.get("ledger_existed"):
            if os.path.isfile(ledger):
                os.remove(ledger)
            if os.path.isdir(ledger_dir) and not os.listdir(ledger_dir):
                os.rmdir(ledger_dir)
        if os.path.isfile(STATE.get("dir_json_backup") or ""):
            shutil.copy2(STATE["dir_json_backup"], os.path.join(lib_dir, "目录.json"))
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
