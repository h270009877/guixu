# -*- coding: utf-8 -*-
"""v0.37 端到端验收：连点「提取问答」只开一个插件窗口 + 关闭全部插件优雅收尾（隔离环境，不动 8765）。

隔离环境：
  - 服务：app/server/main.py --port 8786 --data <临时数据目录>（GX_QA_BASE 指向它，GX_QA_USERDATA 独立）
  - 真插件：plugins/qa-extract 的 Electron 窗口（独立 userData，单实例锁不与用户窗口冲突）

断言：
  A 服务就绪
  B 3 个并发 launch：只起 1 个插件进程；1 个「提取问答」窗口；其余请求 reused 同一个 pid
  C 再过 3 秒仍只有 1 个窗口（不会延迟多开）；launch-status running 且 pid 一致；日志只有 1 条 skill_launch、无 skill_launch_failed
  D 再次 launch 仍复用同一 pid（不新开）
  E close-all：closed=1、forced=False（优雅关闭）、窗口消失、状态回 idle；日志有 skill_close
  F 关完再开：新 pid、1 个窗口；再 close-all 同样优雅关掉（可重复）

运行：plugins/qa-extract 目录下  ../../app/.venv/Scripts/python.exe tests/e2e_v037.py [--keep]
"""
import ctypes
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
GUIXU = os.path.dirname(os.path.dirname(PLUGIN))
PY = os.path.join(GUIXU, "app", ".venv", "Scripts", "python.exe")
SERVER = os.path.join(GUIXU, "app", "server", "main.py")
PORT = int(os.environ.get("GX_QA_E2E037_PORT") or 8786)
BASE = "http://127.0.0.1:%d" % PORT
WS_DIR = os.environ.get("GX_QA_E2E037_DIR") or r"F:\WORK\2026-12-28-15-21-02\.workbuddy\qa_e2e_v037"
DATA_DIR = os.path.join(WS_DIR, "data")
QA_UD = os.path.join(WS_DIR, "qa-ud")
SVC_LOG = os.path.join(WS_DIR, "service.log")
RESULT_JSON = os.path.join(WS_DIR, "验收结果.json")
KEEP = "--keep" in sys.argv
BAD_PREFIX = ("WORKBUDDY_", "CODEBUDDY_", "LSBOX_", "SANDBOX")

u32 = ctypes.windll.user32
RESULTS = []


def clean_env(extra=None):
    env = {}
    for k, v in os.environ.items():
        if k.upper().startswith(BAD_PREFIX) or k in ("ELECTRON_RUN_AS_NODE", "NODE_PATH", "GX_NO_PLUGIN_SCAN"):
            continue
        env[k] = v
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    if extra:
        env.update(extra)
    return env


def check(name, cond, detail=""):
    RESULTS.append({"name": name, "ok": bool(cond), "detail": str(detail)[:400]})
    print(("  ok   " if cond else "  FAIL ") + name + ((" :: " + str(detail)[:300]) if (detail and not cond) else ""), flush=True)
    return bool(cond)


def section(t):
    print("\n== " + t, flush=True)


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


def qa_windows():
    out = []
    proto = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def cb(h, _l):
        try:
            if u32.IsWindowVisible(h):
                n = u32.GetWindowTextLengthW(h)
                if n:
                    b = ctypes.create_unicode_buffer(n + 2)
                    u32.GetWindowTextW(h, b, n + 2)
                    if b.value.strip() == "提取问答":
                        pid = ctypes.c_ulong(0)
                        u32.GetWindowThreadProcessId(h, ctypes.byref(pid))
                        out.append((int(h), int(pid.value)))
        except Exception:
            pass
        return True

    u32.EnumWindows(proto(cb), 0)
    return out


def qa_main_pids():
    out = subprocess.run(["powershell", "-NoProfile", "-Command",
                          "Get-CimInstance Win32_Process -Filter \"Name='electron.exe'\" | Where-Object { $_.CommandLine -match 'qa-extract' -and $_.CommandLine -notmatch '--type=' } | ForEach-Object { $_.ProcessId }"],
                         capture_output=True, text=True)
    return sorted(int(x) for x in out.stdout.split() if x.strip().isdigit())


def log_actions():
    acts = []
    lg = os.path.join(DATA_DIR, "日志", "软件日志.jsonl")
    if os.path.exists(lg):
        with open(lg, encoding="utf-8") as f:
            for ln in f:
                ln = ln.strip()
                if not ln:
                    continue
                try:
                    d = json.loads(ln)
                except Exception:
                    continue
                acts.append((d.get("action"), d.get("detail") or {}))
    return acts


def count_action(acts, name):
    return sum(1 for a, _ in acts if a == name)


def safe_rm(path):
    try:
        shutil.rmtree(path)
        return True
    except Exception:
        pass
    try:
        subprocess.run(["cmd", "/c", "rd", "/s", "/q", path], capture_output=True)
    except Exception:
        pass
    return not os.path.exists(path)


def main():
    svc = None
    try:
        if os.path.exists(WS_DIR):
            safe_rm(WS_DIR)
        os.makedirs(WS_DIR, exist_ok=True)

        section("A 隔离服务启动（端口 %d）" % PORT)
        if os.path.exists(SVC_LOG):
            try:
                os.remove(SVC_LOG)
            except OSError:
                pass
        sf = open(SVC_LOG, "ab")
        env = clean_env({"GX_QA_BASE": BASE, "GX_QA_USERDATA": QA_UD, "GX_DESKTOP_WINDOW": "0"})
        svc = subprocess.Popen([PY, SERVER, "--port", str(PORT), "--data", DATA_DIR], cwd=GUIXU, env=env,
                               stdin=subprocess.DEVNULL, stdout=sf, stderr=subprocess.STDOUT, close_fds=True,
                               creationflags=0x08000000)
        sf.close()

        def _h():
            try:
                with urllib.request.urlopen(BASE + "/api/v1/health", timeout=1) as r:
                    return json.loads(r.read().decode("utf-8"))
            except Exception:
                return None

        h = wait_for(_h, 40, 0.4, "health")
        check("A1 服务就绪（health 200）", bool(h and h.get("ok")), svc.poll())
        if not h:
            return

        section("B 连点 3 次 launch → 只开一个窗口")
        res = []

        def _one(i):
            res.append((i,) + http_json("POST", "/api/v1/skills/qa_extract/launch", {}, timeout=40))

        ts = [threading.Thread(target=_one, args=(i,)) for i in range(3)]
        t0 = time.time()
        for t in ts:
            t.start()
        for t in ts:
            t.join(60)
        print("  3 个并发请求用时 %.2fs" % (time.time() - t0))
        ok_res = [b for _, c, b in res if c == 200 and b.get("ok")]
        pids = sorted({int(b.get("pid") or 0) for b in ok_res})
        reused = [b for b in ok_res if b.get("reused")]
        check("B1 3 个请求都成功返回", len(ok_res) == 3, res)
        check("B2 只对应 1 个插件进程号", len(pids) == 1 and pids[0] > 0, pids)
        check("B3 其余请求标记为复用（reused）", len(reused) >= 2, [(b.get("pid"), b.get("reused")) for b in ok_res])
        w = wait_for(lambda: qa_windows() or None, 8, 0.25, "插件窗口出现")
        time.sleep(0.5)
        wins = qa_windows()
        print("  窗口:", wins)
        check("B4 桌面上只有 1 个「提取问答」窗口", len(wins) == 1, wins)
        if wins and pids:
            check("B5 窗口属于返回的那个进程", wins[0][1] == pids[0], (wins, pids))
        mains = qa_main_pids()
        print("  插件主进程:", mains)
        check("B6 插件主进程只有 1 个", len(mains) == 1, mains)

        section("C 稳定后仍是一个窗口 + 状态/日志")
        time.sleep(3.0)
        wins2 = qa_windows()
        check("C1 3 秒后仍只有 1 个窗口（没有延迟多开）", len(wins2) == 1, wins2)
        st_code, st = http_json("GET", "/api/v1/skills/qa_extract/launch-status")
        check("C2 launch-status：running=true 且 pid 一致", st_code == 200 and st.get("running") and int(st.get("pid") or 0) == (pids[0] if pids else -1), st)
        acts = log_actions()
        check("C3 日志只有 1 条 skill_launch", count_action(acts, "skill_launch") == 1, count_action(acts, "skill_launch"))
        check("C4 日志没有 skill_launch_failed", count_action(acts, "skill_launch_failed") == 0, count_action(acts, "skill_launch_failed"))

        section("D 再点一次仍复用同一个插件")
        c4, b4 = http_json("POST", "/api/v1/skills/qa_extract/launch", {})
        check("D1 再次 launch 返回 reused 且 pid 不变", c4 == 200 and b4.get("reused") and int(b4.get("pid") or 0) == (pids[0] if pids else -2), b4)
        check("D2 窗口数仍是 1", len(qa_windows()) == 1, qa_windows())

        section("E close-all 优雅关闭")
        c5, b5 = http_json("POST", "/api/v1/skills/plugins/close-all", {})
        print("  close-all:", str(b5)[:260])
        check("E1 close-all 返回 ok 且 closed>=1", c5 == 200 and b5.get("ok") and int(b5.get("closed") or 0) >= 1, b5)
        rr = (b5.get("results") or [{}])[0]
        check("E2 不是强杀（forced=False）", rr.get("forced") is False, rr)
        gone = wait_for(lambda: (not qa_windows()) or None, 10, 0.25, "窗口消失")
        check("E3 窗口已消失", not qa_windows(), qa_windows())
        st2 = http_json("GET", "/api/v1/skills/qa_extract/launch-status")[1]
        check("E4 状态为已退出（running=false、exit_code=0）", st2.get("running") is False and st2.get("state") in ("exited", "idle") and st2.get("exit_code") in (0, None), st2)
        acts = log_actions()
        check("E5 日志有 skill_close 且无 skill_close_forced", count_action(acts, "skill_close") >= 1 and count_action(acts, "skill_close_forced") == 0,
              (count_action(acts, "skill_close"), count_action(acts, "skill_close_forced")))

        section("F 关完再开（可重复）")
        c6, b6 = http_json("POST", "/api/v1/skills/qa_extract/launch", {})
        pid6 = int(b6.get("pid") or 0)
        check("F1 重新打开成功且是新进程", c6 == 200 and b6.get("ok") and pid6 > 0 and pid6 != (pids[0] if pids else -3), b6)
        wait_for(lambda: qa_windows() or None, 8, 0.25, "插件窗口出现")
        time.sleep(0.5)
        check("F2 只有 1 个窗口", len(qa_windows()) == 1, qa_windows())
        c7, b7 = http_json("POST", "/api/v1/skills/plugins/close-all", {})
        rr7 = (b7.get("results") or [{}])[0]
        check("F3 再次 close-all 优雅关闭", c7 == 200 and int(b7.get("closed") or 0) == 1 and rr7.get("forced") is False, b7)
        check("F4 窗口消失", wait_for(lambda: (not qa_windows()) or None, 10, 0.25, "窗口消失") is not None or not qa_windows(), qa_windows())
    finally:
        try:
            if svc and svc.poll() is None:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(svc.pid)], capture_output=True)
        except Exception:
            pass
        try:
            for pid in qa_main_pids():
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True)
        except Exception:
            pass
        ok_n = sum(1 for r in RESULTS if r["ok"])
        print("\n===== v0.37 E2E：%d/%d 通过 =====" % (ok_n, len(RESULTS)), flush=True)
        try:
            os.makedirs(WS_DIR, exist_ok=True)
            with open(RESULT_JSON, "w", encoding="utf-8") as f:
                json.dump({"time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "port": PORT,
                           "passed": ok_n, "total": len(RESULTS), "results": RESULTS}, f, ensure_ascii=False, indent=1)
        except Exception:
            pass
        if not KEEP:
            safe_rm(WS_DIR)
        sys.stdout.flush()


if __name__ == "__main__":
    main()
