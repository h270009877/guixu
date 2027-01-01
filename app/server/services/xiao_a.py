# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟 v0.21.0 · 图文总结（精读）（总结页引擎之二，本地 Ollama 视觉模型；只连本机，不出网）

流程（后台线程跑，前端轮询 GET /api/v1/items/{id}/summary 的 xiao_a.job）：
  1) 清点原料：条目正文 + 正文引用的本地图片（附件/assets/*），最多 12 张，压到最长边 1024 的 JPEG。
  2) 三轮问本地视觉模型（Ollama /api/chat，format=json）：
       文本复盘 → 逐图四维拆解（版式 / 构图 / 光影 / 配色 + 可抄点 + 要点坐标）
       → 横向归纳（不变量 / 变量 / 规则卡 / 提示词 / 验收清单 / 避坑 / 场景）
  3) 本地排版落盘（不联网）：
       - 标注图（红点白字序号 + 底部图例）→ 附件/assets/xiao-a/annotated-NN.png + 附件/XIAO-A-标注图-NN.png
       - 自包含图文笔记 → 附件/XIAO-A-图文笔记.html（图片内嵌 data URI、无脚本）
       - PDF（本机 Chrome / Edge 无头打印；找不到就跳过）→ 附件/XIAO-A-图文笔记.pdf
       - 源包 → 附件/XIAO-A-源包.zip（图文笔记 + 标注图 + 原图 + 提示词 + 结果 JSON）
       - 总结页 → 总结.md（图文 Markdown）+ 扩展/总结记录.json（structured 含 xiao_a 块）+ 清单.json summary 登记
  4) 状态 draft（待确认）；确认 / 撤回 / 勾选 / 移除沿用 summary_action；「移除」会一并清理 XIAO-A 产物。
"""
import os
import re
import io
import json
import time
import secrets
import shutil
import base64
import zipfile
import tempfile
import threading
import subprocess
import traceback
from datetime import datetime
from urllib.parse import quote, urlsplit

import httpx
from PIL import Image, ImageDraw, ImageFont

from core import ApiError, content_hash, now_iso, read_json, write_json_atomic, write_text_atomic
from services import item_ops

ENGINE_NAME = "图文总结（精读 · 本地视觉模型 Ollama）"
ENGINE_STEM = "xiao-a-1.0"
PROMPT_ID = "xiao_a.guxu.v1"
PROMPT_VERSION = "1.2.0"
TEMPLATE_ID = "xiao-a"
TEMPLATE_VERSION = "2.0.0"

MAX_IMAGES = 12
MAX_IMG_SIDE = 1024
CLIP_BODY = 6000
MEDIA_SUBDIR = "assets/xiao-a"          # 相对 条目/附件/
TOP_PREFIX = "XIAO-A-"                  # 附件/ 顶层产物前缀（附件区会列出）
IMG_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".avif")
HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
HEX_ALL_RE = re.compile(r"#[0-9a-fA-F]{6}")

_jobs = {}                              # item_id -> job dict（内存，最新状态）
_active = {}                            # item_id -> 当前 worker 的 {"token", "job_id", "cancel"}；与 _jobs 同锁
_jobs_lock = threading.Lock()


class _StaleJob(BaseException):
    """本次后台任务的 run token 已撤销（移除/被新任务替代）；用于立即放弃旧 worker。"""


CHROME_CANDIDATES = (
    r"C:/Program Files/Google/Chrome/Application/chrome.exe",
    r"C:/Program Files (x86)/Google/Chrome/Application/chrome.exe",
    r"C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
    r"C:/Program Files/Microsoft/Edge/Application/msedge.exe",
    r"C:/Users/Administrator/AppData/Local/Google/Chrome/Application/chrome.exe",
    r"D:/绿色软件/【三简】三简版chrome谷歌浏览器/【三简】三简版Chrome/【三简】三简版Chrome/chrome.exe",
)

PROMPT_TEXT = """你是「图文总结（精读）」的文本分析员，也是一名会写编辑稿的资深电商视觉设计师。下面是一篇被收进个人知识库的图文帖（标题：{title}；分类：{category}）。
请读懂原文，只输出一个 JSON 对象（不要解释、不要 markdown 围栏），字段如下：
{{"one_liner":"不超过40字的一句话结论：这篇文章最值得记住的是什么（要具体，不要「分享了设计过程」这类空话）",
 "overview":"120到180字的复盘：原文讲了什么、作者原来的做法是什么、新做法是什么、结果如何",
 "source_review":{{"old_flow":"作者原来的做法或痛点（原文没提就写空串）","new_flow":"作者给出的新做法（120字以内）","key_insight":"全篇最反常识 / 最值得记住的一句（40字以内）"}},
 "viewpoints":["核心观点，4到6条，每条40字以内：说清「哪一点 + 为什么重要」，不要复述标题"],
 "concepts":[{{"term":"术语","definition":"40字以内的解释"}}],
 "conclusions":["重要结论，3到5条，每条40字以内，尽量带数字或方向"],
 "actions":["原文给出的可执行做法 / 步骤，3到6条，每条30字以内，动词开头"],
 "pitfalls":["容易踩的坑或容易被夸大的地方，2到4条，每条写成「问题一句话——解法：具体做法」"]}}
原文如下：
{text}"""

PROMPT_IMAGE = """你是电商视觉设计分析师，正在按「图文四维拆解」看一组海报里的第 {no}/{total} 张（整组标题：{title}）。
请仔细观察这张图，只输出一个 JSON 对象（不要解释、不要 markdown 围栏），字段如下：
{{"caption":"这张图是什么品类 / 画面内容，30字以内，要写出画面里真实看到的主体与文字",
 "layout":"版式：产品、文字、装饰怎么分区排布，文字栏占画面比例大约多少，60字以内，尽量给百分比或方向",
 "composition":"构图：主体在画面里的位置、视角、占比，50字以内",
 "light":"光影：主光方向、明暗对比、轮廓光 / 倒影、质感，50字以内",
 "color":"配色：主色、辅助色、对比关系与大致占比，50字以内",
 "palette":["从图上读到的主色色值，3到5个，#RRGGBB 六位十六进制，不要写文字"],
 "copy_levels":["图上文字的信息层级，按从主到次列出，如：主标题「…」"],
 "steal_points":["可抄点：对电商海报有复用价值的做法，2到3条，每条40字以内，写成能直接照做的话"],
 "points":[{{"no":1,"x":50,"y":30,"label":"要点名（10字以内）","desc":"30字以内说明"}}]}}
其中 points 给 3 到 6 个「值得在图上标出来讲的要点」，x、y 是该要点在图上中心位置的百分比坐标（0到100的整数，x 从左到右，y 从上到下）。"""

PROMPT_SYNTH = """你是「图文总结（精读）」的归纳员，也是一名资深电商视觉设计主编。下面是同一组图文帖的文本分析与逐图拆解结果（JSON）。
请横向对比后只输出一个 JSON 对象（不要解释、不要 markdown 围栏），字段如下：
{{"invariants":["多张图保持不变的做法（不变量），5到8条，每条写成「维度 + 具体做法」，40字以内"],
 "variables":["每张图之间变化的做法（变量），3到5条，每条写成「旋钮名：可选做法」，40字以内"],
 "rule_card":{{"name":"给这套风格起的名字（12字以内）","fields":[{{"k":"字段名","v":"取值"}}]}},
 "prompts":[{{"name":"提示词名称","text":"可直接复制给 AI 作图工具的中文提示词"}}],
 "checklist":["出图后逐条验收的清单，8到10条，每条40字以内，写清「检查什么 + 合格标准」，可判断对错"],
 "scenarios":[{{"title":"应用场景名","how":"40字以内说明怎么用"}}],
 "pitfalls":["这套方法使用时要注意的坑，3到5条，每条写成「问题一句话——解法：具体做法」"]}}
要求：
- rule_card.fields 给 8 到 12 个字段（风格名 / 适用品类 / 画幅 / 版式 / 构图 / 光影 / 配色 / 字体 / 固定组件 / 变量槽位 / 禁忌），每条取值是一句可检查的话（带数字或方向），不要形容词；
- prompts 必须给 3 条：① 拆解提示词（发给能看图的多模态 AI，让它按四维拆解并画线框）；② 沉淀提示词（把结果压成一页规则卡）；③ 出图提示词（含版式 / 主体 / 光影 / 配色 / 文案 / 负面词，180字以内）；
- scenarios 给 2 到 4 条，优先落在家电、3C 电商视觉场景（如冰箱 / 洗衣机 / 手机 / 小家电的新品海报、大促主图）；
- pitfalls 每条都要有「——解法：」；
- 所有条目都要具体、可执行，禁止写「3到6条」这类数量占位符。
参考数据：
{brief}"""

PROMPT_POINTS = """这是刚才那张图。上一轮没有给出要点标注，请只补这一项，只输出一个 JSON 对象：
{{"points":[{{"no":1,"x":50,"y":30,"label":"要点名（10字以内）","desc":"30字以内说明"}}]}}
要求：必须给 3 到 6 个要点；x、y 是该要点在图上的百分比坐标（0到100的整数，x 从左到右，y 从上到下）；挑图上真实看得到、值得指出来讲的细节（主标题、产品主体、光效、配色块、装饰元素等），不要编不存在的东西。"""

PROMPT_JSON_FIX = """你是 JSON 修理工。下面这段本应是严格合法的 JSON（是上一轮归纳的结果），但结构上可能有毛病：缺了右括号、少了逗号、多了逗号或引号没配对。
请只做结构修复：补上缺失的括号与逗号、去掉多余逗号，**不要改字段名、不要删减或改写内容、不要新增内容**。
必须保证：顶层对象只包含这 7 个字段——invariants、variables、rule_card（只需 name 与 fields）、prompts、checklist、scenarios、pitfalls；如果发现后面的字段被错套进了 rule_card 或某个数组里，要挪回顶层。
只输出修复后的完整 JSON 本身（以 {{ 开头、以 }} 结尾），不要解释，不要 Markdown 代码块。如果实在无法修复，输出 {{}}。

待修复内容：
{raw}"""


PROMPT_SYNTH_TOPUP = """你是「图文总结（精读）」的归纳员。下面是一次归纳的结果摘要，以及「还缺的字段」列表。
请只针对缺失字段补全，只输出一个 JSON 对象（只包含缺失字段，不要重复已有内容）：
缺失字段：{missing}
字段格式：
- invariants：字符串数组，5到8条，每条「维度 + 具体做法」；
- variables：字符串数组，3到5条，每条「旋钮名：可选做法」；
- prompts：数组，元素为 {{"name":"名称","text":"可直接复制的提示词"}}，至少 3 条（拆解 / 沉淀规则卡 / 出图）；
- checklist：字符串数组，8到10条，每条「检查什么 + 合格标准」；
- scenarios：数组，元素为 {{"title":"场景名","how":"40字以内怎么用"}}，2到4条，落在家电 / 3C 电商视觉；
- pitfalls：字符串数组，3到5条，每条「问题一句话——解法：具体做法」。
已知信息（JSON）：
{brief}"""


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------

def _now_ts():
    return time.time()


def _fmt_min(iso):
    try:
        return datetime.fromisoformat(str(iso)).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return str(iso or "")[:16].replace("T", " ")


def _clip(s, n):
    s = str(s or "").strip()
    return s if len(s) <= n else s[: max(1, n - 1)].rstrip() + "…"


def _str_list(v, limit=8, clip=120):
    if not isinstance(v, list):
        return []
    out = []
    for x in v:
        if isinstance(x, dict):
            x = x.get("text") or x.get("title") or x.get("desc") or ""
        t = _clip(x, clip)
        if t and not re.search(r"\d\s*(?:到|至|-|~)\s*\d\s*条", t):
            out.append(t)
        if len(out) >= limit:
            break
    return out


def _strip_thinking(s):
    """只剥离开头的思考块（模型偶尔把推理过程写在答案前面），不动正文里的尖括号文本（如提示词中的 HTML 标签）。"""
    t = str(s or "")
    t = re.sub(r"^\s*\x3cthink\x3e.*?\x3c/think\x3e\s*", "", t, flags=re.S | re.I)
    t = re.sub(r"^\s*\x3cthink\x3e\s*|\s*\x3c/think\x3e\s*$", "", t, flags=re.I)
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t.strip(), flags=re.I)
    return t.strip()


def _parse_json_loose(s):
    t = _strip_thinking(s)
    if not t:
        return None
    try:
        return json.loads(t)
    except Exception:
        pass
    i, j = t.find("{"), t.rfind("}")
    if i >= 0 and j > i:
        seg = t[i:j + 1]
        try:
            return json.loads(seg)
        except Exception:
            try:
                return json.loads(re.sub(r",\s*([}\]])", r"\1", seg))
            except Exception:
                return None
    return None


def _is_loopback(base_url):
    try:
        h = (urlsplit(base_url).hostname or "").lower()
    except Exception:
        return False
    return h in ("127.0.0.1", "localhost", "::1")


def _font(size):
    for p in ("C:/Windows/Fonts/msyhbd.ttc", "C:/Windows/Fonts/msyh.ttc",
              "C:/Windows/Fonts/arialbd.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
        if os.path.isfile(p):
            try:
                return ImageFont.truetype(p, int(size))
            except Exception:
                pass
    return ImageFont.load_default()


def _fit_text(draw, text, font, max_w):
    t = str(text or "")
    if draw.textlength(t, font=font) <= max_w:
        return t
    while len(t) > 1 and draw.textlength(t + "…", font=font) > max_w:
        t = t[:-1]
    return t + "…"


# ---------------------------------------------------------------------------
# 视觉模型配置 / 连通性
# ---------------------------------------------------------------------------

def _model_entries(data):
    """把 Ollama /api/tags 的返回整理成设置页下拉用的列表（视觉模型排前面）。

    兼容：capabilities 缺失（旧版 Ollama）时无法判断 → 全部当可用，不误标「非视觉」。
    """
    rows = []
    for m in ((data.get("models") if isinstance(data, dict) else None) or []):
        if not isinstance(m, dict) or not m.get("name"):
            continue
        det = m.get("details") if isinstance(m.get("details"), dict) else {}
        caps = m.get("capabilities") if isinstance(m.get("capabilities"), list) else None
        try:
            size = int(m.get("size") or 0)
        except (TypeError, ValueError):
            size = 0
        rows.append({"name": str(m.get("name")), "size": size,
                     "parameter_size": str(det.get("parameter_size") or ""),
                     "family": str(det.get("family") or ""),
                     "vision": (("vision" in caps) if caps is not None else False)})
    if rows and not any(r["vision"] is True for r in rows):
        for r in rows:
            r["vision"] = None
    rows.sort(key=lambda r: (0 if r["vision"] is not False else 1, r["name"].lower()))
    return rows


def vision_status(core, patch=None):
    """Ollama 连通性 + 模型是否存在（设置页「测试连接」、总结页空态提示用）。"""
    cfg = core.get_vision_config()
    if isinstance(patch, dict):
        for k in ("vision_base_url", "vision_model"):
            if isinstance(patch.get(k), str) and patch[k].strip():
                cfg[k] = patch[k].strip()
    out = {"enabled": bool(cfg.get("vision_enabled")), "provider": cfg.get("vision_provider"),
           "base_url": cfg.get("vision_base_url"), "model": cfg.get("vision_model"),
           "timeout": cfg.get("vision_timeout"), "ok": False, "reachable": False, "model_found": False,
           "models": [], "model_list": [], "message": ""}
    base = (cfg.get("vision_base_url") or "").rstrip("/")
    if base and not _is_loopback(base) and not cfg.get("outbound_enabled"):
        # 与 _precheck 同一道出站闸门：非本机地址且总开关关闭时，连通性测试也不许发请求
        out["message"] = "视觉模型地址不是本机，且出站网络请求总开关未开启；请改回本机 Ollama 地址或先开启出站开关"
        return out
    try:
        with httpx.Client(timeout=4.0, trust_env=False) as cli:
            r = cli.get(base + "/api/tags")
        if r.status_code != 200:
            out["message"] = f"Ollama 返回 HTTP {r.status_code}（{base}）"
            return out
        data = r.json()
        rows = _model_entries(data)
        names = [x["name"] for x in rows]
        out["reachable"] = True
        out["models"] = names
        out["model_list"] = rows
        want = str(cfg.get("vision_model") or "")
        out["model_found"] = want in names or (want + ":latest") in names
        if out["model_found"]:
            out["ok"] = True
            out["message"] = f"本地 Ollama 已连接，模型 {want} 可用"
        else:
            out["message"] = ("本地 Ollama 已连接，但没有找到模型 " + want
                              + "（已装：" + ("、".join(names[:8]) or "无") + "）；请先执行 ollama pull " + want)
    except Exception as e:  # noqa: BLE001
        out["message"] = f"连不上本地 Ollama（{base}）：{e}"
    return out


def _chat(cfg, prompt, images=None, num_predict=1600):
    """调本地 Ollama /api/chat（非流式，JSON 输出）。返回模型 content 字符串。测试可 monkeypatch 本函数。"""
    base = str(cfg.get("vision_base_url") or "").rstrip("/")
    model = str(cfg.get("vision_model") or "")
    msg = {"role": "user", "content": prompt}
    if images:
        msg["images"] = list(images)
    payload = {"model": model, "messages": [msg], "stream": False, "format": "json",
               "options": {"temperature": 0.2, "num_ctx": 8192, "num_predict": int(num_predict)}}
    if "qwen3" in model.lower():
        payload["think"] = False
    timeout = float(cfg.get("vision_timeout") or 300)
    try:
        with httpx.Client(timeout=timeout, trust_env=False) as cli:
            r = cli.post(base + "/api/chat", json=payload)
    except Exception as e:  # noqa: BLE001
        raise RuntimeError(f"连不上本地 Ollama（{base}）：{e}")
    if r.status_code != 200:
        raise RuntimeError(f"Ollama 返回 HTTP {r.status_code}：{r.text[:200]}")
    try:
        data = r.json()
    except Exception:
        raise RuntimeError("Ollama 返回的不是 JSON")
    content = ((data.get("message") or {}).get("content") or "").strip()
    if not content:
        raise RuntimeError("模型没有返回内容（可能被 num_ctx 截断或模型不支持图片）")
    return content


def writer_for(core):
    """文字归纳（原文复盘 + 横向归纳）用哪个引擎：auto（有可用文字模型就用）/ local（只用本地视觉模型）。"""
    try:
        vc = core.get_vision_config()
    except Exception:  # noqa: BLE001
        vc = {}
    mode = str(vc.get("vision_writer") or "auto")
    vmodel = vc.get("vision_model") or ""
    local = {"kind": "local", "label": f"本地视觉模型 {vmodel}".strip(), "model": vmodel}
    if mode == "local":
        return local
    try:
        ai = core.get_ai_config()
    except Exception:  # noqa: BLE001
        ai = {}
    ok = (bool(ai.get("ai_enabled")) and bool(ai.get("outbound_enabled")) and bool(ai.get("ai_api_key"))
          and ai.get("ai_provider") in ("deepseek", "openai_compatible")
          and str(ai.get("ai_base_url") or "").startswith(("http://", "https://")))
    if not ok:
        return local
    return {"kind": "cloud", "provider": ai.get("ai_provider"), "model": ai.get("ai_model"),
            "base_url": ai.get("ai_base_url"), "api_key": ai.get("ai_api_key"),
            "label": f"{ai.get('ai_provider')} 文字模型 {ai.get('ai_model')}"}


def _writer_rounds(writer):
    """云端文字模型失败时自动回退本地视觉模型再跑一轮。"""
    out = [writer]
    if isinstance(writer, dict) and writer.get("kind") == "cloud":
        out.append({"kind": "local", "label": "本地视觉模型（回退）", "model": ""})
    return out


def engine_display_name(model, writer_info):
    """总结.md frontmatter 的引擎显示名：云端写作用「视觉 X · 写作 Y」，本地写作沿用 ENGINE_NAME。"""
    wi = writer_info or {}
    if wi.get("kind") == "cloud":
        return f"图文总结（精读 · 视觉 {model} · 写作 {wi.get('label') or '文字模型'}）"
    return ENGINE_NAME


def _chat_cloud(wcfg, prompt, max_tokens=2600):
    """调云端 OpenAI 兼容文字模型（Chat Completions，JSON 输出）。测试可 monkeypatch 本函数。"""
    base = str(wcfg.get("base_url") or "").rstrip("/")
    payload = {"model": wcfg.get("model") or "deepseek-chat",
               "messages": [{"role": "user", "content": prompt}],
               "temperature": 0.3, "max_tokens": int(max_tokens), "stream": False,
               "response_format": {"type": "json_object"}}
    try:
        with httpx.Client(timeout=150.0, trust_env=False) as cli:
            r = cli.post(base + "/chat/completions",
                         headers={"Authorization": "Bearer " + str(wcfg.get("api_key") or ""),
                                  "Content-Type": "application/json"}, json=payload)
    except Exception as e:  # noqa: BLE001
        raise RuntimeError(f"连不上文字模型接口（{base}）：{e}")
    if r.status_code != 200:
        raise RuntimeError(f"文字模型返回 HTTP {r.status_code}：{r.text[:160]}")
    try:
        data = r.json()
    except Exception:
        raise RuntimeError("文字模型返回的不是 JSON")
    ch0 = (data.get("choices") or [{}])[0] or {}
    content = ((ch0.get("message") or {}).get("content") or "").strip()
    if not content:
        raise RuntimeError("文字模型没有返回内容")
    if (ch0.get("finish_reason") or "") == "length":
        raise RuntimeError(f"文字模型输出被截断（达到 max_tokens={int(max_tokens)} 上限），请加大上限或缩短输入")
    return content


def _call_writer(cfg, writer, prompt, num_predict=1600):
    """按 writer 调文字模型（cloud）或本地视觉模型（local）。"""
    if isinstance(writer, dict) and writer.get("kind") == "cloud":
        return _chat_cloud(writer, prompt, max_tokens=max(6000, int(num_predict) + 3000))
    return _chat(cfg, prompt, num_predict=num_predict)


def _repair_json_cloud(wcfg, raw):
    """云端文字模型偶尔写出结构不合法的 JSON（如漏了 rule_card 的右括号）：让它只做结构修复后再解析。
    只在云端 writer 下使用；修复失败返回 None（由上层重试或回退本地）。"""
    try:
        fixed = _chat_cloud(wcfg, PROMPT_JSON_FIX.format(raw=_clip(raw, 12000)), max_tokens=6000)
    except Exception:  # noqa: BLE001
        return None
    d = _parse_json_loose(fixed)
    return d if isinstance(d, dict) and d else None


# ---------------------------------------------------------------------------
# 原料：正文 + 本地图片
# ---------------------------------------------------------------------------

def collect_sources(folder, body):
    """按正文出现顺序收集本地图片（附件/assets/...）；正文没引用图时退而扫 附件/assets/ 顶层。"""
    seen, out = set(), []
    for m in re.finditer(r"!\[[^\]]*\]\((附件/assets/[^)\s]+)\)", body or ""):
        rel = m.group(1).split("#")[0].split("?")[0]
        if rel in seen:
            continue
        ext = os.path.splitext(rel)[1].lower()
        p = os.path.join(folder, *rel.split("/"))
        if ext in IMG_EXTS and os.path.isfile(p):
            seen.add(rel)
            out.append({"no": len(out) + 1, "rel": rel, "path": p})
        if len(out) >= MAX_IMAGES:
            break
    if not out:
        adir = os.path.join(folder, "附件", "assets")
        if os.path.isdir(adir):
            for name in sorted(os.listdir(adir)):
                if name.startswith(".") or name == "xiao-a":
                    continue
                p = os.path.join(adir, name)
                if os.path.isfile(p) and os.path.splitext(name)[1].lower() in IMG_EXTS:
                    out.append({"no": len(out) + 1, "rel": "附件/assets/" + name, "path": p, "fallback": True})
                if len(out) >= MAX_IMAGES:
                    break
    return out


def total_image_refs(folder, body):
    """正文引用的本地图片总数（去重、只算真实存在的图片文件；不受 MAX_IMAGES 上限影响）。"""
    seen = set()
    for m in re.finditer(r"!\[[^\]]*\]\((附件/assets/[^)\s]+)\)", body or ""):
        rel = m.group(1).split("#")[0].split("?")[0]
        if rel in seen:
            continue
        if os.path.splitext(rel)[1].lower() in IMG_EXTS and os.path.isfile(os.path.join(folder, *rel.split("/"))):
            seen.add(rel)
    return len(seen)


def _img_b64(path, max_side=MAX_IMG_SIDE, quality=82):
    """读图 → 压到最长边 max_side 的 JPEG base64（不带 data: 前缀，Ollama 要裸 base64）。"""
    with Image.open(path) as im:
        try:
            im.seek(0)
        except Exception:
            pass
        if im.mode in ("RGBA", "LA", "P"):
            im2 = im.convert("RGBA")
            bg = Image.new("RGB", im2.size, (255, 255, 255))
            bg.paste(im2, mask=im2.split()[-1])
            im2 = bg
        else:
            im2 = im.convert("RGB")
        im2.thumbnail((max_side, max_side), Image.LANCZOS)
        buf = io.BytesIO()
        im2.save(buf, "JPEG", quality=quality)
        return base64.b64encode(buf.getvalue()).decode("ascii")


# ---------------------------------------------------------------------------
# 三轮分析 + 结果归一
# ---------------------------------------------------------------------------

def _norm_text(data):
    if not isinstance(data, dict):
        data = {}
    sr = data.get("source_review") if isinstance(data.get("source_review"), dict) else {}
    concepts = []
    for c in (data.get("concepts") if isinstance(data.get("concepts"), list) else [])[:6]:
        if isinstance(c, dict) and _clip(c.get("term"), 24):
            concepts.append({"term": _clip(c.get("term"), 24), "definition": _clip(c.get("definition"), 80)})
    return {
        "one_liner": _clip(data.get("one_liner"), 72),
        "overview": _clip(data.get("overview"), 260),
        "source_review": {"old_flow": _clip(sr.get("old_flow"), 160), "new_flow": _clip(sr.get("new_flow"), 160),
                          "key_insight": _clip(sr.get("key_insight"), 90)},
        "viewpoints": _str_list(data.get("viewpoints"), 6, 90),
        "concepts": concepts,
        "conclusions": _str_list(data.get("conclusions"), 5, 90),
        "actions": _str_list(data.get("actions"), 6, 70),
        "pitfalls": _str_list(data.get("pitfalls"), 5, 90),
    }


def _norm_points(raw_pts):
    pts = []
    for p in (raw_pts if isinstance(raw_pts, list) else [])[:6]:
        if not isinstance(p, dict):
            continue
        try:
            x = max(2.0, min(98.0, float(p.get("x"))))
            y = max(2.0, min(98.0, float(p.get("y"))))
        except (TypeError, ValueError):
            x, y = 50.0, 50.0
        pts.append({"no": len(pts) + 1, "x": round(x, 1), "y": round(y, 1),
                    "label": _clip(p.get("label"), 16) or f"要点{len(pts) + 1}", "desc": _clip(p.get("desc"), 50)})
    return pts


def _norm_image(data, no):
    if not isinstance(data, dict):
        data = {}
    pal = []
    raw_pal = data.get("palette")
    if isinstance(raw_pal, str):
        cand = HEX_ALL_RE.findall(raw_pal)
    elif isinstance(raw_pal, list):
        cand = [str(x or "").strip() for x in raw_pal]
        cand = [x for x in cand if HEX_RE.match(x)] + HEX_ALL_RE.findall(" ".join(cand))
    else:
        cand = []
    for h in cand:
        h = str(h or "").strip()
        if HEX_RE.match(h) and h.upper() not in pal:
            pal.append(h.upper())
    if len(pal) < 2:
        for h in HEX_ALL_RE.findall(str(data.get("color") or "")):
            if h.upper() not in pal:
                pal.append(h.upper())
            if len(pal) >= 5:
                break
    pal = pal[:5]
    pts = _norm_points(data.get("points"))
    return {"no": no, "caption": _clip(data.get("caption"), 60), "layout": _clip(data.get("layout"), 100),
            "composition": _clip(data.get("composition"), 90), "light": _clip(data.get("light"), 90),
            "color": _clip(data.get("color"), 90), "palette": pal,
            "copy_levels": _str_list(data.get("copy_levels"), 6, 60), "steal_points": _str_list(data.get("steal_points"), 4, 80),
            "points": pts}


def _norm_synth(data):
    if not isinstance(data, dict):
        data = {}
    rc = data.get("rule_card") if isinstance(data.get("rule_card"), dict) else {}
    raw_fields = rc.get("fields")
    if isinstance(raw_fields, dict):
        raw_fields = [{"k": k, "v": v} for k, v in raw_fields.items()]
    fields = []
    for f in (raw_fields if isinstance(raw_fields, list) else [])[:12]:
        if isinstance(f, str):
            parts = re.split(r"[:：]", f.strip(), maxsplit=1)
            f = {"k": parts[0], "v": parts[1] if len(parts) > 1 else ""}
        if isinstance(f, dict):
            k = _clip(f.get("k") or f.get("key") or f.get("name"), 24)
            v = _clip(f.get("v") or f.get("value"), 120)
            if k:
                fields.append({"k": k, "v": v})
    prompts = []
    raw_prompts = data.get("prompts")
    if isinstance(raw_prompts, dict):
        raw_prompts = [{"name": k, "text": v} for k, v in raw_prompts.items()]
    elif isinstance(raw_prompts, str):
        raw_prompts = [ln for ln in raw_prompts.split("\n") if ln.strip()]
    elif not isinstance(raw_prompts, list):
        raw_prompts = []
    pending_name = ""
    for p in raw_prompts[:8]:
        if isinstance(p, dict):
            if _clip(p.get("text"), 10):
                prompts.append({"name": _clip(p.get("name"), 30) or "提示词", "text": str(p.get("text") or "").strip()[:600]})
            continue
        if not isinstance(p, str) or not p.strip():
            continue
        # 本地小模型常把对象摊平成字符串数组：「提示词名称: X」「提示词: …」两行一对
        s = p.strip()
        m = re.match(r"^(?:提示词名称|名称|name)\s*[:：]\s*(.+)$", s, flags=re.I)
        if m and len(m.group(1)) <= 30:
            pending_name = m.group(1).strip()
            continue
        m2 = re.match(r"^(?:提示词|内容|text)\s*[:：]\s*(.+)$", s, flags=re.I)
        txt = (m2.group(1) if m2 else s).strip()
        if len(txt) < 8:
            continue
        if pending_name:
            nm = pending_name
            pending_name = ""
        else:
            nm = ("拆解提示词", "出图提示词", "提示词 3", "提示词 4")[min(len(prompts), 3)]
        prompts.append({"name": _clip(nm, 30), "text": txt[:600]})
        if len(prompts) >= 4:
            break
    scen = []
    raw_scen = data.get("scenarios")
    if isinstance(raw_scen, dict):
        raw_scen = [{"title": k, "how": v} for k, v in raw_scen.items()]
    elif isinstance(raw_scen, str):
        raw_scen = [ln for ln in raw_scen.split("\n") if ln.strip()]
    elif not isinstance(raw_scen, list):
        raw_scen = []
    pending_t = ""
    for s in raw_scen[:8]:
        if isinstance(s, dict):
            if _clip(s.get("title"), 30):
                scen.append({"title": _clip(s.get("title"), 30), "how": _clip(s.get("how"), 70)})
            continue
        if not isinstance(s, str) or not s.strip():
            continue
        t = s.strip()
        m = re.match(r"^(?:应用场景名|场景名称|场景名|标题|title)\s*[:：]\s*(.+)$", t, flags=re.I)
        if m and len(m.group(1)) <= 30:
            pending_t = m.group(1).strip()
            continue
        m2 = re.match(r"^(?:如何用|怎么用|用法|how|说明)\s*[:：]\s*(.+)$", t, flags=re.I)
        how = (m2.group(1) if m2 else t).strip()
        if len(how) < 4:
            continue
        if pending_t:
            scen.append({"title": _clip(pending_t, 30), "how": _clip(how, 70)})
            pending_t = ""
        else:
            scen.append({"title": _clip(how.split("，")[0].split(",")[0], 16), "how": _clip(how, 70)})
        if len(scen) >= 4:
            break
    return {"invariants": _str_list(data.get("invariants"), 8, 90), "variables": _str_list(data.get("variables"), 6, 90),
            "rule_card": {"name": _clip(rc.get("name"), 30) or "风格规则卡", "fields": fields},
            "prompts": prompts, "checklist": _str_list(data.get("checklist"), 10, 80), "scenarios": scen,
            "pitfalls": _str_list(data.get("pitfalls"), 5, 90)}


def _plain_body(body):
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", body or "")
    t = re.sub(r"\[(视频|音频)：[^\]]*\]\([^)]*\)", " ", t)
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def analyze_text(cfg, title, category, body, writer=None):
    prompt = PROMPT_TEXT.format(title=title, category=category or "未分类", text=_clip(_plain_body(body), CLIP_BODY))
    raw = _call_writer(cfg, writer, prompt, num_predict=1500)
    data = _parse_json_loose(raw)
    if not isinstance(data, dict) and isinstance(writer, dict) and writer.get("kind") == "cloud":
        data = _repair_json_cloud(writer, raw)
    if not isinstance(data, dict):
        raise RuntimeError("文本分析返回的不是 JSON：" + _clip(raw, 80))
    return _norm_text(data)


def analyze_image(cfg, src, no, total, title):
    b64 = _img_b64(src["path"])
    prompt = PROMPT_IMAGE.format(no=no, total=total, title=title)
    raw = _chat(cfg, prompt, images=[b64], num_predict=1100)
    data = _parse_json_loose(raw)
    if not isinstance(data, dict):
        raise RuntimeError("单图分析返回的不是 JSON：" + _clip(raw, 80))
    res = _norm_image(data, no)
    if not res["points"]:
        # 本地小模型常把 points 留空：单独补问一次「只在图上点位置」，失败不影响其余字段
        try:
            raw2 = _chat(cfg, PROMPT_POINTS, images=[b64], num_predict=320)
            d2 = _parse_json_loose(raw2)
            if isinstance(d2, dict):
                res["points"] = _norm_points(d2.get("points"))
        except Exception:  # noqa: BLE001
            pass
    return res


def synthesize(cfg, title, text_res, img_results, writer=None):
    brief = {"title": title, "text": text_res,
             "images": [{k: v for k, v in r.items() if k != "src"} for r in img_results]}
    prompt = PROMPT_SYNTH.format(brief=json.dumps(brief, ensure_ascii=False)[:7000])
    raw = _call_writer(cfg, writer, prompt, num_predict=2200)
    data = _parse_json_loose(raw)
    if not isinstance(data, dict) and isinstance(writer, dict) and writer.get("kind") == "cloud":
        data = _repair_json_cloud(writer, raw)
    if not isinstance(data, dict):
        raise RuntimeError("归纳返回的不是 JSON：" + _clip(raw, 80))
    return _norm_synth(data)


# ---------------------------------------------------------------------------
# 本地派生：标注图 / 图文笔记 HTML / PDF / ZIP
# ---------------------------------------------------------------------------

def _annotate(src_path, points, out_path):
    """按要点坐标画红点白字序号 + 底部图例。返回 True/False。"""
    if not points:
        return False
    with Image.open(src_path) as im:
        im = im.convert("RGB")
        if max(im.size) > 1400:
            im.thumbnail((1400, 1400), Image.LANCZOS)
        w, h = im.size
        pts = []
        for i, p in enumerate(points[:6]):
            try:
                x = max(3.0, min(97.0, float(p.get("x"))))
                y = max(3.0, min(97.0, float(p.get("y"))))
            except (TypeError, ValueError):
                continue
            pts.append((i + 1, x, y, str(p.get("label") or ""), str(p.get("desc") or "")))
        if not pts:
            return False
        legend_h = 16 + 26 * len(pts) + 10
        cw = max(w, 640)  # 原图太窄时给图例区加宽，避免「主标题：图中…」被截断
        canvas = Image.new("RGB", (cw, h + legend_h), (250, 249, 246))
        canvas.paste(im, (0, 0))
        d = ImageDraw.Draw(canvas)
        r = max(13, int(min(w, h) * 0.032))
        f_num = _font(int(r * 1.15))
        f_lb = _font(15)
        for n, x, y, _label, _desc in pts:
            cx, cy = int(w * x / 100.0), int(h * y / 100.0)
            d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(192, 57, 43), outline=(255, 255, 255), width=2)
            t = str(n)
            bb = d.textbbox((0, 0), t, font=f_num)
            d.text((cx - (bb[2] - bb[0]) / 2 - bb[0], cy - (bb[3] - bb[1]) / 2 - bb[1]), t, font=f_num, fill=(255, 255, 255))
        d.line([(0, h), (cw, h)], fill=(226, 222, 214), width=1)
        for i, (n, _x, _y, label, desc) in enumerate(pts):
            yy = h + 8 + i * 26
            d.ellipse([12, yy + 3, 32, yy + 23], fill=(192, 57, 43))
            bb = d.textbbox((0, 0), str(n), font=f_lb)
            d.text((22 - (bb[2] - bb[0]) / 2 - bb[0], yy + 5), str(n), font=f_lb, fill=(255, 255, 255))
            txt = (label + "：" + desc) if desc else label
            d.text((40, yy + 4), _fit_text(d, txt, f_lb, cw - 56), font=f_lb, fill=(40, 38, 34))
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        canvas.save(out_path, "PNG")
        return True


def _data_uri(path, max_side=1000, quality=80):
    """把图片转成 data URI（用于自包含 HTML）：统一转 JPEG 并限长边，避免把几 MB 的 PNG 原样塞进网页。"""
    try:
        with Image.open(path) as im:
            try:
                im.seek(0)
            except Exception:
                pass
            if im.mode in ("RGBA", "LA", "P"):
                im2 = im.convert("RGBA")
                bg = Image.new("RGB", im2.size, (255, 255, 255))
                bg.paste(im2, mask=im2.split()[-1])
                im2 = bg
            else:
                im2 = im.convert("RGB")
            im2.thumbnail((max_side, max_side), Image.LANCZOS)
            buf = io.BytesIO()
            im2.save(buf, "JPEG", quality=quality)
        return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:
        # 读不了的图：退回原文件（保证 HTML 至少能显示）
        ext = os.path.splitext(path)[1].lower()
        mime = "image/png" if ext == ".png" else "image/jpeg"
        with open(path, "rb") as f:
            return f"data:{mime};base64," + base64.b64encode(f.read()).decode("ascii")



def build_html(title, meta_line, text_res, imgs, synth, actions, related, src_summary, model, extra=None):
    """杂志式图文笔记 HTML（模板 v2，见 xiao_a_note.py）。"""
    from services import xiao_a_note
    return xiao_a_note.build_html(title, meta_line, text_res, imgs, synth, actions, related, src_summary, model,
                                  extra=extra)


def _find_chrome():
    for k in ("GUXU_CHROME", "GX_CHROME", "CHROME_PATH"):
        v = os.environ.get(k)
        if v and os.path.isfile(v):
            return v
    for n in ("chrome", "chrome.exe", "google-chrome", "chromium", "msedge", "msedge.exe"):
        p = shutil.which(n)
        if p:
            return p
    for p in CHROME_CANDIDATES:
        if os.path.isfile(p):
            return p
    return None


def _html_to_pdf(html_path, pdf_path, timeout=150):
    """用本机 Chrome/Edge 无头打印 PDF；返回 (ok, reason)。"""
    chrome = _find_chrome()
    if not chrome:
        return False, "未找到本机 Chrome / Edge（可用环境变量 GUXU_CHROME 指定）"
    tmp = tempfile.mkdtemp(prefix="gx_xa_pdf_")
    try:
        # 输出路径用 ASCII 临时名，成功后再复制回中文名（避免部分 Chrome 版本处理非 ASCII 路径的怪问题）
        out_tmp = os.path.join(tmp, "out.pdf")
        html_tmp = os.path.join(tmp, "note.html")
        shutil.copyfile(html_path, html_tmp)
        cmd = [chrome, "--headless", "--disable-gpu", "--no-sandbox", "--hide-scrollbars", "--no-pdf-header-footer",
               "--user-data-dir=" + os.path.join(tmp, "ud"), "--print-to-pdf=" + out_tmp,
               "file:///" + quote(html_tmp.replace("\\", "/"), safe="/:")]
        try:
            subprocess.run(cmd, timeout=timeout, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))  # 无控制台服务下也不弹窗
        except subprocess.TimeoutExpired:
            return False, "无头浏览器打印超时"
        if os.path.isfile(out_tmp) and os.path.getsize(out_tmp) > 1000:
            shutil.copyfile(out_tmp, pdf_path)
            return True, ""
        return False, "无头浏览器没有产出 PDF（可能被系统策略拦截）"
    except Exception as e:  # noqa: BLE001
        return False, f"打印 PDF 失败：{e}"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _build_zip(zip_path, entries):
    """entries: [(arcname, abs_path_or_bytes)]"""
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, src in entries:
            if isinstance(src, (bytes, bytearray)):
                z.writestr(name, bytes(src))
            elif os.path.isfile(src):
                z.write(src, name)


# ---------------------------------------------------------------------------
# 总结 Markdown 正文（图文版）
# ---------------------------------------------------------------------------

def render_markdown(title, text_res, imgs, synth, actions, related, meta_line):
    from services.presentation import RELATION_LABEL
    L = [f"# 总结：{title}", "", f"> 一句话：{text_res.get('one_liner') or ''}", ""]
    sr = text_res.get("source_review") or {}
    L += ["## 一、原文复盘", "", text_res.get("overview") or "（无）", ""]
    if sr.get("old_flow"):
        L.append(f"- **旧做法**：{sr['old_flow']}")
    if sr.get("new_flow"):
        L.append(f"- **新做法**：{sr['new_flow']}")
    if sr.get("key_insight"):
        L.append(f"- **关键一句**：{sr['key_insight']}")
    if text_res.get("viewpoints"):
        L += ["", "### 核心观点", ""] + [f"- {x}" for x in text_res["viewpoints"]]
    if text_res.get("concepts"):
        L += ["", "### 关键概念", ""] + [f"- **{c['term']}**：{c['definition']}" for c in text_res["concepts"]]
    if text_res.get("conclusions"):
        L += ["", "### 重要结论", ""] + [f"- {x}" for x in text_res["conclusions"]]

    if imgs:
        L += ["", "## 二、逐图拆解（版式 · 构图 · 光影 · 配色）", ""]
        for r in imgs:
            L += [f"### 图 {r['no']} · {r.get('caption') or ''}", ""]
            if r.get("rel"):
                L.append(f"![图 {r['no']} 原图]({r['rel']})")
            if r.get("annotated_rel"):
                L.append(f"![图 {r['no']} 标注图]({r['annotated_rel']})")
            L.append("")
            for k, lb in (("layout", "版式"), ("composition", "构图"), ("light", "光影"), ("color", "配色")):
                if r.get(k):
                    L.append(f"- **{lb}**：{r[k]}")
            if r.get("palette"):
                L.append("- **主色**：" + " ".join(f"`{h}`" for h in r["palette"]))
            if r.get("copy_levels"):
                L.append("- **文案层级**：" + "；".join(r["copy_levels"]))
            if r.get("steal_points"):
                L.append("- **可抄点**：" + "；".join(r["steal_points"]))
            if r.get("points"):
                L.append("- **图上要点**：" + "；".join(f"{p['no']}. {p['label']}（{p['desc']}）" for p in r["points"]))
            L.append("")

    L += ["## 三、横向对比：不变量与变量", ""]
    if synth.get("invariants"):
        L.append("### 不变量（锁死）")
        L += [f"- {x}" for x in synth["invariants"]]
        L.append("")
    if synth.get("variables"):
        L.append("### 变量（每张只动 1–2 个）")
        L += [f"- {x}" for x in synth["variables"]]
        L.append("")

    rc = synth.get("rule_card") or {}
    if rc.get("fields"):
        L += [f"## 四、风格规则卡：{rc.get('name') or ''}", "", "| 字段 | 取值 |", "| --- | --- |"]
        for f in rc["fields"]:
            L.append(f"| {f['k']} | {str(f['v']).replace('|', '／')} |")
        L.append("")

    if synth.get("prompts"):
        L += ["## 五、可直接复制的提示词", ""]
        for i, p in enumerate(synth["prompts"]):
            L += [f"### 5.{i + 1} {p['name']}", "", "```text", p["text"].strip(), "```", ""]

    L += ["## 六、验收清单", ""]
    if actions:
        L += [f"- [ ] {a['text'] if isinstance(a, dict) else a}" for a in actions]
    else:
        L.append("（本次未生成验收清单）")
    L.append("")

    pit = list(text_res.get("pitfalls") or []) + list(synth.get("pitfalls") or [])
    L += ["## 七、避坑与落地", ""]
    if pit:
        L += [f"- **避坑**：{x}" for x in pit]
    if text_res.get("actions"):
        L += [f"- **原文建议**：{x}" for x in text_res["actions"]]
    for s in synth.get("scenarios") or []:
        L.append(f"- **场景 · {s['title']}**：{s['how']}")
    if related:
        L.append("")
        L += ["| 关联条目 | 关系 | 为什么 |", "| --- | --- | --- |"]
        for r in related:
            L.append(f"| {r.get('title') or r.get('item_id')}（{r.get('item_id')}） | {RELATION_LABEL.get(r.get('relation'), '相关')} | {r.get('why') or ''} |")
    L += ["", "## 附：生成信息", "", f"- {meta_line}", ""]
    return "\n".join(L)


# ---------------------------------------------------------------------------
# 任务状态
# ---------------------------------------------------------------------------

def _job_file(folder):
    return os.path.join(folder, "扩展", "XIAO-A任务.json")


def _result_file(folder):
    return os.path.join(folder, "扩展", "XIAO-A结果.json")


def html_file(folder):
    """XIAO-A 图文笔记 HTML 的落盘路径（总结页签内嵌预览 / 附件下载共用）。"""
    return os.path.join(folder, "附件", f"{TOP_PREFIX}图文笔记.html")


def _public_job(job):
    if not isinstance(job, dict):
        return None
    keys = ("job_id", "status", "stage", "message", "current", "total", "error", "model", "writer",
            "started_at", "finished_at", "summary_version", "image_count")
    return {k: job.get(k) for k in keys if k in job}


def _write_job_file_locked(folder, job):
    """调用者已持有 _jobs_lock：把任务文件与内存状态按同一顺序发布。"""
    try:
        os.makedirs(os.path.dirname(_job_file(folder)), exist_ok=True)
        write_json_atomic(_job_file(folder), job)
    except Exception:
        pass


def _set_job(folder, job):
    """兼容旧调用：普通任务状态写入；后台 worker 必须走 _update_job_current，不能绕过 token。"""
    with _jobs_lock:
        _jobs[job["item_id"]] = dict(job)
        _write_job_file_locked(folder, job)


def _is_current_locked(item_id, token):
    ent = _active.get(item_id)
    cancel = ent.get("cancel") if isinstance(ent, dict) else None
    return bool(token and isinstance(ent, dict) and ent.get("token") == token
                and not (cancel is not None and cancel.is_set()))


def _require_current(item_id, token):
    """未持有 _jobs_lock 时使用的 token 检查点；_StaleJob 是控制流，不是用户可见失败。"""
    with _jobs_lock:
        if not _is_current_locked(item_id, token):
            raise _StaleJob()


def _update_job_current(folder, item_id, token, patch):
    """只有仍持有该条目 active token 的 worker 才可改 job；返回 None 表示已被移除/替代。"""
    with _jobs_lock:
        if not _is_current_locked(item_id, token):
            return None
        job = _jobs.get(item_id)
        if not isinstance(job, dict):
            return None
        job = dict(job)
        job.update(patch)
        _jobs[item_id] = job
        _write_job_file_locked(folder, job)
        return dict(job)


def _get_job(core, item_id, folder):
    with _jobs_lock:
        j = _jobs.get(item_id)
        if isinstance(j, dict):
            return dict(j)
    j = read_json(_job_file(folder), None)
    if isinstance(j, dict):
        # 进程重启后遗留的 running / queued 视为中断失败
        if j.get("status") in ("queued", "running"):
            j["status"] = "failed"
            j["stage"] = "failed"
            j["error"] = "任务被中断（服务重启或异常退出），请重新生成"
            j["message"] = j["error"]
        return j
    return None


def payload_extra(core, item_id, folder):
    """给 _summary_payload 用的 xiao_a 附加信息：配置 / 任务进度 / 产物附件清单。"""
    cfg = core.get_vision_config()
    job = _get_job(core, item_id, folder)
    present, attachments, images, model_used = False, [], [], None
    rec = read_json(os.path.join(folder, "扩展", "总结记录.json"), None)
    if isinstance(rec, dict) and isinstance(rec.get("xiao_a"), dict):
        xa = rec["xiao_a"]
        present = True
        model_used = xa.get("model")
        for a in xa.get("attachments") or []:
            p = os.path.join(folder, *(str(a.get("rel") or "").split("/")))
            if a.get("rel") and os.path.isfile(p):
                attachments.append({"name": a.get("name"), "rel": a.get("rel"), "kind": a.get("kind") or "",
                                    "label": a.get("label") or "", "size": os.path.getsize(p)})
        images = [{"no": r.get("no"), "rel": r.get("rel"), "annotated_rel": r.get("annotated_rel"),
                   "caption": r.get("caption")} for r in (xa.get("images") or [])]
    wr = None
    if isinstance(rec, dict) and isinstance(rec.get("xiao_a"), dict):
        wr = rec["xiao_a"].get("writer")
    return {"enabled": bool(cfg.get("vision_enabled")), "provider": cfg.get("vision_provider"),
            "model": cfg.get("vision_model"), "base_url": cfg.get("vision_base_url"), "timeout": cfg.get("vision_timeout"),
            "writer_mode": cfg.get("vision_writer") or "auto",
            "present": present, "model_used": model_used, "writer": wr, "job": _public_job(job) if job else None,
            "attachments": attachments, "images": images,
            "has_html": os.path.isfile(html_file(folder))}


# ---------------------------------------------------------------------------
# 启动：校验 + 起后台线程
# ---------------------------------------------------------------------------

def _precheck(core, item_id):
    cfg = core.get_vision_config()
    if not cfg.get("vision_enabled"):
        raise ApiError("vision_disabled", "尚未启用视觉模型（本地 Ollama）：请到「设置 › 视觉模型」勾选启用并保存", 400)
    base = cfg.get("vision_base_url") or ""
    if not _is_loopback(base) and not cfg.get("outbound_enabled"):
        raise ApiError("egress_off", "视觉模型地址不是本机，且出站网络请求总开关未开启；请改回本机 Ollama 地址或先开启出站开关", 403)
    it = core.get_item(item_id)
    if it.get("protected"):
        raise ApiError("protected_whitelist", f"条目「{it.get('title')}」处于受软件保护（白名单），不参与任何 AI 分析；请先移出白名单", 403)
    if it.get("security_level") in ("private", "confidential"):
        raise ApiError("security_sensitive", f"条目「{it.get('title')}」为私密 / 机密级，不参与 AI 分析", 403)
    if it.get("library_mode") and it.get("library_mode") != "standard":
        raise ApiError("library_sensitive", "敏感库的内容不参与任何 AI 分析；请切换到通用库中的条目", 403)
    item_ops.ensure_unlocked(core, item_id, "生成总结页")
    return cfg, it


def start_generate(core, item_id, payload=None):
    """POST /items/{id}/summary {action: generate_xiao_a}：启动后台分析，立即返回 xiao_a.job。"""
    from services import skills as _skills
    if _skills.is_disabled(core, "xiao_a"):
        raise ApiError("skill_disabled", "技能「图文总结（精读）」已停用，请到技能中心启用", 409)
    cfg, it = _precheck(core, item_id)
    folder = core._path_of(item_id)
    old = _get_job(core, item_id, folder)
    if isinstance(old, dict) and old.get("status") in ("queued", "running"):
        raise ApiError("xiao_a_running", "该条目的图文总结（精读）正在进行中，请等待完成", 409)
    fm_item, body, _manifest = core._read_item(folder)
    sources = collect_sources(folder, body)
    job_id = "xa_" + datetime.now().strftime("%Y%m%d_%H%M%S")
    run_token = secrets.token_hex(16)
    cancel = threading.Event()
    job = {"job_id": job_id, "item_id": item_id, "status": "queued", "stage": "queued",
           "message": f"排队中：已清点 {len(sources)} 张图，等待视觉模型", "current": 0, "total": len(sources),
           "image_count": len(sources), "model": cfg.get("vision_model"),
           "writer": (writer_for(core) or {}).get("label"), "started_at": now_iso(), "finished_at": None,
           "error": None, "summary_version": None, "ts": _now_ts()}
    # 与 worker 的快照/排版/错误发布及 remove 共用 core.lock（RLock，路由调用可重入）；
    # 状态检查、登记唯一 run token、发布 queued job、启动线程整体串行。
    with core.lock:
        with _jobs_lock:
            old = _jobs.get(item_id)
            if isinstance(old, dict) and old.get("status") in ("queued", "running"):
                raise ApiError("xiao_a_running", "该条目的图文总结（精读）正在进行中，请等待完成", 409)
            if item_id in _active and not isinstance(old, dict):
                raise ApiError("xiao_a_running", "该条目的图文总结（精读）正在进行中，请等待完成", 409)
            _active[item_id] = {"token": run_token, "job_id": job_id, "cancel": cancel}
            _jobs[item_id] = dict(job)
            _write_job_file_locked(folder, job)
        t = threading.Thread(target=_run_job, args=(core, item_id, job_id, run_token),
                             name="xiao-a-" + item_id, daemon=True)
        try:
            t.start()
        except BaseException:
            # 极端情况下线程未起来：撤销本次登记，避免条目永久卡在 queued。
            with _jobs_lock:
                if _is_current_locked(item_id, run_token):
                    _active.pop(item_id, None)
                    if isinstance(_jobs.get(item_id), dict):
                        _jobs.pop(item_id, None)
                    try:
                        if os.path.isfile(_job_file(folder)):
                            os.remove(_job_file(folder))
                    except OSError:
                        pass
            raise
    return job


def _weak_text(t):
    """文本轮返回近乎空壳（本地小模型偶发只吐 JSON 键不填内容）。"""
    t = t or {}
    return not (t.get("one_liner") or t.get("overview") or t.get("viewpoints") or t.get("concepts") or t.get("actions"))


def _weak_image(r):
    r = r or {}
    return not (r.get("caption") or r.get("points"))


def _weak_synth(s):
    """核心交付物（可直接复制的提示词 + 可勾选验收清单）缺任一 → 视为偏弱，重问一次。"""
    s = s or {}
    return not (s.get("prompts") and s.get("checklist"))


def _run_job(core, item_id, job_id, run_token):
    cfg = None
    folder = None
    try:
        with core.lock:
            _require_current(item_id, run_token)
            cfg = core.get_vision_config()
            folder = core._path_of(item_id)
            fm_item, body, _manifest = core._read_item(folder)
        title = fm_item.get("title") or item_id
        category = fm_item.get("category") or ""
        sources = collect_sources(folder, body)
        n = len(sources)
        total_refs = max(total_image_refs(folder, body), n)
        timings = {}
        writer = writer_for(core)
        writer_used = writer
        writer_fallback = ""

        def stage(stage_name, msg, current=0, total=None):
            updated = _update_job_current(folder, item_id, run_token, {
                "status": "running", "stage": stage_name, "message": msg, "current": current,
                "total": n if total is None else total, "ts": _now_ts()})
            if updated is None:
                raise _StaleJob()

        stage("text", "第 1 步：读原文，提炼复盘与要点…", 0)
        ts = time.time()
        text_res = None
        last_err = ""
        for w in _writer_rounds(writer):
            for _attempt in (1, 2):
                _require_current(item_id, run_token)
                try:
                    text_res = analyze_text(cfg, title, category, body, writer=w)
                except Exception as e:  # noqa: BLE001
                    text_res, last_err = None, str(e)
                    continue
                if not _weak_text(text_res):
                    break
            if text_res is not None and not _weak_text(text_res):
                if w is not writer_used:
                    writer_used = w
                    writer_fallback = _clip("文字模型调用失败，已回退本地：" + last_err, 120)
                break
        if text_res is None or _weak_text(text_res):
            # 文本轮失败/空壳不致命：用正文前几句兜底（并留一条避坑提示）
            snippet = _clip(re.sub(r"\s+", " ", _plain_body(body)), 120)
            note = ("文本分析调用失败：" + last_err[:80]) if last_err else "文本分析返回内容偏少（本地模型偶发，可重试或换更聪明的模型）"
            text_res = _norm_text({"one_liner": (text_res or {}).get("one_liner") or snippet or title,
                                   "overview": (text_res or {}).get("overview") or snippet,
                                   "viewpoints": [], "concepts": [], "conclusions": [], "actions": [],
                                   "pitfalls": list((text_res or {}).get("pitfalls") or [])[:3] + [note]})
        timings["text_s"] = round(time.time() - ts, 1)
        _require_current(item_id, run_token)

        img_results = []
        ti = time.time()
        for idx, src in enumerate(sources):
            stage("image", f"第 2 步：看图拆解 {idx + 1}/{n}…", idx + 1)
            r = None
            for attempt in (1, 2):
                try:
                    r = analyze_image(cfg, src, idx + 1, n, title)
                    if not _weak_image(r):
                        break
                except Exception as e:  # noqa: BLE001
                    r = None
                    if attempt == 2:
                        r = _norm_image({"caption": "（本张图分析失败：" + str(e)[:50] + "）"}, idx + 1)
            if r is None:
                r = _norm_image({"caption": "（本张图未返回内容）"}, idx + 1)
            r["no"] = idx + 1
            r["rel"] = src["rel"]
            r["src"] = src["path"]
            _require_current(item_id, run_token)
            img_results.append(r)
        timings["image_s"] = round(time.time() - ti, 1)

        stage("synthesize", "第 3 步：横向归纳规则卡 / 提示词 / 验收清单…", n)
        ts = time.time()
        synth = None
        last_err = ""
        for w in _writer_rounds(writer_used):
            for _attempt in (1, 2):
                _require_current(item_id, run_token)
                try:
                    synth = synthesize(cfg, title, text_res, img_results, writer=w)
                except Exception as e:  # noqa: BLE001
                    synth, last_err = None, str(e)
                    continue
                if not _weak_synth(synth):
                    break
            if synth is not None and not _weak_synth(synth):
                if w is not writer_used:
                    writer_used = w
                    writer_fallback = _clip("文字模型调用失败，已回退本地：" + last_err, 120)
                break
        if synth is None:
            synth = _norm_synth({"invariants": [], "variables": [], "rule_card": {"name": "风格规则卡", "fields": []},
                                 "prompts": [], "checklist": [], "scenarios": [],
                                 "pitfalls": ["横向归纳调用失败：" + last_err[:80]]})
        # 缺字段补问：本地小模型一次输出长 JSON 时常漏字段，只针对缺失字段再问一次
        _require_current(item_id, run_token)
        try:
            miss = [k for k in ("invariants", "variables", "prompts", "checklist", "scenarios", "pitfalls") if not synth.get(k)]
            if miss:
                brief_t = {"title": title, "text": text_res,
                           "images": [{k: v for k, v in r.items() if k not in ("src", "orig_uri", "ann_uri")} for r in img_results]}
                raw_t = _call_writer(cfg, writer_used, PROMPT_SYNTH_TOPUP.format(
                    missing="、".join(miss), brief=json.dumps(brief_t, ensure_ascii=False)[:5200]), num_predict=1600)
                d_t = _parse_json_loose(raw_t)
                if isinstance(d_t, dict):
                    add = _norm_synth(d_t)
                    for k in miss:
                        if not synth.get(k) and add.get(k):
                            synth[k] = add[k]
        except Exception:  # noqa: BLE001
            pass
        if _weak_synth(synth):
            synth["pitfalls"] = list(synth.get("pitfalls") or [])[:4] + ["（横向归纳返回内容偏少，可点重新生成或换更聪明的模型）"]
        timings["synthesize_s"] = round(time.time() - ts, 1)

        # 阶段快照也在锁内校验 token 后再原样原子写；旧任务不可在这里“复生”或覆盖新产物。
        with core.lock:
            _require_current(item_id, run_token)
            try:
                write_json_atomic(os.path.join(folder, "扩展", "XIAO-A阶段结果.json"),
                                  {"model": cfg.get("vision_model"), "job_id": job_id, "at": now_iso(),
                                   "text": text_res, "images": [ {k: v for k, v in r.items() if k != "src"} for r in img_results],
                                   "synth": synth, "timings": timings})
            except Exception:
                pass

        stage("render", "第 4 步：本地排版、出附件（标注图 / HTML / PDF / ZIP）…", n)
        ts = time.time()
        with core.lock:
            _require_current(item_id, run_token)
            fm_item, body, _manifest = core._read_item(folder)
            rec_extra = _render_and_write(core, item_id, folder, fm_item, body, cfg, text_res, img_results, synth,
                                          timings, job_id, writer=writer_used, writer_fallback=writer_fallback,
                                          total_refs=total_refs)
        timings["render_s"] = round(time.time() - ts, 1)

        updated = _update_job_current(folder, item_id, run_token, {
            "status": "done", "stage": "done", "message": "分析完成：图文总结已写入总结页，附件已放入附件区",
            "current": n, "total": n, "finished_at": now_iso(), "error": None, "ts": _now_ts(),
            "summary_version": rec_extra.get("summary_version"), "attachments": rec_extra.get("attachment_names")})
        if updated is None:
            return
    except _StaleJob:
        return
    except BaseException as e:  # noqa: BLE001
        tb = traceback.format_exc()
        if not folder:
            return
        try:
            with core.lock:
                # 错误文件与 failed 发布也属于旧 worker 的写集；已撤销/替代时连错误文件都不能落。
                with _jobs_lock:
                    current = _is_current_locked(item_id, run_token)
                if not current:
                    return
                try:
                    os.makedirs(os.path.join(folder, "扩展"), exist_ok=True)
                    with open(os.path.join(folder, "扩展", "XIAO-A错误.txt"), "w", encoding="utf-8") as f:
                        f.write(now_iso() + "\n" + tb[-6000:])
                except Exception:
                    pass
                updated = _update_job_current(folder, item_id, run_token, {
                    "status": "failed", "stage": "failed", "message": "分析失败", "error": _clip(str(e), 300),
                    "finished_at": now_iso(), "ts": _now_ts()})
                if updated is None:
                    return
                try:
                    core.log("xiao_a_failed", f"图文总结（精读）失败：「{item_id}」",
                             {"item_id": item_id, "error": _clip(str(e), 200)})
                except Exception:
                    pass
        except Exception:
            pass


# ---------------------------------------------------------------------------
# 落盘：标注图 / 附件 / 总结.md / 总结记录.json / 清单
# ---------------------------------------------------------------------------

def _clean_outputs(folder):
    """清理 XIAO-A 在条目里的旧产物（不动正文，不动其它办公附件）。"""
    att = os.path.join(folder, "附件")
    if os.path.isdir(att):
        for name in os.listdir(att):
            if name.startswith(TOP_PREFIX) and os.path.isfile(os.path.join(att, name)):
                try:
                    os.remove(os.path.join(att, name))
                except OSError:
                    pass
    media = os.path.join(att, *MEDIA_SUBDIR.split("/"))
    if os.path.isdir(media):
        shutil.rmtree(media, ignore_errors=True)
    for p in (_result_file(folder), os.path.join(folder, "扩展", "XIAO-A阶段结果.json"),
              os.path.join(folder, "扩展", "XIAO-A错误.txt")):
        try:
            if os.path.isfile(p):
                os.remove(p)
        except OSError:
            pass


def cleanup_on_remove(core, item_id, folder):
    """「移除总结页」时调用：一并清掉 XIAO-A 产物、结果与任务文件。"""
    # core.lock（RLock）与 worker 的快照/排版/错误发布串行；撤销 token 后才允许清理文件。
    with core.lock:
        with _jobs_lock:
            ent = _active.pop(item_id, None)
            cancel = ent.get("cancel") if isinstance(ent, dict) else None
            if cancel is not None:
                cancel.set()
            _jobs.pop(item_id, None)
            try:
                if os.path.isfile(_job_file(folder)):
                    os.remove(_job_file(folder))
            except OSError:
                pass
        _clean_outputs(folder)


def _render_and_write(core, item_id, folder, fm_item, body, cfg, text_res, img_results, synth, timings, job_id,
                      writer=None, writer_fallback="", total_refs=None):
    from services import presentation as pres
    title = fm_item.get("title") or item_id
    model = cfg.get("vision_model") or ""
    writer_info = {"kind": (writer or {}).get("kind") or "local",
                   "label": (writer or {}).get("label") or f"本地视觉模型 {model}",
                   "model": (writer or {}).get("model") or model}
    writer_label = writer_info["label"]
    engine_name = engine_display_name(model, writer_info)
    att_dir = os.path.join(folder, "附件")
    media_dir = os.path.join(att_dir, *MEDIA_SUBDIR.split("/"))
    os.makedirs(media_dir, exist_ok=True)
    os.makedirs(os.path.join(folder, "扩展"), exist_ok=True)
    _clean_outputs(folder)
    os.makedirs(media_dir, exist_ok=True)

    # 1) 标注图（中间图放 附件/assets/xiao-a/；顶层复制一份 XIAO-A-标注图-NN.png 供附件区点开）
    attachments = []
    for r in img_results:
        ann_rel = None
        if r.get("points") and r.get("src") and os.path.isfile(r["src"]):
            out_media = os.path.join(media_dir, f"annotated-{r['no']:02d}.png")
            try:
                if _annotate(r["src"], r["points"], out_media):
                    r["annotated_rel"] = f"附件/{MEDIA_SUBDIR}/annotated-{r['no']:02d}.png"
                    ann_rel = r["annotated_rel"]
                    top_name = f"{TOP_PREFIX}标注图-{r['no']:02d}.png"
                    shutil.copyfile(out_media, os.path.join(att_dir, top_name))
                    attachments.append({"name": top_name, "rel": "附件/" + top_name, "kind": "image",
                                        "label": f"图 {r['no']} 要点标注图"})
            except Exception:
                r["annotated_rel"] = None
        r["annotated_rel"] = ann_rel

    # 2) 汇总 structured
    actions_src = synth.get("checklist") or text_res.get("actions") or []
    actions = [{"text": _clip(a, 90), "refs": [], "claim": "stated", "done": False} for a in actions_src]
    scenarios = synth.get("scenarios") or []
    item_ctx = {"id": fm_item["id"], "title": title, "category": fm_item.get("category", ""), "topic": fm_item.get("topic", "")}
    try:
        related = pres._related_candidates(core, item_ctx, fm_item, limit=3)
    except Exception:
        related = []
    xa_images = []
    for r in img_results:
        xa_images.append({k: r.get(k) for k in ("no", "rel", "annotated_rel", "caption", "layout", "composition",
                                                 "light", "color", "palette", "copy_levels", "steal_points", "points")})
    st = {
        "one_liner": text_res.get("one_liner") or "",
        "overview": text_res.get("overview") or "",
        "viewpoints": [{"text": x, "refs": [], "claim": "stated"} for x in (text_res.get("viewpoints") or [])],
        "concepts": [{"term": c["term"], "definition": c["definition"], "refs": [], "claim": "stated"}
                     for c in (text_res.get("concepts") or [])],
        "conclusions": [{"text": x, "refs": [], "claim": "stated"} for x in (text_res.get("conclusions") or [])],
        "actions": actions,
        "scenarios": [{"title": s["title"], "how": s["how"]} for s in scenarios],
        "related": related,
        "xiao_a": {
            "engine": ENGINE_STEM, "model": model, "writer": writer_info, "source_review": text_res.get("source_review") or {},
            "images": xa_images, "invariants": synth.get("invariants") or [], "variables": synth.get("variables") or [],
            "rule_card": synth.get("rule_card") or {"name": "风格规则卡", "fields": []},
            "prompts": synth.get("prompts") or [], "pitfalls_text": text_res.get("pitfalls") or [],
            "pitfalls_synth": synth.get("pitfalls") or [], "source_actions": text_res.get("actions") or [],
            "stats": {"images": len(xa_images), "chars_read": len(_plain_body(body))},
        },
    }

    # 3) 元信息
    now_min = pres._fmt_min(now_iso())
    meta_line = f"引擎 图文总结（精读）· 版本 {PROMPT_VERSION}（视觉 {model} · 写作 {writer_label}）· {len(xa_images)} 张图 · 生成于 {now_min}"
    src_summary = f"基于正文 v{fm_item.get('version') or 1}（{_clip(_plain_body(body), 60)}）"

    # 4) 图文笔记 HTML（自包含）
    html_imgs = []
    for r in img_results:
        html_imgs.append({**r, "orig_uri": _data_uri(r["src"]) if r.get("src") and os.path.isfile(r["src"]) else "",
                          "ann_uri": (_data_uri(os.path.join(folder, *r["annotated_rel"].split("/")))
                                      if r.get("annotated_rel") else "")})
    html = build_html(title, meta_line, text_res, html_imgs, synth, actions, related, src_summary, model,
                      extra={"writer_label": writer_label, "generated_at": now_min,
                             "category": fm_item.get("category") or "",
                             "source_text": _clip(_plain_body(body), 1800),
                             "img_total": int(total_refs or len(xa_images) or 0)})
    html_path = os.path.join(att_dir, f"{TOP_PREFIX}图文笔记.html")
    write_text_atomic(html_path, html)
    attachments.append({"name": os.path.basename(html_path), "rel": "附件/" + os.path.basename(html_path),
                        "kind": "html", "label": "自包含图文笔记（浏览器直接打开）"})

    # 5) PDF（Chrome 无头打印；失败跳过）
    pdf_path = os.path.join(att_dir, f"{TOP_PREFIX}图文笔记.pdf")
    pdf_ok, pdf_reason = _html_to_pdf(html_path, pdf_path)
    if pdf_ok:
        attachments.append({"name": os.path.basename(pdf_path), "rel": "附件/" + os.path.basename(pdf_path),
                            "kind": "pdf", "label": "图文笔记 PDF（A4 打印版）"})

    # 6) 源包 ZIP（图文笔记 + 标注图 + 原图 + 提示词 + 结果 JSON）
    prompt_txt = []
    for p in synth.get("prompts") or []:
        prompt_txt.append(f"【{p['name']}】\n{p['text']}\n")
    for a in text_res.get("actions") or []:
        prompt_txt.append(f"【原文建议】{a}")
    zip_entries = [("图文笔记.html", html_path)]
    for r in img_results:
        if r.get("src") and os.path.isfile(r["src"]):
            zip_entries.append((f"原图/图{r['no']:02d}-{os.path.basename(r['src'])}", r["src"]))
        if r.get("annotated_rel"):
            p = os.path.join(folder, *r["annotated_rel"].split("/"))
            if os.path.isfile(p):
                zip_entries.append((f"标注图/图{r['no']:02d}-标注.png", p))
    result_obj = {"schema": "xiao-a.result/1.0", "engine": ENGINE_STEM, "prompt": f"{PROMPT_ID}@{PROMPT_VERSION}",
                  "model": model, "item_id": item_id, "title": title, "generated_at": now_iso(),
                  "text": text_res, "images": xa_images, "synth": synth, "actions": actions, "related": related,
                  "timings": timings}
    zip_entries.append(("结果.json", json.dumps(result_obj, ensure_ascii=False, indent=1).encode("utf-8")))
    zip_entries.append(("提示词.txt", "\n".join(prompt_txt).encode("utf-8")))
    zip_entries.append(("说明.txt", (f"图文总结（精读）源包\n标题：{title}\n{meta_line}\n\n"
                                       "内含：图文笔记.html（自包含）、原图/、标注图/、结果.json（全部结构化结果）、提示词.txt（可复制提示词）\n").encode("utf-8")))
    zip_path = os.path.join(att_dir, f"{TOP_PREFIX}源包.zip")
    _build_zip(zip_path, zip_entries)
    attachments.append({"name": os.path.basename(zip_path), "rel": "附件/" + os.path.basename(zip_path),
                        "kind": "zip", "label": "源包（原图 + 标注图 + 提示词 + 结果 JSON）"})

    # 7) 总结.md + 记录（沿用 presentation 的 frontmatter 渲染与落盘，保证 E0 的解析/确认/勾选/移除逻辑通用）
    folder_md, mdp, recp = pres._summary_files(core, item_id)
    old_ver = old_rev = 0
    if os.path.isfile(mdp):
        try:
            old_text = pres._read_text(mdp)
            old_fm, _old_body = pres._parse_summary_md(old_text)
            old_ver = int(old_fm.get("summary_version") or 0)
            old_rev = int(old_fm.get("revision") or 0)
            pres._archive_history(folder, old_text, old_fm)
        except Exception:
            pass
    fm = {"schema_version": pres.SUMMARY_SCHEMA, "kind": pres.SUMMARY_KIND, "item_id": fm_item["id"],
          "item_title": title, "item_category": fm_item.get("category", ""), "item_tags": list(fm_item.get("tags") or []),
          "source_version": int(fm_item.get("version") or 1), "source_content_hash": content_hash(fm_item, body),
          "source_updated_at": pres._fmt_min(fm_item.get("updated")),
          "summary_version": old_ver + 1, "revision": old_rev + 1, "status": "draft", "language": "zh",
          "generated_at": now_min, "generated_by": "vision:ollama",
          "engine": {"kind": "vision", "id": ENGINE_STEM, "name": engine_name, "model": model,
                     "prompt_id": PROMPT_ID, "prompt_version": PROMPT_VERSION},
          "template": {"id": TEMPLATE_ID, "version": TEMPLATE_VERSION},
          "coverage": {"chars_read": len(_plain_body(body)), "chunks_total": int(total_refs or len(xa_images) or 1),
                       "chunks_used": len(xa_images) or 1},
          "review": {"reviewed_by": None, "reviewed_at": None}, "user_edited": False}
    md_body = render_markdown(title, text_res, xa_images, synth, actions, related, meta_line)
    attachment_names = [a["name"] for a in attachments]
    rec_extra = {"xiao_a": {"schema": "xiao-a.record/1.0", "engine": ENGINE_STEM, "model": model, "writer": writer_info,
                            "writer_fallback": writer_fallback or None, "job_id": job_id,
                            "prompt_id": PROMPT_ID, "prompt_version": PROMPT_VERSION, "image_count": len(xa_images),
                            "images": [{"no": r["no"], "rel": r.get("rel"), "annotated_rel": r.get("annotated_rel"),
                                        "caption": r.get("caption")} for r in xa_images],
                            "attachments": attachments, "pdf_skipped": None if pdf_ok else (pdf_reason or "跳过"),
                            "timings": timings, "finished_at": now_iso(), "generated_at": now_min}}
    rec = pres._write_summary(core, folder, mdp, recp, fm, st, {}, md_body, rec_extra)
    rec_extra["summary_version"] = fm["summary_version"]
    rec_extra["attachment_names"] = attachment_names
    block = pres._manifest_summary_block(fm, rec)
    block["xiao_a"] = {"engine": ENGINE_STEM, "model": model, "attachments": attachment_names,
                       "pdf_skipped": rec_extra["xiao_a"]["pdf_skipped"]}
    pres._manifest_set_summary(folder, block)
    result_obj["record"] = {"summary_version": fm["summary_version"], "revision": fm["revision"],
                            "attachments": attachments, "attachment_names": attachment_names,
                            "pdf_skipped": rec_extra["xiao_a"]["pdf_skipped"], "timings": timings}
    write_json_atomic(_result_file(folder), result_obj)
    try:
        core._item_event(folder, "summary_generate", {"summary_version": fm["summary_version"], "revision": fm["revision"],
                                                      "engine": "xiao_a", "model": model, "md_checksum": rec["md_checksum"]})
        core.log("summary_generate", f"生成总结页（v{fm['summary_version']}，图文总结（精读） · {model}）：「{title}」",
                 {"item_id": item_id, "summary_version": fm["summary_version"], "revision": fm["revision"],
                  "engine": "xiao_a", "model": model, "images": len(xa_images), "attachments": attachment_names,
                  "pdf_skipped": rec_extra["xiao_a"]["pdf_skipped"]})
    except Exception:
        pass
    return rec_extra
