# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟 · 启动自检与故障自愈（仅标准库：依赖没装好、服务还没起来时也能运行）。

做什么：
  1. 启动前自检（preflight）：依赖是否齐全 → 端口状态探测；
  2. 端口被占且不是健康归墟时，先检索 故障记录/ 中相似历史案例；只对白名单进程执行历史成功做法：
       - 残留静态服务器（命令行含 -m http.server）
       - 旧版/僵死的归墟进程（命令行含 app[\\/]server[\\/]main.py）且 /api/v1/health 未返回归墟健康信息
     结束占用进程、等待端口释放；成功/失败都写入故障记录；
  3. 其他程序占用端口：不自动结束，写入一条 unresolved 记录（附相似历史与处理建议）；
  4. 依赖缺失：记录故障并尝试 pip install -r app/requirements.txt；
  5. 运行期未捕获异常：record_runtime_exception() 供 app.py 的 500 处理器调用，按归一化路径+异常类型去重。

命令行（退出码）：
  preflight [--port 8765] [--no-kill] [--json]
      0  端口空闲，可以启动
      10 归墟已在运行（健康检查通过）
      11 自愈成功，端口已释放，可以继续启动
      1  无法自动处理（已写入故障记录）
  doctor [--port 8765] [--json]     只读诊断：端口探测 + 相似历史 + 统计（不结束任何进程）
  list [--limit 20]                 列出故障记录
  search <关键词...>                按相似度检索历史故障
"""
import argparse
import hashlib
import importlib.util
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime

_THIS = os.path.dirname(os.path.abspath(__file__))
_SERVER = os.path.dirname(_THIS)
_APP = os.path.dirname(_SERVER)
if _SERVER not in sys.path:
    sys.path.insert(0, _SERVER)

from services.fault_store import FaultStore, clip  # noqa: E402

IS_WIN = os.name == "nt"
CREATE_NO_WINDOW = 0x08000000 if IS_WIN else 0
REQ_FILE = os.path.join(_APP, "requirements.txt")
BAT_FILE = os.path.join(os.path.dirname(_APP), "启动归墟.bat")
DEP_MODULES = ("fastapi", "uvicorn", "httpx", "trafilatura", "pypdf", "lxml", "docx", "openpyxl", "pptx", "PIL")

HTTP_SERVER_RE = re.compile(r"(?:^|\s)-m\s+http\.server(?:\s|$)", re.I)
GUXU_RE = re.compile(r"app[\\/]+server[\\/]+main\.py", re.I)
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
_CMD_CACHE = {}


def _now():
    return datetime.now().astimezone().replace(microsecond=0).isoformat()


# ---------------- 进程/端口基础探测 ----------------
def _connectable(port, host="127.0.0.1", timeout=0.45):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        return s.connect_ex((host, int(port))) == 0
    except OSError:
        return False
    finally:
        try:
            s.close()
        except OSError:
            pass


def fetch_health(port, timeout=2.0):
    """GET /api/v1/health：只有返回 JSON 且 {"ok": true, "name": "归墟"} 才算健康归墟。"""
    info = {"http": None, "ok": False, "name": "", "version": "", "error": ""}
    req = urllib.request.Request("http://127.0.0.1:%d/api/v1/health" % int(port),
                                 headers={"Accept": "application/json"})
    try:
        with _OPENER.open(req, timeout=timeout) as r:
            info["http"] = getattr(r, "status", 200)
            raw = r.read(65536)
    except urllib.error.HTTPError as e:
        info["http"] = e.code
        info["error"] = "HTTP %d" % e.code
        try:
            e.read(2048)
        except Exception:
            pass
        return info
    except Exception as e:
        info["error"] = str(e)[:200]
        return info
    try:
        data = json.loads(raw.decode("utf-8", "replace"))
    except Exception:
        info["error"] = "健康检查返回不是 JSON（很可能是其他程序的页面）"
        return info
    if not isinstance(data, dict):
        info["error"] = "健康检查返回格式不是归墟"
        return info
    info["name"] = str(data.get("name") or "")
    info["version"] = str(data.get("version") or "")
    info["ok"] = bool(data.get("ok")) and info["name"] == "归墟"
    if not info["ok"]:
        info["error"] = "健康检查未通过（有响应但不是归墟服务）"
    return info


def probe_port(port):
    if not _connectable(port):
        return {"state": "free", "port": int(port), "listening": False, "health": None}
    h = fetch_health(port)
    return {"state": "guxu_ok" if h["ok"] else "unresponsive", "port": int(port),
            "listening": True, "health": h}


def listening_pids(port):
    """本机监听指定 TCP 端口的进程 PID 列表（Windows: netstat -ano；POSIX: ss/lsof）。"""
    pids = []
    want = str(int(port))
    try:
        if IS_WIN:
            r = subprocess.run(["netstat", "-ano"], capture_output=True, timeout=10,
                               creationflags=CREATE_NO_WINDOW)
            text = r.stdout.decode("gbk", "replace")
            for line in text.splitlines():
                parts = line.split()
                if len(parts) < 5 or not parts[0].upper().startswith("TCP"):
                    continue
                if parts[3].upper() != "LISTENING":
                    continue
                if parts[1].rsplit(":", 1)[-1] != want:
                    continue
                if parts[4].isdigit():
                    p = int(parts[4])
                    if p and p not in pids:
                        pids.append(p)
        else:
            r = subprocess.run(["ss", "-ltnp"], capture_output=True, timeout=10)
            for line in r.stdout.decode("utf-8", "replace").splitlines():
                if (":%s " % want) in line or line.rstrip().endswith(":%s" % want):
                    for m in re.finditer(r"pid=(\d+)", line):
                        p = int(m.group(1))
                        if p not in pids:
                            pids.append(p)
    except Exception:
        pass
    return pids


def process_cmdline(pid, timeout=12):
    """取进程命令行（失败返回空串；仅缓存非空结果，避免偶发失败被永久记住）。"""
    pid = int(pid)
    if pid in _CMD_CACHE:
        return _CMD_CACHE[pid]
    cmd = ""
    try:
        if IS_WIN:
            ps = ("$p=Get-CimInstance Win32_Process -Filter 'ProcessId=%d'; "
                  "if($p){[Console]::OutputEncoding=[Text.Encoding]::UTF8; $p.CommandLine}" % pid)
            for _ in range(4):                       # 偶发为空（PowerShell 冷启动/被杀软拖慢）时多重试几次
                r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                                   capture_output=True, timeout=timeout, creationflags=CREATE_NO_WINDOW)
                cmd = r.stdout.decode("utf-8", "replace").strip()
                if cmd:
                    break
                time.sleep(0.3)
            if not cmd:
                r2 = subprocess.run(["wmic", "process", "where", "processid=%d" % pid,
                                     "get", "CommandLine", "/value"],
                                    capture_output=True, timeout=timeout, creationflags=CREATE_NO_WINDOW)
                for line in r2.stdout.decode("gbk", "replace").splitlines():
                    if line.lower().startswith("commandline="):
                        cmd = line.split("=", 1)[1].strip()
        else:
            with open("/proc/%d/cmdline" % pid, "rb") as f:
                cmd = f.read().replace(b"\0", b" ").decode("utf-8", "replace").strip()
    except Exception:
        cmd = ""
    if cmd:
        _CMD_CACHE[pid] = cmd
    return cmd


def classify_process(pid):
    cmd = process_cmdline(pid)
    if not cmd:
        kind = "unknown"
    elif GUXU_RE.search(cmd):
        kind = "guxu"
    elif HTTP_SERVER_RE.search(cmd):
        kind = "http_server"
    else:
        kind = "other"
    return {"pid": int(pid), "cmdline": clip(cmd, 400), "kind": kind}


def kill_pid(pid, timeout=10):
    """结束单个进程；返回是否已成功发出结束请求。"""
    pid = int(pid)
    if IS_WIN:
        try:
            r = subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True,
                               timeout=timeout, creationflags=CREATE_NO_WINDOW)
            return r.returncode == 0
        except Exception:
            return False
    try:
        os.kill(pid, 15)
        time.sleep(0.3)
        try:
            os.kill(pid, 9)
        except OSError:
            pass
        return True
    except OSError:
        return False


def wait_free(port, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        if not _connectable(port):
            return True
        time.sleep(0.2)
    return not _connectable(port)


# ---------------- 依赖检查与安装 ----------------
def missing_dependencies():
    out = []
    for m in DEP_MODULES:
        try:
            if importlib.util.find_spec(m) is None:
                out.append(m)
        except Exception:
            out.append(m)
    return out


def ensure_dependencies(store=None, auto_install=True):
    """依赖缺失时记录故障并尝试 pip install -r app/requirements.txt。"""
    miss = missing_dependencies()
    out = {"ok": True, "missing": miss, "installed": False, "record_id": "", "actions": []}
    if not miss:
        return out
    store = store or FaultStore()
    cmd = [sys.executable, "-m", "pip", "install", "-r", REQ_FILE]
    log = "缺失依赖模块：" + ", ".join(miss) + "\n执行：" + " ".join(cmd) + "\n"
    ok = False
    if auto_install and os.path.isfile(REQ_FILE):
        try:
            r = subprocess.run(cmd, capture_output=True, timeout=900, creationflags=CREATE_NO_WINDOW)
            log += "exit=%s\n" % r.returncode
            log += r.stdout.decode("utf-8", "replace")[-3000:] + "\n" + r.stderr.decode("utf-8", "replace")[-3000:]
            ok = r.returncode == 0
        except Exception as e:
            log += "安装异常：%s\n" % e
        still = missing_dependencies()
        ok = ok and not still
    else:
        still = miss
        log += "未尝试自动安装（auto_install=False 或 requirements.txt 缺失）\n"
    steps = ["执行 %s -m pip install -r %s" % (sys.executable, REQ_FILE),
             "重新检查依赖：" + ", ".join(DEP_MODULES)]
    rec = store.record(
        source="startup", category="dependency_missing", signature="dependency_missing",
        title="Python 依赖缺失，无法启动服务",
        symptom="缺少运行依赖模块：%s；直接运行 app\\server\\main.py 会提示 ModuleNotFoundError。" % ", ".join(miss),
        error_log=log,
        evidence={"missing": miss, "python": sys.executable, "requirements": REQ_FILE,
                  "auto_install": bool(auto_install)},
        resolution={"type": "auto" if auto_install else "manual", "action": "pip_install_requirements",
                    "steps": steps, "result": "ok" if ok else "failed",
                    "notes": "安装成功且依赖复查通过" if ok else "自动安装未成功，请检查网络后手动执行 pip install"},
        status="resolved" if ok else "unresolved",
        tags=["启动", "依赖", "pip"],
    )
    out.update(ok=bool(ok), installed=bool(ok), still_missing=still, record_id=rec["id"])
    out["actions"].append({"action": "pip_install_requirements", "ok": bool(ok), "record_id": rec["id"]})
    return out


# ---------------- 启动自检与自愈 ----------------
def _recent_history(store, text, category=None, signature=None, limit=3):
    ms = store.search(text=text, category=category, signature=signature, limit=limit)
    out = []
    for m in ms:
        r = m["record"]
        out.append({"id": r["id"], "title": r["title"], "score": m["score"],
                    "status": r["status"], "action": r.get("resolution", {}).get("action", ""),
                    "steps": list(r.get("resolution", {}).get("steps", []))[:4]})
    return out


def heal_startup(port=8765, store=None, allow_kill=True, check_deps=True, source="startup"):
    """启动前自检 + 按历史经验自愈；返回 {code, state, healed, actions, record_id, history, message, ...}。

    退出码：0 空闲可启动；10 归墟已在运行；11 自愈成功端口已释放；1 无法自动处理（已记录）。
    """
    port = int(port)
    store = store or FaultStore()
    out = {"port": port, "code": 0, "state": "free", "healed": False, "actions": [],
           "record_id": "", "history": [], "message": "", "probe": None, "processes": []}

    if check_deps:
        dep = ensure_dependencies(store)
        out["actions"].extend(dep.get("actions") or [])
        if not dep["ok"]:
            out.update(code=1, state="deps_missing", record_id=dep.get("record_id") or "",
                       message="Python 依赖缺失且自动安装未成功；已写入故障记录 " + (dep.get("record_id") or ""))
            return out

    pr = probe_port(port)
    out["probe"] = {"state": pr["state"], "health": pr.get("health")}
    if pr["state"] == "free":
        out["message"] = "端口 %d 空闲，可以启动。" % port
        return out
    if pr["state"] == "guxu_ok":
        out.update(code=10, state="guxu_running",
                   message="归墟服务已在 %d 端口运行（v%s），无需重复启动。" % (port, pr["health"].get("version", "")))
        return out

    health = pr.get("health") or {}
    pids = listening_pids(port)
    infos = [classify_process(pid) for pid in pids]
    # 取不到命令行时会判为 unknown（既不能确认白名单、也不能贸然结束进程）。
    # CI / 冷启动机器上 PowerShell 首轮可能返回空，短暂重试分类，避免把 http.server 误判成 other。
    for _ in range(2):
        if not any(i["kind"] == "unknown" for i in infos):
            break
        time.sleep(0.3)
        infos = [classify_process(pid) for pid in pids]
    out["processes"] = infos
    kinds = {i["kind"] for i in infos}
    desc = "; ".join("%s(pid=%s, %s): %s" % (i["kind"], i["pid"], "cmdline", i["cmdline"]) for i in infos) or "未取到监听进程 PID"
    sig = "stale_guxu_instance" if (kinds and kinds <= {"guxu"}) else "port_occupied_foreign"
    cat = "stale_service" if sig == "stale_guxu_instance" else "port_occupied"
    signal_text = "端口 %d 被占用 无法启动 8765 %s %s" % (port, health.get("error", ""), " ".join(i["cmdline"] for i in infos))
    out["history"] = _recent_history(store, signal_text, category=cat, signature=sig, limit=3)
    evidence = {"port": port, "listening": True, "health": health, "processes": infos,
                "pid": pids[0] if len(pids) == 1 else 0,
                "cmdline": infos[0]["cmdline"] if len(infos) == 1 else "",
                "history_matches": [h["id"] for h in out["history"]], "page_title": ""}
    is_http = bool(kinds) and kinds <= {"guxu", "http_server"}
    if is_http and allow_kill:
        killed = []
        for i in infos:
            if i["pid"] not in killed:
                kill_pid(i["pid"])
                killed.append(i["pid"])
        freed = wait_free(port, timeout=5.0)
        steps = []
        for i in infos:
            who = "旧版/僵死的归墟进程" if i["kind"] == "guxu" else "残留的静态文件服务器 python -m http.server"
            steps.append("确认占用 %d 端口的是%s（PID %d，命令行：%s）" % (port, who, i["pid"], i["cmdline"] or "未知"))
        steps.append("结束占用进程：taskkill /F /PID " + "、".join(str(x) for x in killed) if IS_WIN
                     else "结束占用进程：kill " + "、".join(str(x) for x in killed))
        steps.append("等待端口释放（%s）" % ("已释放" if freed else "5 秒内未释放"))
        steps.append("继续启动归墟服务，启动后以 GET /api/v1/health 返回 name=归墟 验证")
        action = "terminate_stale_guxu_and_restart" if sig == "stale_guxu_instance" else "terminate_foreign_listener"
        title = ("%d 端口被旧版归墟进程占用（故障自愈）" % port) if sig == "stale_guxu_instance" \
            else ("%d 端口被残留静态服务器占用（浏览器显示目录列表 / 无法启动）" % port)
        symptom = ("端口 %d 有监听但 /api/v1/health 未返回健康归墟信息：%s；占用进程：%s"
                   % (port, health.get("error") or "无响应", desc))
        log = ("probe_port(%d) -> %s\nhealth -> %s\nprocesses -> %s\nhistory -> %s\n"
               % (port, pr["state"], json.dumps(health, ensure_ascii=False),
                  json.dumps(infos, ensure_ascii=False), json.dumps(out["history"], ensure_ascii=False)))
        if freed:
            rec = store.record(source=source, category=cat, signature=sig, title=title, symptom=symptom,
                               error_log=log, evidence=evidence,
                               resolution={"type": "auto", "action": action, "steps": steps, "result": "ok",
                                           "notes": "按历史故障经验自动结束白名单进程并释放端口",
                                           "verified_at": _now()},
                               status="resolved", tags=["启动", "自愈", "端口"] + (["旧进程"] if sig == "stale_guxu_instance" else ["http.server"]))
            out.update(code=11, state="healed", healed=True, record_id=rec["id"],
                       message="已自动修复：%d 端口被%s（PID %s）占用，已结束占用进程并释放端口（故障记录 %s）。"
                               % (port, "旧版归墟进程" if sig == "stale_guxu_instance" else "残留静态服务器", ", ".join(str(x) for x in killed), rec["id"]))
            out["actions"].append({"action": action, "ok": True, "record_id": rec["id"], "pids": killed})
            return out
        rec = store.record(source=source, category=cat, signature=sig, title=title + "（自愈失败）",
                           symptom=symptom + "；已尝试结束占用进程但端口仍未释放。",
                           error_log=log, evidence=evidence,
                           resolution={"type": "auto", "action": action, "steps": steps, "result": "failed",
                                       "notes": "结束进程后端口仍被占用，可能需要管理员权限或占用进程有守护重启"},
                           status="unresolved", tags=["启动", "自愈失败", "端口"])
        out.update(code=1, state="blocked", record_id=rec["id"],
                   message="已尝试自动结束占用 %d 端口的进程但端口仍未释放；已写入故障记录 %s，请手动处理或改用 --port 9000。" % (port, rec["id"]))
        out["actions"].append({"action": action, "ok": False, "record_id": rec["id"], "pids": killed})
        return out

    # 不能自动结束：其他程序 / 无法识别命令行 / 禁止结束（白名单占用但 --no-kill 时仍沿用原指纹，方便日后匹配）
    if is_http and not allow_kill:
        why = "自愈被禁止（--no-kill）"
    elif not infos:
        why = "监听端口的进程 PID 未找到"
    else:
        why = "占用者不是白名单进程（既不是 -m http.server 也不是 app/server/main.py）"
    out_sig = sig if is_http else "port_occupied_other"
    out_cat = cat if is_http else "port_occupied"
    first_steps = []
    if out["history"] and out["history"][0].get("steps"):
        first_steps.append("参考历史案例 %s：%s" % (out["history"][0]["id"], out["history"][0]["title"]))
    first_steps += [
        "在任务管理器结束占用 %d 端口的程序%s" % (port, ("（PID " + "、".join(str(x) for x in pids) + "）") if pids else ""),
        "或改用其他端口启动：双击 启动归墟.bat 前在命令行运行  启动归墟.bat --port 9000",
    ]
    log = ("probe_port(%d) -> %s\nhealth -> %s\nprocesses -> %s\n不自动结束原因：%s\nhistory -> %s\n"
           % (port, pr["state"], json.dumps(health, ensure_ascii=False),
              json.dumps(infos, ensure_ascii=False), why, json.dumps(out["history"], ensure_ascii=False)))
    rec = store.record(source=source, category=out_cat, signature=out_sig,
                       title="%d 端口被%s占用，归墟无法启动" % (port, "其他程序" if out_sig == "port_occupied_other" else "非健康监听进程"),
                       symptom="端口 %d 已被占用且不是健康归墟服务：%s；占用进程：%s；未自动结束（%s）。" % (port, health.get("error") or "无响应", desc, why),
                       error_log=log, evidence=evidence,
                       resolution={"type": "manual", "action": "manual_release_port", "steps": first_steps,
                                   "result": "pending", "notes": "等待人工关闭占用程序或改用 --port 9000"},
                       status="unresolved", tags=["启动", "端口", "占用", "待处理"])
    out.update(code=1, state="blocked", record_id=rec["id"],
               message="%d 端口被其他程序占用（%s），未自动结束占用进程；已写入故障记录 %s。请关闭占用程序后重试，或改用 启动归墟.bat --port 9000。" % (port, why, rec["id"]))
    return out


def record_runtime_exception(store, method, path, exc, tb_text):
    """运行期未捕获异常 → 故障记录（按 归一化路径 + 异常类型 生成指纹，同类未解决只累加次数）。"""
    store = store or FaultStore()
    norm = normalize_path(path)
    ename = exc.__class__.__name__ if exc is not None else "Exception"
    sig = "runtime_%s_%s" % (re.sub(r"[^a-z0-9]+", "_", ename.lower())[:24],
                             hashlib.sha1(norm.encode("utf-8")).hexdigest()[:8])
    hist = _recent_history(store, sig + " " + ename + " " + str(exc or "") + " " + norm, category="runtime_exception", limit=3)
    steps = ["查看本记录 error_log 的堆栈定位到具体代码行",
             "修复后重启服务，并调用 POST /api/v1/faults/{id}/resolve 登记解决方法（result=ok）"]
    rec = store.record(
        source="runtime", category="runtime_exception", signature=sig,
        title="服务内部错误：%s（%s %s）" % (ename, method, norm),
        symptom="处理 %s %s 时抛出未捕获异常 %s，接口返回 500 internal_error。" % (method, norm, ename),
        error_log=tb_text or repr(exc),
        evidence={"method": method, "path": path, "norm_path": norm, "exception": ename,
                  "history_matches": [h["id"] for h in hist]},
        resolution={"type": "manual", "action": "inspect_traceback_and_fix", "steps": steps, "result": "pending",
                    "notes": ("相似历史案例：" + hist[0]["id"]) if hist else ""},
        status="unresolved", tags=["运行时", "500", "异常"],
    )
    return rec


def normalize_path(path):
    """把路径里的实体 id 归一化（数字、长 hex、含数字的长随机串 → :id），让同类报错归到同一指纹。"""
    out = []
    for seg in str(path or "/").split("/"):
        if not seg:
            out.append(seg)
            continue
        low = seg.lower()
        if re.fullmatch(r"\d+", low) or re.fullmatch(r"[0-9a-f]{6,}", low) or (
                len(low) >= 12 and any(c.isdigit() for c in low) and re.fullmatch(r"[a-z0-9_\-]+", low)):
            out.append(":id")
        else:
            out.append(low)
    return re.sub(r"/+", "/", "/".join(out)) or "/"


# ---------------- 只读诊断 doctor ----------------
def doctor(port=8765, store=None):
    store = store or FaultStore()
    pr = probe_port(port)
    pids = listening_pids(port) if pr["listening"] else []
    infos = [classify_process(pid) for pid in pids]
    out = {"at": _now(), "port": int(port), "probe": pr, "processes": infos,
           "deps_missing": missing_dependencies(), "store": store.stats(),
           "fault_dir": store.base_dir, "bat_exists": os.path.isfile(BAT_FILE),
           "history": []}
    if pr["state"] in ("unresponsive",):
        sig = "stale_guxu_instance" if infos and all(i["kind"] == "guxu" for i in infos) else "port_occupied_foreign"
        out["history"] = _recent_history(store, "端口占用 " + " ".join(i["cmdline"] for i in infos) + " " + pr["health"].get("error", ""),
                                         signature=sig, limit=3)
    return out


# ---------------- 命令行 ----------------
def _print_human_preflight(res):
    code = res.get("code")
    print("[自愈] %s" % res.get("message", ""))
    if res.get("history"):
        h = res["history"][0]
        print("[自愈] 命中历史故障 %s（相似度 %.2f）：%s" % (h["id"], h["score"], h["title"]))
    if res.get("record_id"):
        print("[自愈] 故障记录：%s" % res["record_id"])
    return code if code in (0, 1, 10, 11) else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="归墟 · 启动自检与故障自愈工具")
    sub = ap.add_subparsers(dest="cmd")
    p1 = sub.add_parser("preflight", help="启动前自检（端口/依赖），必要时按历史经验自愈")
    p1.add_argument("--port", type=int, default=8765)
    p1.add_argument("--no-kill", action="store_true", help="只检测不结束任何进程")
    p1.add_argument("--json", action="store_true")
    p2 = sub.add_parser("doctor", help="只读诊断：端口探测 + 相似历史 + 故障记录统计")
    p2.add_argument("--port", type=int, default=8765)
    p2.add_argument("--json", action="store_true")
    p3 = sub.add_parser("list", help="列出故障记录")
    p3.add_argument("--limit", type=int, default=20)
    p3.add_argument("--json", action="store_true")
    p4 = sub.add_parser("search", help="按关键词检索历史故障（相似度排序）")
    p4.add_argument("text", nargs="+")
    p4.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    if args.cmd == "preflight":
        res = heal_startup(args.port, allow_kill=not args.no_kill)
        if args.json:
            print(json.dumps(res, ensure_ascii=True))
        else:
            _print_human_preflight(res)
        return res["code"] if res["code"] in (0, 1, 10, 11) else 1

    store = FaultStore()
    if args.cmd == "doctor":
        res = doctor(args.port, store)
        if args.json:
            print(json.dumps(res, ensure_ascii=True))
        else:
            print("故障记录目录：%s（共 %d 条，已解决 %d，未解决 %d）" % (
                res["fault_dir"], res["store"]["total"], res["store"]["resolved"], res["store"]["unresolved"]))
            print("端口 %d：%s" % (res["port"], res["probe"]["state"]))
            for i in res["processes"]:
                print("  占用进程 PID %s [%s] %s" % (i["pid"], i["kind"], i["cmdline"]))
            if res["deps_missing"]:
                print("缺少依赖：%s" % ", ".join(res["deps_missing"]))
            for h in res["history"]:
                print("  相似历史 %s（%.2f）%s：%s" % (h["id"], h["score"], h["title"], h["action"]))
        return 0

    if args.cmd == "list":
        rows = store.list(limit=args.limit)
        if args.json:
            print(json.dumps({"ok": True, "dir": store.base_dir, "records": rows}, ensure_ascii=True))
        else:
            print("故障记录目录：%s（显示 %d 条）" % (store.base_dir, len(rows)))
            for r in rows:
                print("%s  [%s/%s]  %s  ×%d  %s" % (r["id"], r["status"], r["category"], r["at"], r["occurrences"], r["title"]))
        return 0

    if args.cmd == "search":
        text = " ".join(args.text)
        ms = store.search(text=text, limit=5)
        if args.json:
            print(json.dumps({"ok": True, "matches": [{"id": m["record"]["id"], "score": m["score"],
                                                       "title": m["record"]["title"], "status": m["record"]["status"],
                                                       "action": m["record"]["resolution"]["action"],
                                                       "steps": m["record"]["resolution"]["steps"],
                                                       "matched_terms": m["matched_terms"]} for m in ms]}, ensure_ascii=True))
        else:
            for m in ms:
                r = m["record"]
                print("%.2f  %s  [%s]  %s（%s）" % (m["score"], r["id"], r["status"], r["title"], r["resolution"].get("action", "")))
                for s in r["resolution"].get("steps", [])[:4]:
                    print("        - %s" % s)
            if not ms:
                print("没有匹配的历史故障记录。")
        return 0

    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
