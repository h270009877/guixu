# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟 · 故障智能处理（v0.29.0）：把未解决的故障交给智能体「读取 → 定位 → 修复 → 验证 → 登记」。

两种方式：
  · deepseek —— 真正自动：以 DeepSeek（OpenAI 兼容 chat/completions）为大脑，在本机跑一个工具循环：
        list_dir / search_code / read_file / replace_in_file / write_file / run_test / finish
    读完故障说明与源码后做最小修改、运行项目自带的测试脚本验证，最后调用 finish 登记解决方法
    （result=ok → 故障标记 resolved；resolved=false → 记一次失败尝试，保持 unresolved）。
  · workbuddy —— 半自动：WorkBuddy 桌面客户端没有对外开放的本机提交接口，无法由本程序直接驱动；
    这里生成一份结构化的《故障处理任务单》（Markdown）并保存到 故障记录/待处理/，由页面复制/打开 WorkBuddy 粘贴使用。

安全边界：
  · 只允许读写项目根目录内的文本文件（路径越界、绝对路径、盘符一律拒绝）；data/、故障记录/ 等用户数据禁止改写；
  · 每次改写前自动备份原文件到 故障记录/自动修复备份/<故障编号>/<时间>/；
  · run_test 只允许运行 app/tests/test_*.py（不含 e2e_，避免弹窗/拉起 Electron）；
  · 出站请求仍受「出站网络请求」总开关、AI 服务配置与 SSRF 校验约束；不把 API Key 写入日志/任务/返回值；
  · 每次自动处理最多 MAX_ROUNDS 轮；可在页面点「停止」取消（在当前工具调用结束后生效）。
"""
from __future__ import annotations

import copy
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
from datetime import datetime
from urllib.parse import urlsplit

import httpx

from core import ApiError, now_iso
from services.web_capture import check_host, pinned_http_client

MAX_ROUNDS = 14
MAX_TOOL_OUTPUT = 6000
MAX_READ_LINES = 160
MAX_LIST_ENTRIES = 120
MAX_SEARCH_HITS = 30
MAX_WRITE_CHARS = 200_000
MAX_LOG_ITEMS = 240
TEST_TIMEOUT_S = 180
LLM_TIMEOUT = httpx.Timeout(120.0, connect=8.0)
AI_MAX_RESPONSE_BYTES = 4 * 1024 * 1024

ALLOWED_WRITE_EXTS = (".py", ".js", ".css", ".html", ".md", ".json", ".txt", ".bat", ".vbs", ".yml", ".yaml")
IGNORE_DIRS = {"node_modules", ".venv", "__pycache__", ".git", "data", "dist", "build", ".workbuddy", "故障记录",
               "【备份BK】", "说明文档", "设计资料", "第三方工具", "发布"}
DENY_WRITE_PREFIXES = ("data/", "故障记录/", ".git/", "node_modules/", "app/.venv/",
                       "【备份BK】/", "说明文档/", "设计资料/", "第三方工具/", "发布/")
TEST_REL_RE = re.compile(r"^(?:app/tests/)?(test_[A-Za-z0-9_]+\.py)$")

_JOBS: dict = {}
_JOBS_LOCK = threading.Lock()


class ToolError(Exception):
    """工具调用的可预期错误（路径越界、匹配不唯一等），原样反馈给模型。"""


# ---------------------------------------------------------------- 基础路径与安全
def project_root():
    """项目根目录（归墟/）；测试可用 GX_FAULT_AI_ROOT 指向临时项目。"""
    env = (os.environ.get("GX_FAULT_AI_ROOT") or "").strip()
    if env:
        return os.path.realpath(env)
    return os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))


def safe_path(root, rel):
    """把模型给的相对路径解析为项目内真实路径；越界（../、绝对路径、盘符、其他盘）一律拒绝。"""
    root = os.path.realpath(root)
    raw = str(rel or "").strip().replace("\\", "/")
    if "\x00" in raw:
        raise ToolError("路径包含非法字符")
    if raw in ("", ".", "./"):
        return root
    if raw.startswith("/") or re.match(r"^[A-Za-z]:", raw):
        raise ToolError("只接受项目内的相对路径（如 app/server/core.py）")
    full = os.path.realpath(os.path.join(root, raw))
    if full != root and not full.startswith(root + os.sep):
        raise ToolError("路径越界：只允许访问项目目录内的文件")
    return full


def _rel(root, full):
    """相对 root 的路径：两端都取 realpath（Windows 8.3 短名 / junction 下才不错位）。"""
    rroot = os.path.realpath(root)
    try:
        rel = os.path.relpath(os.path.realpath(full), rroot)
    except ValueError:            # 不同盘符（safe_path 已拒绝，这里兜底不抛异常）
        rel = os.path.realpath(full)
    return rel.replace("\\", "/")


def _check_writable_rel(rel):
    norm = str(rel or "").replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    if not norm or norm == ".":
        raise ToolError("缺少文件路径")
    if norm.startswith("..") or norm.startswith("/") or re.match(r"^[A-Za-z]:", norm):
        raise ToolError("路径越界：只允许访问项目目录内的文件")
    for pre in DENY_WRITE_PREFIXES:
        if norm.lower().startswith(pre):
            raise ToolError(f"禁止改写受保护目录：{pre}（用户数据/运行依赖不可由智能体修改）")
    ext = os.path.splitext(norm)[1].lower()
    if ext not in ALLOWED_WRITE_EXTS:
        raise ToolError(f"只允许修改文本源码文件（{', '.join(ALLOWED_WRITE_EXTS)}）")


# ---------------------------------------------------------------- 工具实现
def _tool_list_dir(root, path="."):
    d = safe_path(root, path)
    if not os.path.isdir(d):
        raise ToolError("不是目录：" + str(path))
    rows = []
    try:
        names = sorted(os.listdir(d))
    except OSError as e:
        raise ToolError("无法读取目录：" + str(e))
    for n in names:
        if n in IGNORE_DIRS or n.startswith(".") and n not in (".env.example",):
            continue
        full = os.path.join(d, n)
        rel = _rel(root, full)
        if os.path.isdir(full):
            rows.append(rel + "/")
        else:
            try:
                rows.append(f"{rel}  ({os.path.getsize(full)} B)")
            except OSError:
                rows.append(rel)
        if len(rows) >= MAX_LIST_ENTRIES:
            rows.append("…（仅显示前 %d 项）" % MAX_LIST_ENTRIES)
            break
    return "\n".join(rows) if rows else "（空目录）"


def _tool_search_code(root, query, path="."):
    q = str(query or "").strip()
    if not q:
        raise ToolError("query 不能为空")
    base = safe_path(root, path)
    hits = []
    ql = q.lower()
    for cur, dirs, files in os.walk(base):
        dirs[:] = [x for x in dirs if x not in IGNORE_DIRS and not x.startswith(".")]
        for f in files:
            ext = os.path.splitext(f)[1].lower()
            if ext not in ALLOWED_WRITE_EXTS:
                continue
            full = os.path.join(cur, f)
            try:
                if os.path.getsize(full) > 600_000:
                    continue
                with open(full, "r", encoding="utf-8", errors="replace") as fh:
                    for i, line in enumerate(fh, 1):
                        if ql in line.lower():
                            hits.append(f"{_rel(root, full)}:{i}: {line.strip()[:180]}")
                            if len(hits) >= MAX_SEARCH_HITS:
                                return "\n".join(hits) + f"\n…（仅显示前 {MAX_SEARCH_HITS} 条）"
            except OSError:
                continue
    return "\n".join(hits) if hits else "没有找到匹配内容"


def _tool_read_file(root, path, start_line=1, end_line=None):
    full = safe_path(root, path)
    if not os.path.isfile(full):
        raise ToolError("文件不存在：" + str(path))
    try:
        with open(full, "r", encoding="utf-8", errors="replace") as fh:
            lines = fh.read().splitlines()
    except OSError as e:
        raise ToolError("无法读取文件：" + str(e))
    total = len(lines)
    try:
        start = max(1, int(start_line or 1))
    except (TypeError, ValueError):
        start = 1
    try:
        end = int(end_line) if end_line is not None else start + MAX_READ_LINES - 1
    except (TypeError, ValueError):
        end = start + MAX_READ_LINES - 1
    end = min(total, max(start, min(end, start + MAX_READ_LINES - 1)))
    chunk = "\n".join(f"{i}: {lines[i - 1]}" for i in range(start, end + 1))
    head = f"{_rel(root, full)}（共 {total} 行，显示第 {start}-{end} 行）\n"
    return head + chunk


def _backup(root, store, fid, rel, full):
    ts = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    bdir = os.path.join(store.base_dir, "自动修复备份", fid, ts)
    dest = os.path.join(bdir, rel.replace("/", os.sep))
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    shutil.copy2(full, dest)
    return _rel(os.path.dirname(bdir), dest)


def _tool_replace_in_file(root, store, fid, ctx, path, old_text, new_text):
    full = safe_path(root, path)
    rel = _rel(root, full)
    _check_writable_rel(rel)
    if not os.path.isfile(full):
        raise ToolError("文件不存在：" + rel)
    old = str(old_text or "")
    if not old:
        raise ToolError("old_text 不能为空")
    with open(full, "r", encoding="utf-8") as fh:
        text = fh.read()
    cnt = text.count(old)
    if cnt == 0:
        raise ToolError("old_text 在文件中未找到，请先用 read_file 核对原文（注意缩进与换行）")
    if cnt > 1:
        raise ToolError(f"old_text 在文件中出现 {cnt} 次，不唯一；请提供更长的上下文使其唯一")
    new = str(new_text if new_text is not None else "")
    out = text.replace(old, new, 1)
    if len(out) > MAX_WRITE_CHARS:
        raise ToolError("修改后的文件过大")
    bak = _backup(root, store, fid, rel, full)
    with open(full, "w", encoding="utf-8", newline="") as fh:
        fh.write(out)
    if rel not in ctx["changes"]:
        ctx["changes"].append(rel)
    ctx["backups"].append(bak)
    return f"已替换 {rel} 的 1 处内容（原文件已备份到 {bak}）"


def _tool_write_file(root, store, fid, ctx, path, content):
    full = safe_path(root, path)
    rel = _rel(root, full)
    _check_writable_rel(rel)
    if rel == "." or full == os.path.realpath(root):
        raise ToolError("需要具体的文件路径")
    body = str(content if content is not None else "")
    if len(body) > MAX_WRITE_CHARS:
        raise ToolError("内容过大（上限 20 万字符）")
    bak = ""
    if os.path.isfile(full):
        bak = _backup(root, store, fid, rel, full)
    else:
        os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w", encoding="utf-8", newline="") as fh:
        fh.write(body)
    if rel not in ctx["changes"]:
        ctx["changes"].append(rel)
    if bak:
        ctx["backups"].append(bak)
    return f"已写入 {rel}" + (f"（原文件已备份到 {bak}）" if bak else "（新文件）")


def _tool_run_test(root, path):
    rel = str(path or "").strip().replace("\\", "/")
    if rel.startswith("./"):
        rel = rel[2:]
    if not rel.startswith("app/tests/"):
        rel = "app/tests/" + rel
    m = TEST_REL_RE.match(rel)
    if not m:
        raise ToolError("run_test 只允许运行 app/tests/ 下的 test_*.py（不含 e2e_ 脚本）")
    full = safe_path(root, rel)
    if not os.path.isfile(full):
        raise ToolError("测试文件不存在：" + rel)
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env.pop("PYTEST_CURRENT_TEST", None)
    try:
        p = subprocess.run([sys.executable, full], cwd=root, env=env, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, timeout=TEST_TIMEOUT_S,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))  # 无控制台服务下也不弹窗
        out = (p.stdout or b"").decode("utf-8", "replace")
        tail = out[-4000:]
        return f"exit={p.returncode}\n{tail}"
    except subprocess.TimeoutExpired:
        raise ToolError(f"测试运行超时（>{TEST_TIMEOUT_S} 秒）：{rel}")
    except OSError as e:
        raise ToolError("无法运行测试：" + str(e))


def _exec_tool(name, args, root, store, rec, job, ctx):
    if name == "list_dir":
        return _tool_list_dir(root, args.get("path") or ".")
    if name == "search_code":
        return _tool_search_code(root, args.get("query"), args.get("path") or ".")
    if name == "read_file":
        return _tool_read_file(root, args.get("path"), args.get("start_line") or 1, args.get("end_line"))
    if name == "replace_in_file":
        return _tool_replace_in_file(root, store, rec["id"], ctx, args.get("path"), args.get("old_text"), args.get("new_text"))
    if name == "write_file":
        return _tool_write_file(root, store, rec["id"], ctx, args.get("path"), args.get("content"))
    if name == "run_test":
        return _tool_run_test(root, args.get("path"))
    raise ToolError("未知工具：" + str(name))


TOOLS = [
    {"type": "function", "function": {
        "name": "list_dir", "description": "列出项目内某个目录的文件与子目录（相对路径）。",
        "parameters": {"type": "object", "properties": {"path": {"type": "string", "description": "相对项目根的目录，默认 ."}}}}},
    {"type": "function", "function": {
        "name": "search_code", "description": "按关键字在项目源码中搜索（忽略大小写），返回 文件:行号: 内容。",
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string", "description": "要搜索的关键字，如函数名或错误信息片段"},
            "path": {"type": "string", "description": "限定搜索的相对目录，默认项目根"}}, "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "read_file", "description": "读取项目内某个文本文件（带行号），单次最多返回约 160 行；长文件请分段读。",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string", "description": "相对项目根的文件路径，如 app/server/routers/pet.py"},
            "start_line": {"type": "integer", "description": "起始行号（从 1 开始）"},
            "end_line": {"type": "integer", "description": "结束行号"}}, "required": ["path"]}}},
    {"type": "function", "function": {
        "name": "replace_in_file", "description": "在文件中用 new_text 替换唯一匹配的 old_text（做最小修改时优先用它；系统会自动备份原文件）。",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string"}, "old_text": {"type": "string", "description": "原文中必须唯一出现的片段（含足够缩进/换行上下文）"},
            "new_text": {"type": "string", "description": "替换后的内容"}}, "required": ["path", "old_text", "new_text"]}}},
    {"type": "function", "function": {
        "name": "write_file", "description": "写入（新建或整体覆盖）项目内某个文本文件（系统会自动备份原文件）。",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string"}, "content": {"type": "string"}}, "required": ["path", "content"]}}},
    {"type": "function", "function": {
        "name": "run_test", "description": "运行项目自带测试脚本（仅 app/tests/test_*.py），返回退出码与输出末尾。",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string", "description": "如 app/tests/test_pet_v028.py"}}, "required": ["path"]}}},
    {"type": "function", "function": {
        "name": "finish", "description": "结束处理并登记解决方法。resolved=true 表示已修好（故障会标记为已解决）；false 表示无法修复或无法确认。",
        "parameters": {"type": "object", "properties": {
            "resolved": {"type": "boolean"},
            "steps": {"type": "array", "items": {"type": "string"}, "description": "实际执行并验证有效的修复步骤（每项一句话，最多 12 条）"},
            "notes": {"type": "string", "description": "故障原因与改动说明（≤ 500 字）"}},
            "required": ["resolved", "steps", "notes"]}}},
]


# ---------------------------------------------------------------- 提示词
def _system_prompt(root):
    return (
        "你是「归墟」本地知识库软件的故障修复工程师。你可以调用工具读取源码、修改源码、运行测试；"
        "必须基于真实代码与运行结果行动，不得编造文件内容。\n"
        f"项目根目录：{root}\n"
        "项目结构：后端是 FastAPI，位于 app/server/（main.py 入口、app.py 应用工厂、core.py 设置与存储、"
        "routers/ 路由、services/ 业务模块）；前端位于 app/web/（index.html、app.js、fault-panel.js、app.css 等）；"
        "自动化测试位于 app/tests/（脚本形式，直接 python 运行；输出包含「通过 / 总数」或逐条 PASS/FAIL）。\n"
        "修复流程：\n"
        "1) 先读懂故障说明里的错误日志，用 search_code / read_file 定位到具体文件与函数；\n"
        "2) 做最小必要修改（优先 replace_in_file），不要重写无关代码，不要改动测试来掩盖问题"
        "（除非测试只是写死了旧版本号）；\n"
        "3) 修改后用 run_test 运行相关测试验证；若该故障没有合适测试，可新建一个最小的 test_*.py 复现并验证；\n"
        "4) 得出明确结论后必须调用 finish 工具：修好则 resolved=true，无法在代码内修复"
        "（如环境/数据/外部服务原因）或无法确认则 resolved=false，并在 notes 说明原因。\n"
        "约束：只能访问和修改项目目录内的文件；禁止修改 data/、故障记录/ 等用户数据；不要删除文件；"
        "不要尝试联网或执行 shell 命令（run_test 是唯一可执行入口）；最多 14 轮。"
    )


def _fault_prompt(rec, root):
    res = rec.get("resolution") or {}
    last = ""
    if res.get("steps"):
        last = "上次尝试/历史解决方法：" + "；".join(str(x) for x in res.get("steps")[:8]) + "\n"
    if res.get("notes"):
        last += "上次备注：" + str(res.get("notes"))[:300] + "\n"
    err = str(rec.get("error_log") or "")
    if len(err) > 5000:
        err = err[:2500] + "\n…（中间省略）…\n" + err[-2200:]
    return (
        "请处理下面这条尚未解决的故障记录，定位原因并修复（修好后调用 finish 登记解决方法）。\n\n"
        f"【故障编号】{rec.get('id')}\n"
        f"【标题】{rec.get('title')}\n"
        f"【类别】{rec.get('category')}　【来源】{rec.get('source')}\n"
        f"【首次】{rec.get('at')}　【最近】{rec.get('last_seen')}　【发生】{rec.get('occurrences', 1)} 次　"
        f"【已尝试】{rec.get('attempts', 0)} 次\n"
        f"【现象】{rec.get('symptom')}\n"
        + last +
        "【错误日志】\n" + (err.strip() or "（无）") + "\n\n"
        f"项目根目录：{root}。请开始排查。"
    )


def build_task_text(rec, root=None):
    """WorkBuddy（人工/客户端粘贴）用的故障处理任务单。"""
    root = root or project_root()
    err = str(rec.get("error_log") or "").strip()
    res = rec.get("resolution") or {}
    lines = [
        "# 归墟故障处理任务单",
        "",
        f"- 故障编号：{rec.get('id')}",
        f"- 标题：{rec.get('title')}",
        f"- 类别：{rec.get('category')}　来源：{rec.get('source')}",
        f"- 首次：{rec.get('at')}　最近：{rec.get('last_seen')}　发生 {rec.get('occurrences', 1)} 次　已尝试 {rec.get('attempts', 0)} 次",
        f"- 项目目录：{root}",
        f"- 登记接口：POST http://127.0.0.1:8765/api/v1/faults/{rec.get('id')}/resolve",
        "",
        "## 请智能体完成",
        "1. 读取下面的故障说明与错误日志，在项目目录中定位根因；",
        "2. 做最小必要修改并运行 `app/tests/` 下的相关测试验证；",
        "3. 修复后调用上面的登记接口（或请用户在归墟故障处理窗口点「登记解决方法」）填写实际解决方法。",
        "",
        "## 故障现象",
        str(rec.get("symptom") or "（未提供）"),
        "",
    ]
    if res.get("steps") or res.get("notes"):
        lines += ["## 历史尝试", "；".join(str(x) for x in (res.get("steps") or [])[:8]) or "（无步骤）",
                  str(res.get("notes") or "")[:400], ""]
    lines += ["## 错误日志", "```", err[:6000] or "（无）", "```", ""]
    return "\n".join(lines)


# ---------------------------------------------------------------- 任务管理
def _new_job(fid, provider):
    return {
        "id": "af_" + secrets.token_hex(6), "fault_id": fid, "provider": provider,
        "status": "queued", "created_at": now_iso(), "updated_at": now_iso(), "finished_at": None,
        "rounds": 0, "log": [], "result": None, "cancel": False,
    }


def _job_append(job, kind, text):
    with _JOBS_LOCK:
        job["log"].append({"t": now_iso(), "kind": kind, "text": str(text)[:1500]})
        if len(job["log"]) > MAX_LOG_ITEMS:
            del job["log"][: len(job["log"]) - MAX_LOG_ITEMS]
        job["updated_at"] = now_iso()


def _job_set(job, **fields):
    with _JOBS_LOCK:
        job.update(fields)
        job["updated_at"] = now_iso()


def snapshot(job):
    with _JOBS_LOCK:
        out = copy.deepcopy(job)
    out.pop("cancel", None)
    return out


def get_job(job_id):
    with _JOBS_LOCK:
        job = _JOBS.get(str(job_id or ""))
    return snapshot(job) if job else None


def cancel_job(job_id):
    with _JOBS_LOCK:
        job = _JOBS.get(str(job_id or ""))
        if not job:
            return None
        if job.get("status") in ("queued", "running"):
            job["cancel"] = True
            job["updated_at"] = now_iso()
    return snapshot(job)


def reset_jobs():
    """仅测试用：清空任务表。"""
    with _JOBS_LOCK:
        _JOBS.clear()


def _require_ai(core):
    cfg = core.get_ai_config()
    if not cfg.get("outbound_enabled"):
        raise ApiError("outbound_disabled", "「出站网络请求」总开关未开启：请先在设置中开启总开关后再发送给 DeepSeek", 403)
    if not cfg.get("ai_enabled"):
        raise ApiError("ai_disabled", "AI 服务未启用：请先在「设置 › AI 服务」中开启并配置 DeepSeek", 403)
    if (cfg.get("ai_provider") or "deepseek") == "mock":
        raise ApiError("ai_not_configured", "当前 AI 服务提供方为 mock（离线模拟），无法用于自动修复；请在设置中改用 DeepSeek", 400)
    if not (cfg.get("ai_base_url") and cfg.get("ai_model") and cfg.get("ai_api_key")):
        raise ApiError("ai_not_configured", "尚未配置完整的 AI 服务（地址 / 模型 / API Key）：请先在「设置 › AI 服务」中完成配置", 400)
    return cfg


def start_fix(core, cfg_runtime, store, fid, provider="deepseek"):
    """开始一次智能处理：deepseek → 后台工具循环；workbuddy → 生成任务单（manual，立即返回）。"""
    rec = store.get(fid)
    if rec is None:
        raise ApiError("not_found", "故障记录不存在", 404)
    provider = str(provider or "deepseek").strip().lower()
    if provider not in ("deepseek", "workbuddy"):
        raise ApiError("bad_request", "provider 只能是 deepseek 或 workbuddy", 400)
    if provider == "workbuddy":
        text = build_task_text(rec)
        task_file = ""
        try:
            d = os.path.join(store.base_dir, "待处理")
            os.makedirs(d, exist_ok=True)
            task_file = os.path.join(d, f"{rec['id']}-WorkBuddy任务单.md")
            with open(task_file, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text)
        except OSError:
            task_file = ""
        job = _new_job(fid, "workbuddy")
        job["status"] = "manual"
        job["result"] = {"resolved": False, "manual": True, "task_text": text, "task_file": task_file,
                         "steps": [], "notes": "已生成 WorkBuddy 故障处理任务单；WorkBuddy 未开放本机自动调用接口，需要粘贴发送"}
        _job_append(job, "info", "已生成故障处理任务单（WorkBuddy 半自动）")
        with _JOBS_LOCK:
            _JOBS[job["id"]] = job
        try:
            core.log("fault_ai_task", "生成 WorkBuddy 故障处理任务单：" + str(rec.get("title") or ""),
                     {"id": fid, "job": job["id"], "file": task_file})
        except Exception:
            pass
        return snapshot(job)

    ai_cfg = _require_ai(core)
    with _JOBS_LOCK:
        for j in _JOBS.values():
            if j.get("fault_id") == fid and j.get("provider") == "deepseek" and j.get("status") in ("queued", "running"):
                return snapshot(j)
        job = _new_job(fid, "deepseek")
        _JOBS[job["id"]] = job
    t = threading.Thread(target=_worker, args=(job, core, cfg_runtime, store, rec, ai_cfg), daemon=True)
    t.start()
    return snapshot(job)


# ---------------------------------------------------------------- DeepSeek 工具循环
def _chat(ai_cfg, cfg_runtime, messages):
    base = (ai_cfg.get("ai_base_url") or "").strip().rstrip("/")
    model = ai_cfg.get("ai_model")
    key = ai_cfg.get("ai_api_key") or ""
    allow_private = bool(getattr(cfg_runtime, "allow_private_fetch", False))
    try:
        u = urlsplit(base)
        u_host, u_port = u.hostname, u.port
    except Exception:
        u_host = u_port = None
        u = None
    if not u or u.scheme not in ("http", "https") or not u_host or u.username or u.password:
        raise ApiError("bad_base_url", "AI 服务地址配置不正确", 400)
    if u.scheme != "https" and not allow_private:
        raise ApiError("bad_base_url", "AI 服务地址必须使用 https", 400)
    check_host(u_host, u_port or (443 if u.scheme == "https" else 80), allow_private)
    endpoint = base if base.endswith("/chat/completions") else base + "/chat/completions"
    body = {"model": model, "messages": messages, "tools": TOOLS, "tool_choice": "auto",
            "temperature": 0.1, "stream": False}
    with pinned_http_client(allow_private, timeout=LLM_TIMEOUT, follow_redirects=False) as client:
        r = client.post(endpoint, headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"}, json=body)
    if r.status_code >= 400:
        detail = ""
        try:
            detail = str(((r.json() or {}).get("error") or {}).get("message") or "")[:300]
        except Exception:
            detail = (r.text or "")[:200]
        raise ApiError("ai_http_error", f"AI 服务返回错误（HTTP {r.status_code}）" + (("：" + detail) if detail else ""), 502)
    if len(r.content or b"") > AI_MAX_RESPONSE_BYTES:
        raise ApiError("ai_bad_response", "AI 返回内容过大", 502)
    try:
        data = r.json()
        msg = ((data.get("choices") or [{}])[0].get("message") or {})
    except Exception:
        raise ApiError("ai_bad_response", "AI 服务返回内容无法解析", 502)
    return {"content": msg.get("content") or "", "tool_calls": msg.get("tool_calls") or []}


def _args_brief(name, args):
    if not isinstance(args, dict):
        return ""
    if name in ("read_file", "list_dir", "run_test"):
        s = str(args.get("path") or ".")
        if name == "read_file" and (args.get("start_line") or args.get("end_line")):
            s += f" 第{args.get('start_line') or 1}-{args.get('end_line') or '…'}行"
        return s
    if name == "search_code":
        return f"{args.get('query')!r} @ {args.get('path') or '.'}"
    if name in ("replace_in_file", "write_file"):
        return str(args.get("path") or "")
    if name == "finish":
        return f"resolved={bool(args.get('resolved'))}，{len(args.get('steps') or [])} 条步骤"
    return ", ".join(f"{k}={str(v)[:40]}" for k, v in list(args.items())[:3])


def _out_brief(name, out):
    s = str(out or "")
    first = s.splitlines()[0] if s.strip() else "（无输出）"
    return f"{name} 结果：" + first[:220] + ("…" if len(s) > 220 else "")


def _fallback_steps(ctx, content):
    steps = []
    for rel in ctx.get("changes") or []:
        steps.append(f"修改文件 {rel}（已自动备份原文件）")
    if not steps:
        return []
    steps.append("重启归墟服务后验证故障是否消失")
    return steps


def _worker(job, core, cfg_runtime, store, rec, ai_cfg):
    _job_set(job, status="running")
    root = project_root()
    ctx = {"backups": [], "changes": [], "finished": None}
    _job_append(job, "info", f"故障 {rec.get('id')}：{rec.get('title')}")
    _job_append(job, "info", f"项目目录：{root}")

    def finalize(fin):
        resolved = bool(fin.get("resolved"))
        steps = [str(s).strip() for s in (fin.get("steps") or []) if str(s or "").strip()][:12]
        notes = str(fin.get("notes") or "").strip()
        if ctx["changes"]:
            notes = notes + f"（本次自动修改 {len(ctx['changes'])} 个文件：{'、'.join(ctx['changes'][:6])}；重启归墟服务后生效）"
        if not steps and resolved and ctx["changes"]:
            steps = _fallback_steps(ctx, "")
        notes = notes[:1000]
        rec2 = store.update_resolution(rec["id"], {
            "result": "ok" if resolved else "failed", "type": "auto",
            "action": "ai_fix_deepseek" if resolved else "ai_fix_deepseek_failed",
            "steps": steps, "notes": notes,
        })
        res = {"resolved": resolved, "steps": steps, "notes": notes, "changes": list(ctx["changes"]),
               "backups": list(ctx["backups"]), "rounds": job.get("rounds"),
               "record_status": (rec2 or {}).get("status")}
        _job_set(job, status="done" if resolved else "failed", finished_at=now_iso(), result=res)
        _job_append(job, "ok" if resolved else "error",
                    "已登记解决方法，故障标记为已解决" if resolved else "已记录本次尝试，故障仍未解决")
        try:
            core.log("fault_ai_fix", ("DeepSeek 自动修复故障：" if resolved else "DeepSeek 尝试修复故障未成功：") + str(rec.get("title") or ""),
                     {"id": rec["id"], "resolved": resolved, "steps": len(steps), "changes": list(ctx["changes"]),
                      "job": job["id"], "rounds": job.get("rounds")})
        except Exception:
            pass

    try:
        messages = [{"role": "system", "content": _system_prompt(root)},
                    {"role": "user", "content": _fault_prompt(rec, root)}]
        nudged = False
        for rnd in range(1, MAX_ROUNDS + 1):
            with _JOBS_LOCK:
                cancelled = bool(job.get("cancel"))
            if cancelled:
                _job_set(job, status="cancelled", finished_at=now_iso(),
                         result={"resolved": False, "steps": [], "notes": "已取消",
                                 "changes": list(ctx["changes"]), "backups": list(ctx["backups"])})
                _job_append(job, "info", "已按请求停止处理（故障记录未改动）")
                return
            _job_set(job, rounds=rnd)
            _job_append(job, "info", f"第 {rnd} 轮：请求 DeepSeek 分析…")
            msg = _chat(ai_cfg, cfg_runtime, messages)
            tool_calls = msg.get("tool_calls") or []
            content = (msg.get("content") or "").strip()
            assistant = {"role": "assistant", "content": msg.get("content") or ""}
            if tool_calls:
                assistant["tool_calls"] = tool_calls
            messages.append(assistant)
            if content and not tool_calls:
                _job_append(job, "ai", "模型回复：" + content[:800])
            if not tool_calls:
                if not nudged and rnd < MAX_ROUNDS:
                    nudged = True
                    messages.append({"role": "user", "content": "请继续：需要修改就调用工具；得出结论后必须调用 finish 工具登记结果。"})
                    continue
                ctx["finished"] = {"resolved": False, "steps": _fallback_steps(ctx, content),
                                   "notes": (content[:600] or "模型未给出明确的修复结论")}
                break
            for tc in tool_calls:
                fn = tc.get("function") or {}
                name = str(fn.get("name") or "")
                raw_args = fn.get("arguments") or "{}"
                try:
                    args = json.loads(raw_args) if isinstance(raw_args, str) else (raw_args or {})
                except Exception:
                    args = {}
                if not isinstance(args, dict):
                    args = {}
                if name == "finish":
                    steps = args.get("steps") if isinstance(args.get("steps"), list) else []
                    ctx["finished"] = {"resolved": bool(args.get("resolved")), "steps": steps,
                                       "notes": str(args.get("notes") or "")}
                    _job_append(job, "ok" if ctx["finished"]["resolved"] else "error",
                                ("模型结论：已修复（finish resolved=true）" if ctx["finished"]["resolved"]
                                 else "模型结论：未能修复（finish resolved=false）")
                                + (("；" + str(args.get("notes") or "")[:240]) if args.get("notes") else ""))
                    break
                _job_append(job, "tool", "调用 " + name + "(" + _args_brief(name, args) + ")")
                try:
                    out = _exec_tool(name, args, root, store, rec, job, ctx)
                except ToolError as e:
                    out = "错误：" + str(e)
                except Exception as e:  # noqa: BLE001
                    out = "工具执行异常：" + type(e).__name__ + ": " + str(e)
                _job_append(job, "result", _out_brief(name, out))
                messages.append({"role": "tool", "tool_call_id": tc.get("id") or ("call_" + secrets.token_hex(4)),
                                 "content": str(out)[:MAX_TOOL_OUTPUT]})
            if ctx["finished"] is not None:
                break
        if ctx["finished"] is None:
            ctx["finished"] = {"resolved": False, "steps": [], "notes": f"超过最大轮数（{MAX_ROUNDS}）仍未完成，已停止"}
        finalize(ctx["finished"])
    except ApiError as e:
        _job_set(job, status="error", finished_at=now_iso(),
                 result={"resolved": False, "error": e.message, "notes": e.message,
                         "changes": list(ctx["changes"]), "backups": list(ctx["backups"]),
                         "steps": []})
        _job_append(job, "error", "处理失败：" + e.message)
    except Exception as e:  # noqa: BLE001
        msg = f"{type(e).__name__}: {e}"
        _job_set(job, status="error", finished_at=now_iso(),
                 result={"resolved": False, "error": msg, "notes": msg[:800],
                         "changes": list(ctx["changes"]), "backups": list(ctx["backups"]), "steps": []})
        _job_append(job, "error", "处理失败：" + msg[:400])
