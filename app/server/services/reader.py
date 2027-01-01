# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟 v0.27 阅读室（B05）：上传原书 → 本地解析切章 → 三层阅读 → 读后草稿 → 审阅台 → 确认入库「阅读心得」。

流程（对应《阅读室》评估文档 V1–V3）：
  1) 上传：multipart 或 JSON；格式白名单 + sha256 去重（同书提示，可 force 重读）；文件落 阅读室/草稿/<book_id>/source.<ext>
  2) 解析（本地、不联网）：services/reader_parse.py → parsed.json（fulltext + chapters）
  3) 三层阅读（map-reduce，模型调用可被测试 monkeypatch：_chat_cloud / _chat_local）：
       · 第一层 全书骨架：目录 + 每章首尾抽样 → JSON（一句话 / 结构 / 重点章 / 主题词 / 术语）
       · 第二层 章节精读：每个「单元」（章或分块）→ 章节卡 JSON（主旨 / 论点+原文短引 / 案例 / 金句 / 关键词）
       · 第三层 成稿：前半（一句话 / 核心内容总结 / 主要结论与要点）+ 后半（心得 / 对我的帮助 / 马上能做的 3 件事 / 金句 / 存疑与异议）→ 分段 Markdown
  4) 草稿隔离：结果只写 阅读室/books.json 与 阅读室/草稿/<id>/，不进知识库、不进全文索引；可在审阅台改字、逐段重生成、丢弃
  5) 确认入库：core.create_item 到「阅读心得」分类（正文 = 读后文档），附件附原书 / 全文 / 阅读记录 / 图文读书卡（HTML，可选 PDF），条目来源记 kind=file
  6) V2：阅读目的 + 读前 3 问、读者画像（全局默认 + 单本可改）、速览 / 标准 / 深读、指定章节、引用 [第N章] 回原文、应用建议转任务（前端复用 /tasks）
  7) V3：书架（按主题词分组）、跨书对照 compare_books、MOBI/AZW3 转换引导（reader_parse 内）、自包含 HTML 读书卡（+ 本机 Chrome 打印 PDF）

外发与台账：云端调用累计 chars_sent，整本结束写一条 AI 台账（kind=reader_request）；未勾选「允许云端」时只用本机 Ollama。
"""
import base64
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import threading
import time
from datetime import datetime
from html import escape as _hesc
from urllib.parse import urlsplit

import httpx

from core import ApiError, now_iso, read_json, write_json_atomic, write_text_atomic
from services import ai_gateway as gw
from services import ask as ask_svc
from services import reader_parse as RP
from services import skills as skills_svc
from services import xiao_a as xa

SCHEMA = "guixu.reader@1.0.0"
DIR_NAME = "阅读室"
REG_REL = "阅读室/books.json"
PROFILE_REL = "阅读室/画像.json"
DRAFT_REL = "阅读室/草稿"
COVER_FILE = "cover.jpg"        # 草稿目录里的书籍封面（PDF 首页 / EPUB 封面图，供主题书架展示）
COVER_W = 520                   # 封面图最大宽度（px）

MODEL_SEL_REL = "阅读室/模型选择.json"   # 阅读室顶部「阅读模型」选择（全局）
CLOUD_PROVIDERS = ("deepseek", "openai_compatible")

# ---- 插件引擎（v0.57）：plugins/books-kb「书 → 可检索知识」 --------------------------------------
# 引擎 ≠ 模型：插件只接管「怎么读」（拆章 / 断点续跑 / 回验 / 锚定 / 知识包），语言生成仍走顶部所选阅读模型。
BOOKS_KB_ID = "books_kb"
BOOKS_KB_ENGINE = "plugin:books_kb"
BOOKS_KB_LABEL = "插件 · 书→可检索知识（Book-Skill 知识化）"
BOOKS_KB_DIRNAME = "books-kb"
_BOOKS_KB_REQUIRED = ("plugin.json", "engine/books_kb.py", "skills/book-to-skill/SKILL.md",
                      "skills/page-reader/SKILL.md", "skills/faithful-verify/SKILL.md",
                      "skills/cited-qa/SKILL.md", "LICENSES/UPSTREAM.md")
_BOOKS_KB_MODS = {}        # (路径, mtime) -> 已加载的引擎模块
_BOOKS_KB_LOCK = threading.Lock()
OLLAMA_TAGS_TIMEOUT = 1.2                 # 读取本机 Ollama 已装模型列表的超时（秒）

DEFAULT_CATEGORY = "阅读心得"
DEFAULT_TOPIC = "阅读"
DEFAULT_TAGS = ("读书笔记",)
DEFAULT_PROFILE = ("电商视觉设计师（广东佛山顺德，家电 / 3C 类目），有 AIGC 作图、空间渲染与电商内容经验；"
                   "想摆脱纯乙方视觉执行，把能力产品化，服务家电出海 B 端客户。")
PROFILE_MAX = 800
PURPOSE_MAX = 500
FOCUS_MAX = 120
MAX_DRAFT = 150000
MAX_CARD_CHARS_CLOUD = 9000
MAX_CARD_CHARS_LOCAL = 4500
LOCAL_NUM_CTX = 16384                   # 本机 Ollama 上下文：8192 装不下云端 7k 字的章节块（曾导致 HTTP 400）
LOCAL_INPUT_CHARS = 8000                # 本机调用时 user 提示词上限（字）：16k 上下文里给输出留足余量
LOCAL_FALLBACK_MAX_TOKENS = 1200        # 云端失败回退本机时的输出上限（本机慢，求稳）
MAX_VISION_OCR_PAGES = 24               # 取字层用本机视觉模型兜底读图，最多处理多少页（很慢，封顶）
MAX_CARDS = 80
MAX_COMPARE = 4
ANNOTATION_MAX = 200            # 单本书最多批注条数
ANNOTATION_QUOTE_MAX = 500      # 单条批注选中的原文上限（字）
ANNOTATION_NOTE_MAX = 2000      # 单条批注内容上限（字）

DEPTHS = {"skim": "速览", "standard": "标准", "deep": "深读"}
DEPTH_ORDER = ("skim", "standard", "deep")
STATUS_LABEL = {"queued": "排队中", "reading": "阅读中", "draft": "待审阅", "confirmed": "已入库",
                "failed": "失败", "discarded": "已丢弃"}

SECTIONS = [
    ("tldr", "一句话读懂"),
    ("summary", "一、核心内容总结"),
    ("points", "二、主要结论与要点"),
    ("insights", "三、读书心得"),
    ("foryou", "四、这本书对我的帮助"),
    ("actions", "五、马上能做的 3 件事"),
    ("quotes", "六、金句与原文摘录"),
    ("doubts", "七、存疑与异议"),
]
RELATED = ("related", "相关条目")
SECTION_TITLE = dict(SECTIONS + [RELATED])
SECTION_ORDER = [k for k, _ in SECTIONS]

DEPTH_LEN = {
    "skim": {"summary": "250–400 字（2–3 段）", "points_n": "5–7", "insights": "2–3 条", "foryou": "2–3 条",
             "quotes": "最多 6 条", "doubts": "1–3 条", "tone": "速览版：少而精，只留最要紧的"},
    "standard": {"summary": "500–900 字（3–6 段）", "points_n": "8–12", "insights": "3–5 条", "foryou": "3–4 条",
                 "quotes": "最多 10 条", "doubts": "2–4 条", "tone": "标准版：读懂作者的路数与关键证据"},
    "deep": {"summary": "900–1600 字（4–6 段）", "points_n": "12–16", "insights": "4–6 条", "foryou": "4–5 条",
             "quotes": "最多 12 条", "doubts": "3–5 条", "tone": "深读版：多做跨章归纳，点出前后呼应、矛盾与前提假设"},
}

FALLBACK_SECTION = {
    "tldr": "（模型没有写出这一段，可点「重生成这一段」再试）",
    "summary": "（这一段模型没有写出，可点「重生成这一段」再试一次。）",
    "points": "- （这一段模型没有写出，可点「重生成这一段」再试一次。）",
    "insights": "（这一段模型没有写出，可点「重生成这一段」再试一次。）",
    "foryou": "（这一段模型没有写出，可点「重生成这一段」再试一次。）",
    "actions": "1. （这一段模型没有写出，可点「重生成这一段」再试一次。）",
    "quotes": "- （这一段模型没有写出，可点「重生成这一段」再试一次。）",
    "doubts": "（这一段模型没有写出，可点「重生成这一段」再试一次。）",
}

_REG_LOCK = threading.RLock()
_RUN_LOCK = threading.Lock()
_RUNNING = {}                     # book_id -> threading.Event（置位 = 请求停止；键存在 = 有后台线程在跑）


class _Cancelled(BaseException):
    """用户主动停止阅读：继承 BaseException，避免被各阶段的 except Exception 吞掉。"""


def _is_running(book_id):
    with _RUN_LOCK:
        return book_id in _RUNNING


def _raise_cancelled(state):
    ev = (state or {}).get("cancel")
    if ev is not None and ev.is_set():
        raise _Cancelled()


def _request_cancel(book_id):
    """请求停止某本书的后台线程；返回当时是否真的有线程在跑。"""
    with _RUN_LOCK:
        ev = _RUNNING.get(book_id)
    if ev is None:
        return False
    ev.set()
    return True


def _heal_stale(core):
    """把「后台线程已不在、状态却仍是 reading」的书标记为已中断（服务退出/重启/线程异常都会造成），
    这样卡片不会永远卡在「阅读中」：会变成失败态，可继续读、可编辑、可删除。"""
    changed = []
    with _REG_LOCK:
        reg = _load_reg(core)
        with _RUN_LOCK:
            live = set(_RUNNING.keys())
        for b in reg["books"]:
            if b.get("status") == "reading" and b.get("id") not in live:
                b["status"] = "failed"
                b["error"] = {"code": "reader_interrupted",
                              "message": "上次阅读被中断（服务退出或重启）。已解析 / 已读的缓存都保留；点「继续读」可以接着读（扫描版 OCR 未完成时会重新识别），或直接删除。"}
                b["progress"] = {"stage": "failed", "label": "上次阅读被中断，可继续读或删除", "pct": 0, "done": 0, "total": 0}
                b["updated_at"] = now_iso()
                changed.append((b.get("id"), b.get("custom_title") or b.get("parsed_title") or b.get("title") or ""))
        if changed:
            _save_reg(core, reg)
    for bid, title in changed:
        try:
            core.log("reader_interrupted", "阅读室：检测到《%s》阅读已中断（服务重启/线程退出），已标记为可继续读" % title, {"book_id": bid})
        except Exception:  # noqa: BLE001
            pass
    return [x[0] for x in changed]


def _fill(tpl, **kw):
    out = tpl
    for k, v in kw.items():
        out = out.replace("{{" + k + "}}", str(v))
    return out


def _as_bool(v, default=False):
    if v is None:
        return default
    if isinstance(v, bool):
        return v
    return str(v).strip().lower() in ("1", "true", "yes", "on", "y")


def _clip(s, n):
    s = str(s or "")
    return s if len(s) <= n else s[:max(0, n - 1)] + "…"


def _read_text(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


# ================================================================ 存储与注册表

def _reg_path(core):
    return os.path.join(core.root, "阅读室", "books.json")


def _draft_dir(core, book_id):
    return os.path.join(core.root, "阅读室", "草稿", book_id)


def _profile_path(core):
    return os.path.join(core.root, "阅读室", "画像.json")


def _model_sel_path(core):
    return os.path.join(core.root, "阅读室", "模型选择.json")


# ================================================================ 插件引擎 books-kb（自检 / 加载）

def _repo_root():
    """归墟项目根目录（app/server/services → 上三级）。"""
    return os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))


def books_kb_dir():
    """插件目录：默认 <归墟>/plugins/books-kb；可用 GX_BOOKS_KB_DIR 覆盖（测试 / 自定义安装）。"""
    return os.environ.get("GX_BOOKS_KB_DIR") or os.path.join(_repo_root(), "plugins", BOOKS_KB_DIRNAME)


def books_kb_info():
    """books-kb 插件自检（只读本地文件、不联网）：目录 / 必需文件 / plugin.json / 版本。"""
    d = books_kb_dir()
    out = {"ok": False, "dir": d, "manifest": None, "version": "", "engine": BOOKS_KB_ENGINE, "problems": []}
    if not os.path.isdir(d):
        out["problems"].append("插件目录不存在：" + d)
        return out
    miss = [f for f in _BOOKS_KB_REQUIRED if not os.path.isfile(os.path.join(d, *f.split("/")))]
    if miss:
        out["problems"].append("插件文件缺失：" + "、".join(miss))
    try:
        man = read_json(os.path.join(d, "plugin.json"), None)
    except Exception:  # noqa: BLE001
        man = None
    if isinstance(man, dict):
        out["manifest"] = man
        out["version"] = str(man.get("version") or "")
        if str(man.get("id") or "") != BOOKS_KB_ID:
            out["problems"].append("plugin.json 的 id 不是 books_kb")
        if str(((man.get("engine") or {}) if isinstance(man.get("engine"), dict) else {}).get("value") or "") != BOOKS_KB_ENGINE:
            out["problems"].append("plugin.json 缺 engine.value=plugin:books_kb")
    else:
        out["problems"].append("plugin.json 缺失或无法解析")
    out["ok"] = not out["problems"]
    return out


def books_kb_module():
    """按文件路径加载 plugins/books-kb/engine/books_kb.py（只用标准库）。不可用返回 None，不抛错。"""
    info = books_kb_info()
    if not info["ok"]:
        return None
    path = os.path.join(info["dir"], "engine", "books_kb.py")
    try:
        key = (path, os.path.getmtime(path))
    except OSError:
        return None
    with _BOOKS_KB_LOCK:
        mod = _BOOKS_KB_MODS.get(key)
        if mod is not None:
            return mod
        try:
            spec = importlib.util.spec_from_file_location("gx_plugin_books_kb", path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
        except Exception:  # noqa: BLE001
            return None
        _BOOKS_KB_MODS.clear()
        _BOOKS_KB_MODS[key] = mod
        return mod


def plugin_choices(core):
    """阅读室下拉里的插件引擎选项（只列当前可用的插件）。"""
    info = books_kb_info()
    if not info["ok"]:
        return []
    return [{"id": BOOKS_KB_ENGINE, "kind": "plugin", "source": BOOKS_KB_ID, "provider": "", "model": BOOKS_KB_ID,
             "label": BOOKS_KB_LABEL, "ready": True, "note": "", "version": info["version"]}]


# ================================================================ 阅读模型选择（主程序已连接的全部大模型）

def _parse_model_id(mid):
    """解析保存的模型标识：auto / cloud:main:<model> / cloud:steward:<model> / local:<model> / plugin:books_kb。"""
    s = str(mid or "auto").strip()
    if s == BOOKS_KB_ENGINE:
        return {"id": s, "kind": "plugin", "source": BOOKS_KB_ID, "model": BOOKS_KB_ID}
    for pfx, kind, source in (("cloud:main:", "cloud", "main"),
                              ("cloud:steward:", "cloud", "steward"),
                              ("local:", "local", "ollama")):
        if s.startswith(pfx) and len(s) > len(pfx):
            return {"id": s, "kind": kind, "source": source, "model": s[len(pfx):]}
    return {"id": "auto", "kind": "auto", "source": "", "model": ""}


def _cloud_cfg(core, source="main"):
    """取一套云端配置（main=主 AI 服务，steward=智能管家 AI 服务），字段统一命名。"""
    if source == "steward":
        sc = core.get_steward_ai_config()
        return {"source": "steward", "enabled": bool(sc.get("steward_ai_enabled")),
                "provider": str(sc.get("steward_ai_provider") or ""), "base_url": str(sc.get("steward_ai_base_url") or ""),
                "model": str(sc.get("steward_ai_model") or ""), "api_key": str(sc.get("steward_ai_api_key") or ""),
                "outbound": bool(sc.get("outbound_enabled"))}
    ai = core.get_ai_config()
    return {"source": "main", "enabled": bool(ai.get("ai_enabled")),
            "provider": str(ai.get("ai_provider") or ""), "base_url": str(ai.get("ai_base_url") or ""),
            "model": str(ai.get("ai_model") or ""), "api_key": str(ai.get("ai_api_key") or ""),
            "outbound": bool(ai.get("outbound_enabled"))}


def _cloud_configured(cfg):
    return bool(cfg.get("enabled") and cfg.get("provider") in CLOUD_PROVIDERS and cfg.get("api_key")
                and str(cfg.get("base_url") or "").startswith(("http://", "https://"))
                and str(cfg.get("model") or "").strip())


def _selected_valid(core):
    """当前保存的阅读模型选择；未保存、对应配置已停用/改掉时回退 auto。"""
    d = read_json(_model_sel_path(core), None)
    sel = _parse_model_id((d or {}).get("model") if isinstance(d, dict) else "auto")
    if sel["kind"] == "cloud":
        cfg = _cloud_cfg(core, sel["source"])
        if _cloud_configured(cfg) and sel["model"] == str(cfg.get("model") or "").strip():
            return sel
        return _parse_model_id("auto")
    if sel["kind"] == "local":
        vc = core.get_vision_config()
        if (vc.get("vision_enabled") and str(vc.get("vision_base_url") or "").startswith(("http://", "https://"))
                and sel["model"] and len(sel["model"]) <= 120 and not re.search(r"[\s\x00-\x1f]", sel["model"])):
            return sel
        return _parse_model_id("auto")
    if sel["kind"] == "plugin":
        return sel if books_kb_info()["ok"] else _parse_model_id("auto")
    return sel


def _model_choice_label(core, sel):
    if sel["kind"] == "auto":
        return "自动选择（云端优先，失败回退本机）"
    if sel["kind"] == "cloud":
        cfg = _cloud_cfg(core, sel["source"])
        if sel["source"] == "steward":
            return "智能管家云端 · %s 文字模型 %s" % (cfg["provider"], sel["model"])
        return "云端 · %s 文字模型 %s" % (cfg["provider"], sel["model"])
    if sel["kind"] == "plugin":
        return BOOKS_KB_LABEL
    return "本机 · Ollama 模型 %s" % sel["model"]


def _av_for_selection(core, av, sel=None):
    """按所选阅读模型校正可用性标签（智能管家云端模型 / 指定本机模型）。"""
    out = dict(av or {})
    sel = sel or _selected_valid(core)
    if sel["kind"] == "cloud" and sel["source"] == "steward":
        cfg = _cloud_cfg(core, "steward")
        why = ""
        if not cfg.get("outbound"):
            why = "出站网络请求总开关未开启"
        elif out.get("library_mode") != "standard":
            why = "当前知识库是敏感库（禁止出网）"
        out["cloud_ready"] = not why
        out["cloud_reason"] = why
        out["cloud_label"] = "%s 文字模型 %s（智能管家配置）" % (cfg.get("provider"), cfg.get("model"))
    elif sel["kind"] == "local":
        out["local_label"] = "Ollama 本地模型 %s" % sel["model"]
    return out


def _auto_engine_for(sel, av):
    """顶部所选模型在「自动」且允许云端时会走哪套引擎（供状态 / 上传提示用）。"""
    if sel.get("kind") == "local":
        return "local" if av.get("local_ready") else ""
    if av.get("cloud_ready"):
        return "cloud"
    if av.get("local_ready"):
        return "local"
    return ""


def _effective_chat_cfg(core, engine_kind):
    """把顶部所选模型落到本次阅读实际使用的云端 / 本机配置：返回 ai_cfg / vc / provider / model / label。"""
    ai = core.get_ai_config()
    vc = core.get_vision_config()
    sel = _selected_valid(core)
    ai_default = {"base_url": ai.get("ai_base_url"), "model": ai.get("ai_model"), "api_key": ai.get("ai_api_key")}
    if engine_kind == "cloud":
        if sel["kind"] == "cloud":
            cfg = _cloud_cfg(core, sel["source"])
            label = "%s 文字模型 %s" % (cfg["provider"], cfg["model"])
            if sel["source"] == "steward":
                label += "（智能管家配置）"
            return {"ai_cfg": {"base_url": cfg["base_url"], "model": sel["model"], "api_key": cfg["api_key"]},
                    "vc": vc, "provider": cfg["provider"], "model": sel["model"], "source": sel["source"], "label": label,
                    "ai_provider": cfg["provider"], "ai_model": sel["model"], "ai_base_url": cfg["base_url"]}
        return {"ai_cfg": ai_default, "vc": vc, "provider": ai.get("ai_provider"), "model": ai.get("ai_model"),
                "source": "main", "label": "%s 文字模型 %s" % (ai.get("ai_provider"), ai.get("ai_model")),
                "ai_provider": ai.get("ai_provider"), "ai_model": ai.get("ai_model"), "ai_base_url": ai.get("ai_base_url")}
    model = sel["model"] if sel["kind"] == "local" else vc.get("vision_model")
    vc2 = dict(vc)
    vc2["vision_model"] = model
    return {"ai_cfg": ai_default, "vc": vc2, "provider": "ollama", "model": model, "source": "ollama",
            "label": "Ollama 本地模型 %s" % model,
            "ai_provider": ai.get("ai_provider"), "ai_model": ai.get("ai_model"), "ai_base_url": ai.get("ai_base_url")}


def _ollama_installed(core):
    """读本机 Ollama 已装模型（GET /api/tags；只列能生成文字的模型；失败返回 (False, [])，不抛错）。"""
    vc = core.get_vision_config()
    base = str(vc.get("vision_base_url") or "").rstrip("/")
    if not base.startswith(("http://", "https://")):
        return False, []
    try:
        if not xa._is_loopback(base) and not vc.get("outbound_enabled"):
            return False, []
        with httpx.Client(timeout=OLLAMA_TAGS_TIMEOUT, trust_env=False) as cli:
            r = cli.get(base + "/api/tags")
        if r.status_code != 200:
            return False, []
        data = r.json()
    except Exception:  # noqa: BLE001
        return False, []
    rows = []
    for m in ((data.get("models") if isinstance(data, dict) else None) or []):
        if not isinstance(m, dict) or not m.get("name"):
            continue
        caps = m.get("capabilities")
        if isinstance(caps, list) and caps and "completion" not in caps:
            continue          # 排除纯 embedding 等不能对话的模型
        rows.append({"name": str(m.get("name")), "vision": bool(isinstance(caps, list) and "vision" in caps)})
    rows.sort(key=lambda x: (0 if x["vision"] else 1, x["name"].lower()))
    return True, rows


def _model_choices(core, library_id=None, av=None):
    """主程序已连接的全部大模型：云端文字模型 / 智能管家云端模型 / 本机 Ollama 已装模型。"""
    av = av or ask_svc.availability(core, library_id)
    choices = [{"id": "auto", "kind": "auto", "source": "", "provider": "", "model": "",
                "label": "自动选择（云端优先，失败回退本机）", "ready": bool(av.get("cloud_ready") or av.get("local_ready")),
                "note": ""}]
    main = _cloud_cfg(core, "main")
    main_ok = _cloud_configured(main)
    if main_ok:
        ok = bool(av.get("cloud_ready"))
        choices.append({"id": "cloud:main:" + main["model"], "kind": "cloud", "source": "main",
                        "provider": main["provider"], "model": main["model"],
                        "label": "云端 · %s 文字模型 %s" % (main["provider"], main["model"]),
                        "ready": ok, "note": "" if ok else "（当前不可用：" + str(av.get("cloud_reason") or "未就绪") + "）"})
    stew = _cloud_cfg(core, "steward")
    same_as_main = (main_ok and main.get("provider") == stew.get("provider") and main.get("base_url") == stew.get("base_url")
                    and main.get("model") == stew.get("model"))
    if _cloud_configured(stew) and not same_as_main:
        s_why = ""
        if not stew.get("outbound"):
            s_why = "出站网络请求总开关未开启"
        elif av.get("library_mode") != "standard":
            s_why = "当前知识库是敏感库（禁止出网）"
        choices.append({"id": "cloud:steward:" + stew["model"], "kind": "cloud", "source": "steward",
                        "provider": stew["provider"], "model": stew["model"],
                        "label": "智能管家云端 · %s 文字模型 %s" % (stew["provider"], stew["model"]),
                        "ready": not s_why, "note": "" if not s_why else "（当前不可用：" + s_why + "）"})
    vc = core.get_vision_config()
    base = str(vc.get("vision_base_url") or "")
    if vc.get("vision_enabled") and base.startswith(("http://", "https://")):
        ok, rows = _ollama_installed(core)
        installed = {r["name"]: r for r in rows}
        want = str(vc.get("vision_model") or "").strip()
        sel = _selected_valid(core)
        names = []
        for nm in ([want] + [r["name"] for r in rows] + ([sel["model"]] if sel["kind"] == "local" else [])):
            if nm and nm not in names:
                names.append(nm)
        for nm in names:
            note = ""
            if not ok:
                note = "（未检测到本机 Ollama）"
            elif nm not in installed:
                note = "（Ollama 未安装）"
            if not av.get("local_ready"):
                note = "（" + str(av.get("local_reason") or "本机模型未就绪") + "）"
            label = "本机 · Ollama 模型 %s" % nm + ("（视觉）" if (nm in installed and installed[nm].get("vision")) else "")
            choices.append({"id": "local:" + nm, "kind": "local", "source": "ollama", "provider": "ollama", "model": nm,
                            "label": label, "ready": bool(av.get("local_ready")), "note": note,
                            "installed": nm in installed, "vision": bool(installed.get(nm, {}).get("vision"))})
    return choices


def list_models(core, library_id=None):
    """阅读室顶部模型选择：可选模型列表 + 插件引擎列表 + 当前选中项（读取本机 Ollama 已装列表，超时很快返回）。"""
    av0 = ask_svc.availability(core, library_id)
    sel = _selected_valid(core)
    av = _av_for_selection(core, av0, sel)
    choices = _model_choices(core, library_id, av=av)
    plugins = plugin_choices(core)
    ids = [c["id"] for c in choices] + [p["id"] for p in plugins]
    sid = sel["id"] if sel["id"] in ids else "auto"
    hit = next((c for c in (choices + plugins) if c["id"] == sid), choices[0])
    return {"ok": True, "library_id": library_id or av0.get("library_id"),
            "models": choices, "plugins": plugins, "selected": sid, "selected_label": hit["label"],
            "default_engine": _auto_engine_for(sel, av),
            "hint": "可选项 = 主程序已连接的全部大模型（云端文字模型 / 智能管家云端模型 / 本机 Ollama 已装模型）"
                    "＋插件引擎（只接管读的流程，语言生成仍用所选模型）；选完立即生效：之后新上传、继续读、重生成、跨书对照都按这个模型。"}


def set_model(core, payload, library_id=None):
    """切换阅读室全局使用的阅读模型（auto / cloud:main:<model> / cloud:steward:<model> / local:<model> / plugin:books_kb）。"""
    b = payload if isinstance(payload, dict) else {}
    mid = str(b.get("model") if b.get("model") is not None else "").strip()
    if not mid:
        raise ApiError("bad_request", "model 不能为空（可选 auto / cloud:main:<模型名> / cloud:steward:<模型名> / local:<模型名> / plugin:books_kb）", 400)
    sel = _parse_model_id(mid)
    if sel["kind"] == "auto":
        if mid != "auto":
            raise ApiError("bad_request", "未知的模型标识：" + _clip(mid, 80), 400)
    elif sel["kind"] == "plugin":
        info = books_kb_info()
        if not info["ok"]:
            raise ApiError("bad_request", "插件引擎不可用：" + "；".join(info["problems"][:2]), 400)
    elif sel["kind"] == "cloud":
        cfg = _cloud_cfg(core, sel["source"])
        if not _cloud_configured(cfg) or sel["model"] != str(cfg.get("model") or "").strip():
            raise ApiError("bad_request", "云端模型未连接：" + _clip(mid, 80) + "（请先在设置里启用 AI 服务并填写对应模型）", 400)
    else:
        vc = core.get_vision_config()
        nm = sel["model"]
        if not (vc.get("vision_enabled") and str(vc.get("vision_base_url") or "").startswith(("http://", "https://"))):
            raise ApiError("bad_request", "本机模型未启用：请先在设置里启用本机 Ollama 模型", 400)
        if not nm or len(nm) > 120 or re.search(r"[\s\x00-\x1f]", nm):
            raise ApiError("bad_request", "本机模型名不合法：" + _clip(nm, 60), 400)
    write_json_atomic(_model_sel_path(core), {"model": mid, "updated_at": now_iso()})
    lib = library_id or core.current_library()
    choices = _model_choices(core, lib)
    plugins = plugin_choices(core)
    hit = next((c for c in (choices + plugins) if c["id"] == mid), None) or {
        "id": mid, "label": _model_choice_label(core, sel), "kind": sel["kind"]}
    core.log("reader_model", "阅读室：切换阅读模型为「%s」" % hit["label"], {"model": mid, "kind": sel["kind"]})
    return {"ok": True, "selected": mid, "selected_label": hit["label"], "model": hit,
            "models": choices, "plugins": plugins}


def _load_reg(core):
    d = read_json(_reg_path(core), None)
    if not isinstance(d, dict):
        d = {}
    if not isinstance(d.get("books"), list):
        d["books"] = []
    return d


def _save_reg(core, d):
    d["schema"] = SCHEMA
    d["updated_at"] = now_iso()
    os.makedirs(os.path.dirname(_reg_path(core)), exist_ok=True)
    write_json_atomic(_reg_path(core), d)


def _get_book(core, book_id):
    bid = str(book_id or "").strip()
    with _REG_LOCK:
        for b in _load_reg(core)["books"]:
            if b.get("id") == bid:
                return dict(b)
    raise ApiError("book_not_found", "阅读室里没有这本书（可能已被丢弃或删除）", 404)


def _update_book(core, book_id, **fields):
    with _REG_LOCK:
        reg = _load_reg(core)
        for b in reg["books"]:
            if b.get("id") == book_id:
                b.update(fields)
                b["updated_at"] = now_iso()
                rec = dict(b)
                _save_reg(core, reg)
                return rec
    raise ApiError("book_not_found", "阅读室里没有这本书（可能已被丢弃或删除）", 404)


def _source_file(core, book_id):
    d = _draft_dir(core, book_id)
    if not os.path.isdir(d):
        return ""
    for fn in os.listdir(d):
        if fn.startswith("source."):
            return os.path.join(d, fn)
    return ""


# ---------------------------------------------------------------- 书籍封面（主题书架）
def _looks_blank(img):
    """判断一页是否接近纯白（扫描书里常见的空白页 / 衬页），用于挑真正的封面页。"""
    try:
        from PIL import ImageStat
        st = ImageStat.Stat(img.convert("L"))
        return (st.mean[0] if st.mean else 0) > 246 and (st.stddev[0] if st.stddev else 0) < 4
    except Exception:  # noqa: BLE001
        return False


def _encode_cover(raw):
    """把任意图片字节统一成宽 ≤ COVER_W 的 JPEG（RGB，白底）；识别不了返回 None。"""
    from PIL import Image
    try:
        with Image.open(io.BytesIO(raw)) as im:
            im.seek(0)
            if im.mode in ("RGBA", "LA", "P"):
                im = im.convert("RGBA")
                bg = Image.new("RGB", im.size, (255, 255, 255))
                bg.paste(im, mask=im.split()[-1])
                im = bg
            else:
                im = im.convert("RGB")
            w, h = im.size
            if w <= 0 or h <= 0:
                return None
            if w > COVER_W:
                im = im.resize((COVER_W, max(1, int(round(h * COVER_W / float(w))))), Image.LANCZOS)
            out = io.BytesIO()
            im.save(out, format="JPEG", quality=85, optimize=True)
            data = out.getvalue()
            return data if len(data) > 1000 else None
    except Exception:  # noqa: BLE001
        return None


def _cover_from_pdf(src):
    """PDF 封面：取前 3 页里第一张非空白的页（通常就是书封），渲染成 JPEG 字节；失败返回 None。"""
    try:
        import pypdfium2 as pdfium
        doc = pdfium.PdfDocument(src)
    except Exception:  # noqa: BLE001
        return None
    try:
        if len(doc) <= 0:
            return None
        for idx in range(min(3, len(doc))):
            try:
                page = doc[idx]
                pw = float(page.get_width() or 0)
                if pw <= 0:
                    continue
                scale = max(0.35, min(1.6, COVER_W / pw))
                img = page.render(scale=scale).to_pil()
                try:
                    if idx < 2 and _looks_blank(img):
                        continue
                    buf = io.BytesIO()
                    img.convert("RGB").save(buf, format="JPEG", quality=88)
                    out = _encode_cover(buf.getvalue())
                    if out:
                        return out
                finally:
                    img.close()
            except Exception:  # noqa: BLE001
                continue
        return None
    finally:
        try:
            doc.close()
        except Exception:  # noqa: BLE001
            pass


def _zip_member(base, href, known):
    """把 OPF 里的相对 href 解析成 zip 内的真实成员名（忽略锚点 / 查询串 / 大小写差异）。"""
    href = str(href or "").split("#")[0].split("?")[0].strip()
    if not href:
        return ""
    if href.startswith("/"):
        full = href.lstrip("/")
    else:
        import posixpath
        full = posixpath.normpath(posixpath.join(base, href)) if base else href
    if full in known:
        return full
    low = {k.lower(): k for k in known}
    return low.get(full.lower(), "")


def _cover_from_epub(src):
    """EPUB 封面：优先 OPF 的 cover-image / meta cover 指向的图片，其次文件名带 cover 的图片。"""
    import posixpath
    import zipfile
    from urllib.parse import unquote
    try:
        with zipfile.ZipFile(src) as z:
            infos = {i.filename: i for i in z.infolist() if not i.is_dir()}
            names = list(infos.keys())
            cand = ""
            for n in names:
                if not n.lower().endswith(".opf"):
                    continue
                try:
                    opf = z.read(n).decode("utf-8", "ignore")
                except Exception:  # noqa: BLE001
                    continue
                base = posixpath.dirname(n)
                # EPUB3：<item properties="cover-image" href="...">
                m3 = re.search(r'<item\b[^>]*properties=["\'][^"\']*cover-image[^"\']*["\'][^>]*>', opf, re.I)
                if m3:
                    hm = re.search(r'href=["\']([^"\']+)["\']', m3.group(0), re.I)
                    if hm:
                        cand = _zip_member(base, unquote(hm.group(1)), names)
                        if cand:
                            break
                # EPUB2：<meta name="cover" content="id"> + manifest item
                m2 = re.search(r'<meta\b[^>]*name=["\']cover["\'][^>]*content=["\']([^"\']+)["\']', opf, re.I)
                if m2:
                    mi = re.search(r'<item\b[^>]*id=["\']%s["\'][^>]*>' % re.escape(m2.group(1)), opf, re.I)
                    if mi:
                        hm = re.search(r'href=["\']([^"\']+)["\']', mi.group(0), re.I)
                        if hm:
                            cand = _zip_member(base, unquote(hm.group(1)), names)
                            if cand:
                                break
            if not cand:
                for n in names:
                    bn = posixpath.basename(n).lower()
                    if "cover" in bn and bn.endswith((".jpg", ".jpeg", ".png", ".webp", ".gif")):
                        cand = n
                        break
            info = infos.get(cand) if cand else None
            if not info or info.file_size > 20 * 1024 * 1024:
                return None
            return _encode_cover(z.read(cand))
    except Exception:  # noqa: BLE001
        return None


def _ensure_cover_file(core, book_id):
    """为书生成草稿目录下的 cover.jpg（PDF 首页 / EPUB 封面图）。已有直接 True；没有可用图源 False。"""
    ddir = _draft_dir(core, book_id)
    if not os.path.isdir(ddir):
        return False
    target = os.path.join(ddir, COVER_FILE)
    if os.path.isfile(target) and os.path.getsize(target) > 1000:
        return True
    src = _source_file(core, book_id)
    if not src or not os.path.isfile(src):
        return False
    ext = os.path.splitext(src)[1].lower()
    try:
        if ext == ".pdf":
            data = _cover_from_pdf(src)
        elif ext == ".epub":
            data = _cover_from_epub(src)
        else:
            data = None
    except Exception:  # noqa: BLE001
        data = None
    if not data:
        return False
    try:
        tmp = target + ".tmp"
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, target)
        return True
    except Exception:  # noqa: BLE001
        return False


def ensure_cover(core, book_id):
    """按需取 / 生成封面，返回 cover.jpg 路径；没有封面返回 ""（结果记在 books.json 的 has_cover）。"""
    book = _get_book(core, book_id)
    target = os.path.join(_draft_dir(core, book_id), COVER_FILE)
    if os.path.isfile(target) and os.path.getsize(target) > 1000:
        if not book.get("has_cover"):
            _update_book(core, book_id, has_cover=True)
        return target
    if book.get("has_cover") is False:
        return ""
    ok = _ensure_cover_file(core, book_id)
    _update_book(core, book_id, has_cover=bool(ok))
    return target if ok else ""


def _load_cards(ddir):
    cdir = os.path.join(ddir, "cards")
    out = []
    if not os.path.isdir(cdir):
        return out
    for fn in sorted(os.listdir(cdir)):
        if fn.endswith(".json"):
            c = read_json(os.path.join(cdir, fn), None)
            if isinstance(c, dict):
                out.append(c)
    return out


def _new_book_id(core):
    with _REG_LOCK:
        reg = _load_reg(core)
        seq = int(reg.get("seq") or 0) + 1
        reg["seq"] = seq
        _save_reg(core, reg)
    return "bk_%s_%03d" % (datetime.now().strftime("%Y%m%d"), seq)


# ================================================================ 读者画像与状态

def get_profile(core):
    d = read_json(_profile_path(core), None)
    custom = isinstance(d, dict) and isinstance(d.get("profile"), str) and bool(d["profile"].strip())
    return {"ok": True, "profile": d["profile"].strip() if custom else DEFAULT_PROFILE,
            "default_profile": DEFAULT_PROFILE, "custom": bool(custom),
            "updated_at": (d or {}).get("updated_at") if isinstance(d, dict) else None}


def set_profile(core, payload):
    b = payload if isinstance(payload, dict) else {}
    p = str(b.get("profile") if b.get("profile") is not None else "").strip()
    if len(p) > PROFILE_MAX:
        raise ApiError("bad_request", "读者画像过长（最多 %d 字）" % PROFILE_MAX, 400)
    if not p:
        try:
            if os.path.isfile(_profile_path(core)):
                os.remove(_profile_path(core))
        except OSError:
            pass
        core.log("reader_profile", "阅读室：读者画像恢复默认", {})
        return get_profile(core)
    os.makedirs(os.path.dirname(_profile_path(core)), exist_ok=True)
    write_json_atomic(_profile_path(core), {"profile": p, "updated_at": now_iso()})
    core.log("reader_profile", "阅读室：更新读者画像", {"chars": len(p)})
    return get_profile(core)


def status(core, library_id=None):
    """阅读室可用性（只读配置，不发网络请求）。"""
    av0 = ask_svc.availability(core, library_id)
    sel = _selected_valid(core)
    av = _av_for_selection(core, av0, sel)
    prof = get_profile(core)
    kb = books_kb_info()
    return {
        "ok": True, "library_id": av.get("library_id"), "library_mode": av.get("library_mode"),
        "cloud_ready": av.get("cloud_ready"), "cloud_label": av.get("cloud_label"), "cloud_reason": av.get("cloud_reason"),
        "local_ready": av.get("local_ready"), "local_label": av.get("local_label"), "local_reason": av.get("local_reason"),
        "default_engine": _auto_engine_for(sel, av), "hint": av.get("hint"),
        "model_selected": sel["id"], "model_label": _model_choice_label(core, sel),
        "model_plugin": BOOKS_KB_ID if sel["kind"] == "plugin" else "",
        "plugin_ready": bool(kb["ok"]), "plugin_id": BOOKS_KB_ID, "plugin_engine": BOOKS_KB_ENGINE,
        "plugin_version": kb["version"] or "", "plugin_label": BOOKS_KB_LABEL,
        "plugin_chip": ("插件就绪：books-kb v%s" % (kb["version"] or "0.1.0")) if kb["ok"] else "插件未就绪",
        "plugin_note": "" if kb["ok"] else "；".join(kb["problems"][:2]),
        "depths": DEPTHS, "depth_order": list(DEPTH_ORDER),
        "profile": prof["profile"], "default_profile": prof["default_profile"], "profile_custom": prof["custom"],
        "formats": ["pdf", "epub", "docx", "txt", "md", "html"],
        "accept_text": RP.ACCEPT_TEXT, "max_upload_mb": RP.MAX_FILE_BYTES // (1024 * 1024),
        "sections": [{"key": k, "title": t} for k, t in SECTIONS],
        "default_category": DEFAULT_CATEGORY, "default_topic": DEFAULT_TOPIC,
    }


def _view(book, full=False):
    b = book
    out = {
        "id": b.get("id"), "title": b.get("custom_title") or b.get("parsed_title") or b.get("title") or "未命名书籍",
        "author": b.get("parsed_author") or "",
        "filename": b.get("filename"), "format": b.get("format"), "format_label": b.get("format_label"),
        "size": b.get("size"), "sha256": b.get("sha256"),
        "chars": b.get("chars") or 0, "pages": b.get("pages") or 0, "ocr": bool(b.get("ocr")),
        "chapters_total": b.get("chapters_total") or 0, "chapters_sel": b.get("chapters_sel") or 0,
        "status": b.get("status"), "status_label": STATUS_LABEL.get(b.get("status"), b.get("status")),
        "progress": b.get("progress") or {}, "error": b.get("error"),
        "failed_units": b.get("failed_units") or [],
        "warnings": b.get("warnings") or [],
        "depth": b.get("depth"), "depth_label": DEPTHS.get(b.get("depth"), b.get("depth")),
        "engine_requested": b.get("engine_requested"), "engine": b.get("engine") or {},
        "allow_cloud": bool(b.get("allow_cloud", True)),
        "purpose": b.get("purpose") or "", "questions": b.get("questions") or [], "chapters_focus": b.get("chapters") or "",
        "library_id": b.get("library_id"), "profile_used": b.get("profile_used") or "",
        "created_at": b.get("created_at"), "updated_at": b.get("updated_at"),
        "draft_at": b.get("draft_at"), "confirmed_at": b.get("confirmed_at"),
        "item_id": b.get("item_id"), "item_title": b.get("item_title"),
        "rating": b.get("rating") or 0, "shelf": b.get("shelf") or "",
        "one_line": b.get("one_line") or "", "themes": b.get("themes") or [],
        "title_suggestion": b.get("title_suggestion") or "", "quote_check": b.get("quote_check") or {},
        "stats": b.get("stats") or {}, "has_card": bool(b.get("has_card")), "has_card_pdf": bool(b.get("has_card_pdf")),
        "has_cover": bool(b.get("has_cover")),
        "card_pdf_note": b.get("card_pdf_note") or "",
        "ledger": b.get("ledger") or "",
        "plugin": b.get("plugin") or {},
    }
    if full:
        secs = b.get("sections") or {}
        out["sections"] = [{"key": k, "title": SECTION_TITLE.get(k, k), "body": secs.get(k) or "",
                            "chars": len(secs.get(k) or "")}
                           for k, _t in SECTIONS + [RELATED] if k in secs]
        out["draft_md"] = b.get("draft_md") or ""
        out["chapters_index"] = b.get("chapters_index") or []
        out["annotations"] = b.get("annotations") or []
    return out


# ================================================================ 引擎与模型调用

def _auto_resolve(sel, av, allow_cloud):
    """「自动」选引擎的规则（auto 与 plugin:books_kb 共用）：顶部选本机就走本机；否则云端优先、失败 / 不可用回退本机。"""
    if sel.get("kind") == "local":
        if not av.get("local_ready"):
            raise ApiError("reader_local_unavailable",
                           "本机模型未就绪：" + (av.get("local_reason") or "") + "；请到设置启用本机 Ollama 模型，或在阅读室顶部改选云端模型", 409)
        return "local"
    if allow_cloud and av.get("cloud_ready"):
        return "cloud"
    if av.get("local_ready"):
        return "local"
    if not allow_cloud and av.get("cloud_ready"):
        raise ApiError("reader_cloud_not_allowed",
                       "没有勾选「允许把本书内容发送给云端模型」，而本机模型未就绪（" + (av.get("local_reason") or "") +
                       "）；请勾选允许云端，或先到设置启用本机模型", 409)
    raise ApiError("reader_no_engine",
                   "没有可用的阅读引擎：云端不可用（" + (av.get("cloud_reason") or "") + "），本机不可用（" +
                   (av.get("local_reason") or "") + "）。请到设置启用 AI 服务（DeepSeek，需密钥与出站总开关），或启用本机 Ollama 模型", 409)


def resolve_engine(core, lib_id, requested="auto", allow_cloud=True):
    """选引擎：auto（按顶部所选模型；默认云端优先）/ cloud / local / plugin:books_kb（插件引擎）。

    插件引擎只接管「怎么读」（拆章 / 续跑 / 回验 / 锚定 / 知识包），语言生成仍按「自动」的规则落云端或本机；
    插件不可用时不算失败：自动回退到 auto 规则，原因写进返回的 av["plugin_fallback"]（流水线记进这本书的 warnings）。
    """
    req = str(requested or "auto").strip().lower()
    if req not in ("auto", "cloud", "local", BOOKS_KB_ENGINE):
        raise ApiError("bad_request", "engine 只能是 auto / cloud / local / " + BOOKS_KB_ENGINE, 400)
    sel = _selected_valid(core)
    av = _av_for_selection(core, ask_svc.availability(core, lib_id), sel)

    def local_ok():
        if not av.get("local_ready"):
            raise ApiError("reader_local_unavailable",
                           "本机模型未就绪：" + (av.get("local_reason") or "") + "；请到设置启用本机 Ollama 模型，或在阅读室顶部改选云端模型", 409)

    plugin_fallback = ""
    if req == BOOKS_KB_ENGINE or (req == "auto" and sel.get("kind") == "plugin"):
        info = books_kb_info()
        if info["ok"]:
            return _auto_resolve(sel, av, allow_cloud), av
        if req == BOOKS_KB_ENGINE:
            plugin_fallback = "；".join(info["problems"][:2]) or "插件自检未通过"
            req = "auto"
    if req == "local":
        local_ok()
        return "local", av
    if req == "cloud":
        if not allow_cloud:
            raise ApiError("reader_cloud_not_allowed",
                           "还没有勾选「允许把本书内容发送给云端模型」：请勾选，或把引擎改成「仅本机」（engine=local）", 409)
        if not av.get("cloud_ready"):
            raise ApiError("reader_cloud_unavailable",
                           "云端引擎未就绪：" + (av.get("cloud_reason") or "") + "；可改用本机模型（engine=local）", 409)
        return "cloud", av
    # auto：顶部选的是本机模型就直接走本机；否则维持云端优先、失败 / 不可用时回退本机
    kind = _auto_resolve(sel, av, allow_cloud)
    if plugin_fallback:
        av = dict(av)
        av["plugin_fallback"] = plugin_fallback
    return kind, av


def _chat_cloud(ai_cfg, system, user, max_tokens=3000, json_mode=False):
    """云端 OpenAI 兼容文字模型（测试可 monkeypatch 本函数）。"""
    base = str(ai_cfg.get("base_url") or "").rstrip("/")
    payload = {"model": ai_cfg.get("model") or "deepseek-chat",
               "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
               "temperature": 0.3, "max_tokens": int(max_tokens), "stream": False}
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    headers = {"Authorization": "Bearer " + str(ai_cfg.get("api_key") or ""), "Content-Type": "application/json"}
    try:
        with httpx.Client(timeout=httpx.Timeout(150.0, connect=8.0), trust_env=False) as cli:
            r = cli.post(base + "/chat/completions", headers=headers, json=payload)
            if r.status_code == 400 and json_mode:
                payload.pop("response_format", None)
                r = cli.post(base + "/chat/completions", headers=headers, json=payload)
    except Exception as e:  # noqa: BLE001
        raise RuntimeError("连不上文字模型接口（%s）：%s" % (base, e)) from None
    if r.status_code != 200:
        raise RuntimeError("文字模型返回 HTTP %d：%s" % (r.status_code, r.text[:160]))
    try:
        data = r.json()
    except Exception:  # noqa: BLE001
        raise RuntimeError("文字模型返回的不是 JSON") from None
    ch0 = (data.get("choices") or [{}])[0] or {}
    content = ((ch0.get("message") or {}).get("content") or "").strip()
    if not content:
        raise RuntimeError("文字模型没有返回内容")
    if (ch0.get("finish_reason") or "") == "length":
        raise RuntimeError("文字模型输出被截断（达到 max_tokens=%d 上限）" % int(max_tokens))
    return content


def _chat_local(vc, system, user, max_tokens=1200):
    """本机 Ollama（测试可 monkeypatch 本函数）。"""
    base = str(vc.get("vision_base_url") or "").rstrip("/")
    model = str(vc.get("vision_model") or "")
    payload = {"model": model, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
               "stream": False, "options": {"temperature": 0.25, "num_ctx": int(vc.get("num_ctx") or LOCAL_NUM_CTX),
                                            "num_predict": int(max_tokens)}}
    if "qwen3" in model.lower():
        payload["think"] = False
    timeout = float(vc.get("vision_timeout") or 300)
    try:
        with httpx.Client(timeout=timeout, trust_env=False) as cli:
            r = cli.post(base + "/api/chat", json=payload)
    except Exception as e:  # noqa: BLE001
        raise RuntimeError("连不上本地 Ollama（%s）：%s" % (base, e)) from None
    if r.status_code != 200:
        raise RuntimeError("Ollama 返回 HTTP %d：%s" % (r.status_code, r.text[:160]))
    try:
        data = r.json()
    except Exception:  # noqa: BLE001
        raise RuntimeError("Ollama 返回的不是 JSON") from None
    content = ((data.get("message") or {}).get("content") or "").strip()
    if not content:
        raise RuntimeError("本地模型没有返回内容（可能被 num_ctx 截断）")
    return xa._strip_thinking(content)


def _mk_state(core, book, engine_kind, av):
    mc = _effective_chat_cfg(core, engine_kind)
    req = str(book.get("engine_requested") or "auto").strip().lower()
    allow_cloud = bool(book.get("allow_cloud", True))
    sel = _selected_valid(core)
    # 插件引擎（books-kb）：req 明确要插件，或顶部「阅读模型」选的是插件（这时「自动」也走插件流程）
    plugin_id, plugin_ver, plugin_note = "", "", str((av or {}).get("plugin_fallback") or "")
    if req == BOOKS_KB_ENGINE or (req == "auto" and sel.get("kind") == "plugin"):
        info = books_kb_info()
        if info["ok"] and not plugin_note:
            plugin_id, plugin_ver = BOOKS_KB_ID, info["version"]
        elif not plugin_note:
            plugin_note = "；".join(info["problems"][:2]) or "插件自检未通过"
    # 候选引擎链：显式「只用云端 / 只用本机」严格单引擎；自动（auto）与插件引擎才允许失败后互相切换
    chain = [engine_kind]
    if req in ("auto", BOOKS_KB_ENGINE):
        if engine_kind == "cloud" and av.get("local_ready"):
            chain.append("local")
        elif engine_kind == "local" and allow_cloud and av.get("cloud_ready"):
            chain.append("cloud")
    vc = dict(mc["vc"])
    vc["num_ctx"] = LOCAL_NUM_CTX
    return {
        "engine": engine_kind, "primary_engine": engine_kind, "chain": chain, "dead": {},
        "av": av, "book_id": book.get("id") or "",
        "usage_engine": engine_kind, "fallback_from": "", "fallback_count": 0, "fallback_events": [],
        "local_clipped": 0, "fallback_allowed": len(chain) > 1,
        "plugin": plugin_id, "plugin_version": plugin_ver, "plugin_fallback": plugin_note,
        "ai_cfg": mc["ai_cfg"], "vc": vc,
        "provider": mc["provider"], "model": mc["model"], "model_label": mc["label"],
        "ai_provider": mc["ai_provider"], "ai_model": mc["ai_model"], "ai_base_url": mc["ai_base_url"],
        "calls": 0, "chars_sent": 0, "cloud_chars": 0,
        "depth": book.get("depth") or "standard",
        "title": book.get("custom_title") or book.get("parsed_title") or book.get("title") or "",
        "author": book.get("parsed_author") or "",
    }


def _engine_meta(state, av, kind):
    """某个引擎候选的可展示信息（kind / label / provider / model）。"""
    if kind == "cloud":
        if state.get("primary_engine") == "cloud":
            return {"kind": "cloud", "label": state.get("model_label") or "",
                    "provider": state.get("provider") or state.get("ai_provider"),
                    "model": state.get("model") or state.get("ai_model")}
        return {"kind": "cloud", "label": av.get("cloud_label") or "",
                "provider": state.get("ai_provider"), "model": state.get("ai_model")}
    if state.get("primary_engine") == "local":
        return {"kind": "local", "label": state.get("model_label") or "",
                "provider": "ollama", "model": state.get("model")}
    vcm = (state.get("vc") or {}).get("vision_model") or ""
    return {"kind": "local", "label": "Ollama 本地模型 %s" % vcm, "provider": "ollama", "model": vcm}


def _used_engine_meta(state, av=None, used=None):
    """本次实际使用的引擎记录（kind / label / provider / model），含云端 / 本机互相回退的情况。"""
    state = state or {}
    av = av or state.get("av") or {}
    used = used or state.get("usage_engine") or state.get("engine") or "local"
    return _engine_meta(state, av, used)


def _engine_view(state):
    """挂到书上的引擎/回退全景：实际在用哪个、从哪回退过来、切了几次、最近事件、插件引擎信息。"""
    av = state.get("av") or {}
    out = dict(_engine_meta(state, av, state.get("usage_engine") or state.get("engine") or "local"))
    out["primary"] = state.get("primary_engine") or out.get("kind")
    out["fallback_from"] = state.get("fallback_from") or ""
    out["fallback_count"] = int(state.get("fallback_count") or 0)
    out["events"] = list(state.get("fallback_events") or [])[-4:]
    if int(state.get("local_clipped") or 0) > 0:
        out["local_clipped"] = int(state.get("local_clipped") or 0)
    if state.get("plugin"):
        out["plugin"] = {"id": state.get("plugin"), "version": state.get("plugin_version") or "",
                         "label": "插件引擎 · 书→可检索知识（books-kb）"}
    if state.get("plugin_fallback"):
        out["plugin_fallback"] = state.get("plugin_fallback") or ""
    return out


def _note_fallback(core, state, ev):
    """引擎切换时写日志，并把当前引擎状态挂到书上（阅读中卡片也能即时看到「已回退本机」）。"""
    try:
        frm = "云端" if ev.get("from") == "cloud" else "本机"
        to = "云端" if ev.get("to") == "cloud" else "本机"
        core.log("reader_fallback", "阅读室：%s调用失败，自动切换到%s（%s）" % (frm, to, ev.get("reason") or ""),
                 {"book_id": state.get("book_id") or "", "from": ev.get("from"), "to": ev.get("to"),
                  "reason": ev.get("reason") or "", "call": state.get("calls")})
    except Exception:  # noqa: BLE001
        pass
    bid = state.get("book_id")
    if bid:
        try:
            _update_book(core, bid, engine=_engine_view(state))
        except Exception:  # noqa: BLE001
            pass


def _demote_engine(core, state, reason):
    """当前引擎输出格式不对（接口没报错、但内容不可用）：记为本次失效并切到下一个候选。无候选可切返回 False。"""
    cur = state.get("engine") or ""
    chain = list(state.get("chain") or [])
    dead = state.setdefault("dead", {})
    if not cur or cur in dead:
        return False
    dead[cur] = _clip(str(reason or "输出格式不对"), 160)
    nxt = next((e for e in chain if e not in dead), "")
    if not nxt:
        return False
    state["fallback_count"] = int(state.get("fallback_count") or 0) + 1
    if not state.get("fallback_from"):
        state["fallback_from"] = cur
    ev = {"at": now_iso(), "from": cur, "to": nxt, "reason": "输出格式不对"}
    state.setdefault("fallback_events", []).append(ev)
    state["engine"] = nxt
    state["usage_engine"] = nxt
    _note_fallback(core, state, ev)
    return True


def _call_model(core, state, system, user, max_tokens=3000, json_mode=False):
    """按候选引擎链调用：主引擎超时 / 报错 / 不可用时自动切下一个候选（auto 模式）。
    切过一次的引擎记为本次失效，后面不再每章都白等一次超时；_Cancelled（用户停止）不吞。"""
    _raise_cancelled(state)
    state["calls"] = int(state.get("calls") or 0) + 1
    state["chars_sent"] = int(state.get("chars_sent") or 0) + len(system) + len(user)
    chain = list(state.get("chain") or [state["engine"]])
    dead = state.setdefault("dead", {})
    cands = [e for e in chain if e not in dead] or [state.get("engine") or chain[0]]
    errs, last_err = [], None
    for idx, eng in enumerate(cands):
        try:
            if eng == "cloud":
                text = _chat_cloud(state["ai_cfg"], system, user, max_tokens=max_tokens, json_mode=json_mode)
                state["cloud_chars"] = int(state.get("cloud_chars") or 0) + len(system) + len(user)
            else:
                lu = user if len(user) <= LOCAL_INPUT_CHARS else _clip(user, LOCAL_INPUT_CHARS)
                if lu is not user:
                    state["local_clipped"] = int(state.get("local_clipped") or 0) + 1
                lmax = int(max_tokens)
                if state.get("primary_engine") == "cloud":
                    lmax = min(lmax, LOCAL_FALLBACK_MAX_TOKENS)
                text = _chat_local(state["vc"], system, lu, max_tokens=lmax)
            _raise_cancelled(state)
            state["engine"] = eng
            state["usage_engine"] = eng
            return text
        except Exception as e:  # noqa: BLE001
            last_err = e
            msg = _clip(str(e), 160)
            errs.append("%s：%s" % ("云端" if eng == "cloud" else "本机", msg))
            dead[eng] = msg
            nxt = cands[idx + 1] if idx + 1 < len(cands) else ""
            if nxt:
                state["fallback_count"] = int(state.get("fallback_count") or 0) + 1
                if not state.get("fallback_from"):
                    state["fallback_from"] = eng
                ev = {"at": now_iso(), "from": eng, "to": nxt, "reason": msg}
                state.setdefault("fallback_events", []).append(ev)
                state["engine"] = nxt
                state["usage_engine"] = nxt
                _note_fallback(core, state, ev)
    if len(errs) > 1:
        raise RuntimeError("；".join(errs))
    raise RuntimeError(str(last_err) if last_err else "模型调用失败")


# ================================================================ 上传

def _norm_questions(v):
    if isinstance(v, str):
        raw = re.split(r"[\n\r]+", v)
    elif isinstance(v, (list, tuple)):
        raw = [str(x) for x in v]
    else:
        raw = []
    out = []
    for x in raw:
        s = re.sub(r"^\s*(?:\d+[.、)]|[-*•])\s*", "", str(x or "")).strip()
        if s:
            out.append(s[:200])
    return out[:3]


def _clean_focus(v):
    s = str(v or "").strip()
    if len(s) > FOCUS_MAX:
        raise ApiError("bad_request", "指定章节过长（最多 %d 字，写法如 1-3,5）" % FOCUS_MAX, 400)
    if s and not re.match(r"^[\d０-９\s,，、;；~～\-—]+$", s):
        raise ApiError("bad_request", "指定章节的写法是章节号，如 1-3,5（留空 = 读全书）", 400)
    return s


def upload_book(core, filename, data, meta=None):
    """上传原书 → 建草稿记录；调用方随后用 start_book 起后台线程（或测试里直接 process_book）。"""
    if skills_svc.is_disabled(core, "reader"):
        raise ApiError("skill_disabled", "技能「阅读室」已停用，请到技能中心启用", 409)
    meta = meta if isinstance(meta, dict) else {}
    name = os.path.basename(str(filename or "").replace("\\", "/")).strip() or "未命名"
    if len(name) > 200:
        name = name[-200:]
    data = data if isinstance(data, (bytes, bytearray)) else b""
    fmt, ext = RP.sniff(name, bytes(data))
    reg = core._registry()
    lib_id = str(meta.get("library_id") or "").strip() or reg.get("current_library_id")
    if not any(e.get("library_id") == lib_id for e in reg.get("libraries", [])):
        raise ApiError("library_not_found", "知识库不存在", 404)
    depth = str(meta.get("depth") or "standard").strip().lower()
    if depth not in DEPTHS:
        raise ApiError("bad_request", "depth 只能是 skim / standard / deep", 400)
    allow_cloud = _as_bool(meta.get("allow_cloud"), True)
    purpose = str(meta.get("purpose") or "").strip()[:PURPOSE_MAX]
    questions = _norm_questions(meta.get("questions"))
    focus = _clean_focus(meta.get("chapters"))
    engine_req = str(meta.get("engine") or "auto").strip().lower()
    resolve_engine(core, lib_id, engine_req, allow_cloud)   # 提前校验引擎，不通就别上传
    force = _as_bool(meta.get("force"), False)
    sha = hashlib.sha256(data).hexdigest()
    if not force:
        with _REG_LOCK:
            for b in _load_reg(core)["books"]:
                if b.get("sha256") == sha and b.get("status") in ("reading", "draft", "confirmed"):
                    raise ApiError("duplicate_book",
                                   "这本书已经处理过：《%s》（%s）。可以打开旧的那份；确实要重读，请选「仍然重新生成」" %
                                   (b.get("parsed_title") or b.get("title") or name, STATUS_LABEL.get(b.get("status"), "")), 409)
    bid = _new_book_id(core)
    ddir = _draft_dir(core, bid)
    os.makedirs(ddir, exist_ok=True)
    src_name = "source" + ext
    with open(os.path.join(ddir, src_name), "wb") as f:
        f.write(data)
    prof = get_profile(core)["profile"]
    stem = re.sub(r"[_]+", " ", os.path.splitext(name)[0]).strip() or "未命名书籍"
    now = now_iso()
    book = {
        "id": bid, "title": stem[:100], "filename": name, "ext": ext, "format": fmt,
        "format_label": RP.FORMAT_LABEL.get(fmt, fmt), "size": len(data), "sha256": sha,
        "library_id": lib_id, "status": "queued", "error": None, "warnings": [],
        "depth": depth, "engine_requested": engine_req, "allow_cloud": allow_cloud,
        "purpose": purpose, "questions": questions, "chapters": focus, "profile_used": prof,
        "progress": {"stage": "queued", "label": "已上传，排队等待解析", "pct": 0, "done": 0, "total": 0},
        "parsed_at": None, "draft_at": None, "confirmed_at": None,
        "created_at": now, "updated_at": now,
    }
    with _REG_LOCK:
        reg2 = _load_reg(core)
        reg2["books"].append(book)
        _save_reg(core, reg2)
    core.log("reader_upload", "阅读室：上传《%s》（%s，%.1f MB）" % (stem[:40], RP.FORMAT_LABEL.get(fmt, fmt), len(data) / 1048576.0),
             {"book_id": bid, "library_id": lib_id, "depth": depth, "engine": engine_req, "allow_cloud": allow_cloud})
    return {"ok": True, "book": _view(book), "started": True}


def start_book(core, book_id):
    ev = threading.Event()
    with _RUN_LOCK:
        if book_id in _RUNNING:
            return None
        _RUNNING[book_id] = ev
    t = threading.Thread(target=process_book, args=(core, book_id, ev), kwargs={"_registered": True},
                         name="gx-reader-%s" % book_id, daemon=True)
    try:
        t.start()
    except Exception:  # noqa: BLE001
        with _RUN_LOCK:
            _RUNNING.pop(book_id, None)
        raise
    return t


# ================================================================ 提示词

_SKELETON_SYS = ("你是资深读书编辑与图书拆解专家。只依据用户给出的目录和章节抽样判断，不要编造书里没有的内容；"
                 "没有把握就留空。只输出一个严格合法的 JSON 对象，不要输出解释或代码围栏。")
_SKELETON_USER = """【书名】{{title}}
【作者】{{author}}
【阅读深度】{{depth_label}}
【目录与章节抽样】（共 {{n}} 章；每章给出开头与结尾的抽样；带「（未选读）」的是读者没选的章节）
{{outline}}

请通读目录与抽样，输出 JSON：
{
  "one_line": "用一句话说清这本书讲什么、对谁有用（≤50 字）",
  "genre": "书的大类（如 商业方法 / 设计 / 心理学 / 历史 / 技术 / 文学）",
  "themes": ["3-6 个主题词"],
  "structure": [{"part": "部分名（可自拟）", "chapters": [章节号], "gist": "这一部分讲什么（≤40 字）"}],
  "key_chapters": [最值得精读的章节号，3-8 个],
  "author_view": "作者的背景 / 立场 / 成书目的（没把握就写空字符串）",
  "glossary": [{"term": "术语", "meaning": "一句话解释"}]
}
注意：chapters 数组里只放上面目录里存在的章节号（数字）。"""

_CARD_SYS = ("你是严谨的精读员。只依据给出的原文提取观点与引文；引文必须逐字摘自原文，不能改写、不能补全、不能编造。"
             "只输出一个严格合法的 JSON 对象，不要输出解释或代码围栏。")
_CARD_USER = """【书名】{{title}}
【章节】{{chapter_title}}
【原文】（共 {{n}} 字）
{{text}}

请读这段原文并输出 JSON：
{
  "gist": "这一段的主旨（1-2 句，≤70 字）",
  "points": [{"claim": "一个核心论点或结论（≤50 字）", "quote": "支撑它的原文短引（≤50 字，必须逐字出自上面原文）"}],
  "cases": ["书里举的案例 / 例证（≤40 字；没有就给空数组）"],
  "quotes": ["值得记的原句（≤60 字，必须逐字出自上面原文）"],
  "keywords": ["3-6 个关键词"]
}
要求：points 给 2-5 条；quotes 给 1-3 条；如果原文没有清楚的观点，就如实写 gist 并只给少量 points。"""

_DRAFTA_SYS = ("你是「归墟·阅读室」的读后编辑。依据已读的章节卡与全书骨架，写出读后文档的前半部分。写作要求：简体中文；"
               "具体、有信息量、说人话；不写空话套话；不编造书里没有的事实、案例或引文；引用原文用「」并在句末标出来源章节，"
               "格式 [第N章]；拿不准的地方标「（未核验）」。只输出 Markdown 正文，不要输出解释或代码围栏。")
_DRAFTA_USER = """【书名】{{title}}
【作者】{{author}}
【阅读深度】{{tone}}
【全书骨架】
{{skeleton}}

【章节精读卡】
{{cards}}

请输出严格的 Markdown，且必须使用下面这三个二级标题（一字不改），不要输出别的大标题：
## 一句话读懂
（≤60 字，直说这本书讲什么、对谁有用）

## 一、核心内容总结
（{{summary_len}}；讲清作者想解决什么问题、怎么展开、结论是什么；用段落，不要列清单）

## 二、主要结论与要点
（{{points_n}} 条；每条一行：`- **要点**：一句白话解释。依据：第N章「原文短引」`；短引尽量用章节卡里的 quote，找不到就把依据写成章节号并标（未核验））"""

_DRAFTB_SYS = ("你是「归墟·阅读室」的读后编辑，正在替一位具体的读者写读后文档的后半部分。写作要求：简体中文；"
               "所有建议必须落在这位读者的真实身份、目标与工作场景上；拒绝「提升认知、开阔视野」这类空话；"
               "不编造书中内容，引用出处标 [第N章]。只输出 Markdown 正文，不要输出解释或代码围栏。")
_DRAFTB_USER = """【书名】{{title}}
【作者】{{author}}
【阅读深度】{{tone}}
【读者画像】{{profile}}
【这次阅读想解决的问题】{{purpose}}
{{questions_req}}

【全书骨架】
{{skeleton}}

【章节精读卡】
{{cards}}

【前半部分已经写好的内容（供衔接，不要重复）】
{{part_a}}

请输出严格的 Markdown，必须使用下面 5 个二级标题（一字不改），不要输出别的大标题：
## 三、读书心得
（{{insights}}启发，每条 1-3 句，写「这本书提醒了我什么」，能联系读者工作就联系；不许抒情和空话；文末单独加一行 `> 我的批注：` 留白给读者自己写）

## 四、这本书对我的帮助
（{{foryou}}；必须针对读者画像与阅读目的，落到具体工作场景；不许写「提升认知」这类空话）

## 五、马上能做的 3 件事
（编号列表，每条格式：`1. **动作标题**：具体做法（用上书里的哪个方法 / 概念）→ 验收：怎么算做完了。`；必须能在读者本周的工作里直接开始做）

## 六、金句与原文摘录
（{{quotes}}；每条 `- 「原句」（第N章）`；原句只能从章节卡 quotes 或原文里逐字选，不要改字）

## 七、存疑与异议
（{{doubts}}；指出论证薄弱 / 可能过时 / 与读者经验冲突 / 需要核实之处，每条一句）"""

_REGEN_SYS = ("你是「归墟·阅读室」的读后编辑。只重写指定的一个段落，其他段落不动。只输出这一段 Markdown 正文，"
              "不要输出 `## 标题` 行，不要输出解释或代码围栏。")
_REGEN_USER = """【书名】{{title}}
【作者】{{author}}
【阅读深度】{{tone}}
【读者画像】{{profile}}
【这次阅读想解决的问题】{{purpose}}

【全书骨架】
{{skeleton}}

【章节精读卡】
{{cards}}

【当前草稿（只作参考，避免重复，可沿用里面没问题的句子）】
{{current}}

【要重写的段落】{{sec_title}}
【这一段的要求】{{sec_instr}}
【读者对这段的额外要求】{{extra}}

请直接输出「{{sec_title}}」的正文（不要写 `## {{sec_title}}` 这一行标题）。"""

SEC_INSTR = {
    "tldr": "一句话读懂：≤60 字，直说这本书讲什么、对谁有用。只输出这一句。",
    "summary": "核心内容总结：先一句话交代作者想解决的问题，再按书的结构或主题展开（%s），讲清作者怎么论证、结论是什么。用段落，不要列清单。",
    "points": "主要结论与要点：列出 %s 条，每条一行 `- **要点**：一句白话解释。依据：第N章「原文短引」`。短引尽量取自章节卡里的 quote，不能编造；找不到依据就标（未核验）。",
    "insights": "读书心得：%s启发，每条 1–3 句，写「这本书提醒了我什么」，可联系读者工作，但不许空话套话；文末单独加一行 `> 我的批注：` 留白给读者。",
    "foryou": "这本书对我的帮助：%s；必须针对读者画像与阅读目的，落到具体工作场景，不许写「提升认知」这类空话。若读者有读前问题，要逐条回答（`问题：… → 这本书的答案：…`）。",
    "actions": "马上能做的 3 件事：编号列表，每条 `1. **动作标题**：具体做法（用上书里的哪个方法 / 概念）→ 验收：怎么算做完了。`，要能在读者本周工作里直接开始。",
    "quotes": "金句与原文摘录：%s，每条 `- 「原句」（第N章）`，原句只能从章节卡 quotes 或原文里逐字选，不要改字。",
    "doubts": "存疑与异议：%s，指出论证薄弱 / 可能过时 / 与读者经验冲突 / 需要核实之处，每条一句。",
}

_COMPARE_SYS = ("你是「归墟·阅读室」的跨书对照编辑。只依据给出的读后笔记做对照，不要编造书里没有的内容；"
                "讲清共识、分歧、互补，并落到这位读者的实际工作上。简体中文，具体、有信息量、不写空话。只输出 Markdown 正文。")
_COMPARE_USER = """【读者画像】{{profile}}
{{question}}

【这次要对照的书（读后笔记节选）】
{{books}}

请输出 Markdown，使用下面 4 个二级标题（一字不改）：
## 共识
（这些书都同意的要点，2-4 条，每条注明出自哪本书）
## 分歧与张力
（观点冲突、前提不同或侧重点不同之处，2-4 条）
## 互补与组合
（怎么把这些书拼成一套可用的方法）
## 给我的建议
（结合读者画像，列出 2-4 条可以马上做的动作）"""


def _qa_req(questions):
    if questions:
        lines = ["读者读前的 %d 个问题，请在「四、这本书对我的帮助」里逐条回答，每条格式：`问题：… → 这本书的答案：…`（书上没讲就直说「这本书没讲」）：" % len(questions)]
        lines += ["%d. %s" % (i, q) for i, q in enumerate(questions, 1)]
        return "\n".join(lines)
    return ("读者没有填读前问题：请按读者画像给具体帮助（2–5 条），每条落到具体工作场景"
            "（例如电商视觉设计、AIGC 出图、主图 / 详情页、家电出海 B 端客户沟通），不要写泛泛的好处。")


def _sec_instr(key, depth):
    L = DEPTH_LEN.get(depth) or DEPTH_LEN["standard"]
    tpl = SEC_INSTR.get(key) or ""
    if key == "summary":
        return tpl % L["summary"]
    if key == "points":
        return tpl % L["points_n"]
    if key == "insights":
        return tpl % L["insights"]
    if key == "foryou":
        return tpl % L["foryou"]
    if key == "quotes":
        return tpl % L["quotes"]
    if key == "doubts":
        return tpl % L["doubts"]
    return tpl


# ================================================================ 文本拼装

def _outline_text(chapters, sel_idx, limit=12000):
    lines = []
    for i, ch in enumerate(chapters, 1):
        t = ch.get("text") or ""
        flag = "" if i in sel_idx else "（未选读）"
        lines.append("第%d章 %s%s｜约%d字｜首：%s｜尾：%s" % (
            i, _clip((ch.get("title") or "")[:40], 40), flag, len(t),
            _clip(t[:100].replace("\n", " "), 100), _clip(t[-60:].replace("\n", " "), 60)))
    txt = "\n".join(lines)
    if len(txt) > limit:
        txt = txt[:limit] + "\n…（后面章节略）"
    return txt or "（无目录）"


def _skeleton_text(title, author, depth, skel):
    skel = skel if isinstance(skel, dict) else {}
    lines = ["书名：%s｜作者：%s｜深度：%s" % (title or "未命名", author or "未知", DEPTHS.get(depth, depth))]
    if skel.get("one_line"):
        lines.append("一句话：" + str(skel.get("one_line")))
    if skel.get("genre"):
        lines.append("大类：" + str(skel.get("genre")))
    if skel.get("themes"):
        lines.append("主题词：" + "、".join(str(x) for x in skel.get("themes") or []))
    if skel.get("author_view"):
        lines.append("作者立场：" + str(skel.get("author_view")))
    for st in (skel.get("structure") or [])[:8]:
        if isinstance(st, dict):
            chs = ",".join(str(x) for x in (st.get("chapters") or [])[:20])
            lines.append("- %s（第%s章）：%s" % (st.get("part") or "", chs, st.get("gist") or ""))
    if skel.get("key_chapters"):
        lines.append("重点章：" + ",".join(str(x) for x in skel.get("key_chapters") or []))
    gl = skel.get("glossary") or []
    if gl:
        lines.append("术语：" + "；".join("%s=%s" % (g.get("term"), g.get("meaning")) for g in gl[:8] if isinstance(g, dict)))
    return "\n".join(lines)


def _cards_text(cards, limit=14000):
    parts = []
    for c in cards or []:
        parts_n = int(c.get("parts") or 1)
        part_note = ("·第%d/%d节" % (c.get("part") or 1, parts_n)) if parts_n > 1 else ""
        lines = ["【第%d章 %s%s】" % (int(c.get("chapter") or 0), _clip(c.get("title") or "", 30), part_note),
                 "主旨：" + str(c.get("gist") or "")]
        for p in (c.get("points") or [])[:5]:
            if isinstance(p, dict):
                q = ("；引文「%s」" % p.get("quote")) if p.get("quote") else ""
                lines.append("· 论点：%s%s" % (p.get("claim") or "", q))
        if c.get("quotes"):
            lines.append("原句：" + " / ".join("「%s」" % q for q in c["quotes"][:4]))
        if c.get("cases"):
            lines.append("案例：" + "；".join(str(x) for x in c["cases"][:4]))
        if c.get("error"):
            lines.append("（本章读取失败）")
        parts.append("\n".join(lines))
    txt = "\n\n".join(parts)
    if len(txt) > limit:
        txt = txt[:limit] + "\n…（后面的章节卡已省略）"
    return txt or "（无章节卡）"


def _sec_key(title):
    t = re.sub(r"[\s、，,.．:：·\-—_]", "", str(title or ""))
    if not t:
        return None
    pairs = [
        ("tldr", ("一句话", "电梯")),
        ("summary", ("核心内容", "内容总结", "核心总结")),
        ("points", ("要点", "主要结论", "结论与要点", "核心观点")),
        ("insights", ("心得", "感悟", "读后感")),
        ("foryou", ("帮助", "对我的意义")),
        ("actions", ("马上能做", "行动", "件事", "落地", "可执行")),
        ("quotes", ("金句", "摘录", "原句")),
        ("doubts", ("存疑", "异议", "质疑", "商榷")),
        ("related", ("相关条目", "延伸阅读", "相关阅读")),
    ]
    for key, kws in pairs:
        if any(k in t for k in kws):
            return key
    return None


def _split_sections(md):
    md = str(md or "").replace("\r\n", "\n")
    s = md.strip()
    if s.startswith("```"):
        s = re.sub(r"^```[a-zA-Z]*\n?", "", s)
        s = re.sub(r"\n?```$", "", s).strip()
    lines = s.split("\n")
    found = []
    for i, ln in enumerate(lines):
        m = re.match(r"^\s{0,3}##\s+(.+?)\s*#*\s*$", ln)
        if m:
            k = _sec_key(m.group(1))
            if k:
                found.append((i, k))
    out = {}
    for k, (i, key) in enumerate(found):
        j = found[k + 1][0] if k + 1 < len(found) else len(lines)
        body = "\n".join(lines[i + 1:j]).strip()
        if key not in out or (body and not out[key]):
            out[key] = body
    return out


def _render_draft(sections):
    parts = []
    for key, title in SECTIONS + [RELATED]:
        body = str((sections or {}).get(key) or "").strip()
        if key == "related" and not body:
            continue
        parts.append("## %s\n\n%s" % (title, body))
    return "\n\n".join(parts) + "\n"


def _split_for_focus(raw, n):
    """把 '1-3,5' 解析成章节号集合；返回 (set, warning)。"""
    s = str(raw or "").strip().replace("，", ",").replace("、", ",")
    if not s:
        return set(range(1, n + 1)), ""
    out, bad = set(), []
    for part in re.split(r"[,;；\s]+", s):
        if not part:
            continue
        m = re.match(r"^(\d{1,4})\s*[-~～—]\s*(\d{1,4})$", part)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            a, b = min(a, b), max(a, b)
        elif part.isdigit():
            a = b = int(part)
        else:
            bad.append(part)
            continue
        for x in range(a, b + 1):
            if 1 <= x <= n:
                out.add(x)
            else:
                bad.append(str(x))
    if not out:
        return set(range(1, n + 1)), "指定的章节（%s）全部超出范围（全书共 %d 章），已改为读全书" % (s[:40], n)
    warn = ("部分章节号无效已忽略：%s" % "、".join(bad[:6])) if bad else ""
    return out, warn


def _plan_units(chapters, sel_idx, depth, skel, max_chars):
    """把章节拆成阅读单元（章 / 分块）；超过上限时优先重点章 + 均匀抽样。"""
    max_units = {"skim": 6, "standard": 30, "deep": 48}.get(depth, 30)
    cand = [i for i in range(1, len(chapters) + 1) if i in sel_idx] or list(range(1, len(chapters) + 1))
    key = [i for i in (skel.get("key_chapters") or []) if i in cand] if isinstance(skel, dict) else []
    if len(cand) > max_units:
        chosen = set(key[:max_units])
        rest = [i for i in cand if i not in chosen]
        need = max_units - len(chosen)
        if need > 0 and rest:
            step = len(rest) / float(need)
            for k in range(need):
                idx = min(len(rest) - 1, int(k * step + step / 2.0))
                chosen.add(rest[idx])
        chosen = sorted(chosen)[:max_units]
    else:
        chosen = cand
    units = []
    for ci in chosen:
        ch = chapters[ci - 1]
        title = ch.get("title") or ("第 %d 章" % ci)
        text = ch.get("text") or ""
        if len(text) <= max_chars:
            units.append({"chapter": ci, "title": title, "part": 0, "parts": 1, "text": text})
        else:
            chunks = _chunk_text(text, max_chars, 150)
            for k, ck in enumerate(chunks):
                units.append({"chapter": ci, "title": title, "part": k + 1, "parts": len(chunks), "text": ck})
    if len(units) > MAX_CARDS:
        units = units[:MAX_CARDS]
    return units


def _chunk_text(text, size, overlap=150):
    out, i, n = [], 0, len(text)
    while i < n:
        end = min(n, i + size)
        if end < n:
            cut = text.rfind("\n", i + int(size * 0.7), end)
            if cut > i:
                end = cut
        seg = text[i:end].strip()
        if seg:
            out.append(seg)
        if end >= n:
            break
        i = max(end - overlap, i + 1)
    return out or [text]


# ================================================================ 流水线各阶段

def _stage_skeleton(core, book_id, ddir, state, chapters, sel_idx):
    sp = os.path.join(ddir, "skeleton.json")
    if os.path.isfile(sp):
        d = read_json(sp, None)
        if isinstance(d, dict):
            return d
    outline = _outline_text(chapters, sel_idx, limit=12000 if state["engine"] == "cloud" else 6500)
    user = _fill(_SKELETON_USER, title=state["title"] or "未命名", author=state["author"] or "未知",
                 depth_label=DEPTHS.get(state["depth"], state["depth"]), n=len(chapters), outline=outline)
    raw = _call_model(core, state, _SKELETON_SYS, user, max_tokens=1600 if state["engine"] == "cloud" else 900,
                      json_mode=(state["engine"] == "cloud"))
    d = xa._parse_json_loose(raw)
    if not isinstance(d, dict):
        d = {}
    struct = []
    for st in (d.get("structure") or [])[:10]:
        if isinstance(st, dict):
            chs = []
            for x in (st.get("chapters") or [])[:30]:
                try:
                    v = int(x)
                    if 1 <= v <= len(chapters):
                        chs.append(v)
                except (TypeError, ValueError):
                    continue
            struct.append({"part": _clip(st.get("part") or "", 40), "chapters": chs, "gist": _clip(st.get("gist") or "", 80)})
    key_ch = []
    for x in (d.get("key_chapters") or [])[:12]:
        try:
            v = int(x)
            if 1 <= v <= len(chapters) and v not in key_ch:
                key_ch.append(v)
        except (TypeError, ValueError):
            continue
    gl = []
    for g in (d.get("glossary") or [])[:10]:
        if isinstance(g, dict) and g.get("term"):
            gl.append({"term": _clip(g.get("term"), 40), "meaning": _clip(g.get("meaning") or "", 100)})
    out = {
        "one_line": _clip(d.get("one_line") or "", 120), "genre": _clip(d.get("genre") or "", 40),
        "themes": [ _clip(x, 24) for x in (d.get("themes") or []) if str(x).strip() ][:6] if isinstance(d.get("themes"), list) else [],
        "structure": struct, "key_chapters": key_ch, "author_view": _clip(d.get("author_view") or "", 300), "glossary": gl,
        "at": now_iso(),
    }
    write_json_atomic(sp, out)
    return out


def _norm_card(d, u):
    d = d if isinstance(d, dict) else {}
    out = {"chapter": u["chapter"], "title": u["title"], "part": u.get("part") or 0, "parts": u.get("parts") or 1,
           "gist": _clip(d.get("gist") or "", 240), "points": [], "cases": [], "quotes": [], "keywords": []}
    for p in (d.get("points") or [])[:6]:
        if isinstance(p, dict):
            c = _clip(p.get("claim") or "", 180)
            q = _clip(p.get("quote") or "", 180)
            if c or q:
                out["points"].append({"claim": c, "quote": q})
        elif isinstance(p, str) and p.strip():
            out["points"].append({"claim": _clip(p, 180), "quote": ""})
    for k, n in (("cases", 6), ("quotes", 4), ("keywords", 8)):
        v = d.get(k)
        if isinstance(v, list):
            out[k] = [_clip(x, 180 if k != "keywords" else 24) for x in v if str(x).strip()][:n]
    return out


def _sig(text):
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()[:16]


def _failed_units_of(cards):
    """从章节卡里挑出没读成的段（带原因），供界面展示 / 继续读只补这些。"""
    out = []
    for c in cards or []:
        if not isinstance(c, dict) or not c.get("error"):
            continue
        out.append({"chapter": c.get("chapter") or 0, "title": c.get("title") or "",
                    "part": c.get("part") or 0, "parts": c.get("parts") or 1,
                    "error": _clip(str(c.get("error") or "未知原因"), 160)})
    return out


def _stage_cards(core, book_id, ddir, state, units, max_chars):
    cdir = os.path.join(ddir, "cards")
    os.makedirs(cdir, exist_ok=True)
    cards, errors = [], 0
    total = len(units)
    for idx, u in enumerate(units, 1):
        _raise_cancelled(state)
        cp = os.path.join(cdir, "%03d.json" % idx)
        sig = _sig(u["text"])
        old = read_json(cp, None)
        if isinstance(old, dict) and old.get("text_sig") == sig and not old.get("error"):
            cards.append(old)
            _plugin_unit(core, state, u, idx, total, old)
            _update_book(core, book_id, progress={"stage": "cards", "label": "第二层：逐章精读 %d/%d（已有缓存）" % (idx, total),
                                                  "pct": 16 + int(68 * idx / max(1, total)), "done": idx, "total": total})
            continue
        part_note = ("（第 %d/%d 节）" % (u["part"], u["parts"])) if (u.get("parts") or 1) > 1 else ""
        user = _fill(_CARD_USER, title=state["title"] or "未命名", chapter_title=u["title"] + part_note,
                     n=len(u["text"]), text=u["text"])
        card = None
        for _attempt in range(2):
            try:
                raw = _call_model(core, state, _CARD_SYS, user,
                                  max_tokens=1500 if state["engine"] == "cloud" else 900,
                                  json_mode=(state["engine"] == "cloud"))
                d = xa._parse_json_loose(raw)
                if isinstance(d, dict) and (d.get("gist") or d.get("points")):
                    card = _norm_card(d, u)
                    break
                _demote_engine(core, state, "输出格式不对")   # 内容不可用：下一次尝试换下一个候选引擎
            except Exception as e:  # noqa: BLE001
                card = {"chapter": u["chapter"], "title": u["title"], "part": u.get("part") or 0,
                        "parts": u.get("parts") or 1, "gist": "", "points": [], "cases": [], "quotes": [],
                        "keywords": [], "error": _clip(str(e), 160)}
        if card is None:
            card = {"chapter": u["chapter"], "title": u["title"], "part": u.get("part") or 0,
                    "parts": u.get("parts") or 1, "gist": "", "points": [], "cases": [], "quotes": [],
                    "keywords": [], "error": "模型返回格式不对"}
        if card.get("error"):
            errors += 1
        card["text_sig"] = sig
        write_json_atomic(cp, card)
        cards.append(card)
        _plugin_unit(core, state, u, idx, total, card)
        _update_book(core, book_id, progress={"stage": "cards", "label": "第二层：逐章精读 %d/%d" % (idx, total),
                                              "pct": 16 + int(68 * idx / max(1, total)), "done": idx, "total": total})
    if errors >= max(1, total // 2):
        try:
            _update_book(core, book_id, failed_units=_failed_units_of(cards))
        except Exception:  # noqa: BLE001
            pass
        raise ApiError("reader_cards_failed", "逐章精读多数失败（%d/%d）：可能是模型不可用或上下文不够；已读的部分已缓存，可修好后再点「继续读」" % (errors, total), 502)
    return cards


def _draft_call(core, state, system, user, max_tokens):
    try:
        return _call_model(core, state, system, user, max_tokens=max_tokens, json_mode=False)
    except RuntimeError as e:
        if "截断" in str(e):
            return _call_model(core, state, system, user + "\n\n（上一次输出太长被截断了：请精炼，只保留最重要的内容，篇幅减半。）",
                               max_tokens=max_tokens, json_mode=False)
        raise


def _regen_once(core, state, key, book, skel, cards, sections, fulltext, extra=""):
    limit = 8000 if state["engine"] == "cloud" else 4600
    current = ""
    for k, _t in SECTIONS:
        b = str((sections or {}).get(k) or "").strip()
        if b:
            current += "## %s\n%s\n\n" % (SECTION_TITLE.get(k, k), b)
    current = _clip(current or "（还没有草稿）", 2600)
    user = _fill(_REGEN_USER, title=state["title"] or "未命名", author=state["author"] or "未知",
                 tone=DEPTH_LEN.get(state["depth"], DEPTH_LEN["standard"])["tone"],
                 profile=book.get("profile_used") or get_profile(core)["profile"],
                 purpose=book.get("purpose") or "（读者没填，按画像推断最相关的方向）",
                 skeleton=_skeleton_text(state["title"], state["author"], state["depth"], skel),
                 cards=_cards_text(cards, limit), current=current,
                 sec_title=SECTION_TITLE[key], sec_instr=_sec_instr(key, state["depth"]),
                 extra=(extra or "（无）"))
    raw = _call_model(core, state, _REGEN_SYS, user, max_tokens=1500 if state["engine"] == "cloud" else 900, json_mode=False)
    body = _strip_heading(raw, SECTION_TITLE[key])
    return body.strip()


def _strip_heading(text, title):
    t = str(text or "").strip()
    if t.startswith("```"):
        t = re.sub(r"^```[a-zA-Z]*\n?", "", t)
        t = re.sub(r"\n?```$", "", t).strip()
    lines = t.split("\n")
    while lines and re.match(r"^\s{0,3}#{1,4}\s+", lines[0]):
        lines = lines[1:]
    if lines and _sec_key(t.split("\n")[0]) is not None and len(t.split("\n")[0]) < 40:
        lines = t.split("\n")[1:]
    return "\n".join(lines).strip()


def _stage_draft(core, book_id, ddir, state, skel, cards, fulltext, book):
    _raise_cancelled(state)
    depth = state["depth"]
    L = DEPTH_LEN.get(depth, DEPTH_LEN["standard"])
    limit = 9500 if state["engine"] == "cloud" else 5200
    skel_txt = _skeleton_text(state["title"], state["author"], depth, skel)
    cards_txt = _cards_text(cards, limit)
    profile = book.get("profile_used") or get_profile(core)["profile"]
    purpose = book.get("purpose") or "（读者没填，按画像推断最相关的方向）"
    a_user = _fill(_DRAFTA_USER, title=state["title"] or "未命名", author=state["author"] or "未知", tone=L["tone"],
                   skeleton=skel_txt, cards=cards_txt, summary_len=L["summary"], points_n=L["points_n"])
    part_a = _draft_call(core, state, _DRAFTA_SYS, a_user, max_tokens=2600 if depth != "deep" else 3600)
    _raise_cancelled(state)
    b_user = _fill(_DRAFTB_USER, title=state["title"] or "未命名", author=state["author"] or "未知", tone=L["tone"],
                   profile=profile, purpose=purpose, questions_req=_qa_req(book.get("questions") or []),
                   skeleton=skel_txt, cards=cards_txt if depth != "deep" else _cards_text(cards, 6000),
                   part_a=_clip(part_a, 1500), insights=L["insights"], foryou=L["foryou"],
                   quotes=L["quotes"], doubts=L["doubts"])
    part_b = _draft_call(core, state, _DRAFTB_SYS, b_user, max_tokens=3000 if depth != "deep" else 4200)
    _raise_cancelled(state)
    raw = part_a + "\n\n" + part_b
    secs = _split_sections(raw)
    sections = {}
    for key in SECTION_ORDER:
        _raise_cancelled(state)
        body = (secs.get(key) or "").strip()
        if len(body) < 8 or "模型没有写出" in body:
            try:
                body = _regen_once(core, state, key, book, skel, cards, sections or secs, fulltext, "")
            except Exception:  # noqa: BLE001
                body = ""
        if not body or len(body) < 8:
            body = FALLBACK_SECTION[key]
        sections[key] = body
    return _render_draft(sections), sections


# ================================================================ 引文校验与相关条目

def _verify_sections(sections, fulltext):
    norm_full = RP.norm_for_quote(fulltext)
    total = ok = 0
    unv = []
    out = dict(sections or {})
    for key, body in list(out.items()):
        if key == "related":
            continue
        body = str(body or "")
        new_body = body
        if key == "quotes":
            lines = []
            for ln in body.split("\n"):
                bad = False
                for m in re.finditer(r"「([^「」]{6,90})」", ln):
                    q = m.group(1)
                    total += 1
                    if RP.norm_for_quote(q) in norm_full:
                        ok += 1
                    else:
                        bad = True
                        unv.append({"section": key, "quote": _clip(q, 80)})
                if bad and "未核验" not in ln:
                    ln = ln.rstrip() + "（未核验）"
                lines.append(ln)
            new_body = "\n".join(lines)
        else:
            for m in re.finditer(r"「([^「」]{6,90})」", body):
                q = m.group(1)
                total += 1
                if RP.norm_for_quote(q) in norm_full:
                    ok += 1
                else:
                    unv.append({"section": key, "quote": _clip(q, 80)})
        out[key] = new_body
    qc = {"total": total, "ok": ok, "unverified_count": len(unv), "unverified": unv[:40], "checked_at": now_iso()}
    return out, qc


def _related_items(core, lib_id, draft_md, title):
    try:
        from services import presentation as pres
        ctx = {"reg": core._registry()}
        ids = [r[0] for r in core.db.execute(
            "SELECT id FROM docs WHERE library_id=? ORDER BY updated DESC LIMIT 300", (lib_id,)).fetchall()]
        docs = []
        for iid in ids:
            try:
                docs.append(core.get_item(iid, ctx=ctx))
            except Exception:  # noqa: BLE001
                continue
        if not docs:
            return ""
        target = {"id": "__reader__", "title": title or "", "tags": ["读书笔记"], "category": DEFAULT_CATEGORY,
                  "topic": DEFAULT_TOPIC, "body": str(draft_md or "")[:20000]}
        ranked = pres._tfidf_rank(target, docs)
        lines = []
        for sim, it in ranked[:30]:
            if float(sim) <= 0.03:
                continue
            lines.append("- 《%s》" % _clip(it.get("title") or "", 50))
            if len(lines) >= 4:
                break
        return "\n".join(lines)
    except Exception:  # noqa: BLE001
        return ""


# ================================================================ 解析入口（取字层兜底：OCR → 本机视觉模型逐页读图）

def _parse_book_src(RP_mod, raw_bytes, fname, on_prog, ocr_dir, vision_fn):
    """调用 parse_document；兼容不认识 vision_fn 的旧签名（测试替身）。"""
    try:
        return RP_mod.parse_document(raw_bytes, fname, on_progress=on_prog, ocr_cache_dir=ocr_dir, vision_fn=vision_fn)
    except TypeError as e:  # noqa: PERF203
        if "vision_fn" not in str(e):
            raise
        return RP_mod.parse_document(raw_bytes, fname, on_progress=on_prog, ocr_cache_dir=ocr_dir)


_VISION_OCR_PROMPT = ("请逐字转写这一页图片里的全部正文文字（中文）。只输出转写出的文字，不要解释、不要总结、不要加标题或评论；"
                      "保持原来的段落换行；实在看不清的字用 □ 代替，整页没有文字就什么都不输出。")


def _vision_ocr_fn(core):
    """取字层兜底：返回「JPEG 页图字节 → 文字」的函数（本机 Ollama 视觉模型）；未启用/地址不对返回 None。"""
    try:
        vc = core.get_vision_config()
    except Exception:  # noqa: BLE001
        return None
    if not vc.get("vision_enabled"):
        return None
    base = str(vc.get("vision_base_url") or "").rstrip("/")
    model = str(vc.get("vision_model") or "").strip()
    if not base.startswith(("http://", "https://")) or not model:
        return None
    if not xa._is_loopback(base) and not vc.get("outbound_enabled"):
        return None
    return lambda jpeg: _vision_page_text(vc, jpeg)


def _vision_page_text(vc, jpeg_bytes):
    """本机视觉模型读一页图 → 文字（RapidOCR 不可用 / 某页 OCR 为空时兜底）。"""
    base = str(vc.get("vision_base_url") or "").rstrip("/")
    model = str(vc.get("vision_model") or "")
    b64 = base64.b64encode(jpeg_bytes).decode("ascii")
    payload = {"model": model,
               "messages": [{"role": "user", "content": _VISION_OCR_PROMPT, "images": [b64]}],
               "stream": False, "options": {"temperature": 0, "num_ctx": 8192, "num_predict": 2048}}
    if "qwen3" in model.lower():
        payload["think"] = False
    timeout = float(vc.get("vision_timeout") or 300)
    try:
        with httpx.Client(timeout=timeout, trust_env=False) as cli:
            r = cli.post(base + "/api/chat", json=payload)
    except Exception as e:  # noqa: BLE001
        raise RuntimeError("连不上本机视觉模型（%s）：%s" % (base, e)) from None
    if r.status_code != 200:
        raise RuntimeError("本机视觉模型返回 HTTP %d：%s" % (r.status_code, r.text[:120]))
    try:
        data = r.json()
    except Exception:  # noqa: BLE001
        raise RuntimeError("本机视觉模型返回的不是 JSON") from None
    content = ((data.get("message") or {}).get("content") or "").strip()
    return xa._strip_thinking(content)


# ================================================================ 插件引擎 books-kb 挂钩（v0.57）

def _plugin_begin(core, state, ddir, book, chapters, sel_idx):
    """插件引擎开始：加载引擎模块，读断点（没有就新建）并记下本次的选读章与深度。返回断点 dict（未启用返回 None）。"""
    if not state.get("plugin"):
        return None
    mod = books_kb_module()
    if mod is None:
        state["plugin"] = ""
        state["plugin_version"] = ""
        state["plugin_fallback"] = "引擎模块加载失败"
        return None
    ck = mod.checkpoint_load(ddir, book.get("id") or state.get("book_id") or "", len(chapters))
    ck["chapters_sel"] = sorted(sel_idx)
    ck["depth"] = state.get("depth") or "standard"
    ck["chapters_total"] = len(chapters)
    state["_plugin_mod"] = mod
    state["_plugin_ck"] = ck
    state["_plugin_dir"] = ddir
    if int(ck.get("units_done") or 0) > 0:
        core.log("reader_plugin_resume", "阅读室：插件引擎 books-kb 从断点继续（已完成 %d 段，读到第 %s 章）"
                 % (int(ck.get("units_done") or 0), ck.get("read_until") or 0), {"book_id": state.get("book_id") or ""})
    try:
        mod.checkpoint_write(ddir, ck)
    except Exception:  # noqa: BLE001
        pass
    return ck


def _plugin_unit(core, state, u, idx, total, card):
    """插件引擎：每读完（或命中缓存 / 失败）一段就更新断点（断点续跑，page-reader）。"""
    mod = state.get("_plugin_mod")
    ck = state.get("_plugin_ck")
    ddir = state.get("_plugin_dir")
    if mod is None or ck is None or not ddir:
        return
    err = str((card or {}).get("error") or "")
    try:
        mod.checkpoint_mark(ck, u.get("chapter") or 0, u.get("part") or 0, u.get("parts") or 1, len(u.get("text") or ""),
                            ok=not err, error=err, title=u.get("title") or "", total=total)
        mod.checkpoint_write(ddir, ck)
    except Exception:  # noqa: BLE001
        pass


def _plugin_finish(core, book_id, ddir, state, chapters, sel_idx, skel, cards, sections):
    """插件引擎收尾：引文回验（faithful-verify）→ 写知识包（book-to-skill）→ 断点标完成（防剧透用断点 read_until）。
    返回要挂到书上的 plugin 元数据；未启用 / 引擎不可用返回 None。
    """
    if not state.get("plugin"):
        return None
    mod = state.get("_plugin_mod")
    ck = state.get("_plugin_ck")
    if mod is None or ck is None:
        return None
    try:
        faithful = mod.verify_cards(cards, chapters, norm_fn=RP.norm_for_quote)
        manifest = mod.build_pack(ddir, {"id": state.get("book_id") or book_id, "title": state.get("title") or "",
                                         "author": state.get("author") or ""},
                                  chapters, skel, cards, sections, faithful, ck,
                                  sel_idx=sorted(sel_idx), norm_fn=RP.norm_for_quote)
        mod.checkpoint_done(ck)
        mod.checkpoint_write(ddir, ck)
    except Exception as e:  # noqa: BLE001
        core.log("reader_plugin_error", "阅读室：插件引擎 books-kb 收尾失败：%s" % str(e)[:80],
                 {"book_id": book_id, "error": str(e)[:160]})
        return {"id": BOOKS_KB_ID, "version": state.get("plugin_version") or "", "error": str(e)[:160]}
    core.log("reader_plugin_pack", "阅读室：插件引擎 books-kb 生成知识包《%s》（%d 个文件，引文回验 %d/%d）"
             % (_clip(state.get("title") or "", 40), len(manifest.get("files") or []),
                int(faithful.get("ok") or 0), int(faithful.get("total") or 0)),
             {"book_id": book_id, "files": len(manifest.get("files") or []), "ok": faithful.get("ok"),
              "total": faithful.get("total")})
    return {"id": BOOKS_KB_ID, "name": getattr(mod, "ENGINE_LABEL", BOOKS_KB_LABEL),
            "version": state.get("plugin_version") or getattr(mod, "VERSION", ""),
            "faithful": {k: faithful.get(k) for k in ("total", "ok", "unverified_count", "rate", "unverified", "checked_at")},
            "pack": manifest,
            "checkpoint": {"stage": ck.get("stage"), "units_total": ck.get("units_total"),
                           "units_done": ck.get("units_done"), "read_until": ck.get("read_until"),
                           "locked": mod.locked_chapters(ck, len(chapters))}}


def get_pack(core, book_id):
    """知识包预览（GET /api/v1/reader/books/<id>/pack）：文件清单 + SKILL.md 正文 + 各章章节文件正文。"""
    book = _get_book(core, book_id)
    p = book.get("plugin") or {}
    if not p.get("id"):
        raise ApiError("pack_not_found",
                       "这本书没有知识包：它没有用插件引擎读。可在上传弹窗 / 编辑里把「阅读引擎」改成「插件 · 书→可检索知识」后重读", 404)
    ddir = os.path.abspath(_draft_dir(core, book_id))
    files, chapters = [], []
    for f in ((p.get("pack") or {}).get("files") or []):
        rel = str((f or {}).get("path") or "")
        if not rel:
            continue
        fp = os.path.abspath(os.path.join(ddir, *rel.split("/")))
        if not (fp == ddir or fp.startswith(ddir + os.sep)):
            continue
        files.append({"path": rel, "bytes": os.path.getsize(fp) if os.path.isfile(fp) else 0,
                      "chars": int((f or {}).get("chars") or 0)})
        if rel.startswith("chapters/") and os.path.isfile(fp):
            chapters.append({"path": rel, "text": _clip(_read_text(fp), 20000)})
    skill_md = _clip(_read_text(os.path.join(ddir, "SKILL.md")), 30000) if os.path.isfile(os.path.join(ddir, "SKILL.md")) else ""
    return {"ok": True, "book_id": book_id,
            "plugin": {"id": p.get("id"), "name": p.get("name") or BOOKS_KB_LABEL, "version": p.get("version") or ""},
            "files": files, "chapters": chapters, "skill_md": skill_md,
            "faithful": p.get("faithful") or {}, "checkpoint": p.get("checkpoint") or {}}


# ================================================================ 主流水线

def process_book(core, book_id, cancel=None, _registered=False):
    """同步跑完一本书（后台线程 / 测试直接调用）。失败不抛异常，把错误写进 book.error。"""
    cancel = cancel or threading.Event()
    with _RUN_LOCK:
        dup = (not _registered) and (book_id in _RUNNING)
        if not dup:
            _RUNNING[book_id] = cancel
    if dup:
        return _get_book(core, book_id)
    t0 = time.time()
    state = None
    lib_id = ""
    try:
        book = _get_book(core, book_id)
        if book.get("status") == "confirmed":
            raise ApiError("already_confirmed", "这本书已入库；想重读请重新上传", 409)
        if skills_svc.is_disabled(core, "reader"):
            raise ApiError("skill_disabled", "技能「阅读室」已停用，请到技能中心启用", 409)
        lib_id = book.get("library_id") or core.current_library()
        ddir = _draft_dir(core, book_id)
        if cancel.is_set():
            raise _Cancelled()
        _update_book(core, book_id, status="reading", error=None, failed_units=[], engine={},
                     progress={"stage": "parse", "label": "正在解析原书", "pct": 2, "done": 0, "total": 0})
        # ---- 1) 解析
        pj = os.path.join(ddir, "parsed.json")
        if not os.path.isfile(pj):
            src = _source_file(core, book_id)
            if not src:
                raise ApiError("source_missing", "草稿目录里找不到原书文件，请重新上传", 410)
            with open(src, "rb") as f:
                raw_bytes = f.read()

            def on_prog(done, total, _bid=book_id, _cancel=cancel):
                if _cancel.is_set():
                    raise _Cancelled()
                _update_book(core, _bid, progress={"stage": "ocr", "label": "扫描版逐页识别文字（OCR）%d/%d 页" % (done, total),
                                                    "pct": 2 + int(10 * done / max(1, total)), "done": done, "total": total})
            vision_fn = _vision_ocr_fn(core)
            fname = book.get("filename") or os.path.basename(src)
            try:
                parsed = _parse_book_src(RP, raw_bytes, fname, on_prog, os.path.join(ddir, "ocr"), vision_fn)
            except TypeError as _e:
                # 兼容旧测试替身 / 旧签名的 parse_document（不接受 ocr_cache_dir）
                if "ocr_cache_dir" not in str(_e):
                    raise
                parsed = RP.parse_document(raw_bytes, book.get("filename") or os.path.basename(src), on_progress=on_prog)
            if cancel.is_set():
                raise _Cancelled()
            parsed["parsed_at"] = now_iso()
            write_json_atomic(pj, parsed)
        else:
            parsed = read_json(pj, None)
            if not isinstance(parsed, dict) or not parsed.get("chapters"):
                raise ApiError("parse_cache_broken", "解析缓存损坏，请重新上传", 500)
        chapters = parsed["chapters"]
        fulltext = parsed.get("fulltext") or "\n\n".join(c["text"] for c in chapters)
        sel_idx, focus_warn = _split_for_focus(book.get("chapters") or "", len(chapters))
        warnings = list(parsed.get("warnings") or [])
        if focus_warn:
            warnings.append(focus_warn)
        _update_book(core, book_id, parsed=True, parsed_title=parsed.get("title") or "",
                     parsed_author=parsed.get("author") or "", chars=len(fulltext), pages=parsed.get("pages") or 0,
                     format=parsed.get("format") or book.get("format"), format_label=parsed.get("format_label") or book.get("format_label"),
                     ocr=bool(parsed.get("ocr")), chapters_total=len(chapters), chapters_sel=len(sel_idx),
                     chapters_index=[{"index": i + 1, "title": chapters[i]["title"], "chars": len(chapters[i]["text"]),
                                      "sel": (i + 1) in sel_idx} for i in range(len(chapters))],
                     warnings=warnings,
                     progress={"stage": "parse", "label": "解析完成：%d 章 / %d 字" % (len(chapters), len(fulltext)),
                               "pct": 12, "done": 0, "total": 0})
        # ---- 2) 引擎
        if cancel.is_set():
            raise _Cancelled()
        engine_kind, av = resolve_engine(core, lib_id, book.get("engine_requested") or "auto", bool(book.get("allow_cloud", True)))
        state = _mk_state(core, dict(book, parsed_title=parsed.get("title") or book.get("title"),
                                     parsed_author=parsed.get("author") or ""), engine_kind, av)
        state["local_ready"] = bool(av.get("local_ready"))
        state["cancel"] = cancel
        # ---- 插件引擎（books-kb）：加载引擎 + 读断点；插件不可用则记 warning 并继续走原有流程（不报死错）
        _plugin_begin(core, state, ddir, book, chapters, sel_idx)
        if state.get("plugin_fallback"):
            note = "插件引擎不可用（%s），已自动回退到%s引擎" % (
                state["plugin_fallback"], "云端" if engine_kind == "cloud" else "本机")
            if note not in warnings:
                warnings.append(note)
                _update_book(core, book_id, warnings=warnings)
            core.log("reader_plugin_fallback", "阅读室：插件引擎不可用，已自动回退（%s）" % state["plugin_fallback"],
                     {"book_id": book_id, "reason": state["plugin_fallback"]})
        max_chars = MAX_CARD_CHARS_CLOUD if engine_kind == "cloud" else MAX_CARD_CHARS_LOCAL
        if state["depth"] == "deep" and engine_kind == "cloud":
            max_chars = 7000
        # ---- 3) 第一层：骨架
        if cancel.is_set():
            raise _Cancelled()
        _update_book(core, book_id, progress={"stage": "skeleton", "label": "第一层：翻目录，画全书骨架", "pct": 15, "done": 0, "total": 0})
        skel = _stage_skeleton(core, book_id, ddir, state, chapters, sel_idx)
        if cancel.is_set():
            raise _Cancelled()
        # ---- 4) 第二层：章节卡
        units = _plan_units(chapters, sel_idx, state["depth"], skel, max_chars)
        _update_book(core, book_id, units_total=len(units))
        cards = _stage_cards(core, book_id, ddir, state, units, max_chars)
        failed_units = _failed_units_of(cards)
        _update_book(core, book_id, failed_units=failed_units)
        if cancel.is_set():
            raise _Cancelled()
        # ---- 5) 第三层：成稿
        _update_book(core, book_id, progress={"stage": "draft", "label": "第三层：合并去重，写成读后文档", "pct": 86,
                                              "done": len(cards), "total": len(units)})
        draft_md, sections = _stage_draft(core, book_id, ddir, state, skel, cards, fulltext, dict(book, parsed_title=state["title"]))
        if cancel.is_set():
            raise _Cancelled()
        sections["related"] = _related_items(core, lib_id, draft_md, state["title"])
        sections, qc = _verify_sections(sections, fulltext)
        draft_md = _render_draft(sections)
        write_text_atomic(os.path.join(ddir, "draft.md"), draft_md)
        # 插件引擎收尾：引文回验 + 写知识包（SKILL.md / chapters / glossary / patterns / cheatsheet）
        plugin_meta = _plugin_finish(core, book_id, ddir, state, chapters, sel_idx, skel, cards, sections)
        has_card = bool(_write_card_html(core, book_id, sections, skel, book, parsed, state))
        if cancel.is_set():
            raise _Cancelled()
        elapsed = int(round((time.time() - t0) * 1000))
        led = ""
        if state.get("cloud_chars", 0) > 0:
            led = _ledger(core, {"status": "ok", "channel": "reader", "book_id": book_id, "library_id": lib_id,
                                 "book_title": _clip(state["title"], 80), "provider": state.get("ai_provider"),
                                 "model": state.get("ai_model"),
                                 "base_url_host": urlsplit(state.get("ai_base_url") or "").hostname or "",
                                 "chars_sent": state["cloud_chars"], "calls": state["calls"], "elapsed_ms": elapsed})
        used = state["usage_engine"]
        eng = _engine_view(state)
        book_title = state["title"] or book.get("title") or "未命名"
        _update_book(core, book_id, status="draft", draft_at=now_iso(), draft_md=draft_md, sections=sections,
                     engine=eng, quote_check=qc, has_card=has_card, ledger=led, failed_units=failed_units,
                     plugin=plugin_meta or {},
                     stats={"calls": state["calls"], "chars_sent": state["chars_sent"], "cloud_chars": state["cloud_chars"],
                            "elapsed_ms": elapsed, "cards": len(cards), "units": len(units),
                            "fallback_count": int(state.get("fallback_count") or 0)},
                     title_suggestion="《%s》读后笔记" % book_title,
                     one_line=(skel.get("one_line") if isinstance(skel, dict) else "") or "",
                     themes=(skel.get("themes") if isinstance(skel, dict) else []) or [],
                     progress={"stage": "draft", "label": "读后草稿已就绪，等待审阅", "pct": 100, "done": len(cards), "total": len(units)})
        core.log("reader_draft", "阅读室：生成读后草稿《%s》（%d 章 / %d 次模型调用）" % (book_title, len(chapters), state["calls"]),
                 {"book_id": book_id, "library_id": lib_id, "chapters": len(chapters), "calls": state["calls"],
                  "engine": used, "elapsed_ms": elapsed})
        return _get_book(core, book_id)
    except _Cancelled:
        err = {"code": "reader_stopped",
               "message": "已手动停止。已解析 / 已读的缓存都保留（扫描版 OCR 未完成时继续读会重新识别）；可以点「继续读」或直接删除。"}
        try:
            rec = _update_book(core, book_id, status="failed", error=err,
                               progress={"stage": "failed", "label": "已手动停止（可继续读或删除）", "pct": 0, "done": 0, "total": 0})
            core.log("reader_stopped", "阅读室：手动停止《%s》" % (rec.get("custom_title") or rec.get("parsed_title") or rec.get("title") or book_id),
                     {"book_id": book_id})
        except Exception:  # noqa: BLE001
            pass
        try:
            return _get_book(core, book_id)
        except Exception:  # noqa: BLE001
            return {"id": book_id, "status": "failed", "error": err}
    except Exception as e:  # noqa: BLE001
        err = {"code": e.code, "message": e.message} if isinstance(e, ApiError) else {"code": "reader_failed", "message": str(e)[:300]}
        try:
            fields = {"status": "failed", "error": err,
                      "progress": {"stage": "failed", "label": "处理失败", "pct": 0, "done": 0, "total": 0}}
            _update_book(core, book_id, **fields)
            if state and state.get("cloud_chars", 0) > 0:
                _ledger(core, {"status": "failed", "channel": "reader", "book_id": book_id, "library_id": lib_id,
                               "error": err["message"][:200], "chars_sent": state["cloud_chars"], "calls": state["calls"]})
            core.log("reader_failed", "阅读室处理失败：%s" % err["message"][:80],
                     {"book_id": book_id, "code": err["code"]})
        except Exception:  # noqa: BLE001
            pass
        try:
            return _get_book(core, book_id)
        except Exception:  # noqa: BLE001
            return {"id": book_id, "status": "failed", "error": err}
    finally:
        with _RUN_LOCK:
            _RUNNING.pop(book_id, None)


def _ledger(core, fields):
    try:
        led = gw._ledger_append(core, {"kind": "reader_request", **fields})
        return led.get("event_hash") or ""
    except Exception:  # noqa: BLE001
        return ""


# ================================================================ 审阅 / 重生成 / 丢弃 / 重跑

def get_book(core, book_id, full=True):
    _heal_stale(core)
    return {"ok": True, "book": _view(_get_book(core, book_id), full=full)}


def save_draft(core, book_id, payload):
    b = payload if isinstance(payload, dict) else {}
    book = _get_book(core, book_id)
    if book.get("status") == "confirmed":
        raise ApiError("already_confirmed", "这本书已入库；要改内容请直接编辑知识库里的条目", 409)
    if book.get("status") != "draft":
        raise ApiError("not_draft", "只有「待审阅」的草稿可以编辑保存（当前：%s）" % STATUS_LABEL.get(book.get("status"), ""), 409)
    md = str(b.get("markdown") if b.get("markdown") is not None else b.get("draft_md") or "").replace("\r\n", "\n").strip()
    if not md:
        raise ApiError("bad_request", "草稿内容不能为空", 400)
    if len(md) > MAX_DRAFT:
        raise ApiError("bad_request", "草稿过长（上限 %d 字）" % MAX_DRAFT, 400)
    secs = _split_sections(md)
    if not secs:
        raise ApiError("bad_draft",
                       "草稿里至少要保留一个标准二级标题（例如 `## 一句话读懂`、`## 一、核心内容总结`）；请别把段落标题都删了", 400)
    sections = {}
    for key in SECTION_ORDER:
        body = (secs.get(key) or "").strip()
        sections[key] = body if body else (book.get("sections") or {}).get(key) or ""
    if secs.get("related"):
        sections["related"] = secs["related"]
    elif (book.get("sections") or {}).get("related"):
        sections["related"] = book["sections"]["related"]
    ddir = _draft_dir(core, book_id)
    parsed = read_json(os.path.join(ddir, "parsed.json"), None) or {}
    fulltext = parsed.get("fulltext") or "\n\n".join(c.get("text") or "" for c in (parsed.get("chapters") or []))
    sections, qc = _verify_sections(sections, fulltext)
    draft_md = _render_draft(sections)
    write_text_atomic(os.path.join(ddir, "draft.md"), draft_md)
    _update_book(core, book_id, sections=sections, draft_md=draft_md, quote_check=qc, edited_at=now_iso())
    core.log("reader_edit", "阅读室：编辑保存读后草稿《%s》" % (book.get("parsed_title") or book.get("title")),
             {"book_id": book_id, "chars": len(draft_md)})
    return {"ok": True, "book": _view(_get_book(core, book_id), full=True)}


def regenerate_section(core, book_id, payload):
    if skills_svc.is_disabled(core, "reader"):
        raise ApiError("skill_disabled", "技能「阅读室」已停用，请到技能中心启用", 409)
    b = payload if isinstance(payload, dict) else {}
    key = str(b.get("section") or b.get("key") or "").strip()
    if key not in SECTION_ORDER:
        raise ApiError("bad_request", "section 只能是 " + " / ".join(SECTION_ORDER), 400)
    book = _get_book(core, book_id)
    if book.get("status") == "confirmed":
        raise ApiError("not_draft", "已入库的条目不能再整段重生成；请直接编辑知识库里的条目正文", 409)
    if book.get("status") != "draft":
        raise ApiError("not_draft", "只有「待审阅」的草稿可以重生成段落（当前：%s）" % STATUS_LABEL.get(book.get("status"), ""), 409)
    extra = _clip(str(b.get("instruction") or "").strip(), 300)
    lib_id = book.get("library_id") or core.current_library()
    # 重生成跟随「阅读模型」当前所选（auto 解析：选了本机就走本机，否则云端优先并允许回退）；仍受本书 allow_cloud 约束
    engine_kind, av = resolve_engine(core, lib_id, "auto", bool(book.get("allow_cloud", True)))
    state = _mk_state(core, book, engine_kind, av)
    state["local_ready"] = bool(av.get("local_ready"))
    ddir = _draft_dir(core, book_id)
    parsed = read_json(os.path.join(ddir, "parsed.json"), None) or {}
    chapters = parsed.get("chapters") or []
    fulltext = parsed.get("fulltext") or "\n\n".join(c.get("text") or "" for c in chapters)
    skel = read_json(os.path.join(ddir, "skeleton.json"), None) or {}
    cards = _load_cards(ddir)
    try:
        body = _regen_once(core, state, key, book, skel, cards, book.get("sections") or {}, fulltext, extra)
    except Exception as e:  # noqa: BLE001
        raise ApiError("reader_regen_failed", "重生成失败：" + str(e)[:200], 502) from None
    if not body:
        raise ApiError("reader_regen_empty", "模型没有返回这一段的正文，请再试一次", 502)
    sections = dict(book.get("sections") or {})
    sections[key] = body
    sections, qc = _verify_sections(sections, fulltext)
    draft_md = _render_draft(sections)
    write_text_atomic(os.path.join(ddir, "draft.md"), draft_md)
    st = dict(book.get("stats") or {})
    st["calls"] = int(st.get("calls") or 0) + int(state.get("calls") or 0)
    st["chars_sent"] = int(st.get("chars_sent") or 0) + int(state.get("chars_sent") or 0)
    st["cloud_chars"] = int(st.get("cloud_chars") or 0) + int(state.get("cloud_chars") or 0)
    st["fallback_count"] = int(st.get("fallback_count") or 0) + int(state.get("fallback_count") or 0)
    eng = _engine_view(state)
    led = book.get("ledger") or ""
    if state.get("cloud_chars", 0) > 0:
        led = _ledger(core, {"status": "ok", "channel": "reader", "book_id": book_id, "library_id": lib_id,
                             "book_title": _clip(state["title"], 80), "provider": state.get("ai_provider"),
                             "model": state.get("ai_model"), "chars_sent": state["cloud_chars"], "calls": state["calls"],
                             "section": key}) or led
    _update_book(core, book_id, sections=sections, draft_md=draft_md, quote_check=qc, stats=st, edited_at=now_iso(),
                 engine=eng, ledger=led)
    core.log("reader_regen", "阅读室：重生成「%s」段落《%s》" % (SECTION_TITLE.get(key), book.get("parsed_title") or book.get("title")),
             {"book_id": book_id, "section": key, "engine": state.get("usage_engine")})
    return {"ok": True, "section": key, "book": _view(_get_book(core, book_id), full=True)}


def stop_book(core, book_id):
    """强行停止：打断后台线程（OCR 逐页循环 / 模型调用前后都会检查），并把书标成可「继续读」的失败态。"""
    book = _get_book(core, book_id)
    if book.get("status") == "confirmed":
        raise ApiError("already_confirmed", "这本书已入库，不用停止", 409)
    active = book.get("status") in ("reading", "queued")
    was_running = _request_cancel(book_id)
    if active:
        err = {"code": "reader_stopped",
               "message": "已手动停止。已解析 / 已读的缓存都保留（扫描版 OCR 未完成时继续读会重新识别）；可以点「继续读」或直接删除。"}
        _update_book(core, book_id, status="failed", error=err,
                     progress={"stage": "failed", "label": "已手动停止（可继续读或删除）", "pct": 0, "done": 0, "total": 0})
        core.log("reader_stopped", "阅读室：手动停止《%s》" % (book.get("custom_title") or book.get("parsed_title") or book.get("title") or book_id),
                 {"book_id": book_id, "was_running": was_running})
    return {"ok": True, "stopped": bool(active), "book": _view(_get_book(core, book_id), full=True)}


def _rmtree_quiet(core, path, label=""):
    """尽力删除草稿目录：被环境拦截 / 删除异常（含 SystemExit）只记日志不抛出，绝不影响主服务。"""
    try:
        if os.path.isdir(path):
            shutil.rmtree(path)
        return True
    except BaseException as e:  # noqa: BLE001
        if isinstance(e, (KeyboardInterrupt, GeneratorExit)):
            raise
        try:
            core.log("reader_delete_lag", "阅读室：草稿目录有残留（%s），已跳过不影响使用：%s" % (label or path, str(e)[:100]),
                     {"path": path})
        except Exception:  # noqa: BLE001
            pass
        return False


def discard_book(core, book_id):
    book = _get_book(core, book_id)
    if book.get("status") == "confirmed":
        raise ApiError("already_confirmed", "这本书已入库；如要删除，请到知识库里删除对应条目（会进回收站）", 409)
    _request_cancel(book_id)        # 正在后台读的先请求停止，线程会在下一个检查点退出
    with _REG_LOCK:
        reg = _load_reg(core)
        before = len(reg["books"])
        reg["books"] = [b for b in reg["books"] if b.get("id") != book_id]
        if len(reg["books"]) == before:
            raise ApiError("book_not_found", "阅读室里没有这本书", 404)
        _save_reg(core, reg)
    _rmtree_quiet(core, _draft_dir(core, book_id), "丢弃草稿")
    core.log("reader_discard", "阅读室：丢弃草稿《%s》" % (book.get("parsed_title") or book.get("title")), {"book_id": book_id})
    return {"ok": True, "deleted": book_id}


def restart_book(core, book_id, payload=None):
    """失败后继续读 / 改参数后重读：保留已缓存的解析与章节卡，只重跑骨架与成稿。"""
    if skills_svc.is_disabled(core, "reader"):
        raise ApiError("skill_disabled", "技能「阅读室」已停用，请到技能中心启用", 409)
    b = payload if isinstance(payload, dict) else {}
    book = _get_book(core, book_id)
    if book.get("status") == "confirmed":
        raise ApiError("already_confirmed", "这本书已入库；想重读请重新上传", 409)
    if book.get("status") == "reading":
        raise ApiError("reader_busy", "这本书正在读，请稍候", 409)
    ddir = _draft_dir(core, book_id)
    if _as_bool(b.get("fresh"), False):
        for fn in ("skeleton.json", "draft.md", "card.html", "card.pdf",
                   "SKILL.md", "glossary.md", "patterns.md", "cheatsheet.md", "reading-checkpoint.json"):
            try:
                os.remove(os.path.join(ddir, fn))
            except OSError:
                pass
        _rmtree_quiet(core, os.path.join(ddir, "cards"), "重读清章节卡")
        _rmtree_quiet(core, os.path.join(ddir, "chapters"), "重读清知识包章节")
    else:
        for fn in ("skeleton.json",):
            try:
                os.remove(os.path.join(ddir, fn))
            except OSError:
                pass
    _update_book(core, book_id, status="queued", error=None, failed_units=[], draft_md="", sections={}, quote_check={},
                 progress={"stage": "queued", "label": "已重新排队，等待继续读", "pct": 0, "done": 0, "total": 0})
    core.log("reader_rerun", "阅读室：继续读 / 重读《%s》" % (book.get("parsed_title") or book.get("title")),
             {"book_id": book_id, "fresh": _as_bool(b.get("fresh"), False)})
    return {"ok": True, "book": _view(_get_book(core, book_id)), "started": True}


def update_book(core, book_id, payload):
    """改参数：阅读目的 / 读前问题 / 深度 / 引擎 / 是否允许云端 / 指定章节 / 评分 / 书架名。"""
    b = payload if isinstance(payload, dict) else {}
    book = _get_book(core, book_id)
    confirmed = book.get("status") == "confirmed"
    fields = {}
    if "title" in b:
        fields["custom_title"] = re.sub(r"\s+", " ", str(b.get("title") or "").strip())[:100]
    if "rating" in b:
        try:
            r = int(b.get("rating") or 0)
        except (TypeError, ValueError):
            raise ApiError("bad_request", "rating 只能是 0–5 的整数", 400) from None
        fields["rating"] = max(0, min(5, r))
    if "shelf" in b:
        fields["shelf"] = _clip(str(b.get("shelf") or "").strip(), 24)
    if not confirmed:
        if "purpose" in b:
            fields["purpose"] = _clip(str(b.get("purpose") or "").strip(), PURPOSE_MAX)
        if "questions" in b:
            fields["questions"] = _norm_questions(b.get("questions"))
        if "depth" in b:
            d = str(b.get("depth") or "").strip().lower()
            if d not in DEPTHS:
                raise ApiError("bad_request", "depth 只能是 skim / standard / deep", 400)
            fields["depth"] = d
        if "engine" in b:
            e = str(b.get("engine") or "auto").strip().lower()
            if e not in ("auto", "cloud", "local", BOOKS_KB_ENGINE):
                raise ApiError("bad_request", "engine 只能是 auto / cloud / local / " + BOOKS_KB_ENGINE, 400)
            fields["engine_requested"] = e
        if "allow_cloud" in b:
            fields["allow_cloud"] = _as_bool(b.get("allow_cloud"), True)
        if "chapters" in b:
            fields["chapters"] = _clean_focus(b.get("chapters"))
        if ("engine" in fields or "allow_cloud" in fields):
            resolve_engine(core, book.get("library_id") or core.current_library(),
                           fields.get("engine_requested", book.get("engine_requested") or "auto"),
                           fields.get("allow_cloud", bool(book.get("allow_cloud", True))))
    else:
        for k in ("purpose", "questions", "depth", "engine", "allow_cloud", "chapters"):
            if k in b:
                raise ApiError("already_confirmed", "已入库的书不能再改阅读参数（只可改评分与书架）", 409)
    if not fields:
        return {"ok": True, "book": _view(book, full=True), "changed": []}
    if "chapters" in fields or "depth" in fields:
        # 章节选择 / 深度变了：下一次「继续读」生效
        pass
    rec = _update_book(core, book_id, **fields)
    core.log("reader_update", "阅读室：更新《%s》的参数（%s）" % (book.get("parsed_title") or book.get("title"), "、".join(fields.keys())),
             {"book_id": book_id, "fields": list(fields.keys())})
    return {"ok": True, "book": _view(rec, full=True), "changed": list(fields.keys())}


# ================================================================ 原文

def book_text(core, book_id, chapter=None):
    _get_book(core, book_id)
    ddir = _draft_dir(core, book_id)
    parsed = read_json(os.path.join(ddir, "parsed.json"), None)
    if not isinstance(parsed, dict) or not parsed.get("chapters"):
        raise ApiError("not_parsed", "这本书还没有解析完成，暂时看不了原文", 409)
    chapters = parsed["chapters"]
    n = len(chapters)
    _ch = "" if chapter is None else str(chapter).strip()
    idx = int(_ch) if _ch.isdigit() else 1  # 注意：chapter=0 不能被当成「没传」而回退到第 1 章
    if idx < 1 or idx > n:
        raise ApiError("chapter_not_found", "没有第 %s 章（全书共 %d 章）" % (chapter, n), 404)
    ch = chapters[idx - 1]
    text = ch["text"]
    clipped = False
    if len(text) > 120000:
        text = text[:120000]
        clipped = True
    return {"ok": True, "book_id": book_id, "chapter": {"index": idx, "title": ch["title"], "chars": len(ch["text"]),
                                                         "text": text, "clipped": clipped},
            "chapters_count": n,
            "chapters": [{"index": i + 1, "title": c["title"], "chars": len(c["text"])} for i, c in enumerate(chapters)]}


# ================================================================ 正文批注

def _ann_title(book):
    return book.get("parsed_title") or book.get("title") or "未命名书籍"


def list_annotations(core, book_id):
    book = _get_book(core, book_id)
    return {"ok": True, "annotations": book.get("annotations") or []}


def add_annotation(core, book_id, payload):
    """给读后稿正文里选中的文字加一条批注（存在 books.json 的 annotations 里，随书保留）。"""
    b = payload if isinstance(payload, dict) else {}
    book = _get_book(core, book_id)
    if book.get("status") not in ("draft", "confirmed"):
        raise ApiError("not_ready", "这本书还没有可批注的读后稿（读完待审阅或已入库后才能加批注）", 409)
    quote = str(b.get("quote") or "").strip()
    note = str(b.get("note") or "").strip()
    if not quote:
        raise ApiError("annotation_quote_required", "请先在正文里选中要批注的文字", 400)
    if not note:
        raise ApiError("annotation_note_required", "批注内容不能为空", 400)
    if len(quote) > ANNOTATION_QUOTE_MAX:
        raise ApiError("annotation_quote_too_long", "选中的文字过长（最多 %d 字），请缩短后再批注" % ANNOTATION_QUOTE_MAX, 400)
    if len(note) > ANNOTATION_NOTE_MAX:
        raise ApiError("annotation_note_too_long", "批注内容过长（最多 %d 字）" % ANNOTATION_NOTE_MAX, 400)
    anns = list(book.get("annotations") or [])
    if len(anns) >= ANNOTATION_MAX:
        raise ApiError("annotation_limit", "这本书的批注已达上限（%d 条）" % ANNOTATION_MAX, 400)
    section = str(b.get("section") or "").strip()[:40]
    if section not in set(SECTION_ORDER) | {"related"}:
        section = ""
    try:
        occurrence = max(0, min(200, int(b.get("occurrence") or 0)))
    except (TypeError, ValueError):
        occurrence = 0
    now = now_iso()
    ann = {"id": "an_%s_%s" % (datetime.now().strftime("%Y%m%d%H%M%S"), os.urandom(3).hex()),
           "quote": quote, "note": note, "section": section, "occurrence": occurrence,
           "created_at": now, "updated_at": now}
    anns.append(ann)
    _update_book(core, book_id, annotations=anns)
    core.log("reader_annotate", "阅读室：给《%s》添加批注" % _ann_title(book),
             {"book_id": book_id, "ann_id": ann["id"], "chars": len(note)})
    return {"ok": True, "annotation": ann, "annotations": anns}


def update_annotation(core, book_id, ann_id, payload):
    b = payload if isinstance(payload, dict) else {}
    book = _get_book(core, book_id)
    anns = [dict(a) for a in (book.get("annotations") or [])]
    aid = str(ann_id or "").strip()
    target = None
    for a in anns:
        if a.get("id") == aid:
            target = a
            break
    if target is None:
        raise ApiError("annotation_not_found", "这条批注不存在（可能已被删除）", 404)
    if "note" in b:
        note = str(b.get("note") or "").strip()
        if not note:
            raise ApiError("annotation_note_required", "批注内容不能为空", 400)
        if len(note) > ANNOTATION_NOTE_MAX:
            raise ApiError("annotation_note_too_long", "批注内容过长（最多 %d 字）" % ANNOTATION_NOTE_MAX, 400)
        target["note"] = note
    target["updated_at"] = now_iso()
    _update_book(core, book_id, annotations=anns)
    core.log("reader_annotate", "阅读室：修改《%s》的批注" % _ann_title(book), {"book_id": book_id, "ann_id": aid})
    return {"ok": True, "annotation": target, "annotations": anns}


def delete_annotation(core, book_id, ann_id):
    book = _get_book(core, book_id)
    anns = list(book.get("annotations") or [])
    aid = str(ann_id or "").strip()
    left = [a for a in anns if a.get("id") != aid]
    if len(left) == len(anns):
        raise ApiError("annotation_not_found", "这条批注不存在（可能已被删除）", 404)
    _update_book(core, book_id, annotations=left)
    core.log("reader_annotate", "阅读室：删除《%s》的批注" % _ann_title(book), {"book_id": book_id, "ann_id": aid})
    return {"ok": True, "annotations": left}


# ================================================================ 确认入库

def _safe_filename(name):
    s = os.path.basename(str(name or "原书").replace("\\", "/"))
    s = re.sub(r"[<>:\"/\\|?*\x00-\x1f]", "_", s).strip().strip(".")
    return (s or "原书")[:120]


def confirm_book(core, book_id, payload=None):
    if skills_svc.is_disabled(core, "reader"):
        raise ApiError("skill_disabled", "技能「阅读室」已停用，请到技能中心启用", 409)
    b = payload if isinstance(payload, dict) else {}
    book = _get_book(core, book_id)
    if book.get("status") == "confirmed":
        raise ApiError("already_confirmed", "这本书已经入库了（条目 %s），不用重复确认" % (book.get("item_id") or ""), 409)
    if book.get("status") != "draft":
        raise ApiError("not_draft", "只有「待审阅」的草稿才能确认入库（当前：%s）" % STATUS_LABEL.get(book.get("status"), ""), 409)
    md = str(book.get("draft_md") or "").strip()
    if not md:
        raise ApiError("draft_empty", "草稿是空的，没法入库", 409)
    reg = core._registry()
    lib_id = str(b.get("library_id") or book.get("library_id") or reg.get("current_library_id") or "").strip()
    if not any(e.get("library_id") == lib_id for e in reg.get("libraries", [])):
        raise ApiError("library_not_found", "知识库不存在", 404)
    title = str(b.get("title") or book.get("title_suggestion") or ("《%s》读后笔记" % (book.get("parsed_title") or book.get("title") or "未命名"))).strip()[:120]
    if not title:
        raise ApiError("title_required", "标题必填", 400)
    category = str(b.get("category") or DEFAULT_CATEGORY).strip()[:60] or DEFAULT_CATEGORY
    topic = str(b.get("topic") or DEFAULT_TOPIC).strip()[:40] or DEFAULT_TOPIC
    tags = []
    raw_tags = b.get("tags")
    if isinstance(raw_tags, str):
        raw_tags = re.split(r"[,，;；、\s]+", raw_tags)  # 顿号也要拆：确认弹窗默认用「、」拼接标签
    if isinstance(raw_tags, (list, tuple)):
        tags = [str(x).strip()[:24] for x in raw_tags if str(x).strip()]
    if not tags:
        tags = list(DEFAULT_TAGS)
        bt = book.get("parsed_title") or book.get("title")
        if bt:
            tags.append(_clip(bt, 24))
        if book.get("parsed_author"):
            tags.append(_clip(book.get("parsed_author"), 24))
        for th in (book.get("themes") or [])[:3]:
            if str(th).strip():
                tags.append(_clip(str(th), 24))
    tags = list(dict.fromkeys(tags))[:10]
    shelf = _clip(str(b.get("shelf") or book.get("shelf") or "").strip() or ((book.get("themes") or [""])[0] or DEFAULT_TOPIC), 24)
    make_card = _as_bool(b.get("make_card"), True)
    want_pdf = _as_bool(b.get("pdf"), True)
    ddir = _draft_dir(core, book_id)
    extras = {}
    src = _source_file(core, book_id)
    if src and os.path.isfile(src):
        # 放 附件/ 顶层（附件区只列顶层文件）：原书-xxx.pdf / 原书全文.txt / 阅读卡.html|pdf
        with open(src, "rb") as f:
            extras["附件/原书-" + _safe_filename(book.get("filename"))] = f.read()
    parsed = read_json(os.path.join(ddir, "parsed.json"), None) or {}
    chapters = parsed.get("chapters") or []
    if chapters:
        lines = ["# 《%s》原文（解析清洗版）" % (parsed.get("title") or book.get("title") or "")]
        if parsed.get("author"):
            lines.append("作者：%s" % parsed.get("author"))
        for i, ch in enumerate(chapters, 1):
            lines.append("\n## 第 %d 章 %s\n\n%s" % (i, ch.get("title") or "", ch.get("text") or ""))
        extras["附件/原书全文.txt"] = ("\n".join(lines) + "\n").encode("utf-8")
    card_html = os.path.join(ddir, "card.html")
    card_pdf = os.path.join(ddir, "card.pdf")
    pdf_note, has_pdf = "", False
    if make_card and os.path.isfile(card_html):
        with open(card_html, "rb") as f:
            extras["附件/阅读卡.html"] = f.read()
        if want_pdf:
            try:
                if os.path.isfile(card_pdf) and os.path.getsize(card_pdf) > 1000:
                    ok, reason = True, ""
                else:
                    ok, reason = xa._html_to_pdf(card_html, card_pdf)
                if ok and os.path.isfile(card_pdf):
                    with open(card_pdf, "rb") as f:
                        extras["附件/阅读卡.pdf"] = f.read()
                    has_pdf = True
                else:
                    pdf_note = "未附 PDF：%s" % (reason or "打印失败")
            except Exception as e:  # noqa: BLE001
                pdf_note = "未附 PDF：%s" % str(e)[:80]
    record = {
        "schema": "guixu.reader-record@1.0.0", "book_id": book_id, "source": {
            "filename": book.get("filename"), "format": book.get("format") or parsed.get("format"),
            "size": book.get("size"), "sha256": book.get("sha256"), "pages": book.get("pages") or parsed.get("pages") or 0,
            "ocr": bool(book.get("ocr")), "chars": book.get("chars") or parsed.get("chars") or 0,
            "chapters": len(chapters), "parsed_title": parsed.get("title") or "", "parsed_author": parsed.get("author") or "",
            "warnings": book.get("warnings") or [],
        },
        "reading": {"depth": book.get("depth"), "depth_label": DEPTHS.get(book.get("depth"), ""),
                    "engine": book.get("engine") or {}, "engine_requested": book.get("engine_requested"),
                    "allow_cloud": bool(book.get("allow_cloud", True)), "purpose": book.get("purpose") or "",
                    "questions": book.get("questions") or [], "chapters_focus": book.get("chapters") or "",
                    "profile_used": book.get("profile_used") or "", "stats": book.get("stats") or {},
                    "quote_check": book.get("quote_check") or {}, "ledger": book.get("ledger") or "",
                    "created_at": book.get("created_at"), "draft_at": book.get("draft_at")},
        "card": {"html": bool(make_card and os.path.isfile(card_html)), "pdf": has_pdf, "pdf_note": pdf_note},
        "confirmed_at": now_iso(),
    }
    extras["扩展/阅读记录.json"] = (json.dumps(record, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    src_label = "阅读室 · 《%s》%s" % (_clip(book.get("parsed_title") or book.get("title") or "", 40),
                                      (" · " + book.get("filename")) if book.get("filename") else "")
    item = core.create_item(lib_id, title, md, category=category, topic=topic, tags=tags,
                            source={"kind": "file", "label": _clip(src_label, 110), "author": (book.get("parsed_author") or "")[:60]},
                            extras=extras)
    item_id = item.get("id") or item.get("item_id")
    try:
        cover_ok = _ensure_cover_file(core, book_id)
    except Exception:  # noqa: BLE001
        cover_ok = False
    _update_book(core, book_id, status="confirmed", confirmed_at=now_iso(), item_id=item_id, item_title=item.get("title"),
                 item_library_id=lib_id, item_category=category, item_topic=topic, item_tags=tags, shelf=shelf,
                 has_card=bool(make_card and os.path.isfile(card_html)), has_card_pdf=has_pdf, card_pdf_note=pdf_note,
                 has_cover=bool(cover_ok))
    core.log("reader_confirm", "阅读室：读后文档入库《%s》（条目 %s，分类 %s）" % (title[:40], item_id, category),
             {"book_id": book_id, "item_id": item_id, "library_id": lib_id, "category": category,
              "attachments": sorted(extras.keys())})
    return {"ok": True, "item_id": item_id, "item_title": item.get("title"), "item": item, "library_id": lib_id,
            "category": category, "topic": topic, "tags": tags, "shelf": shelf, "has_card_pdf": has_pdf,
            "card_pdf_note": pdf_note, "book": _view(_get_book(core, book_id), full=True)}


# ================================================================ 列表 / 书架 / 角标

def list_books(core, status_filter=None):
    _heal_stale(core)
    with _REG_LOCK:
        books = list(_load_reg(core)["books"])
    counts = {"total": len(books), "review": 0}
    for k in STATUS_LABEL:
        counts[k] = 0
    for b in books:
        s = b.get("status")
        if s in counts:
            counts[s] += 1
    counts["review"] = counts.get("draft", 0)
    sf = str(status_filter or "").strip().lower()
    if sf:
        books = [b for b in books if b.get("status") == sf]
    books.sort(key=lambda x: x.get("updated_at") or "", reverse=True)
    return {"ok": True, "books": [_view(b) for b in books], "counts": counts,
            "status_label": STATUS_LABEL, "depths": DEPTHS}


def badge_counts(core):
    try:
        _heal_stale(core)
        with _REG_LOCK:
            books = _load_reg(core)["books"]
        return {"review": sum(1 for b in books if b.get("status") == "draft"),
                "reading": sum(1 for b in books if b.get("status") == "reading")}
    except Exception:  # noqa: BLE001
        return {"review": 0, "reading": 0}


def shelf(core):
    """主题书架：已入库的书按主题词（shelf，可手动改）分组。"""
    with _REG_LOCK:
        books = [b for b in _load_reg(core)["books"] if b.get("status") == "confirmed"]
    # 旧数据 / 升级前入库的书没有 has_cover：首次打开书架时补生成一次封面（失败不阻断书架）
    for b in books:
        if b.get("has_cover") is None and b.get("id"):
            try:
                ok = _ensure_cover_file(core, b["id"])
            except Exception:  # noqa: BLE001
                ok = False
            b["has_cover"] = bool(ok)
            try:
                _update_book(core, b["id"], has_cover=bool(ok))
            except Exception:  # noqa: BLE001
                pass
    groups = {}
    for b in books:
        name = (b.get("shelf") or "").strip() or ((b.get("themes") or [""])[0] or DEFAULT_TOPIC)
        groups.setdefault(name, []).append(b)
    shelves = []
    for name, items in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        items.sort(key=lambda x: x.get("confirmed_at") or x.get("updated_at") or "", reverse=True)
        shelves.append({"name": name, "count": len(items), "books": [_view(x) for x in items]})
    return {"ok": True, "shelves": shelves, "total": len(books)}


# ================================================================ 跨书对照（V3）

def compare_books(core, payload=None):
    if skills_svc.is_disabled(core, "reader"):
        raise ApiError("skill_disabled", "技能「阅读室」已停用，请到技能中心启用", 409)
    b = payload if isinstance(payload, dict) else {}
    item_ids = core._norm_ids(b.get("item_ids")) if b.get("item_ids") is not None else []
    if len(item_ids) < 2:
        raise ApiError("bad_request", "请选择 2–4 篇读后笔记做跨书对照", 400)
    if len(item_ids) > MAX_COMPARE:
        raise ApiError("bad_request", "一次最多对照 %d 本书" % MAX_COMPARE, 400)
    items, lib_id = [], ""
    for iid in item_ids:
        try:
            it = core.get_item(iid)
        except Exception:  # noqa: BLE001
            raise ApiError("item_not_found", "找不到条目 %s" % iid, 404) from None
        body = str(it.get("body") or "").strip()
        if len(body) < 100:
            raise ApiError("bad_request", "《%s》正文太短，不像读后笔记" % _clip(it.get("title") or iid, 30), 400)
        lib_id = lib_id or it.get("library_id") or ""
        items.append({"item_id": iid, "title": it.get("title") or iid, "body": body})
    allow_cloud = _as_bool(b.get("allow_cloud"), True)
    engine_req = str(b.get("engine") or "auto").strip().lower()
    engine_kind, av = resolve_engine(core, lib_id or core.current_library(), engine_req, allow_cloud)
    question = _clip(str(b.get("question") or "").strip(), 300)
    profile = get_profile(core)["profile"]
    per = 6000 if engine_kind == "cloud" else 2600
    books_txt = "\n\n".join("【读书笔记 %d】%s\n%s" % (i, it["title"], _clip(it["body"], per)) for i, it in enumerate(items, 1))
    q_txt = ("【这次对照想解决的问题】" + question) if question else ""
    user = _fill(_COMPARE_USER, profile=profile, question=q_txt, books=books_txt)
    if engine_kind == "local":
        user = _clip(user, 5400)
    mc = _effective_chat_cfg(core, engine_kind)
    lcf = _effective_chat_cfg(core, "local")
    t0 = time.time()
    fallback_from = ""
    usage = engine_kind
    try:
        if engine_kind == "cloud":
            try:
                md = _chat_cloud(mc["ai_cfg"], _COMPARE_SYS, user, max_tokens=2600, json_mode=False)
            except Exception as e:  # noqa: BLE001
                if engine_req == "auto" and av.get("local_ready"):
                    fallback_from = "cloud"
                    usage = "local"
                    md = _chat_local(lcf["vc"], _COMPARE_SYS, _clip(user, 5400), max_tokens=1400)
                else:
                    raise RuntimeError(str(e)) from None
        else:
            md = _chat_local(mc["vc"], _COMPARE_SYS, _clip(user, 5400), max_tokens=1400)
    except Exception as e:  # noqa: BLE001
        raise ApiError("reader_compare_failed", "跨书对照失败：" + str(e)[:200], 502) from None
    md = str(md or "").strip()
    if md.startswith("```"):
        md = re.sub(r"^```[a-zA-Z]*\n?", "", md)
        md = re.sub(r"\n?```$", "", md).strip()
    elapsed = int(round((time.time() - t0) * 1000))
    led = ""
    if usage == "cloud":
        led = _ledger(core, {"status": "ok", "channel": "reader_compare", "library_id": lib_id, "item_ids": item_ids,
                             "provider": mc["provider"], "model": mc["model"],
                             "base_url_host": urlsplit(mc["ai_cfg"].get("base_url") or "").hostname or "",
                             "chars_sent": len(user), "elapsed_ms": elapsed, "response_chars": len(md)})
    used_cfg = mc if usage == "cloud" else lcf
    label = used_cfg["label"] or ""
    eng = {"kind": usage, "label": label, "provider": (mc["provider"] if usage == "cloud" else "ollama"),
           "model": used_cfg["model"], "fallback_from": fallback_from}
    core.log("reader_compare", "阅读室：跨书对照 %d 本（%s）" % (len(items), label),
             {"item_ids": item_ids, "engine": usage, "elapsed_ms": elapsed})
    return {"ok": True, "markdown": md, "books": [{"item_id": x["item_id"], "title": x["title"]} for x in items],
            "engine": eng, "elapsed_ms": elapsed, "at": now_iso(), "ledger": led,
            "notice": "对照 %d 本书 · 引擎 %s%s" % (len(items), label, "（云端失败已回退本地）" if fallback_from else "")}


# ================================================================ 图文读书卡（V3：自包含 HTML + 可选 PDF）

def _md_inline(s):
    s = _hesc(str(s or ""))
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    s = re.sub(r"\[第(\d+)章\]", r'<span class="cite">第\1章</span>', s)
    return s


def _md_body(md):
    """极简 Markdown → HTML（段落 / 无序有序列表 / 引用 / 小标题 / 粗体 / 行内代码）。"""
    lines = str(md or "").replace("\r\n", "\n").split("\n")
    out, i = [], 0
    n = len(lines)
    while i < n:
        ln = lines[i]
        s = ln.strip()
        if not s:
            i += 1
            continue
        if s.startswith("###") or s.startswith("####"):
            out.append("<h4>%s</h4>" % _md_inline(s.lstrip("#").strip()))
            i += 1
            continue
        if s.startswith("> "):
            buf = []
            while i < n and lines[i].strip().startswith(">"):
                buf.append(_md_inline(lines[i].strip().lstrip(">").strip()))
                i += 1
            out.append("<blockquote>%s</blockquote>" % "<br>".join(buf))
            continue
        if re.match(r"^[-*•]\s+", s):
            items = []
            while i < n and re.match(r"^\s*[-*•]\s+", lines[i]):
                items.append("<li>%s</li>" % _md_inline(re.sub(r"^\s*[-*•]\s+", "", lines[i]).strip()))
                i += 1
            out.append("<ul>%s</ul>" % "".join(items))
            continue
        if re.match(r"^\d+[.、)]\s+", s):
            items = []
            while i < n and re.match(r"^\s*\d+[.、)]\s+", lines[i]):
                items.append("<li>%s</li>" % _md_inline(re.sub(r"^\s*\d+[.、)]\s+", "", lines[i]).strip()))
                i += 1
            out.append("<ol>%s</ol>" % "".join(items))
            continue
        buf = []
        while i < n and lines[i].strip() and not re.match(r"^\s*(?:[-*•]\s+|\d+[.、)]\s+|>\s|#{3,4}\s)", lines[i]):
            buf.append(_md_inline(lines[i].strip()))
            i += 1
        out.append("<p>%s</p>" % "<br>".join(buf))
    return "\n".join(out)


def _write_card_html(core, book_id, sections, skel, book, parsed, state):
    """把读后文档写成一张自包含的 HTML 读书卡（内联样式、无脚本、可打印）。失败返回空字符串。"""
    try:
        ddir = _draft_dir(core, book_id)
        title = parsed.get("title") or book.get("title") or "未命名"
        author = parsed.get("author") or ""
        secs = sections or {}
        depth_label = DEPTHS.get(state.get("depth"), state.get("depth") or "")
        engine_label = _used_engine_meta(state, {}).get("label") or ("云端 DeepSeek" if state.get("usage_engine") == "cloud" else "本机模型")
        date_s = datetime.now().strftime("%Y-%m-%d")
        chips = ["《%s》读后笔记" % title]
        if author:
            chips.append(author)
        chips += ["%s精读" % depth_label, "%d 字" % (book.get("chars") or parsed.get("chars") or 0),
                  "%d 章" % (len(parsed.get("chapters") or [])), engine_label, date_s]
        purpose = str(book.get("purpose") or "").strip()
        qs = book.get("questions") or []
        meta_html = ""
        if purpose:
            meta_html += '<div class="meta-row"><span class="meta-k">阅读目的</span><span class="meta-v">%s</span></div>' % _hesc(purpose)
        if qs:
            meta_html += '<div class="meta-row"><span class="meta-k">读前问题</span><span class="meta-v">%s</span></div>' % _hesc("；".join(qs))
        sec_html = []
        for key, stitle in SECTIONS:
            body = str(secs.get(key) or "").strip()
            if not body:
                continue
            cls = "sec sec-" + key
            if key == "tldr":
                sec_html.append('<section class="%s"><div class="tldr-label">一句话读懂</div><div class="tldr">%s</div></section>' % (cls, _md_inline(body)))
            else:
                sec_html.append('<section class="%s"><h2>%s</h2>%s</section>' % (cls, _hesc(stitle), _md_body(body)))
        rel = str(secs.get("related") or "").strip()
        if rel:
            sec_html.append('<section class="sec sec-related"><h2>相关条目</h2>%s</section>' % _md_body(rel))
        html_doc = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>《%s》读后笔记 · 归墟阅读室</title>
<style>
:root{--paper:#f6f1e7;--ink:#1f2a24;--muted:#6b6257;--accent:#2f5d50;--gold:#b45309;--line:#e3dac8;--card:#fffdf8}
*{box-sizing:border-box}
body{margin:0;background:var(--paper);color:var(--ink);font-family:"Noto Serif SC","Source Han Serif SC","Songti SC","SimSun",Georgia,serif;line-height:1.85;font-size:15px}
.page{max-width:820px;margin:0 auto;padding:34px 28px 40px}
.cover{background:var(--accent);color:#f7f3ea;border-radius:14px;padding:30px 30px 24px;margin-bottom:22px}
.kicker{font-size:12px;letter-spacing:.22em;opacity:.82;font-family:system-ui,"Microsoft YaHei",sans-serif}
.cover h1{margin:10px 0 6px;font-size:30px;line-height:1.3;font-weight:600}
.cover .author{font-size:15px;opacity:.9}
.chips{margin-top:14px;display:flex;flex-wrap:wrap;gap:6px}
.chips span{font-size:12px;padding:3px 9px;border-radius:999px;background:rgba(255,255,255,.14);border:1px solid rgba(255,255,255,.25);font-family:system-ui,"Microsoft YaHei",sans-serif}
.meta-box{margin-top:14px;padding-top:12px;border-top:1px solid rgba(255,255,255,.22);font-family:system-ui,"Microsoft YaHei",sans-serif;font-size:13px}
.meta-row{display:flex;gap:10px;margin-top:4px}
.meta-k{flex:none;opacity:.75;min-width:60px}
.sec{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:20px 24px;margin-bottom:14px;page-break-inside:avoid}
.sec h2{margin:0 0 10px;font-size:18px;color:var(--accent);font-weight:600;letter-spacing:.02em}
.sec h4{margin:14px 0 6px;font-size:15px}
.sec p{margin:8px 0}
.sec ul,.sec ol{margin:8px 0;padding-left:22px}
.sec li{margin:5px 0}
.sec blockquote{margin:10px 0;padding:8px 14px;border-left:3px solid var(--gold);background:#faf4e6;color:#5c4a2f;border-radius:0 8px 8px 0}
.sec code{font-family:Consolas,monospace;font-size:13px;background:#f1ece0;padding:1px 5px;border-radius:4px}
.cite{font-family:system-ui,"Microsoft YaHei",sans-serif;font-size:12px;color:var(--accent);background:#e7f0eb;border-radius:999px;padding:1px 7px;white-space:nowrap}
.sec-tldr{background:#fbf7ec;border-color:#e8d9b8}
.tldr-label{font-family:system-ui,"Microsoft YaHei",sans-serif;font-size:12px;letter-spacing:.2em;color:var(--gold);margin-bottom:6px}
.tldr{font-size:20px;line-height:1.6;font-weight:600}
.sec-related{background:transparent;border-style:dashed}
footer{margin-top:20px;color:var(--muted);font-size:12px;text-align:center;font-family:system-ui,"Microsoft YaHei",sans-serif}
@media print{body{background:#fff}.page{max-width:none;padding:0}.cover{-webkit-print-color-adjust:exact;print-color-adjust:exact}.sec{border-color:#ddd}}
</style></head>
<body><main class="page">
<header class="cover"><div class="kicker">GUIXU · 阅读室 · 读后笔记</div><h1>《%s》</h1>%s<div class="chips">%s</div>%s</header>
%s
<footer>由归墟 · 阅读室生成 · 仅供个人学习笔记使用 · %s</footer>
</main></body></html>
""" % (_hesc(title), _hesc(title), ('<div class="author">%s</div>' % _hesc(author)) if author else "",
       "".join("<span>%s</span>" % _hesc(c) for c in chips), ('<div class="meta-box">%s</div>' % meta_html) if meta_html else "",
       "\n".join(sec_html), date_s)
        path = os.path.join(ddir, "card.html")
        write_text_atomic(path, html_doc)
        return path
    except Exception:  # noqa: BLE001
        return ""
