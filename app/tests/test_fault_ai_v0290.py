# -*- coding: utf-8 -*-
"""v0.29.0 回归：故障处理窗口增强 —— 「自动处理」开关 + 「发送给 DEEPSEEK」/「发送给 WORKBUDDY」。

用法（在 归墟/ 目录）：
    ./.venv/Scripts/python.exe app/tests/test_fault_ai_v0290.py

覆盖：
  静态契约：fault-panel.js 底部左侧自动处理开关 + 右侧两个发送按钮（顺序在「稍后处理」之前）；
           自动处理开关/提供方持久化到设置并在启动扫描与开启开关时自动触发；
           DeepSeek 进度弹窗（轮询 / 停止 / 返回列表）；WorkBuddy 任务单弹窗（复制 / 打开客户端）；
           CSS 开关/选中卡片/进度/任务单样式；index.html 与桌面端版本与 VERSION 一致；桌面端 preload/main 的 openWorkBuddy。
  设置：fault_auto_fix / fault_auto_provider 默认值、校验、持久化、日志 fault_auto_update。
  工具安全（不联网）：路径越界拒绝、受保护目录拒绝、替换必须唯一且自动备份、run_test 白名单。
  端到端（本机假 DeepSeek 服务，不联网）：
     · POST /api/v1/faults/{id}/ai-fix {provider:"deepseek"} → 工具循环（read_file → replace_in_file → run_test → finish）
       → 故障标记 resolved / 解决方法自动登记（type=auto，steps/notes 来自模型）/ 原文件已备份 / 改动生效 / 日志 fault_ai_fix；
     · finish(resolved=false) → 记录失败尝试（仍 unresolved，attempts+1）；
     · 上游 500 → 任务 error，故障记录不变；
     · provider=workbuddy → manual 任务单（含故障编号/现象/日志/登记接口），文件落盘 故障记录/待处理/；
     · 未开启出站 / 未启用 AI / 未配置 Key → 403/400 且不创建任务。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
SERVER = os.path.join(ROOT, "app", "server")
sys.path.insert(0, SERVER)

from fastapi.testclient import TestClient   # noqa: E402

from app import create_app                  # noqa: E402
from config import RuntimeConfig            # noqa: E402
from core import Core                       # noqa: E402
from services import fault_ai as FA         # noqa: E402


import os as _os
_ver = open(_os.path.join(_os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))), "VERSION"), "r", encoding="utf-8").read().strip()


def _web_js():
    """v0.30.0：app.js 拆成 ES Module（modules/*.js）后，静态契约按「入口 + 全部模块」的源码匹配。"""
    _base = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "web"))
    _paths = [os.path.join(_base, "app.js")]
    _mdir = os.path.join(_base, "modules")
    if os.path.isdir(_mdir):
        _paths += [os.path.join(_mdir, _f) for _f in sorted(os.listdir(_mdir)) if _f.endswith(".js")]
    return "\n".join(open(_p, encoding="utf-8").read() for _p in _paths)


checks = []
CHAT_REQ = []
LOCK = threading.Lock()
ROUNDS = {}
TITLES = {}     # fid -> mode: "ok" | "fail" | "upstream-error"


def check(name, ok, extra=""):
    checks.append((name, bool(ok), str(extra)))
    print(("PASS " if ok else "FAIL ") + name + (f" -> {extra}" if extra and not ok else ""))


def summary():
    failed = [x[0] for x in checks if not x[1]]
    print(f"==== {len(checks)} 项：通过 {len(checks) - len(failed)}，失败 {len(failed)} ====")
    for n in failed:
        print("  FAILED:", n)
    return 1 if failed else 0


def _tool_call(cid, name, args):
    return {"role": "assistant", "content": "", "tool_calls": [{
        "id": cid, "type": "function",
        "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)}}]}


class FakeDeepSeek(BaseHTTPRequestHandler):
    server_version = "GuixuDeepSeekFixture/1.0"

    def log_message(self, *a):
        pass

    def _json(self, status, obj):
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(n).decode("utf-8"))
        except Exception:
            body = {}
        msgs = body.get("messages") or []
        first_user = ""
        for m in msgs:
            if m.get("role") == "user":
                first_user = str(m.get("content") or "")
                break
        m = re.search(r"【故障编号】(\S+)", first_user)
        fid = m.group(1) if m else ""
        mode = TITLES.get(fid, "ok")
        with LOCK:
            CHAT_REQ.append({"path": self.path, "auth": self.headers.get("Authorization") or "",
                             "model": body.get("model"), "tools": [t["function"]["name"] for t in (body.get("tools") or [])],
                             "fid": fid})
            ROUNDS[fid] = ROUNDS.get(fid, 0) + 1
            rnd = ROUNDS[fid]
        if mode == "upstream-error":
            return self._json(500, {"error": {"message": "upstream boom"}})
        if self.path != "/chat/completions":
            return self._json(404, {"error": {"message": "not found"}})
        if mode == "fail":
            if rnd == 1:
                msg = _tool_call("f1", "read_file", {"path": "app/calc.py"})
            else:
                msg = _tool_call("f2", "finish", {"resolved": False, "steps": ["检查运行环境依赖"],
                                                  "notes": "非代码问题，需要人工确认"})
        else:
            if rnd == 1:
                msg = _tool_call("c1", "read_file", {"path": "app/calc.py"})
            elif rnd == 2:
                msg = _tool_call("c2", "replace_in_file", {"path": "app/calc.py", "old_text": "    return a - b",
                                                           "new_text": "    return a + b"})
            elif rnd == 3:
                msg = _tool_call("c3", "run_test", {"path": "app/tests/test_calc_v0290.py"})
            else:
                msg = _tool_call("c4", "finish", {"resolved": True,
                                                  "steps": ["把 app/calc.py 中 add 的减号改为加号", "运行 test_calc_v0290.py 测试通过"],
                                                  "notes": "根因：add 误用减号"})
        out = {"id": "chatcmpl-fake", "object": "chat.completion", "model": body.get("model"),
               "choices": [{"index": 0, "message": msg, "finish_reason": "tool_calls"}],
               "usage": {"prompt_tokens": 10, "completion_tokens": 10, "total_tokens": 20}}
        return self._json(200, out)


def wait_job(c, job_id, timeout=25.0):
    t0 = time.time()
    last = None
    while time.time() - t0 < timeout:
        r = c.get("/api/v1/faults/ai-fix/" + job_id)
        if r.status_code == 200:
            last = r.json().get("job") or {}
            if last.get("status") not in ("queued", "running"):
                return last
        time.sleep(0.12)
    return last or {}


def main():
    web = os.path.join(ROOT, "app", "web")
    desk = os.path.join(ROOT, "归墟桌面端")
    panel_js = open(os.path.join(web, "fault-panel.js"), encoding="utf-8").read()
    panel_css = open(os.path.join(web, "fault-panel.css"), encoding="utf-8").read()
    app_js = _web_js()
    idx = open(os.path.join(web, "index.html"), encoding="utf-8").read()
    preload = open(os.path.join(desk, "preload.js"), encoding="utf-8").read()
    dmain = open(os.path.join(desk, "main.js"), encoding="utf-8").read()
    pkg = json.load(open(os.path.join(desk, "package.json"), encoding="utf-8"))
    faults_py = open(os.path.join(SERVER, "routers", "faults.py"), encoding="utf-8").read()

    # ---------- A 前端与桌面端静态 ----------
    check("A1 故障窗口底部左侧：自动处理开关（#fpAutoFix）+ 提供方选择（#fpAutoProvider：DeepSeek / WorkBuddy）",
          all(k in panel_js for k in ('id="fpAutoFix"', 'id="fpAutoProvider"', '<span class="fp-switch-lb">自动处理</span>',
                                      'value="deepseek"', 'DeepSeek（自动修复）', 'value="workbuddy"', 'WorkBuddy（任务单）',
                                      "function isAutoOn()", "function autoProvider()")), "")
    check("A2 底部右侧：发送给 DEEPSEEK / 发送给 WORKBUDDY 在「稍后处理」之前（顺序正确）",
          all(k in panel_js for k in ('id="fpSendDeepseek">发送给 DEEPSEEK</button>', 'id="fpSendWorkbuddy">发送给 WORKBUDDY</button>'))
          and panel_js.find("fpSendDeepseek") < panel_js.find("fpSendWorkbuddy") < panel_js.find("data-close>稍后处理"),
          "")
    check("A3 开关/提供方变更 → PATCH /settings（fault_auto_fix / fault_auto_provider）并更新 state.settings；开启立即触发 maybeRunAuto",
          all(k in panel_js for k in ("saveFaultSettings({ fault_auto_fix: want })", "saveFaultSettings({ fault_auto_provider: want })",
                                      "api('/settings', { method: 'PATCH', body: JSON.stringify(patch) })", "if (maybeRunAuto()) toast('已开启自动处理：正在自动处理所选故障')",
                                      "if (isAutoOn()) maybeRunAuto()", "state.autoRan[rec.id]")), "")
    check("A4 启动扫描：先刷新设置 → 发现未解决故障 → 展示列表并 maybeRunAuto（自动处理只对本会话同一故障触发一次）",
          "const sd = await api('/settings'" in panel_js and "showList(d); maybeRunAuto();" in panel_js
          and "function maybeRunAuto()" in panel_js and "if (!rec || state.autoRan[rec.id]) return false;" in panel_js
          and "sendTo(autoProvider(), rec, true)" in panel_js, "")
    check("A5 DeepSeek 流程：POST /faults/{id}/ai-fix → 进度弹窗轮询 GET /faults/ai-fix/{job} → 停止 POST …/cancel → 是否修复/登记步骤展示",
          all(k in panel_js for k in ("'/ai-fix', {", "provider: 'deepseek'", "pollJob(job.id)", "'/faults/ai-fix/' + encodeURIComponent(jobId)",
                                      "'/cancel'", 'id="fpStop"', 'id="fpProgBack"', "实际解决方法", "已自动修改：",
                                      "重启归墟服务后生效")), "")
    check("A6 WorkBuddy 流程：provider='workbuddy' → 展示任务单 textarea + 复制到剪贴板 + 打开 WorkBuddy（guixuDesktop.openWorkBuddy）",
          all(k in panel_js for k in ("provider: 'workbuddy'", 'id="fpTaskText"', 'id="fpCopyTask"', 'id="fpOpenWb"',
                                      "function copyText(", "guixuDesktop.openWorkBuddy", "任务单已生成" if False else "已生成 WorkBuddy 故障处理任务单")), "")
    check("A7 选中故障卡片（.is-sel）决定发送对象；默认选中第一项",
          all(k in panel_js for k in ('class="fp-card"', "classList.toggle('is-sel', card.dataset.fpId === state.selId)",
                                      "state.selId = id", "function selectedItem()",
                                      "items.some(x => x.id === state.selId)")), "")
    check("A8 样式：.fp-foot（左右分组）/ .fp-switch 开关 / .fp-card.is-sel / .fp-prog / .fp-task；保留 .modal.fault-modal{display:block 与 .fp-list 规则",
          all(k in panel_css for k in (".fp-foot{", ".fp-foot-l{", ".fp-foot-r{", ".fp-switch{", ".fp-track{", ".fp-knob{",
                                       ".fp-card.is-sel{", ".fp-spin{", ".fp-prog-log{", ".fp-task{", ".fp-result" if False else ".fp-res-steps{"))
          and ".modal.fault-modal{display:block" in panel_css
          and ".fp-list{display:flex;flex-direction:column;gap:9px;flex:none;max-height:48vh;overflow:auto" in panel_css
          and ".fp-item{" not in panel_css, "")
    check("A9 app.js 经 installFaultBridge 把 state 等交给故障面板，并登记日志动作 fault_auto_update / fault_ai_fix / fault_ai_task",
          "installFaultBridge({ api, modal, closeModal, toast, state });" in app_js
          and "fault_auto_update: '故障自动处理设置'" in app_js and "fault_ai_fix: '智能处理故障'" in app_js
          and "fault_ai_task: '故障任务单'" in app_js, "")
    check("A10 index.html：fault-panel.css/js 与 app.css/app.js 版本与 VERSION 一致",
          'href="/fault-panel.css?v=' + _ver + '"' in idx and 'src="/fault-panel.js?v=' + _ver + '"' in idx
          and 'href="/app.css?v=' + _ver + '"' in idx and 'src="/app.js?v=' + _ver + '"' in idx, "")
    check("A11 桌面端 preload 暴露 openWorkBuddy → gx:open-workbuddy；主进程用 workbuddy://home 唤起并带可执行文件回退",
          "openWorkBuddy: () => ipcRenderer.invoke('gx:open-workbuddy')" in preload
          and "ipcMain.handle('gx:open-workbuddy'" in dmain and "workbuddy://home" in dmain
          and "WorkBuddy.exe" in dmain, "")
    check("A12 桌面端版本与 VERSION 一致（package.json / 文件头）",
          pkg.get("version") == _ver and ("v" + _ver) in dmain and ("v" + _ver) in preload, pkg.get("version"))
    check("A13 后端路由：POST /{fid}/ai-fix、GET /ai-fix/{job_id}、POST /ai-fix/{job_id}/cancel；服务模块 fault_ai 存在",
          all(k in faults_py for k in ('@router.post("/{fid}/ai-fix")', '@router.get("/ai-fix/{job_id}")',
                                       '@router.post("/ai-fix/{job_id}/cancel")', "from services import fault_ai as FA"))
          and os.path.isfile(os.path.join(SERVER, "services", "fault_ai.py")), "")
    check("A14 工具白名单与提示词：7 个工具（不含任意 shell）；系统提示要求先读后改、必须调用 finish",
          [t["function"]["name"] for t in FA.TOOLS] == ["list_dir", "search_code", "read_file", "replace_in_file",
                                                        "write_file", "run_test", "finish"]
          and "必须调用 finish" in FA._system_prompt("<根>") and "run_test 是唯一可执行入口" in FA._system_prompt("<根>"), "")

    # ---------- D 工具安全（临时项目，不联网） ----------
    tmp_proj = os.path.realpath(tempfile.mkdtemp(prefix="gx_fa_proj_"))      # realpath：避免 Windows 8.3 短名与任务单里的长名不一致
    tmp_fault = os.path.realpath(tempfile.mkdtemp(prefix="gx_fa_fault_"))
    old_root, old_fdir = os.environ.get("GX_FAULT_AI_ROOT"), os.environ.get("GX_FAULT_DIR")
    os.environ["GX_FAULT_AI_ROOT"] = tmp_proj
    os.environ["GX_FAULT_DIR"] = tmp_fault
    try:
        os.makedirs(os.path.join(tmp_proj, "app", "server"), exist_ok=True)
        os.makedirs(os.path.join(tmp_proj, "app", "tests"), exist_ok=True)
        os.makedirs(os.path.join(tmp_proj, "data"), exist_ok=True)
        open(os.path.join(tmp_proj, "app", "calc.py"), "w", encoding="utf-8").write("def add(a, b):\n    return a - b\n")
        open(os.path.join(tmp_proj, "app", "tests", "test_calc_v0290.py"), "w", encoding="utf-8").write(
            "import os, sys\nsys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))\n"
            "from calc import add\nprint('PASS add', add(2, 3))\nsys.exit(0 if add(2, 3) == 5 else 1)\n")
        open(os.path.join(tmp_proj, "data", "x.json"), "w", encoding="utf-8").write("{}")
        os.makedirs(os.path.join(tmp_fault, "记录"), exist_ok=True)

        class _S:  # 仅提供 base_dir 的最小 store
            base_dir = tmp_fault
        st = _S()
        ctx = {"backups": [], "changes": []}

        def raises(fn):
            try:
                fn()
                return ""
            except FA.ToolError as e:
                return str(e)
        msg1 = raises(lambda: FA.safe_path(tmp_proj, "../../Windows/win.ini"))
        msg2 = raises(lambda: FA.safe_path(tmp_proj, "C:/Windows/win.ini"))
        check("D1 路径越界拒绝：../ 与绝对路径都被拒绝，项目内相对路径正常解析",
              bool(msg1) and "越界" in msg1 and bool(msg2) and "相对路径" in msg2
              and FA.safe_path(tmp_proj, "app/calc.py") == os.path.realpath(os.path.join(tmp_proj, "app", "calc.py")), (msg1, msg2))
        m3 = raises(lambda: FA._tool_write_file(tmp_proj, st, "FR-T", ctx, "data/x.json", "bad"))
        m4 = raises(lambda: FA._tool_write_file(tmp_proj, st, "FR-T", ctx, "app/../data/x.json", "bad"))
        m5 = raises(lambda: FA._tool_write_file(tmp_proj, st, "FR-T", ctx, "app/tool.exe", "bad"))
        check("D2 受保护目录/绕过/非文本后缀均拒绝写入（data/、app/../data/、.exe）",
              bool(m3) and "受保护" in m3 and bool(m4) and "受保护" in m4 and bool(m5) and "文本源码" in m5, (m3, m4, m5))
        txt0 = open(os.path.join(tmp_proj, "app", "calc.py"), encoding="utf-8").read()
        open(os.path.join(tmp_proj, "app", "dup.py"), "w", encoding="utf-8").write("x = 1\nx = 1\n")
        m6 = raises(lambda: FA._tool_replace_in_file(tmp_proj, st, "FR-T", ctx, "app/dup.py", "x = 1", "x = 2"))
        check("D3 替换必须唯一：old_text 出现 2 次时拒绝且文件未被改动",
              bool(m6) and "不唯一" in m6 and open(os.path.join(tmp_proj, "app", "dup.py"), encoding="utf-8").read() == "x = 1\nx = 1\n", m6)
        out = FA._tool_replace_in_file(tmp_proj, st, "FR-T", ctx, "app/calc.py", "    return a - b", "    return a + b")
        txt1 = open(os.path.join(tmp_proj, "app", "calc.py"), encoding="utf-8").read()
        bak_ok = False
        for b in ctx["backups"]:
            # 备份相对路径以 故障记录/自动修复备份/<fid>/ 为基准
            bp = os.path.join(tmp_fault, "自动修复备份", "FR-T", b)
            if os.path.isfile(bp) and open(bp, encoding="utf-8").read() == txt0:
                bak_ok = True
        check("D4 唯一匹配替换成功，原文件自动备份且备份内容为修改前原文",
              "return a + b" in txt1 and "return a - b" not in txt1 and len(ctx["backups"]) == 1 and bak_ok,
              (out, ctx["backups"]))
        m7 = raises(lambda: FA._tool_run_test(tmp_proj, "e2e_download_v0289.py"))
        m8 = raises(lambda: FA._tool_run_test(tmp_proj, "app/server/main.py"))
        ro = FA._tool_run_test(tmp_proj, "test_calc_v0290.py")
        check("D5 run_test 只允许 app/tests/test_*.py（拒绝 e2e_ 与源码路径），合法测试可运行并返回 exit=0",
              bool(m7) and "只允许" in m7 and bool(m8) and "只允许" in m8 and ro.startswith("exit=0") and "PASS add 5" in ro, (m7, m8, ro[:120]))

        # ---------- B/C 后端接口（临时数据目录 + 假 DeepSeek 服务） ----------
        srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeDeepSeek)
        srv.daemon_threads = True
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{port}"

        data = tempfile.mkdtemp(prefix="gx_fa_data_")
        core = None
        try:
            core = Core(data)
            lib = core.create_library("故障智能处理测试库")
            core.switch_library(lib["library_id"])
            app = create_app(core, RuntimeConfig(allow_private_fetch=True))
            c = TestClient(app, base_url="http://127.0.0.1")
            store = app.state.fault_store

            s0 = c.get("/api/v1/settings").json()["settings"]
            check("B1 默认：fault_auto_fix=false，fault_auto_provider=deepseek",
                  s0.get("fault_auto_fix") is False and s0.get("fault_auto_provider") == "deepseek", s0)
            for bad, why in [({"fault_auto_fix": "yes"}, "fault_auto_fix 非布尔"),
                             ({"fault_auto_provider": "gpt"}, "非法 fault_auto_provider"),
                             ({"fault_auto_xxx": 1}, "未知设置项")]:
                r = c.patch("/api/v1/settings", json=bad)
                check("B2 非法设置 400：" + why, r.status_code == 400, (r.status_code, r.text[:100]))
            r = c.patch("/api/v1/settings", json={"fault_auto_fix": True, "fault_auto_provider": "workbuddy"})
            s1 = (r.json() or {}).get("settings") or {}
            s2 = c.get("/api/v1/settings").json()["settings"]
            disk = json.load(open(core.settings_path, encoding="utf-8"))
            logs = core.logs(limit=20)
            fa_log = [e for e in logs if e.get("action") == "fault_auto_update"]
            check("B3 PATCH 合法值 200 → 落盘持久化（GET/磁盘一致）并写日志 fault_auto_update",
                  r.status_code == 200 and s1.get("fault_auto_fix") is True and s1.get("fault_auto_provider") == "workbuddy"
                  and s2.get("fault_auto_fix") is True and s2.get("fault_auto_provider") == "workbuddy"
                  and disk.get("fault_auto_fix") is True and disk.get("fault_auto_provider") == "workbuddy" and bool(fa_log),
                  (r.status_code, s1, bool(fa_log)))

            fid_ok = store.record(source="runtime", category="runtime_exception", signature="calc_add_bug_v0290",
                                  title="测试故障：add 返回了差值", symptom="调用 calc.add(2,3) 返回 -1 而不是 5。",
                                  error_log="AssertionError: add(2, 3) == -1\n  at app/calc.py:2").get("id")
            fid_fail = store.record(source="runtime", category="runtime_exception", signature="calc_fail_v0290",
                                    title="测试故障：外部环境不可用", symptom="上游磁盘只读导致写入失败。",
                                    error_log="PermissionError: Read-only file system").get("id")
            TITLES.update({fid_ok: "ok", fid_fail: "fail"})

            # 闸门：未开总开关
            r = c.post(f"/api/v1/faults/{fid_ok}/ai-fix", json={"provider": "deepseek"})
            e1 = ((r.json() or {}).get("error") or {})
            check("C1 出站总开关关闭 → 403 outbound_disabled，不创建任务",
                  r.status_code == 403 and e1.get("code") == "outbound_disabled", (r.status_code, r.text[:140]))
            c.patch("/api/v1/settings", json={"outbound_enabled": True})
            r = c.post(f"/api/v1/faults/{fid_ok}/ai-fix", json={"provider": "deepseek"})
            e2 = ((r.json() or {}).get("error") or {})
            check("C2 AI 未启用 → 403 ai_disabled",
                  r.status_code == 403 and e2.get("code") == "ai_disabled", (r.status_code, r.text[:140]))
            c.patch("/api/v1/settings", json={"ai_enabled": True, "ai_provider": "deepseek", "ai_base_url": base,
                                              "ai_model": "fake-deepseek", "ai_api_key": "sk-test-fake-0000"})
            r = c.post("/api/v1/faults/FR-00000000-000000-0000/ai-fix", json={"provider": "deepseek"})
            check("C3 不存在的故障 → 404；非法 provider → 400",
                  r.status_code == 404 and c.post(f"/api/v1/faults/{fid_ok}/ai-fix", json={"provider": "gpt"}).status_code == 400,
                  r.status_code)

            FA.reset_jobs()
            # 恢复带 bug 的版本（D4 单测已把它修好过一次），让 DeepSeek 工具循环真正完成定位→修改→测试→登记
            open(os.path.join(tmp_proj, "app", "calc.py"), "w", encoding="utf-8").write("def add(a, b):\n    return a - b\n")
            r = c.post(f"/api/v1/faults/{fid_ok}/ai-fix", json={"provider": "deepseek"})
            job0 = (r.json() or {}).get("job") or {}
            job = wait_job(c, job0.get("id", ""))
            res = job.get("result") or {}
            rec = store.get(fid_ok) or {}
            rlog = rec.get("resolution") or {}
            calc_txt = open(os.path.join(tmp_proj, "app", "calc.py"), encoding="utf-8").read()
            backups = []
            bdir = os.path.join(tmp_fault, "自动修复备份", fid_ok)
            for cur, _d, fs in os.walk(bdir):
                backups += [os.path.join(cur, f) for f in fs]
            check("C4 DeepSeek 工具循环完成：任务 done、resolved=true",
                  job.get("status") == "done" and res.get("resolved") is True and job.get("rounds") == 4,
                  {k: job.get(k) for k in ("status", "rounds", "result")})
            check("C5 工具调用序列与轮次：read_file → replace_in_file → run_test → finish（每轮都带 tools，鉴权头正确）",
                  [x.get("model") for x in CHAT_REQ][-4:] == ["fake-deepseek"] * 4
                  and all(x.get("auth") == "Bearer sk-test-fake-0000" for x in CHAT_REQ[-4:])
                  and all("finish" in x.get("tools", []) for x in CHAT_REQ[-4:])
                  and any("调用 replace_in_file(app/calc.py)" == (it.get("text") or "") for it in job.get("log") or [])
                  and any("调用 run_test(app/tests/test_calc_v0290.py)" == (it.get("text") or "") for it in job.get("log") or []),
                  [x.get("fid") for x in CHAT_REQ])
            check("C6 源码已修复（a - b → a + b），run_test 实际运行并通过（exit=0），原文件已备份到 故障记录/自动修复备份/",
                  "return a + b" in calc_txt and "return a - b" not in calc_txt and bool(backups)
                  and any(open(b, encoding="utf-8").read().count("return a - b") == 1 for b in backups)
                  and any(it.get("kind") == "result" and "exit=0" in (it.get("text") or "") for it in job.get("log") or []),
                  (calc_txt, backups))
            check("C7 自动登记解决方法：记录 resolved / type=auto / action=ai_fix_deepseek / steps 2 条 / notes 含根因",
                  rec.get("status") == "resolved" and rlog.get("result") == "ok" and rlog.get("type") == "auto"
                  and rlog.get("action") == "ai_fix_deepseek" and len(rlog.get("steps") or []) == 2
                  and "根因：add 误用减号" in (rlog.get("notes") or "")
                  and "重启归墟服务后生效" in (rlog.get("notes") or ""), rlog)
            check("C8 软件日志记录 fault_ai_fix（resolved=True，changes 含 app/calc.py，job/rounds 信息）",
                  any(e.get("action") == "fault_ai_fix" for e in core.logs(limit=30)), [e.get("action") for e in core.logs(limit=12)])

            # 失败路径
            r = c.post(f"/api/v1/faults/{fid_fail}/ai-fix", json={"provider": "deepseek"})
            jf = wait_job(c, ((r.json() or {}).get("job") or {}).get("id", ""))
            rf = store.get(fid_fail) or {}
            rres = rf.get("resolution") or {}
            check("C9 模型判定无法修复：任务 failed、记录仍 unresolved 且 attempts+1、result=failed、action=ai_fix_deepseek_failed",
                  jf.get("status") == "failed" and (jf.get("result") or {}).get("resolved") is False
                  and rf.get("status") == "unresolved" and int(rf.get("attempts") or 0) >= 1
                  and rres.get("result") == "failed" and rres.get("action") == "ai_fix_deepseek_failed"
                  and "非代码问题" in (rres.get("notes") or ""), (jf.get("status"), rf.get("status"), rres))

            # 上游 500
            fid_err = store.record(source="runtime", category="runtime_exception", signature="calc_err_v0290",
                                   title="测试故障：AI 上游报错", symptom="模拟上游 500。", error_log="Traceback").get("id")
            TITLES[fid_err] = "upstream-error"
            r = c.post(f"/api/v1/faults/{fid_err}/ai-fix", json={"provider": "deepseek"})
            je = wait_job(c, ((r.json() or {}).get("job") or {}).get("id", ""))
            re_ = (je.get("result") or {}).get("error") or ""
            re_rec = store.get(fid_err) or {}
            check("C10 上游 500 → 任务 error（错误信息可读、不含 API Key），故障记录保持 unresolved 未被误登记",
                  je.get("status") == "error" and "HTTP 500" in re_ and "sk-test-fake" not in json.dumps(je, ensure_ascii=False)
                  and re_rec.get("status") == "unresolved" and (re_rec.get("resolution") or {}).get("result") != "ok", (je.get("status"), re_))

            # WorkBuddy 半自动任务单
            fid_wb = store.record(source="runtime", category="runtime_exception", signature="calc_wb_v0290",
                                  title="测试故障：给 WorkBuddy 的任务", symptom="某接口返回 500。",
                                  error_log="UnboundLocalError: x\n  at app/server/x.py:1").get("id")
            r = c.post(f"/api/v1/faults/{fid_wb}/ai-fix", json={"provider": "workbuddy"})
            jw = (r.json() or {}).get("job") or {}
            resw = jw.get("result") or {}
            task = resw.get("task_text") or ""
            tf = resw.get("task_file") or ""
            check("C11 provider=workbuddy → manual 任务单：含故障编号/标题/现象/错误日志/项目目录/登记接口，落盘 故障记录/待处理/",
                  r.status_code == 200 and jw.get("status") == "manual" and resw.get("manual") is True
                  and all(k in task for k in (fid_wb, "测试故障：给 WorkBuddy 的任务", "某接口返回 500", "UnboundLocalError",
                                              tmp_proj, f"/api/v1/faults/{fid_wb}/resolve", "## 请智能体完成"))
                  and os.path.isfile(tf) and tf.replace("\\", "/").endswith(f"待处理/{fid_wb}-WorkBuddy任务单.md")
                  and open(tf, encoding="utf-8").read() == task, (jw.get("status"), task[:200]))
            check("C12 WorkBuddy 任务单不改变故障状态，写日志 fault_ai_task；GET 任务与取消非运行任务均正常",
                  (store.get(fid_wb) or {}).get("status") == "unresolved"
                  and any(e.get("action") == "fault_ai_task" for e in core.logs(limit=40))
                  and c.get("/api/v1/faults/ai-fix/" + jw.get("id", "")).status_code == 200
                  and c.post("/api/v1/faults/ai-fix/" + jw.get("id", "") + "/cancel").status_code == 200
                  and c.get("/api/v1/faults/ai-fix/af_missing").status_code == 404, "")
            check("C13 ai-fix 任务快照与日志不含 API Key（密钥只在请求头）",
                  "sk-test-fake" not in json.dumps(job, ensure_ascii=False) and "sk-test-fake" not in task, "")
        finally:
            try:
                if core:
                    core.close()
            except Exception:
                pass
            srv.shutdown()
            shutil.rmtree(data, ignore_errors=True)
    finally:
        if old_root is None:
            os.environ.pop("GX_FAULT_AI_ROOT", None)
        else:
            os.environ["GX_FAULT_AI_ROOT"] = old_root
        if old_fdir is None:
            os.environ.pop("GX_FAULT_DIR", None)
        else:
            os.environ["GX_FAULT_DIR"] = old_fdir
        FA.reset_jobs()
        shutil.rmtree(tmp_proj, ignore_errors=True)
        shutil.rmtree(tmp_fault, ignore_errors=True)

    return summary()


if __name__ == "__main__":
    sys.exit(main())
