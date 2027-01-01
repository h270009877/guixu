# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟 v0.39.0 导航设置接口：/api/v1/nav

- GET  /api/v1/nav/settings：读取「导航设置.json」（侧栏入口显示/隐藏 + 快捷启动软件清单）。
- PATCH /api/v1/nav/settings：保存显示/隐藏（hidden: 入口 key 数组）与快捷启动清单（shortcuts）。
- POST /api/v1/nav/launch：启动一个快捷启动软件（按 id 取清单里的路径，或直接传 cmd 立即试启动）。

存储：<数据目录>/设置/导航设置.json
  {
    "hidden": ["graph", "reader"],          # 被隐藏（闭眼）的入口 key
    "shortcuts": [                          # 自定义快捷启动软件
      {"id": "sc_ab12cd34", "name": "CC Switch", "cmd": "E:/.../cc-switch.exe", "hidden": false}
    ],
    "updated_at": "2026-12-29T04:40:00+08:00"
  }

安全：启动只走「直接创建进程」（不经 shell 解释整串命令，无 shell=True）；
路径不存在时返回可照做的中文提示；每次启动写软件日志（nav_shortcut_launch）。
"""
import os
import re
import shutil
import subprocess
import uuid

from fastapi import APIRouter, Body, Depends

from core import Core, now_iso, read_json, write_json_atomic
from deps import get_core
from errors import ApiError

router = APIRouter(prefix="/api/v1/nav", tags=["nav"])

# 侧栏入口（顺序与 index.html 的 sideNav 一致）；key 即 data-nav 的值
NAV_ENTRIES = [
    {"key": "import", "label": "导入资料"},
    {"key": "home", "label": "工作台"},
    {"key": "all", "label": "全部知识"},
    {"key": "inbox", "label": "收件箱"},
    {"key": "graph", "label": "关键词图谱"},
    {"key": "mind", "label": "活知识"},
    {"key": "ask", "label": "总归墟"},
    {"key": "tasks", "label": "任务看板"},
    {"key": "cron", "label": "定时巡检"},
    {"key": "skills", "label": "技能中心"},
    {"key": "reader", "label": "阅读室"},
    {"key": "assist", "label": "外部协助"},
    {"key": "ai", "label": "智能分析"},
    {"key": "log", "label": "操作日志"},
    {"key": "trash", "label": "回收站"},
    {"key": "spec", "label": "数据格式"},
    {"key": "settings", "label": "设置"},
]
NAV_KEYS = [e["key"] for e in NAV_ENTRIES]
MAX_SHORTCUTS = 24
MAX_CMD = 500
MAX_NAME = 24
ID_RE = re.compile(r"^sc_[A-Za-z0-9]{4,16}$")


def _nav_path(core):
    return os.path.join(core.root, "设置", "导航设置.json")


def _clean_name(v):
    if not isinstance(v, str):
        raise ApiError("bad_request", "快捷启动的「名称」必须是文字", 400)
    name = v.strip()
    if not name:
        raise ApiError("bad_request", "请填写快捷启动的「名称」（如 CC Switch）", 400)
    if len(name) > MAX_NAME:
        raise ApiError("bad_request", "快捷启动的「名称」最多 %d 个字" % MAX_NAME, 400)
    if re.search(r"[\x00-\x1f\x7f]", name):
        raise ApiError("bad_request", "快捷启动的「名称」不能包含换行或控制字符", 400)
    return name


def _clean_cmd(v):
    if not isinstance(v, str):
        raise ApiError("bad_request", "快捷启动的「路径/命令」必须是文字", 400)
    cmd = v.strip()
    if not cmd:
        raise ApiError("bad_request", "请填写要启动的软件的「路径/命令」（可点「选择…」挑选程序）", 400)
    if len(cmd) > MAX_CMD:
        raise ApiError("bad_request", "「路径/命令」过长（最多 %d 个字符）" % MAX_CMD, 400)
    if re.search(r"[\r\n\x00-\x1f\x7f]", cmd):
        raise ApiError("bad_request", "「路径/命令」不能包含换行或控制字符", 400)
    return cmd


def _clean_id(v):
    if isinstance(v, str) and ID_RE.match(v.strip()):
        return v.strip()
    return "sc_" + uuid.uuid4().hex[:8]


def _clean_hidden(v, strict=True):
    if not isinstance(v, list):
        if strict:
            raise ApiError("bad_request", "hidden 必须是导航入口 key 的数组", 400)
        return []
    out = []
    for k in v:
        if not isinstance(k, str) or k not in NAV_KEYS:
            if strict:
                raise ApiError("bad_request", "未知的导航入口：%s" % str(k)[:40], 400)
            continue
        if k not in out:
            out.append(k)
    return out


def _clean_shortcuts(v, strict=True):
    if not isinstance(v, list):
        if strict:
            raise ApiError("bad_request", "shortcuts 必须是数组", 400)
        return []
    if len(v) > MAX_SHORTCUTS:
        raise ApiError("bad_request", "快捷启动最多添加 %d 个" % MAX_SHORTCUTS, 400)
    out, seen_ids, seen_names = [], set(), set()
    for i, it in enumerate(v):
        if not isinstance(it, dict):
            if strict:
                raise ApiError("bad_request", "第 %d 个快捷启动格式不正确" % (i + 1), 400)
            continue
        try:
            name = _clean_name(it.get("name"))
            cmd = _clean_cmd(it.get("cmd"))
        except ApiError:
            if strict:
                raise
            continue
        sid = _clean_id(it.get("id"))
        while sid in seen_ids:
            sid = "sc_" + uuid.uuid4().hex[:8]
        seen_ids.add(sid)
        if name in seen_names and strict:
            raise ApiError("bad_request", "快捷启动「%s」重名了，请换一个名称" % name, 400)
        seen_names.add(name)
        out.append({"id": sid, "name": name, "cmd": cmd, "hidden": bool(it.get("hidden"))})
    return out


def _read_nav(core):
    raw = read_json(_nav_path(core), None)
    raw = raw if isinstance(raw, dict) else {}
    return {
        "hidden": _clean_hidden(raw.get("hidden"), strict=False),
        "shortcuts": _clean_shortcuts(raw.get("shortcuts"), strict=False),
        "updated_at": raw.get("updated_at") if isinstance(raw.get("updated_at"), str) else "",
    }


def _public(core, data):
    return {
        "ok": True,
        "hidden": data["hidden"],
        "shortcuts": data["shortcuts"],
        "entries": [{"key": e["key"], "label": e["label"], "hidden": e["key"] in data["hidden"]} for e in NAV_ENTRIES],
        "limits": {"max_shortcuts": MAX_SHORTCUTS, "max_name": MAX_NAME, "max_cmd": MAX_CMD},
        "updated_at": data["updated_at"],
    }


@router.get("/settings")
def get_nav_settings(core: Core = Depends(get_core)):
    with core.lock:
        data = _read_nav(core)
    return _public(core, data)


@router.patch("/settings")
def patch_nav_settings(payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    b = payload or {}
    if not isinstance(b, dict):
        raise ApiError("bad_request", "请求体必须是 JSON 对象", 400)
    unknown = [k for k in b if k not in ("hidden", "shortcuts")]
    if unknown:
        raise ApiError("bad_request", "未知字段：" + "、".join(map(str, unknown[:5])), 400)
    with core.lock:
        cur = _read_nav(core)
        new = dict(cur)
        if "hidden" in b:
            new["hidden"] = _clean_hidden(b["hidden"], strict=True)
        if "shortcuts" in b:
            new["shortcuts"] = _clean_shortcuts(b["shortcuts"], strict=True)
        changed = []
        if new["hidden"] != cur["hidden"]:
            changed.append("hidden")
        if new["shortcuts"] != cur["shortcuts"]:
            changed.append("shortcuts")
        if changed:
            new["updated_at"] = now_iso()
            os.makedirs(os.path.dirname(_nav_path(core)), exist_ok=True)
            write_json_atomic(_nav_path(core), new)
            detail = {
                "changed": changed,
                "hidden": new["hidden"],
                "shortcuts": [{"id": s["id"], "name": s["name"], "hidden": s["hidden"]} for s in new["shortcuts"]],
            }
            summary = "导航设置已更新：隐藏 %d 个入口，快捷启动 %d 个" % (len(new["hidden"]), len(new["shortcuts"]))
            try:
                core.log("nav_settings", summary, detail)
            except Exception:  # noqa: BLE001
                pass
    return _public(core, new)


def split_cmd(cmd):
    """把「路径/命令」拆成参数列表：支持用双引号 / 单引号包住带空格的路径，不做变量展开与管道解析。"""
    out, cur, quote, has = [], [], None, False
    for ch in str(cmd or "").strip():
        if quote:
            if ch == quote:
                quote = None
            else:
                cur.append(ch)
        elif ch in ('"', "'"):
            quote = ch
            has = True
        elif ch.isspace():
            if cur or has:
                out.append("".join(cur))
                cur, has = [], False
        else:
            cur.append(ch)
    if cur or has:
        out.append("".join(cur))
    return out


def _resolve_exe(token):
    p = os.path.expandvars(os.path.expanduser(str(token or "").strip().strip('"')))
    if not p:
        return ""
    if os.path.exists(p):
        return os.path.abspath(p)
    found = shutil.which(p)
    return os.path.abspath(found) if found else p


def _launch(cmd):
    """直接创建进程启动程序；返回 (pid, exe)。失败抛 ApiError（带可照做的中文提示）。"""
    tokens = split_cmd(cmd)
    if not tokens:
        raise ApiError("bad_request", "请先填写要启动的软件的「路径/命令」", 400)
    exe = _resolve_exe(tokens[0])
    args = tokens[1:]
    if not os.path.exists(exe):
        raise ApiError("program_not_found",
                       "找不到要启动的程序：%s。请检查路径是否写对，或点「选择…」重新挑选程序。" % tokens[0][:180], 400)
    ext = os.path.splitext(exe)[1].lower()
    cwd = os.path.dirname(exe) or None
    base_kw = dict(cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
    try:
        if os.path.isdir(exe):
            if args:
                raise ApiError("bad_request", "选中的是文件夹，不能带参数启动", 400)
            if os.name == "nt":
                os.startfile(exe)  # type: ignore[attr-defined]
                return 0, exe
            raise ApiError("bad_request", "暂不支持直接打开文件夹：%s" % exe, 400)
        if ext in (".exe", ".com"):
            flags = 0
            if os.name == "nt":
                flags = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
            proc = subprocess.Popen([exe] + args, creationflags=flags, **base_kw) if os.name == "nt" \
                else subprocess.Popen([exe] + args, **base_kw)
            return int(proc.pid or 0), exe
        if ext in (".bat", ".cmd"):
            flags = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW：不弹黑色命令行窗口
            comspec = os.environ.get("COMSPEC") or "cmd.exe"
            proc = subprocess.Popen([comspec, "/c", exe] + args, creationflags=flags, **base_kw)
            return int(proc.pid or 0), exe
        # 其它文件（.lnk 快捷方式、文档等）：交给系统默认方式打开（不接受参数）
        if args:
            raise ApiError("bad_request", "只有 .exe / .bat 程序才支持在后面带参数启动", 400)
        if os.name == "nt":
            os.startfile(exe)  # type: ignore[attr-defined]
            return 0, exe
        proc = subprocess.Popen([exe], **base_kw)
        return int(proc.pid or 0), exe
    except ApiError:
        raise
    except OSError as e:
        raise ApiError("launch_failed", "启动失败：%s（%s）" % (os.path.basename(exe), e), 400)


@router.post("/launch")
def launch_shortcut(payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    b = payload or {}
    if not isinstance(b, dict):
        raise ApiError("bad_request", "请求体必须是 JSON 对象", 400)
    sid = b.get("id") if isinstance(b.get("id"), str) else ""
    name, cmd = "", ""
    if sid:
        with core.lock:
            data = _read_nav(core)
        hit = next((s for s in data["shortcuts"] if s["id"] == sid), None)
        if not hit:
            raise ApiError("shortcut_not_found", "找不到这个快捷启动项（可能已被删除），请回到「设置 › 导航设置」查看", 404)
        name, cmd = hit["name"], hit["cmd"]
    else:
        raw_cmd = b.get("cmd")
        if not isinstance(raw_cmd, str) or not raw_cmd.strip():
            raise ApiError("bad_request", "缺少要启动的快捷项 id 或路径/命令 cmd", 400)
        cmd = _clean_cmd(raw_cmd)
        raw_name = b.get("name")
        name = raw_name.strip()[:MAX_NAME] if isinstance(raw_name, str) and raw_name.strip() else os.path.basename(split_cmd(cmd)[0])
    pid, exe = _launch(cmd)
    try:
        core.log("nav_shortcut_launch", "快捷启动：%s" % name,
                 {"id": sid or "", "name": name, "exe": exe, "pid": pid})
    except Exception:  # noqa: BLE001
        pass
    return {"ok": True, "pid": pid, "name": name, "exe": exe, "message": "已启动「%s」" % name}
