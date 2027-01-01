# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟 v0.26 技能中心服务（B04）：归墟能力卡（启停 / 依赖 / 试跑一次）+ 只读列出 WorkBuddy 自建技能 + 学习技能草稿。

数据落盘：`<data>/技能/skills.json`（启停 / 最近试跑 / 草稿与已登记索引）；
学习技能草稿文件：`<data>/技能/草稿/<id>/SKILL.md`；试跑通过后登记的文件：`<data>/技能/已登记/<id>/SKILL.md`。
草稿只落在库内，不会去改全局 `~/.workbuddy/skills/` 下的任何文件。
"""
import importlib.util
import io
import os
import re
import secrets
import shutil
import subprocess
import time
import threading
from datetime import datetime

import httpx

from core import ApiError, now_iso, read_json, write_json_atomic

SCHEMA = "guixu.skills@1.0.0"
REL_PATH = "技能/skills.json"
DRAFT_DIR = "技能/草稿"
REG_DIR = "技能/已登记"

# 归墟自有能力卡（顺序即界面顺序）
BUILTIN = [
    {"id": "ask", "name": "问归墟问答", "group": "入口", "icon": "i-sparkle", "ver": "v0.24",
     "what": "用自然语言向知识库提问：本地检索相关条目 → 云端或本地模型作答 → 回答带可点引用，可一键存为新条目 / 追加到条目 / 转为任务草案。",
     "input": "一句问题（可选：指定条目范围、回答引擎）", "output": "回答正文 + 引用条目清单 + 发送/未外发说明"},
    {"id": "xiao_a", "name": "图文总结（精读）", "group": "分析", "icon": "i-img", "ver": "v0.21",
     "what": "用本机 Ollama 视觉模型逐张看图（四维拆解），再用云端文字模型或本地模型归纳成杂志式图文笔记（HTML / PDF / ZIP）。",
     "input": "一条带图片的条目（最多读 12 张图）", "output": "总结.md + 图文笔记 HTML + PDF + 标注图 + 源包 ZIP"},
    {"id": "e0_summary", "name": "提炼要点", "group": "分析", "icon": "i-note", "ver": "v0.16",
     "what": "本地确定性规则引擎，从正文里抽七段要点（一句话 / 概要 / 观点 / 概念 / 结论 / 可执行要点 / 场景），秒出、不联网。",
     "input": "任意条目的正文", "output": "总结.md（草稿 / 已确认 / 已过期状态可管）"},
    {"id": "ocr", "name": "图片文字识别（OCR）", "group": "采集", "icon": "i-search", "ver": "v0.23",
     "what": "用本地 RapidOCR 离线识别图片里的文字，结果可预填到图片下方图注。", "input": "图片（本地附件或 data URL）",
     "output": "识别文字 + 分行 + 耗时"},
    {"id": "web_capture", "name": "网页 / 文档抓取入库", "group": "采集", "icon": "i-globe", "ver": "v0.9",
     "what": "抓取网页、PDF、Office、TXT 转 Markdown 入库：结构嗅探 + 模块清单 + 站点规则库 + 图片本地化。",
     "input": "网址或本地文件", "output": "知识条目（正文.md + 附件 + 操作日志）"},
    {"id": "image_localize", "name": "图片本地化与补采", "group": "采集", "icon": "i-img", "ver": "v0.20",
     "what": "把正文里的外链图片下载进条目附件（预取缓存优先），失败可重试或从浏览器补采。", "input": "带外链图片的条目",
     "output": "本地图片 + 离线就绪标记"},
    {"id": "backup_verify", "name": "备份与三级校验", "group": "治理", "icon": "i-shield", "ver": "v0.9",
     "what": "把数据目录打包成版本化备份，并做 L1 回读 / L2 清单指纹 / L3 校验清单三级校验。", "input": "数据目录",
     "output": "备份版本 + 校验通过 / 失败记录"},
    {"id": "tasks", "name": "任务看板", "group": "协作", "icon": "i-board", "ver": "v0.25",
     "what": "把总结的验收清单、问归墟的回答转成任务：草案 → 待办 → 进行中 → 待验收 → 完成，来源原句常驻可回跳。",
     "input": "任务（标题 / 目标 / 交付 / 截止 / 来源）", "output": "看板卡片 + 评论 + 清单勾选 + 状态历史"},
    {"id": "scheduler", "name": "定时巡检", "group": "自动化", "icon": "i-clock", "ver": "v0.26",
     "what": "跟随服务启动的内置调度线程：每日备份并校验、每周知识体检、每周备份复验、批量总结队列；错过补跑一次。",
     "input": "预设任务（可改时间 / 启停）", "output": "每次运行的结果记录"},
    {"id": "reader", "name": "阅读室", "group": "分析", "icon": "i-book", "ver": "v0.27",
     "what": "上传 PDF / EPUB / DOCX / TXT 原书 → 本地解析切章 → 三层阅读（骨架 → 章节卡 → 成稿）→ 带原文引用的读后文档草稿 → 审阅台改稿 / 逐段重生成 → 确认入库「阅读心得」，附原书、全文、阅读记录与图文读书卡；支持主题书架与跨书对照。",
     "input": "电子书文件（≤100MB）+ 阅读目的 / 读前问题（可选）", "output": "读后文档条目（分类：阅读心得）+ 附件（原书 / 全文 / 阅读记录 / 阅读卡）"},
    {"id": "qa_extract", "name": "提取问答", "group": "采集", "icon": "i-note", "ver": "v0.34",
     "what": "归墟的功能插件（plugins/qa-extract）：把捕捉标记拖到聊天窗口上锁定窗口 → 自动读出窗口里的问答对，并同步找出问答过程中生成的 HTML / PDF / MD / TXT / JSON / BAT 等文件、归属到产生它的那轮问答 → 检索、筛选、勾选后一键收集进归墟知识库（附件随问答一起写入「附件/」，不重复保存）。",
     "input": "一个打开的聊天 / 问答窗口（点「打开插件」启动插件窗口）",
     "output": "知识条目（正文.md + 附件/ 生成文件 + 扩展/问答附件.json + 指纹记录）",
     "plugin": "plugins/qa-extract", "launchable": True},
    # ---- v0.57：阅读室插件引擎 books-kb（plugins/books-kb）的四步技能，分别改编自四个 MIT 开源项目 ----
    {"id": "book_to_skill", "name": "书 → 可检索知识（book-to-skill）", "group": "分析", "icon": "i-book", "ver": "v0.1.0",
     "what": "插件引擎 books-kb 第 1 步（改编自 virgiliojr94/book-to-skill，MIT）：把读完的一本书整理成按需加载的可检索知识包 —— SKILL.md 总索引 + chapters/ 每章一个文件 + glossary.md 术语表 + patterns.md 做法清单 + cheatsheet.md 一页速查。不额外调用模型，内容全部来自已读出的章节卡与全书骨架。",
     "input": "阅读室读完一本书后的章节卡、全书骨架、读后稿",
     "output": "阅读室/草稿/<book_id>/ 下 SKILL.md、chapters/*.md、glossary.md、patterns.md、cheatsheet.md",
     "plugin": "plugins/books-kb", "upstream": "virgiliojr94/book-to-skill（MIT）"},
    {"id": "page_reader", "name": "逐章提取 + 断点续跑（page-reader）", "group": "分析", "icon": "i-book", "ver": "v0.1.0",
     "what": "插件引擎 books-kb 第 2 步（改编自 echohive42/AI-reads-books-page-by-page，MIT）：逐章（超长章自动分块）提取要点，每读完一段就把进度写进 reading-checkpoint.json；中途停止或失败后点「继续读」从断点接着跑，已读段落命中缓存、不重复调用模型。",
     "input": "阅读室解析出的章节单元（按章 / 分块）",
     "output": "reading-checkpoint.json（已完成 / 失败段落、断点位置、已读至第 N 章）",
     "plugin": "plugins/books-kb", "upstream": "echohive42/AI-reads-books-page-by-page（MIT）"},
    {"id": "faithful_verify", "name": "结论回查原文（faithful-verify）", "group": "分析", "icon": "i-shield", "ver": "v0.1.0",
     "what": "插件引擎 books-kb 第 3 步（改编自 bookleme/bookleme，MIT）：每条论点引文与金句都回到所属章节的原文逐字核对（忽略空白与标点）；核不上的不冒充原文，在知识包里标「（未核验）」并降级措辞、挪到「待核对的说法」。",
     "input": "章节卡里的 points[].quote 与 quotes[]、各章原文",
     "output": "books.json → plugin.faithful（引文总数 / 核上数 / 未核验数 / 比例 / 明细）",
     "plugin": "plugins/books-kb", "upstream": "bookleme/bookleme（MIT）"},
    {"id": "cited_qa", "name": "引用锚定 + 防剧透（cited-qa）", "group": "分析", "icon": "i-search", "ver": "v0.1.0",
     "what": "插件引擎 books-kb 第 4 步（改编自 Jatin-Roopchandani/LORE，MIT）：每条核得上的结论后面带（第N章·第P段）锚点，可回原书该段逐字核对；按阅读进度（断点里的 read_until）把还没读到的章节上锁，标在 SKILL.md 与 plugin.pack.locked 里，问答与检索不提前剧透。",
     "input": "核上的引文 + 所属章节原文（切段）+ 断点 read_until",
     "output": "锚点标签（✓ 原文依据（第N章·第P段））/ 上锁章节清单",
     "plugin": "plugins/books-kb", "upstream": "Jatin-Roopchandani/LORE（MIT）"},
]
BUILTIN_IDS = [s["id"] for s in BUILTIN]
BOOKS_KB_SKILL_IDS = ("book_to_skill", "page_reader", "faithful_verify", "cited_qa")
_ALIASES = {"e0": "e0_summary", "xiao-a": "xiao_a", "ocd": "ocr", "reading": "reader", "qa": "qa_extract",
            "books_kb": "book_to_skill", "book2skill": "book_to_skill", "b2s": "book_to_skill"}


# ---------------- 功能插件：提取问答（plugins/qa-extract，v0.34） ----------------
QA_PLUGIN_ID = "qa_extract"
QA_PLUGIN_DIRNAME = "qa-extract"
_QA_REQUIRED_FILES = ("plugin.json", "main.js", "preload.js", "package.json",
                      "renderer/index.html", "renderer/app.js", "renderer/style.css",
                      "helper/qa_helper.py", "helper/qa_parse.py", "helper/qa_files.py")
LAUNCH_SETTLE_S = 1.0      # 启动后观察窗口进程是否秒退（秒）


def _tail_text(path, limit=600):
    """读日志文件末尾（插件启动诊断用），读不到就返回空串。"""
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - limit * 4))
            data = f.read()
        return data.decode("utf-8", "replace")[-limit:].strip()
    except OSError:
        return ""


def _repo_root():
    """归墟项目根目录（app/server/services → 上三级）。"""
    return os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))


def qa_plugin_dir():
    """插件目录：默认 <归墟>/plugins/qa-extract；可用 GX_QA_PLUGIN_DIR 覆盖（测试 / 自定义安装）。"""
    return os.environ.get("GX_QA_PLUGIN_DIR") or os.path.join(_repo_root(), "plugins", QA_PLUGIN_DIRNAME)


def qa_plugin_electron():
    """Electron 运行时：GX_QA_ELECTRON → 归墟桌面端里的 electron（与启动脚本一致）。"""
    exe = "electron.exe" if os.name == "nt" else "electron"
    cand = [os.environ.get("GX_QA_ELECTRON") or "",
            os.path.join(_repo_root(), "归墟桌面端", "node_modules", "electron", "dist", exe)]
    for p in cand:
        if p and os.path.isfile(p):
            return p
    return ""


def qa_plugin_info():
    """提取问答插件自检：目录 / 必需文件 / plugin.json / Electron 运行时。"""
    d = qa_plugin_dir()
    out = {"ok": False, "dir": d, "manifest": None, "version": "", "electron": qa_plugin_electron(), "problems": []}
    if not os.path.isdir(d):
        out["problems"].append("插件目录不存在：" + d)
        return out
    miss = [f for f in _QA_REQUIRED_FILES if not os.path.isfile(os.path.join(d, *f.split("/")))]
    if miss:
        out["problems"].append("插件文件缺失：" + "、".join(miss))
    try:
        man = read_json(os.path.join(d, "plugin.json"), None)
    except Exception:  # noqa: BLE001
        man = None
    if isinstance(man, dict):
        out["manifest"] = man
        out["version"] = str(man.get("version") or "")
    else:
        out["problems"].append("plugin.json 缺失或无法解析")
    if not out["electron"]:
        out["problems"].append("未找到 Electron 运行时（归墟桌面端/node_modules/electron/dist）")
    out["ok"] = not out["problems"]
    return out


def _resolve_id(skill_id):
    sid = _ALIASES.get(str(skill_id or ""), str(skill_id or ""))
    if sid not in BUILTIN_IDS:
        raise ApiError("skill_not_found", "技能不存在：" + str(skill_id), 404)
    return sid


def _store_path(core):
    return os.path.join(core.root, *REL_PATH.split("/"))


def _load(core):
    d = read_json(_store_path(core), None)
    if not isinstance(d, dict):
        d = {}
    out = {"schema": SCHEMA, "disabled": [], "trials": {}, "drafts": [], "registered": []}
    for k in ("disabled", "drafts", "registered"):
        if isinstance(d.get(k), list):
            out[k] = d[k]
    if isinstance(d.get("trials"), dict):
        out["trials"] = d["trials"]
    return out


def _save(core, d):
    d["schema"] = SCHEMA
    d["updated_at"] = now_iso()
    p = _store_path(core)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    write_json_atomic(p, d)


def is_disabled(core, skill_id):
    try:
        sid = _ALIASES.get(str(skill_id), str(skill_id))
        return sid in (_load(core).get("disabled") or [])
    except Exception:  # noqa: BLE001
        return False


def _cloud_ready(core):
    from services import ask as ask_svc
    av = ask_svc.availability(core, None)
    return bool(av.get("cloud_ready")), av


def _deps(core, sid):
    """依赖配置是否就绪（只读本地配置，不发网络请求）。返回 (ok, detail)。"""
    settings = core.get_settings()
    outbound = bool(settings.get("outbound_enabled"))
    if sid == "ask":
        ok, av = _cloud_ready(core)
        cloud = av.get("cloud_ready")
        local = av.get("local_ready")
        detail = "云端：%s；本地：%s" % ("可用" if cloud else "未就绪", "可用" if local else "未就绪")
        return bool(cloud or local), detail
    if sid == "xiao_a":
        vc = core.get_vision_config()
        en = bool(vc.get("vision_enabled"))
        return en, ("视觉模型已启用：%s @ %s" % (vc.get("vision_model"), vc.get("vision_base_url"))) if en else "视觉模型未启用（设置 › 视觉模型）"
    if sid == "reader":
        ok, av = _cloud_ready(core)
        cloud = av.get("cloud_ready")
        local = av.get("local_ready")
        detail = "云端：%s；本地：%s；解析：本地离线" % ("可用" if cloud else "未就绪", "可用" if local else "未就绪")
        return bool(cloud or local), detail
    if sid == "e0_summary":
        return True, "本地规则引擎，无需配置"
    if sid == "ocr":
        ok = bool(importlib.util.find_spec("rapidocr") or importlib.util.find_spec("rapidocr_onnxruntime"))
        return ok, "RapidOCR 已安装（本地离线）" if ok else "未安装 RapidOCR（pip install rapidocr onnxruntime）"
    if sid == "web_capture":
        return outbound, "出站总开关已开启" if outbound else "出站总开关未开启（设置 › AI / 出站）"
    if sid == "image_localize":
        return outbound, "出站总开关已开启" if outbound else "出站总开关未开启（外链图片无法下载）"
    if sid == "backup_verify":
        try:
            from services import backup as bk
            lst = bk.list_backups(core).get("backups") or []
            latest = lst[0].get("backup_version") if lst else ""
            return True, ("最近备份：%s（共 %d 个版本）" % (latest, len(lst))) if latest else "还没有备份（可先点「立即备份」）"
        except Exception:  # noqa: BLE001
            return True, "备份模块可用"
    if sid == "qa_extract":
        info = qa_plugin_info()
        if info["ok"]:
            return True, "插件目录 plugins/%s 完整（v%s）；Electron 运行时就绪" % (QA_PLUGIN_DIRNAME, info["version"] or "—")
        return False, "；".join(info["problems"])
    if sid in BOOKS_KB_SKILL_IDS:
        from services import reader as _rd
        info = _rd.books_kb_info()
        if info["ok"]:
            return True, "插件目录 plugins/%s 完整（v%s）；在阅读室「阅读引擎 / 阅读模型」里选「插件 · 书→可检索知识」即可使用" % (
                _rd.BOOKS_KB_DIRNAME, info["version"] or "—")
        return False, "；".join(info["problems"])
    return True, "本地功能，无需配置"


def _card(core, meta, store):
    sid = meta["id"]
    dis = sid in (store.get("disabled") or [])
    deps_ok, deps_detail = _deps(core, sid)
    status = "disabled" if dis else ("ready" if deps_ok else "needs_config")
    return {**meta, "enabled": not dis, "deps_ok": deps_ok, "deps_detail": deps_detail,
            "status": status, "status_label": {"ready": "就绪", "needs_config": "缺配置", "disabled": "已停用"}[status],
            "trial": (store.get("trials") or {}).get(sid)}


# ---------------- 试跑一次 ----------------

def _trial_ask(core):
    av = core_ask_av(core)
    if av.get("cloud_ready"):
        return True, "云端回答引擎可用：" + str(av.get("cloud_label") or "")
    if av.get("local_ready"):
        return True, "本地 Ollama 回答引擎可用：" + str(av.get("local_label") or "")
    return False, "没有可用回答引擎：请到设置启用 AI 服务（DeepSeek，含密钥与出站总开关），或启用本机 Ollama 视觉模型"


def core_ask_av(core):
    from services import ask as ask_svc
    return ask_svc.availability(core, None)


def _trial_xiao_a(core):
    from services import xiao_a as xa
    st = xa.vision_status(core)
    return bool(st.get("ok")), str(st.get("message") or "")


def _trial_e0(core):
    from services import presentation as pres
    item = {"id": "trial", "title": "技能试跑", "category": "试跑", "topic": "试跑"}
    body = ("# 技能试跑\n\n归墟技能中心试跑：验收时必须逐条核对。\n- 先说结论，再给依据；\n- 出图后检查主标题不超过两行。\n")
    st, cit, cov = pres._extract_e0(item, body)
    ok = bool(st.get("one_liner")) and isinstance(st.get("actions"), list)
    return ok, "提炼要点（E0）试跑通过：抽出 %d 条要点" % len(st.get("actions") or []) if ok else "E0 抽取结果异常"


def _trial_ocr(core):
    try:
        from PIL import Image, ImageDraw
        from services import ocr as ocr_svc
    except Exception as e:  # noqa: BLE001
        return False, "OCR 依赖缺失：" + str(e)[:80]
    im = Image.new("RGB", (520, 120), (255, 255, 255))
    dr = ImageDraw.Draw(im)
    dr.text((24, 46), "GUIXU OCR 2026", fill=(20, 20, 20))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    try:
        res = ocr_svc.recognize(buf.getvalue())
    except Exception as e:  # noqa: BLE001
        return False, "OCR 识别失败：" + str(e)[:120]
    txt = str(res.get("text") or "").upper().replace(" ", "")
    ok = ("OCR" in txt) or ("2026" in txt) or bool(res.get("count"))
    return ok, ("识别到 %d 行：%s" % (res.get("count", 0), str(res.get("text") or "").replace("\n", " / "))[:80]) if ok else "OCR 没有识别出测试文字"


def _trial_outbound(core, label):
    s = core.get_settings()
    if s.get("outbound_enabled"):
        return True, "%s 依赖就绪：出站总开关已开启" % label
    return False, "%s 需要联网：请先在设置里开启「出站网络请求」总开关" % label


def _trial_backup(core):
    from services import backup as bk
    lst = bk.list_backups(core).get("backups") or []
    if not lst:
        return False, "还没有备份，先到「备份中心」运行一次备份"
    ver = lst[0].get("backup_version")
    res = bk.verify_backup(core, {"version": ver})
    ok = bool(res.get("ok"))
    return ok, ("备份 %s 校验通过（%d 个文件）" % (ver, res.get("files_checked", 0))) if ok else ("备份 %s 校验未通过" % ver)


def _trial_tasks(core):
    from services import tasks as tk
    c = tk.badge_counts(core)
    return True, "任务看板可用：共 %d 个任务，未完成 %d 个" % (c.get("total", 0), c.get("open", 0))


def _trial_scheduler(core):
    from services import scheduler as sch
    sch.ensure_jobs(core)
    d = sch.jobs_overview(core)
    return True, "定时巡检可用：启用 %d 个任务，下一个 %s" % (d.get("enabled", 0), d.get("next_run_at") or "—")


def _trial_reader(core):
    from services import reader as rd
    av = core_ask_av(core)
    b = rd.badge_counts(core)
    if not (av.get("cloud_ready") or av.get("local_ready")):
        return False, "没有可用的阅读引擎：请到设置启用 AI 服务（DeepSeek，需密钥与出站总开关），或启用本机 Ollama 模型"
    ok_parse = True
    try:
        from services import reader_parse as _rp  # noqa: F401
    except Exception:  # noqa: BLE001
        ok_parse = False
    return ok_parse, ("阅读室可用：待审阅 %d 本 / 阅读中 %d 本；解析器（PDF / EPUB / DOCX / TXT 本地离线）就绪"
                      % (b.get("review", 0), b.get("reading", 0)))


def _trial_qa_extract(core):
    info = qa_plugin_info()
    if not info["ok"]:
        return False, "插件自检未通过：" + "；".join(info["problems"])
    from services import qa_archive as qa
    tg = qa.targets(core)
    libs = tg.get("libraries") or []
    if not libs:
        return False, "归墟里还没有可归档的知识库（需要至少一个非敏感库）"
    names = {x["library_id"]: x["name"] for x in libs}
    dft = names.get(tg.get("default_library_id") or "", "—")
    return True, ("提取问答插件 v%s 就绪：可归档 %d 个库（默认「%s」）；Electron 运行时已找到"
                  % (info["version"] or "—", len(libs), dft))


def _trial_books_kb(core, sid):
    """books-kb 插件引擎四步技能的自检（只读本地文件，不联网、不调模型）。"""
    from services import reader as _rd
    info = _rd.books_kb_info()
    if not info["ok"]:
        return False, "插件自检未通过：" + "；".join(info["problems"])
    meta = next((m for m in BUILTIN if m["id"] == sid), {})
    return True, ("插件引擎 books-kb v%s 就绪：「%s」可用（上游 %s）；在阅读室「阅读引擎 / 阅读模型」里选「插件 · 书→可检索知识」即可使用"
                  % (info["version"] or "—", meta.get("name") or sid, meta.get("upstream") or "MIT"))


_TRIALS = {
    "ask": _trial_ask, "xiao_a": _trial_xiao_a, "e0_summary": _trial_e0, "ocr": _trial_ocr,
    "web_capture": lambda c: _trial_outbound(c, "网页抓取"), "image_localize": lambda c: _trial_outbound(c, "图片本地化"),
    "backup_verify": _trial_backup, "tasks": _trial_tasks, "scheduler": _trial_scheduler, "reader": _trial_reader,
    "qa_extract": _trial_qa_extract,
    "book_to_skill": lambda c: _trial_books_kb(c, "book_to_skill"),
    "page_reader": lambda c: _trial_books_kb(c, "page_reader"),
    "faithful_verify": lambda c: _trial_books_kb(c, "faithful_verify"),
    "cited_qa": lambda c: _trial_books_kb(c, "cited_qa"),
}


_LAUNCH_STATE = {}   # v0.35.0：最近一次由技能中心启动的插件进程（按 skill_id 记录 Popen），供「隐藏主界面 → 插件关闭后自动返回」查询

_LAUNCH_LOCK = threading.Lock()   # v0.37.0：launch_skill 互斥 —— 连点 / 并发 launch 只放行一个，不会再起第二个插件窗口
_SCAN_WINDOWS = True             # v0.37.0：是否扫描桌面上现存的「提取问答」窗口（单测里关掉，避免碰到真实窗口）


def _pid_alive(pid):
    """进程是否还活着（v0.37.0：认领的外部插件窗口没有 Popen 对象，用 pid 判断存活）。"""
    try:
        pid = int(pid)
    except Exception:  # noqa: BLE001
        return False
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        k32 = ctypes.windll.kernel32
        k32.OpenProcess.restype = ctypes.c_void_p
        k32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
        k32.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
        k32.CloseHandle.argtypes = [ctypes.c_void_p]
        h = k32.OpenProcess(0x1000, 0, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        try:
            code = ctypes.c_ulong()
            if not k32.GetExitCodeProcess(h, ctypes.byref(code)):
                return False
            return code.value == 259          # STILL_ACTIVE
        finally:
            k32.CloseHandle(h)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _find_qa_plugin_pids():
    """桌面上现有「提取问答」插件窗口的主进程号（v0.37.0）。

    只认标题恰好是「提取问答」（renderer/index.html 的 <title>）、窗口类是 Chrome_WidgetWin_1（Electron）的
    顶层可见窗口 —— 这样即使服务重启过、或插件是被启动脚本/别的入口手动打开的，也能被识别
    （启动时复用同一个窗口 / 退出时一并安全关闭）。
    """
    if os.name != "nt" or not _SCAN_WINDOWS or os.environ.get("GX_NO_PLUGIN_SCAN") == "1":
        return []
    import ctypes
    from ctypes import wintypes
    u32 = ctypes.windll.user32
    out = []
    proto = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

    def _cb(hwnd, _lp):
        try:
            h = wintypes.HWND(int(hwnd))
            if not u32.IsWindowVisible(h):
                return True
            n = u32.GetWindowTextLengthW(h)
            if n <= 0 or n > 64:
                return True
            buf = ctypes.create_unicode_buffer(n + 2)
            u32.GetWindowTextW(h, buf, n + 2)
            if buf.value.strip() != "提取问答":
                return True
            cls = ctypes.create_unicode_buffer(128)
            u32.GetClassNameW(h, cls, 128)
            if cls.value != "Chrome_WidgetWin_1":
                return True
            pid = wintypes.DWORD(0)
            u32.GetWindowThreadProcessId(h, ctypes.byref(pid))
            p = int(pid.value)
            if p > 0 and p not in out:
                out.append(p)
        except Exception:  # noqa: BLE001
            pass
        return True

    try:
        u32.EnumWindows(proto(_cb), 0)
    except Exception:  # noqa: BLE001
        pass
    return out
CLOSE_TIMEOUT_S = 5.0        # v0.36.0：请求插件优雅退出的等待时间（秒）
CLOSE_FORCE_WAIT_S = 2.0     # 强制结束进程后的等待时间
CLOSE_POLL_S = 0.1


def launch_status(core, skill_id):
    """查询最近一次由「技能中心」启动的插件窗口是否还开着（v0.35.0）。

    返回 running=True/False、pid、exit_code 与已运行秒数；从未启动过（或服务重启后）返回 state=idle。
    正文工具栏「提取问答」在隐藏主界面后据此判断提取是否完成，桌面端主进程也在轮询这个接口。
    """
    sid = _resolve_id(skill_id)
    st = _LAUNCH_STATE.get(sid)
    if not st:
        return {"ok": True, "skill_id": sid, "state": "idle", "running": False, "pid": None,
                "exit_code": None, "started_at": None, "elapsed_s": None}
    proc = st.get("proc")
    if proc is not None:
        rc = proc.poll()
        running = rc is None
    else:   # v0.37.0：认领的桌面已有窗口（服务重启前 / 手动打开）没有 Popen，按 pid 判断存活
        running = _pid_alive(st.get("pid"))
        rc = None if running else -1
    if not running and st.get("exit_code") is None:
        st["exit_code"] = rc
        st["ended_ts"] = time.time()
    end_ts = st.get("ended_ts") or time.time()
    return {"ok": True, "skill_id": sid, "state": "running" if running else "exited",
            "running": running, "pid": st.get("pid"), "exit_code": st.get("exit_code", rc),
            "plugin": {"id": QA_PLUGIN_ID, "name": st.get("name"), "version": st.get("version")},
            "started_at": st.get("at"), "elapsed_s": round(end_ts - st.get("ts", end_ts), 1)}


def launch_skill(core, skill_id):
    """打开功能插件窗口（v0.34）：目前只有 qa_extract（提取问答）可启动独立窗口。"""
    sid = _resolve_id(skill_id)
    meta = next(m for m in BUILTIN if m["id"] == sid)
    if not meta.get("launchable"):
        raise ApiError("skill_not_launchable", "「%s」没有独立插件窗口，直接在归墟主界面使用即可" % meta["name"], 400)
    if sid in (_load(core).get("disabled") or []):
        raise ApiError("skill_disabled", "技能已停用，请先启用再打开插件", 409)
    info = qa_plugin_info()
    if not info["ok"]:
        raise ApiError("plugin_not_ready", "插件暂时打不开：" + "；".join(info["problems"]), 409)
    man = info["manifest"] or {}
    name = str(man.get("name") or meta["name"])
    cmd = [info["electron"], info["dir"]]
    base_ret = {"ok": True, "skill_id": sid,
                "plugin": {"id": str(man.get("id") or QA_PLUGIN_ID), "name": name,
                           "version": info["version"], "dir": info["dir"]}}
    if os.environ.get("GX_QA_LAUNCH_DRY"):
        return {**base_ret, "dry_run": True, "command": cmd, "message": "（演练）将打开「%s」插件窗口" % name}
    # v0.37.0：并发/连点防重 —— 「查重 → 启动 → 先登记 → 观察是否秒退」整段加锁：
    # 点击两三次时第一次请求持锁完成登记，后面的请求进来直接复用同一个进程，不会再拉第二个窗口。
    with _LAUNCH_LOCK:
        cur = _LAUNCH_STATE.get(sid)
        if cur and cur.get("proc") is not None and cur["proc"].poll() is None:
            return {**base_ret, "pid": cur["pid"], "reused": True,
                    "message": "「%s」插件窗口已经在运行（pid %d）" % (name, cur["pid"])}
        if cur is None or cur.get("proc") is None or cur["proc"].poll() is not None:
            # 服务端记录里没有（服务重启过 / 旧的已退出）：看看桌面上是不是还开着「提取问答」窗口
            ext = _find_qa_plugin_pids()
            if ext:
                pid0 = int(ext[0])
                _LAUNCH_STATE[sid] = {"pid": pid0, "proc": None, "ts": time.time(), "at": now_iso(),
                                      "name": name, "version": info["version"], "adopted": True}
                core.log("skill_launch_reuse", "复用已打开的「%s」插件窗口（pid %d）" % (name, pid0),
                         {"skill_id": sid, "pid": pid0})
                return {**base_ret, "pid": pid0, "reused": True,
                        "message": "「%s」插件窗口已经在运行（pid %d）" % (name, pid0)}
        _LAUNCH_STATE.pop(sid, None)   # 新一次启动：先作废上一次的进程记录
        log_path = os.path.join(core.root, "日志", "插件启动.log")
        errf = None
        try:
            os.makedirs(os.path.dirname(log_path), exist_ok=True)
            errf = open(log_path, "ab")
            errf.write(("\n[%s] 打开「%s」v%s：%s\n" % (now_iso(), name, info["version"] or "—", " ".join(cmd))).encode("utf-8"))
            errf.flush()
        except OSError:
            errf = None
        env = os.environ.copy()
        for k in ("ELECTRON_RUN_AS_NODE", "NODE_PATH"):
            env.pop(k, None)
        # 插件进程的 stdout/stderr 落到 data/日志/插件启动.log：窗口打不开时能说清原因（v0.34）
        kw = {"cwd": info["dir"], "env": env, "stdin": subprocess.DEVNULL,
              "stdout": errf if errf is not None else subprocess.DEVNULL,
              "stderr": subprocess.STDOUT if errf is not None else subprocess.DEVNULL, "close_fds": True}
        if os.name == "nt":
            kw["creationflags"] = 0x00000200 | 0x00000008  # CREATE_NEW_PROCESS_GROUP | DETACHED_PROCESS
        try:
            proc = subprocess.Popen(cmd, **kw)
        except Exception as e:  # noqa: BLE001
            raise ApiError("plugin_launch_failed", "启动插件窗口失败：" + str(e)[:160], 500) from None
        finally:
            if errf is not None:
                try:
                    errf.close()
                except OSError:
                    pass
        # v0.37.0：Popen 一成功就先登记进程（旧版是 settle 观察之后才登记 —— 连点时那 1 秒空窗里会被再启动一个）
        _LAUNCH_STATE[sid] = {"pid": proc.pid, "proc": proc, "ts": time.time(), "at": now_iso(),
                              "name": name, "version": info["version"]}
        # 稍等片刻确认插件进程没有秒退（缺运行库 / 脚本报错 / 没有桌面会话），把真实原因回给界面
        deadline = time.time() + LAUNCH_SETTLE_S
        while time.time() < deadline and proc.poll() is None:
            time.sleep(0.05)
        rc = proc.poll()
        if rc is not None:
            _LAUNCH_STATE.pop(sid, None)
            tail = _tail_text(log_path, 600)
            if isinstance(rc, int) and rc >= 0:
                detail = "退出码 %d" % rc
            else:
                detail = "状态 %s" % rc
            core.log("skill_launch_failed", "功能插件启动后立即退出：%s（%s）" % (name, detail),
                     {"skill_id": sid, "plugin": base_ret["plugin"]["id"], "rc": rc, "tail": tail})
            raise ApiError("plugin_launch_failed",
                           "「%s」插件窗口没能打开（%s）：%s。可改用 plugins/qa-extract 里的启动脚本，或查看 data/日志/插件启动.log"
                           % (name, detail, tail.splitlines()[-1][:200] if tail.strip() else "没有更多错误信息"), 500)
        core.log("skill_launch", "打开功能插件：%s（pid %d）" % (name, proc.pid),
                 {"skill_id": sid, "plugin": base_ret["plugin"]["id"], "version": info["version"], "pid": proc.pid})
        return {**base_ret, "pid": proc.pid, "message": "已打开「%s」插件窗口（v%s）" % (name, info["version"] or "—")}


def _titled_windows_of_pid(pid):
    """返回某进程（Windows）带标题的顶层窗口句柄列表；非 Windows 返回空。"""
    if os.name != "nt":
        return []
    import ctypes
    from ctypes import wintypes
    u32 = ctypes.windll.user32
    out = []
    proto = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

    def _cb(hwnd, _lp):
        p = wintypes.DWORD()
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
        if p.value == int(pid) and u32.GetWindowTextLengthW(hwnd) > 0:
            out.append(int(hwnd))
        return True

    try:
        u32.EnumWindows(proto(_cb), 0)
    except Exception:  # noqa: BLE001
        return []
    return out


def _request_graceful_close(pid, with_taskkill_fallback=False):
    """请求插件进程自己走正常关闭流程（v0.36.0）。

    Windows：给它的带标题顶层窗口逐个发 WM_CLOSE → Electron 关闭窗口 → window-all-closed → app.quit()
    → before-quit 清理读取助手。刚启动的插件窗口可能还没创建出来，调用方会在超时内每 0.5 秒重试；
    窗口一直找不到时可用 with_taskkill_fallback 退回 `taskkill /PID`（不带 /F，也只是请求关闭）。
    其他系统发 SIGTERM。返回触达的窗口/请求数。
    """
    if os.name == "nt":
        import ctypes
        u32 = ctypes.windll.user32
        WM_CLOSE = 0x0010
        n = 0
        for hwnd in _titled_windows_of_pid(pid):
            try:
                if u32.PostMessageW(hwnd, WM_CLOSE, 0, 0):
                    n += 1
            except Exception:  # noqa: BLE001
                pass
        if n == 0 and with_taskkill_fallback:
            try:
                subprocess.run(["taskkill", "/PID", str(pid)], stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, timeout=5,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                n = 1
            except Exception:  # noqa: BLE001
                n = 0
        return n
    try:
        import signal
        os.kill(int(pid), signal.SIGTERM)
        return 1
    except Exception:  # noqa: BLE001
        return 0


def _force_kill_pid(pid):
    """兜底强杀插件进程树（仅在优雅关闭超时后使用）。"""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=8,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        else:
            import signal
            os.kill(int(pid), signal.SIGKILL)
        return True
    except Exception:  # noqa: BLE001
        return False


def _close_pid_loop(core, pid, name, is_running, timeout=None, force=True):
    """对某个插件进程做优雅关闭：每 0.5 秒发一次 WM_CLOSE（刚启动还没建好窗口也能收到），
    timeout 秒内不退才强制结束进程树。返回 {alive, forced, targeted, close_s}。"""
    t0 = time.time()
    tmo = CLOSE_TIMEOUT_S if timeout is None else float(timeout)
    deadline = t0 + max(0.2, tmo)
    targeted = 0
    first_posted = False
    next_try = 0.0
    while time.time() < deadline and is_running():
        now = time.time()
        if now >= next_try:
            # 每 0.5 秒重发 WM_CLOSE：刚打开还没建好窗口的插件在下一次就能收到；已收到的会直接退出循环
            n = _request_graceful_close(pid, with_taskkill_fallback=(not first_posted and now - t0 >= 0.8))
            if not first_posted and n > 0:
                first_posted = True
            targeted += n
            next_try = now + 0.5
        time.sleep(CLOSE_POLL_S)
    alive = is_running()
    forced = False
    if alive and force:
        forced = True
        _force_kill_pid(pid)
        deadline = time.time() + CLOSE_FORCE_WAIT_S
        while time.time() < deadline and is_running():
            time.sleep(CLOSE_POLL_S)
        alive = is_running()
    return {"alive": alive, "forced": forced, "targeted": targeted, "close_s": round(time.time() - t0, 1)}


def close_skill_plugin(core, skill_id, timeout=None, force=True):
    """安全关闭由技能中心打开的插件窗口（v0.36.0）。

    先请求插件自己正常退出（WM_CLOSE / SIGTERM），在 timeout 内退出 = 安全退出；
    超时才强杀进程树并记 `skill_close_forced`，保证主程序退出时不会留下孤儿插件。
    返回 {ok, skill_id, state, closed, pid, forced, exit_code, close_s, message}。
    """
    sid = _resolve_id(skill_id)
    st = _LAUNCH_STATE.get(sid)
    if not st:
        return {"ok": True, "skill_id": sid, "state": "idle", "closed": False, "pid": None,
                "forced": False, "exit_code": None, "close_s": 0.0, "message": "没有由技能中心打开的插件窗口"}
    proc = st.get("proc")
    pid = int(st.get("pid") or 0)
    name = st.get("name") or sid
    if proc is not None:
        rc = proc.poll()
        is_running = lambda: proc.poll() is None  # noqa: E731
    else:   # v0.37.0：认领的桌面已有窗口（手动启动 / 服务重启前遗留）
        rc = None if _pid_alive(pid) else -1
        is_running = lambda: _pid_alive(pid)  # noqa: E731
    if rc is not None:
        if st.get("exit_code") is None:
            st["exit_code"] = rc
            st["ended_ts"] = time.time()
        return {"ok": True, "skill_id": sid, "state": "exited", "closed": False, "pid": pid,
                "forced": False, "exit_code": st.get("exit_code"), "close_s": 0.0,
                "message": "「%s」插件窗口已经关闭" % name}
    res = _close_pid_loop(core, pid, name, is_running, timeout=timeout, force=force)
    targeted = res["targeted"]
    close_s = res["close_s"]
    forced = res["forced"]
    if res["alive"]:
        core.log("skill_close_failed", "功能插件未能退出：%s（pid %d）" % (name, pid),
                 {"skill_id": sid, "pid": pid, "forced": forced, "targeted": targeted})
        return {"ok": False, "skill_id": sid, "state": "running", "closed": False, "pid": pid,
                "forced": forced, "exit_code": None, "close_s": close_s,
                "message": "「%s」插件窗口没有响应关闭请求" % name}
    rc = proc.poll() if proc is not None else -1
    st["exit_code"] = rc
    st["ended_ts"] = time.time()
    core.log("skill_close_forced" if forced else "skill_close",
             ("强制结束功能插件：%s（pid %d，退出码 %s）" if forced else "安全关闭功能插件：%s（pid %d，退出码 %s）")
             % (name, pid, rc),
             {"skill_id": sid, "pid": pid, "forced": forced, "exit_code": rc,
              "targeted": targeted, "close_s": close_s})
    return {"ok": True, "skill_id": sid, "state": "exited", "closed": True, "pid": pid,
            "forced": forced, "exit_code": rc, "close_s": close_s,
            "message": ("已强制结束「%s」插件窗口" if forced else "已安全关闭「%s」插件窗口") % name}


def _close_pid_graceful(core, pid, name="提取问答", timeout=None, force=True):
    """按进程号关闭一个「提取问答」窗口（v0.37.0：服务端没有跟踪记录的残留 / 手动启动的实例）。"""
    res = _close_pid_loop(core, pid, name, lambda: _pid_alive(pid), timeout=timeout, force=force)
    targeted = res["targeted"]
    close_s = res["close_s"]
    forced = res["forced"]
    if res["alive"]:
        core.log("skill_close_failed", "功能插件未能退出：%s（pid %d）" % (name, pid),
                 {"skill_id": "qa_extract", "pid": pid, "forced": forced, "targeted": targeted})
        return {"ok": False, "state": "running", "closed": False, "forced": forced,
                "exit_code": None, "close_s": close_s, "message": "「%s」插件窗口没有响应关闭请求" % name}
    core.log("skill_close_forced" if forced else "skill_close",
             ("强制结束功能插件：%s（pid %d，退出码 %s）" if forced else "安全关闭功能插件：%s（pid %d，退出码 %s）")
             % (name, pid, "-1"),
             {"skill_id": "qa_extract", "pid": pid, "forced": forced, "exit_code": None,
              "targeted": targeted, "close_s": close_s})
    return {"ok": True, "state": "exited", "closed": True, "forced": forced,
            "exit_code": None, "close_s": close_s,
            "message": ("已强制结束「%s」插件窗口" if forced else "已安全关闭「%s」插件窗口") % name}


def close_all_plugins(core, timeout=None, force=True):
    """安全关闭所有正在运行的插件窗口（v0.36.0：主程序 / 服务退出前调用，幂等）。

    v0.37.0：除技能中心启动并记录的实例外，还扫一遍桌面上的「提取问答」窗口（手动启动的、
    服务重启前遗留的、历史上多开的），同样按「先优雅关闭、超时才强杀」处理。
    """
    results = []
    seen = set()
    for sid in list(_LAUNCH_STATE.keys()):
        st = _LAUNCH_STATE.get(sid) or {}
        try:
            seen.add(int(st.get("pid") or 0))
        except Exception:  # noqa: BLE001
            pass
        try:
            results.append(close_skill_plugin(core, sid, timeout=timeout, force=force))
        except Exception as e:  # noqa: BLE001
            results.append({"ok": False, "skill_id": sid, "closed": False, "state": "error",
                            "message": "关闭插件出错：" + str(e)[:160]})
    for pid in _find_qa_plugin_pids():
        if pid in seen:
            continue
        try:
            r = _close_pid_graceful(core, pid, "提取问答", timeout=timeout, force=force)
            r.update({"skill_id": "qa_extract", "pid": pid})
            results.append(r)
        except Exception as e:  # noqa: BLE001
            results.append({"ok": False, "skill_id": "qa_extract", "closed": False, "state": "error", "pid": pid,
                            "message": "关闭插件出错：" + str(e)[:160]})
    closed = [r for r in results if r.get("closed")]
    still = [r for r in results if not r.get("ok")]
    return {"ok": not still, "closed": len(closed), "running": len(still), "results": results,
            "message": ("已安全关闭 %d 个插件窗口" % len(closed)) if closed else "没有正在运行的插件窗口"}


def run_trial(core, skill_id):
    sid = _resolve_id(skill_id)
    store = _load(core)
    if sid in (store.get("disabled") or []):
        raise ApiError("skill_disabled", "技能已停用，请先启用再试跑", 409)
    t0 = time.time()
    try:
        ok, message = _TRIALS[sid](core)
    except ApiError as e:
        ok, message = False, e.message
    except Exception as e:  # noqa: BLE001
        ok, message = False, "试跑出错：" + str(e)[:160]
    tr = {"ok": bool(ok), "message": str(message)[:300], "elapsed_ms": int(round((time.time() - t0) * 1000)), "at": now_iso()}
    store.setdefault("trials", {})[sid] = tr
    _save(core, store)
    core.log("skill_trial", "技能试跑：%s（%s）" % (sid, "通过" if ok else "未通过"), {"skill_id": sid, "ok": bool(ok), "elapsed_ms": tr["elapsed_ms"]})
    return {"ok": True, "skill_id": sid, "trial": tr}


def set_enabled(core, skill_id, enabled):
    sid = _resolve_id(skill_id)
    store = _load(core)
    dis = [x for x in (store.get("disabled") or []) if x != sid]
    if not enabled:
        dis.append(sid)
    store["disabled"] = dis
    _save(core, store)
    core.log("skill_toggle", "技能「%s」已%s" % (sid, "启用" if enabled else "停用"), {"skill_id": sid, "enabled": bool(enabled)})
    meta = next(m for m in BUILTIN if m["id"] == sid)
    return {"ok": True, "skill": _card(core, meta, store)}


# ---------------- 只读列出 WorkBuddy 自建技能 ----------------

def _wb_skills_dir():
    return os.environ.get("GX_WORKBUDDY_SKILLS_DIR") or os.path.join(os.path.expanduser("~"), ".workbuddy", "skills")


def _parse_skill_md(text):
    out = {}
    if not text.startswith("---"):
        return out
    parts = text.split("---", 2)
    if len(parts) < 3:
        return out
    for ln in parts[1].splitlines():
        if ":" in ln:
            k, v = ln.split(":", 1)
            k = k.strip().lower()
            v = v.strip().strip('"').strip("'")
            if k and v and k not in out:
                out[k] = v
    out["_body"] = parts[2].strip()
    return out


def list_workbuddy_skills(core=None):
    base = _wb_skills_dir()
    out = {"dir": base, "exists": os.path.isdir(base), "count": 0, "skills": []}
    if not out["exists"]:
        return out
    try:
        names = sorted(os.listdir(base))
    except OSError:
        return out
    for nm in names[:120]:
        if nm.startswith((".", "_")):
            continue
        d = os.path.join(base, nm)
        p = os.path.join(d, "SKILL.md")
        if not (os.path.isdir(d) and os.path.isfile(p)):
            continue
        try:
            with open(p, encoding="utf-8", errors="replace") as f:
                head = f.read(6000)
        except OSError:
            continue
        fm = _parse_skill_md(head)
        desc = re.sub(r"\s+", " ", str(fm.get("description") or "")).strip()
        if not desc:
            body = re.sub(r"^#.*$", "", fm.get("_body") or "", flags=re.M).strip()
            desc = re.sub(r"\s+", " ", body)[:120]
        out["skills"].append({"name": nm, "title": str(fm.get("name") or nm)[:60],
                              "description": desc[:180], "version": str(fm.get("version") or fm.get("standard_version") or "")[:24],
                              "has_notes": os.path.isfile(os.path.join(d, "NOTES.md")),
                              "has_references": os.path.isdir(os.path.join(d, "references")),
                              "has_scripts": os.path.isdir(os.path.join(d, "scripts"))})
    out["skills"].sort(key=lambda x: x["name"].lower())
    out["count"] = len(out["skills"])
    return out


# ---------------- 学习技能（草稿 → 试跑 → 登记） ----------------

def _safe_seg(s):
    s = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff_\-]+", "-", str(s or "")).strip("-")
    return (s[:40] or "skill")


def _draft_dir(core, did):
    return os.path.join(core.root, *DRAFT_DIR.split("/"), did)


def _reg_dir(core, did):
    return os.path.join(core.root, *REG_DIR.split("/"), did)


def _strip_html(html):
    txt = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html, flags=re.S | re.I)
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = re.sub(r"&nbsp;", " ", txt)
    txt = re.sub(r"\s+", " ", txt)
    return txt.strip()


def _fetch_url(core, url):
    from urllib.parse import urlsplit
    from services.web_capture import check_host
    u = urlsplit(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ApiError("bad_url", "链接必须是 http:// 或 https:// 开头的网址", 400)
    if not core.get_settings().get("outbound_enabled"):
        raise ApiError("outbound_disabled", "「出站网络请求」总开关未开启，不能联网学习；可改用本地目录", 400)
    check_host(u.hostname, u.port or (443 if u.scheme == "https" else 80))
    try:
        with httpx.Client(timeout=httpx.Timeout(15.0, connect=6.0), follow_redirects=True, trust_env=False) as cli:
            r = cli.get(url, headers={"User-Agent": "GuixuSkillLearn/1.0"})
    except Exception as e:  # noqa: BLE001
        raise ApiError("learn_fetch_failed", "抓取失败：" + str(e)[:120], 502) from None
    if r.status_code != 200:
        raise ApiError("learn_fetch_failed", "抓取失败：HTTP %d" % r.status_code, 502)
    html = r.text[:400000]
    mt = re.search(r"<title[^>]*>(.*?)</title>", html, flags=re.S | re.I)
    title = _strip_html(mt.group(1))[:80] if mt else u.hostname
    md = re.search(r'<meta[^>]+name=["\']description["\'][^>]+content=["\'](.*?)["\']', html, flags=re.S | re.I)
    desc = _strip_html(md.group(1))[:200] if md else _strip_html(html)[:200]
    return title, desc, _strip_html(html)[:6000]


def _read_dir_source(path):
    p = os.path.abspath(path)
    if not os.path.isdir(p):
        raise ApiError("bad_source", "目录不存在：" + path, 400)
    name = os.path.basename(p.rstrip("/\\")) or "本地目录"
    desc, files, body = "", [], []
    sp = os.path.join(p, "SKILL.md")
    if os.path.isfile(sp):
        try:
            with open(sp, encoding="utf-8", errors="replace") as f:
                head = f.read(8000)
            fm = _parse_skill_md(head)
            if fm.get("name"):
                name = str(fm["name"])[:60]
            desc = re.sub(r"\s+", " ", str(fm.get("description") or ""))[:200]
            body.append(fm.get("_body") or head[:1500])
        except OSError:
            pass
    try:
        files = sorted(x for x in os.listdir(p) if not x.startswith("."))[:20]
    except OSError:
        files = []
    if not desc:
        desc = "来自本地目录 %s（%d 个条目）" % (name, len(files))
    return name, desc, files, "\n".join(body)[:1500]


def _build_draft_md(name, desc, source, source_kind, facts):
    ts = now_iso()
    lines = [
        "---", "name: %s" % name, "description: %s" % desc,
        "standard_version: 0.1.0-draft", "source: %s" % source, "source_kind: %s" % source_kind,
        "created_at: %s" % ts, "status: draft", "---", "",
        "# %s" % name, "",
        "## 它能做什么", desc or "（待补充：一句话说明这个技能解决什么问题）", "",
        "## 什么时候用", "- 遇到同类任务时优先调用本方法，不必从空白开始。", "",
        "## 步骤", "1. 明确输入与期望产出（见「资料摘录」）。", "2. 按资料里的做法逐步执行，每步留下可检查的结果。",
        "3. 完成后逐条对照「验收清单」自检。", "",
        "## 输入 / 输出", "- 输入：%s" % ("资料目录 / 链接：" + source), "- 输出：按本技能步骤得到的可复用结果", "",
        "## 验收清单", "- [ ] 产出符合「它能做什么」里写的目标", "- [ ] 步骤可复现，关键判断有依据", "- [ ] 已人工检查一遍并试跑通过", "",
        "## 资料摘录", facts or "（没有取到可摘录的资料，请补充）", "",
        "## 来源", "- %s（%s）" % (source, source_kind),
    ]
    return "\n".join(lines) + "\n"


def learn_skill(core, payload=None):
    b = payload if isinstance(payload, dict) else {}
    source = str(b.get("source") or "").strip()
    if not source:
        raise ApiError("bad_source", "请提供学习来源：本地目录路径或 http(s) 链接", 400)
    if len(source) > 1000:
        raise ApiError("bad_source", "来源过长（最多 1000 字符）", 400)
    if re.match(r"^https?://", source, re.I):
        kind = "url"
        title, desc, text = _fetch_url(core, source)
        facts = "网页标题：%s\n摘要：%s\n正文节选：%s" % (title, desc, text[:1200])
        name = str(b.get("name") or title or "网页技能").strip()[:40]
    elif os.path.isdir(source):
        kind = "dir"
        name, desc, files, body = _read_dir_source(source)
        name = str(b.get("name") or name).strip()[:40]
        facts = "目录条目：%s\n%s" % ("、".join(files[:12]) or "（空目录）", ("\n" + body) if body else "")
    else:
        raise ApiError("bad_source", "来源不存在：请提供本机已存在的目录路径，或 http(s) 链接", 400)
    ts = now_iso()
    did = "skd_" + datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + secrets.token_hex(2)
    md = _build_draft_md(name, desc or "学习草稿（待补充说明）", source, kind, facts)
    ddir = _draft_dir(core, did)
    os.makedirs(ddir, exist_ok=True)
    with open(os.path.join(ddir, "SKILL.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write(md)
    store = _load(core)
    rec = {"id": did, "name": name, "source": source, "source_kind": kind, "created_at": ts,
           "status": "draft", "trial_ok": False, "trial": None, "slug": _safe_seg(name)}
    store["drafts"].append(rec)
    _save(core, store)
    core.log("skill_learn", "学习技能草稿：「%s」（来源 %s）" % (name, kind), {"draft_id": did, "source_kind": kind})
    return {"ok": True, "draft": rec, "content": md}


def _find_draft(store, did):
    rec = next((x for x in store.get("drafts") or [] if x.get("id") == did), None)
    if not rec:
        raise ApiError("draft_not_found", "技能草稿不存在", 404)
    return rec


def trial_draft(core, draft_id):
    store = _load(core)
    rec = _find_draft(store, draft_id)
    p = os.path.join(_draft_dir(core, draft_id), "SKILL.md")
    ok, msg = False, "草稿文件缺失"
    if os.path.isfile(p):
        with open(p, encoding="utf-8", errors="replace") as f:
            md = f.read()
        ok_head = md.startswith("---") and "\nname:" in md
        ok_sec = "## 验收清单" in md and "## 步骤" in md
        ok = bool(ok_head and ok_sec and len(md) > 120)
        msg = "草稿结构检查通过（含文件头 / 步骤 / 验收清单，共 %d 字）" % len(md) if ok else "草稿结构不完整：需要文件头、步骤、验收清单"
    tr = {"ok": ok, "message": msg, "at": now_iso()}
    rec["trial"] = tr
    rec["trial_ok"] = bool(ok)
    _save(core, store)
    core.log("skill_draft_trial", "技能草稿试跑：「%s」（%s）" % (rec.get("name"), "通过" if ok else "未通过"), {"draft_id": draft_id, "ok": ok})
    return {"ok": True, "draft": rec}


def approve_draft(core, draft_id):
    store = _load(core)
    rec = _find_draft(store, draft_id)
    if not rec.get("trial_ok"):
        raise ApiError("trial_required", "草稿还没有试跑通过：请先点「试跑一次」，通过后才能登记为正式技能", 409)
    src = os.path.join(_draft_dir(core, draft_id), "SKILL.md")
    if not os.path.isfile(src):
        raise ApiError("draft_not_found", "草稿文件缺失", 404)
    rdir = _reg_dir(core, draft_id)
    os.makedirs(rdir, exist_ok=True)
    shutil.copyfile(src, os.path.join(rdir, "SKILL.md"))
    rec["status"] = "registered"
    rec["registered_at"] = now_iso()
    store["registered"].append({**rec})
    store["drafts"] = [x for x in store["drafts"] if x.get("id") != draft_id]
    _save(core, store)
    core.log("skill_register", "学习技能已登记：「%s」" % rec.get("name"), {"draft_id": draft_id, "skill_name": rec.get("name")})
    return {"ok": True, "registered": store["registered"][-1]}


def delete_draft(core, draft_id):
    store = _load(core)
    rec = _find_draft(store, draft_id)
    store["drafts"] = [x for x in store["drafts"] if x.get("id") != draft_id]
    _save(core, store)
    d = os.path.abspath(_draft_dir(core, draft_id))
    base = os.path.abspath(os.path.join(core.root, *DRAFT_DIR.split("/")))
    if d.startswith(base + os.sep) and os.path.isdir(d):
        shutil.rmtree(d, ignore_errors=True)
    core.log("skill_draft_delete", "删除技能草稿：「%s」" % rec.get("name"), {"draft_id": draft_id})
    return {"ok": True, "deleted": draft_id}


def list_skills(core):
    store = _load(core)
    cards = [_card(core, m, store) for m in BUILTIN]
    drafts = []
    for rec in store.get("drafts") or []:
        p = os.path.join(_draft_dir(core, rec["id"]), "SKILL.md")
        content = ""
        if os.path.isfile(p):
            try:
                with open(p, encoding="utf-8", errors="replace") as f:
                    content = f.read()
            except OSError:
                content = ""
        drafts.append({**rec, "content": content})
    return {"ok": True, "schema": SCHEMA, "builtin": cards, "drafts": drafts,
            "registered": store.get("registered") or [], "workbuddy": list_workbuddy_skills(core),
            "git_guard": "学习技能只写入归墟库内 技能/ 目录，不会修改全局 ~/.workbuddy/skills/ 下的任何文件"}
