# -*- coding: utf-8 -*-
"""归墟 · 阅读室「失败自动切换 + 失败章可见 + OCR 视觉兜底」(v0.56) 专项测试（不联网）。

运行：app/.venv/Scripts/python.exe app/tests/test_reader_fallback_v056.py

覆盖：
  A 静态契约：reader.py / reader_parse.py / reader.js / v027.css / index.html
  B 理解层候选链（单元）：
      auto 云端→本机 / auto 本机→云端 / 显式单引擎不切换 / 两引擎都失败报错含双方原因 /
      本机输入截断与回退 max_tokens / _chat_local num_ctx=16384 / _demote_engine 格式不对切换 /
      _engine_view 回退视图
  C 失败章清单（单元）：_failed_units_of / _stage_cards 部分失败保留 + 多数失败抛错并写 failed_units
  D 端到端（TestClient + 假模型）：
      D1 auto 一章读失败 → 仍出草稿 + failed_units 精确到章 + 引擎回退可见 → 继续读只补失败章
      D2 显式只选云端 + 一章读失败 → 不切换本机，但失败章照样列出来
      D3 云端返回内容格式不对 → 自动降级本机，后续调用走本机
  E 取字层（reader_parse）：
      _jpeg_has_ink / OCR 不可用→视觉模型逐页兜底 / 无视觉函数仍抛 ocr_unavailable /
      OCR 为空但有墨迹→视觉模型救 / 空白页跳过 / 页数封顶与失败计数 / parse_document 全链路 /
      _vision_ocr_fn 开关与地址校验 / _vision_page_text 请求体（图片 base64、num_ctx、qwen3 think=False）
"""
import base64
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
WEB = os.path.normpath(os.path.join(HERE, "..", "web"))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, SERVER)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

from fastapi.testclient import TestClient  # noqa: E402

from app import create_app                  # noqa: E402
from config import RuntimeConfig            # noqa: E402
from core import Core, ApiError             # noqa: E402
from seed import seed_if_empty              # noqa: E402
from services import reader as rd           # noqa: E402
from services import reader_parse as RP     # noqa: E402
from services import ocr as ocr_svc         # noqa: E402

PASS, FAIL = [], []


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:320]) if (extra and not cond) else ""))


def raises_code(fn, want):
    try:
        fn()
    except ApiError as e:
        return e.code == want, e.code
    except Exception as e:  # noqa: BLE001
        return False, type(e).__name__ + ":" + str(e)[:60]
    return False, "no-error"


def code_of(r):
    try:
        return (r.json() or {}).get("error", {}).get("code", "")
    except Exception:  # noqa: BLE001
        return ""


# ================================================================ 样本文本（与 v027 同风格，4 章）
CH1 = ("第一章 主图的第一秒\n\n" + "白底图的第一秒决定点击率。" * 12 + "\n\n" + "背景要干净，金属反光要克制。" * 10)
CH2 = ("第二章 详情页的节奏\n\n" + "详情页不是信息越多越好，而是节奏。" * 12 + "\n\n" + "先给结论，再给证据，最后给行动。" * 10)
CH3 = ("第三章 出海与本地化\n\n" + "家电出海要理解当地家庭的厨房尺寸。" * 12 + "\n\n" + "文案要短，卖点要能被一眼看懂。" * 12)
CH4 = ("第四章 补读与复核\n\n" + "读失败的部分要能单独补读，不用整本重来。" * 10 + "\n\n" + "补读只跑没读成的章节，已读好的直接用缓存。" * 10)
CH4 = CH4.replace("读失败的部分", "毒章标记读失败的部分")
BOOK4_TXT = ("这是一本关于电商视觉的小书。\n\n" + CH1 + "\n\n" + CH2 + "\n\n" + CH3 + "\n\n" + CH4).encode("utf-8")

CH1_SENT = "白底图的第一秒决定点击率"
CH2_SENT = "详情页不是信息越多越好，而是节奏"
CH3_SENT = "家电出海要理解当地家庭的厨房尺寸"

# ---------------- 假模型 ----------------
CALLS = []
POISON = {"on": False, "mark": "毒章标记"}
BAD = {"garbage": False}


def _fake_gen(system, user):
    if "图书拆解专家" in system:
        return json.dumps({"one_line": "一本讲电商视觉执行的小书", "genre": "设计", "themes": ["电商视觉", "详情页"],
                           "structure": [{"part": "上篇 图", "chapters": [1], "gist": "主图"},
                                         {"part": "下篇 页面", "chapters": [2, 3, 4], "gist": "详情与出海"}],
                           "key_chapters": [1, 2], "author_view": "", "glossary": [{"term": "白底图", "meaning": "纯白背景商品图"}]},
                          ensure_ascii=False)
    if "严谨的精读员" in system:
        m = re.search(r"【原文】.*?\n(.*)$", user, flags=re.S)
        text = (m.group(1) if m else "").strip()
        first = (re.split(r"[。\n]", text)[0] if text else "原文")[:30]
        return json.dumps({"gist": "讲了" + first, "points": [{"claim": "核心主张：" + first, "quote": first}],
                           "cases": ["案例A"], "quotes": [first], "keywords": ["视觉", "主图"]}, ensure_ascii=False)
    if "前半部分" in system:
        return ("## 一句话读懂\n\n一本把电商视觉讲透的小书。\n\n"
                "## 一、核心内容总结\n\n作者想解决点击率与转化的问题。" + "内容总结第一段，讲主图与白底图。[第1章]\n\n" + "内容总结第二段，讲详情页节奏与出海。[第2章]\n\n"
                "## 二、主要结论与要点\n\n"
                "- **白底图决定点击率**：第一秒很关键。依据：第1章「" + CH1_SENT + "」\n"
                "- **详情页讲节奏**：先结论再证据。依据：第2章「" + CH2_SENT + "」\n")
    if "后半部分" in system:
        return ("## 三、读书心得\n\n- 视觉执行也要讲节奏。[第2章]\n- 出海要先懂当地家庭。[第3章]\n\n> 我的批注：\n\n"
                "## 四、这本书对我的帮助\n\n问题：如何提升点击率？ → 这本书的答案：先把白底图第一秒做好。[第1章]\n\n"
                "## 五、马上能做的 3 件事\n\n1. **重做一张白底图**：按书里方法处理反光 → 验收：主图点击率对比。\n2. **重排详情页**：先结论后证据 → 验收：首屏三秒能看懂卖点。\n3. **改写一段出海文案**：短句卖点 → 验收：本地同事能一眼读懂。\n\n"
                "## 六、金句与原文摘录\n\n- 「" + CH1_SENT + "」（第1章）\n- 「根本不存在的假金句」（第2章）\n\n"
                "## 七、存疑与异议\n\n- 有些方法对低价快消未必适用。\n")
    return "## 通用回答\n\n测试用。"


def fake_cloud(ai_cfg, system, user, max_tokens=3000, json_mode=False):
    CALLS.append({"who": "cloud", "sys": system, "user": user, "max_tokens": max_tokens, "json": json_mode})
    if POISON["on"] and "严谨的精读员" in system and POISON["mark"] in user:
        raise RuntimeError("模拟这一章读失败（云端）")
    if BAD["garbage"] and "严谨的精读员" in system:
        return "这不是 JSON，只是模型跑偏写的一段话。"
    return _fake_gen(system, user)


def fake_local(vc, system, user, max_tokens=1200):
    CALLS.append({"who": "local", "sys": system, "user": user, "max_tokens": max_tokens, "json": False,
                  "num_ctx": vc.get("num_ctx")})
    if POISON["on"] and "严谨的精读员" in system and POISON["mark"] in user:
        raise RuntimeError("模拟这一章读失败（本机）")
    return _fake_gen(system, user)


# ---------------- 图片 / PDF 样本 ----------------
def _page_jpeg(ink=True, size=(620, 480)):
    from PIL import Image, ImageDraw
    im = Image.new("RGB", size, (255, 255, 255))
    if ink:
        d = ImageDraw.Draw(im)
        for j in range(6):
            d.rectangle([40, 40 + j * 60, 580, 40 + j * 60 + 22], fill=(20, 20, 20))
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def make_pdf(n, blank_idx=()):
    """n 页 PDF：默认每页画黑条（有墨迹），blank_idx 里的页是纯白空白页。"""
    from PIL import Image, ImageDraw
    ims = []
    for i in range(n):
        im = Image.new("RGB", (620, 480), (255, 255, 255))
        if i not in blank_idx:
            d = ImageDraw.Draw(im)
            for j in range(6):
                d.rectangle([40, 40 + j * 60, 580, 40 + j * 60 + 22], fill=(20, 20, 20))
        ims.append(im)
    buf = io.BytesIO()
    ims[0].save(buf, format="PDF", save_all=True, append_images=ims[1:])
    return buf.getvalue()


def _font_path():
    for c in (r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\msyhbd.ttc",
              "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"):
        if os.path.isfile(c):
            return c
    return ""


# ================================================================ main
def main():
    rjs = open(os.path.join(WEB, "reader.js"), encoding="utf-8").read()
    css = open(os.path.join(WEB, "v027.css"), encoding="utf-8").read()
    html = open(os.path.join(WEB, "index.html"), encoding="utf-8").read()
    reader_py = open(os.path.join(SERVER, "services", "reader.py"), encoding="utf-8").read()
    parse_py = open(os.path.join(SERVER, "services", "reader_parse.py"), encoding="utf-8").read()

    # ============================================================ A 静态契约
    check("A1 reader.py：候选链 / 本机上下文 16384 / 截断 8000 / 回退 max_tokens / 视觉兜底入口齐全",
          all(k in reader_py for k in ("LOCAL_NUM_CTX = 16384", "LOCAL_INPUT_CHARS = 8000",
                                       "LOCAL_FALLBACK_MAX_TOKENS = 1200", "MAX_VISION_OCR_PAGES = 24",
                                       "chain = [engine_kind]", "def _call_model", "def _note_fallback",
                                       "def _demote_engine", "def _engine_view", "reader_fallback",
                                       "def _failed_units_of", "def _parse_book_src",
                                       "def _vision_ocr_fn", "def _vision_page_text")), None)
    check("A2 reader.py：_call_model 按候选链逐个尝试并把失效引擎记入 dead；输出格式不对时降级",
          all(k in reader_py for k in ('cands = [e for e in chain if e not in dead]', "dead[eng] = msg",
                                       "state[\"local_clipped\"]", "_demote_engine(core, state, \"输出格式不对\")",
                                       '"failed_units": b.get("failed_units") or []')), None)
    check("A3 reader_parse.py：_jpeg_has_ink / _pdf_ocr 视觉兜底 / 页数封顶 / 警告文案",
          all(k in parse_py for k in ("MAX_VISION_OCR_PAGES = 24", "def _jpeg_has_ink",
                                      "def _pdf_ocr(data, warnings, on_progress=None, cache_dir=None, vision_fn=None)",
                                      "ocr_unavailable", "vision_fn=vision_fn", "本机视觉模型",
                                      "本机 OCR 不可用", "最多处理前")), None)
    check("A4 reader.js / v027.css：回退引擎可见 + 失败章清单 + 「补读这 N 段」按钮 + 进度中回退提示",
          all(k in rjs for k in ("function engineLine", "function failedUnitsHtml", "rdFixUnits", "rd-fb",
                                 "rd-units", "failed_units", "engineLine(b)", "failedUnitsHtml(b, draft)",
                                 "function progHtml", "function draftCard", "function renderReview"))
          and all(k in css for k in (".rd-fb", ".rd-units", ".rd-units-h", ".rd-units-list", ".rd-mini"))
          and "/reader.js?v=" in html, None)
    check("A4b 重生成弹窗：底栏模型下拉 rdrModel + 复用模型清单（modelOptsHtml）+ 选择即 POST /reader/model + 提示 rdrEng",
          all(k in rjs for k in ("function ensureModels", "function modelOptsHtml", "rd-regen-foot", "rd-regen-left",
                                 'id="rdrModel"', 'id="rdrEng"', "选本次重生成用哪个模型", "fillModels()",
                                 "modelOptsHtml(cur)", "/reader/model", "已选模型："))
          and all(k in css for k in (".rd-regen-foot", ".rd-regen-left", ".rd-regen-model")), None)
    node = shutil.which("node")
    if node:
        ok = subprocess.run([node, "--check", os.path.join(WEB, "reader.js")], capture_output=True).returncode == 0
        check("A5 node --check reader.js 语法通过", ok, ok)
    else:
        check("A5 node --check（跳过：未安装 node）", True, "")

    # ============================================================ 环境
    tmp = tempfile.mkdtemp(prefix="gx_rfb_")
    core = Core(os.path.join(tmp, "data"))
    seed_if_empty(core)
    core.update_settings({"ai_enabled": True, "outbound_enabled": True, "ai_provider": "deepseek", "ai_api_key": "sk-test",
                          "vision_enabled": True, "vision_base_url": "http://127.0.0.1:11434", "vision_model": "gemma3:4b"})
    app = create_app(core, RuntimeConfig())
    c = TestClient(app, base_url="http://127.0.0.1")
    lib_id = next(l for l in c.get("/api/v1/libraries").json()["libraries"] if l["mode"] == "standard")["library_id"]

    def log_actions():
        return set(l.get("action") for l in c.get("/api/v1/logs", params={"limit": 600}).json().get("logs", []))

    orig_cloud, orig_local = rd._chat_cloud, rd._chat_local

    # ============================================================ B 候选链单元
    engine_kind, av = rd.resolve_engine(core, lib_id, "auto", True)
    check("B0 前置：云端 + 本机都就绪（auto 默认云端优先）",
          engine_kind == "cloud" and av.get("cloud_ready") is True and av.get("local_ready") is True,
          [engine_kind, av.get("cloud_ready"), av.get("local_ready")])

    dict_ = lambda **kw: dict({"id": "bk_unit", "depth": "standard", "title": "单元书", "parsed_author": ""}, **kw)
    s_auto_c = rd._mk_state(core, dict_(engine_requested="auto", allow_cloud=True), "cloud", av)
    s_auto_l = rd._mk_state(core, dict_(engine_requested="auto", allow_cloud=True), "local", av)
    s_auto_l_nc = rd._mk_state(core, dict_(engine_requested="auto", allow_cloud=False), "local", av)
    s_local = rd._mk_state(core, dict_(engine_requested="local", allow_cloud=True), "local", av)
    s_cloud = rd._mk_state(core, dict_(engine_requested="cloud", allow_cloud=True), "cloud", av)
    check("B1 候选链：auto 才双向互备；显式 cloud/local 严格单引擎；不允许云端时 auto 本机不挂云端",
          s_auto_c["chain"] == ["cloud", "local"] and s_auto_l["chain"] == ["local", "cloud"]
          and s_auto_l_nc["chain"] == ["local"] and s_local["chain"] == ["local"] and s_cloud["chain"] == ["cloud"]
          and s_auto_c["primary_engine"] == "cloud" and s_auto_c["vc"]["num_ctx"] == 16384,
          [s_auto_c["chain"], s_auto_l["chain"], s_auto_l_nc["chain"], s_local["chain"], s_cloud["chain"]])

    FC = {"cloud": [], "local": [], "fail_cloud": False, "fail_local": False}

    def t_cloud(ai_cfg, system, user, max_tokens=3000, json_mode=False):
        FC["cloud"].append({"user": user, "max_tokens": max_tokens, "json": json_mode})
        if FC["fail_cloud"]:
            raise RuntimeError("模拟云端超时")
        return "云端好"

    def t_local(vc, system, user, max_tokens=1200):
        FC["local"].append({"user": user, "max_tokens": max_tokens, "num_ctx": vc.get("num_ctx")})
        if FC["fail_local"]:
            raise RuntimeError("模拟本机失败")
        return "本机好"

    rd._chat_cloud, rd._chat_local = t_cloud, t_local
    try:
        # B2 auto 云端→本机
        FC.update(cloud=[], local=[], fail_cloud=True, fail_local=False)
        st = rd._mk_state(core, dict_(engine_requested="auto", allow_cloud=True), "cloud", av)
        out1 = rd._call_model(core, st, "sys", "内容")
        out2 = rd._call_model(core, st, "sys", "内容2")
        check("B2 auto 云端失败 → 自动切本机；切过后记住失效，后续直接走本机不再等云端超时",
              out1 == "本机好" and out2 == "本机好" and len(FC["cloud"]) == 1 and len(FC["local"]) == 2
              and st["usage_engine"] == "local" and st["engine"] == "local" and st["fallback_from"] == "cloud"
              and st["fallback_count"] == 1 and len(st["fallback_events"]) == 1
              and st["fallback_events"][0]["from"] == "cloud" and st["fallback_events"][0]["to"] == "local"
              and "cloud" in st["dead"] and "reader_fallback" in log_actions(),
              [out1, out2, len(FC["cloud"]), len(FC["local"]), st["usage_engine"], st["fallback_from"], st["fallback_count"]])

        # B3 auto 本机→云端
        FC.update(cloud=[], local=[], fail_cloud=False, fail_local=True)
        st = rd._mk_state(core, dict_(engine_requested="auto", allow_cloud=True), "local", av)
        out1 = rd._call_model(core, st, "sys", "内容")
        out2 = rd._call_model(core, st, "sys", "内容2")
        check("B3 auto 本机为先（顶部选的是本机模型）且允许云端 → 本机失败自动切云端，之后直接走云端",
              out1 == "云端好" and out2 == "云端好" and len(FC["local"]) == 1 and len(FC["cloud"]) == 2
              and st["usage_engine"] == "cloud" and st["fallback_from"] == "local" and st["fallback_count"] == 1
              and "local" in st["dead"], [out1, out2, len(FC["local"]), len(FC["cloud"]), st["usage_engine"]])

        # B4 显式只选云端 → 不切换
        FC.update(cloud=[], local=[], fail_cloud=True, fail_local=False)
        st = rd._mk_state(core, dict_(engine_requested="cloud", allow_cloud=True), "cloud", av)
        err4 = ""
        try:
            rd._call_model(core, st, "sys", "内容")
        except RuntimeError as e:
            err4 = str(e)
        check("B4 显式只选云端：云端失败不偷偷切本机，原样报错",
              "模拟云端超时" in err4 and len(FC["local"]) == 0 and len(FC["cloud"]) == 1
              and st["fallback_count"] == 0 and st["fallback_from"] == "", [err4, len(FC["local"])])

        # B5 两引擎都失败
        FC.update(cloud=[], local=[], fail_cloud=True, fail_local=True)
        st = rd._mk_state(core, dict_(engine_requested="auto", allow_cloud=True), "cloud", av)
        err5 = ""
        try:
            rd._call_model(core, st, "sys", "内容")
        except RuntimeError as e:
            err5 = str(e)
        check("B5 auto 两引擎都失败：错误里同时写出云端与本机的原因（便于排查）",
              "云端" in err5 and "本机" in err5 and "模拟云端超时" in err5 and "模拟本机失败" in err5
              and st["fallback_count"] == 1 and "cloud" in st["dead"] and "local" in st["dead"],
              [err5, st["fallback_count"], sorted(st["dead"].keys())])

        # B6 本机输入截断 + 回退 max_tokens
        FC.update(cloud=[], local=[], fail_cloud=True, fail_local=False)
        st = rd._mk_state(core, dict_(engine_requested="auto", allow_cloud=True), "cloud", av)
        long_user = "长" * 9000
        rd._call_model(core, st, "sys", long_user, max_tokens=1500)
        clip_ok = (len(FC["local"][0]["user"]) == rd.LOCAL_INPUT_CHARS == 8000
                   and FC["local"][0]["max_tokens"] == rd.LOCAL_FALLBACK_MAX_TOKENS == 1200
                   and FC["local"][0]["num_ctx"] == 16384 and st["local_clipped"] == 1)
        FC.update(cloud=[], local=[], fail_cloud=False, fail_local=False)
        st2 = rd._mk_state(core, dict_(engine_requested="auto", allow_cloud=True), "local", av)
        rd._call_model(core, st2, "sys", "短内容", max_tokens=1500)
        check("B6 本机调用：超长输入截到 8000 字并计数；云端回退本机时 max_tokens 封顶 1200；本机为主时保留 1500",
              clip_ok and FC["local"][0]["max_tokens"] == 1500 and len(FC["local"][0]["user"]) == 3
              and not st2.get("local_clipped"), [len(FC["local"][0]["user"]), FC["local"][0]["max_tokens"], clip_ok])

        # B7 _chat_local 请求体 num_ctx
        class _FakeResp:
            status_code = 200
            text = ""

            def json(self):
                return {"message": {"content": "本地回答"}}

        class _FakeClient:
            posts = []

            def __init__(self, *a, **k):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def post(self, url, json=None, headers=None):
                _FakeClient.posts.append({"url": url, "json": json})
                return _FakeResp()

        orig_client = rd.httpx.Client
        rd.httpx.Client = _FakeClient
        try:
            _FakeClient.posts.clear()
            out_a = orig_local({"vision_base_url": "http://127.0.0.1:11434", "vision_model": "qwen3-vl:4b",
                                "num_ctx": 16384, "vision_timeout": 5}, "S", "U", max_tokens=900)
            p_a = _FakeClient.posts[0]["json"]
            out_b = orig_local({"vision_base_url": "http://127.0.0.1:11434", "vision_model": "gemma3:4b",
                                "vision_timeout": 5}, "S", "U", max_tokens=800)
            p_b = _FakeClient.posts[1]["json"]
            check("B7 _chat_local 用配置的 num_ctx（默认 16384）且 qwen3 关闭思考；不再硬编码 8192",
                  out_a == "本地回答" and out_b == "本地回答"
                  and _FakeClient.posts[0]["url"].endswith("/api/chat")
                  and p_a["options"]["num_ctx"] == 16384 and p_a["options"]["num_predict"] == 900
                  and p_a.get("think") is False and "think" not in p_b
                  and p_b["options"]["num_ctx"] == 16384 and p_b["options"]["num_predict"] == 800,
                  [p_a.get("options"), p_b.get("options"), p_a.get("think"), p_b.get("think")])
        finally:
            rd.httpx.Client = orig_client

        # B8 _demote_engine
        st = rd._mk_state(core, dict_(engine_requested="auto", allow_cloud=True), "cloud", av)
        ok1 = rd._demote_engine(core, st, "输出格式不对")
        ok2 = rd._demote_engine(core, st, "输出格式不对")
        st_x = rd._mk_state(core, dict_(engine_requested="cloud", allow_cloud=True), "cloud", av)
        okx = rd._demote_engine(core, st_x, "输出格式不对")
        check("B8 _demote_engine：auto 下格式不对切到下一候选并计一次回退；切无可切 / 显式单引擎返回 False",
              ok1 is True and ok2 is False and st["engine"] == "local" and st["usage_engine"] == "local"
              and st["dead"]["cloud"] == "输出格式不对" and st["fallback_count"] == 1
              and st["fallback_from"] == "cloud" and st["fallback_events"][0]["reason"] == "输出格式不对"
              and okx is False and st_x["engine"] == "cloud" and st_x["fallback_count"] == 0,
              [ok1, ok2, okx, st["engine"], st["dead"], st_x["engine"]])

        # B9 _engine_view
        v = rd._engine_view({"primary_engine": "cloud", "engine": "local", "usage_engine": "local",
                             "fallback_from": "cloud", "fallback_count": 2, "local_clipped": 3,
                             "fallback_events": [{"i": i} for i in range(5)], "av": av,
                             "model_label": "本机模型X", "provider": "ollama", "model": "X",
                             "vc": {"vision_model": "gemma3:4b"}})
        v2 = rd._engine_view({"primary_engine": "cloud", "engine": "cloud", "usage_engine": "cloud", "av": av,
                              "model_label": "云端模型Y", "provider": "deepseek", "model": "Y"})
        check("B9 _engine_view：给出实际引擎 + primary + 回退来源/次数/最近 4 条事件 + 截断计数（无则不带）",
              v["kind"] == "local" and v["primary"] == "cloud" and v["fallback_from"] == "cloud"
              and v["fallback_count"] == 2 and len(v["events"]) == 4 and v["local_clipped"] == 3
              and v2["kind"] == "cloud" and v2["primary"] == "cloud" and v2["fallback_from"] == ""
              and v2["fallback_count"] == 0 and v2["events"] == [] and "local_clipped" not in v2
              and v2.get("label") == "云端模型Y",
              [v, v2])
    finally:
        rd._chat_cloud, rd._chat_local = fake_cloud, fake_local

    # ============================================================ C 失败章清单（单元）
    fu = rd._failed_units_of([
        {"chapter": 1, "title": "第一章", "part": 0, "parts": 1, "gist": "好", "error": ""},
        {"chapter": 2, "title": "第二章", "part": 1, "parts": 2, "error": "超时" * 100},
        {"chapter": 4, "title": "第四章", "part": 0, "parts": 1, "error": "本机：模型没返回"},
        "不是字典",
    ])
    check("C1 _failed_units_of 只挑出带 error 的段，带章号 / 标题 / 分块信息，错误原因截到 160 字",
          len(fu) == 2 and fu[0]["chapter"] == 2 and fu[0]["part"] == 1 and fu[0]["parts"] == 2
          and len(fu[0]["error"]) == 160 and fu[1]["chapter"] == 4 and fu[1]["title"] == "第四章"
          and fu[1]["error"] == "本机：模型没返回", fu)

    UPD = []

    def fake_update(_core, _bid, **kw):
        UPD.append(kw)
        return {}

    rd._chat_cloud, rd._chat_local = fake_cloud, fake_local
    orig_update = rd._update_book
    rd._update_book = fake_update
    try:
        ddir = os.path.join(tmp, "cards_partial")
        st = rd._mk_state(core, dict_(engine_requested="auto", allow_cloud=True, id="bk_partial"), "cloud", av)
        units = [{"chapter": i + 1, "title": "第%d章 单元" % (i + 1), "part": 0, "parts": 1,
                  "text": (POISON["mark"] if i == 3 else "") + ("正文内容%d。" % (i + 1)) * 20} for i in range(4)]
        POISON["on"] = True
        CALLS.clear()
        UPD.clear()
        cards = rd._stage_cards(core, "bk_partial", ddir, st, units, 5000)
        bad_cards = [x for x in cards if x.get("error")]
        check("C2a 一段失败（1/4）不拖垮整本：其余照常成卡，失败卡带原因并落盘缓存",
              len(cards) == 4 and len(bad_cards) == 1 and bad_cards[0]["chapter"] == 4
              and "模拟这一章读失败" in bad_cards[0]["error"]
              and os.path.isfile(os.path.join(ddir, "cards", "004.json"))
              and json.load(open(os.path.join(ddir, "cards", "004.json"), encoding="utf-8")).get("error")
              and not any("failed_units" in u for u in UPD)
              and len(rd._failed_units_of(cards)) == 1,
              [len(cards), bad_cards, [list(u.keys()) for u in UPD][:3]])

        ddir2 = os.path.join(tmp, "cards_fail")
        st = rd._mk_state(core, dict_(engine_requested="auto", allow_cloud=True, id="bk_fail"), "cloud", av)
        units2 = [{"chapter": i + 1, "title": "失败章%d" % (i + 1), "part": 0, "parts": 1,
                   "text": POISON["mark"] + "读不到的正文%d。" % (i + 1)} for i in range(2)]
        UPD.clear()
        got_code, exc_msg = "", ""
        try:
            rd._stage_cards(core, "bk_fail", ddir2, st, units2, 5000)
        except ApiError as e:
            got_code, exc_msg = e.code, e.message
        fu_writes = [u["failed_units"] for u in UPD if "failed_units" in u]
        check("C2b 失败过半 → 抛 reader_cards_failed（提示可修好后再继续读），并把失败清单写回书上",
              got_code == "reader_cards_failed" and "多数失败" in exc_msg and "继续读" in exc_msg
              and len(fu_writes) == 1 and len(fu_writes[0]) == 2
              and [f["chapter"] for f in fu_writes[0]] == [1, 2],
              [got_code, exc_msg, fu_writes])
    finally:
        rd._update_book = orig_update
        POISON["on"] = False

    # ============================================================ D 端到端
    def api_upload(name, data_bytes, meta=None):
        m = {"inline": True, "library_id": lib_id}
        if meta:
            m.update(meta)
        return c.post("/api/v1/reader/books",
                      files={"file": (name, data_bytes, "application/octet-stream")},
                      data={"meta": json.dumps(m, ensure_ascii=False)})

    def new_book(name, data_bytes, meta=None):
        r0 = api_upload(name, data_bytes, meta)
        assert r0.status_code == 201, (r0.status_code, r0.text[:300])
        return r0.json()["book"]["id"]

    def get_book(bid):
        return c.get("/api/v1/reader/books/" + bid).json()["book"]

    def run_book(bid):
        rd.process_book(core, bid)
        return get_book(bid)

    # ---- D1 auto：一章失败 → 失败清单可见 + 引擎回退可见 → 继续读只补失败章
    CALLS.clear()
    POISON["on"] = True
    bid1 = new_book("四章失败可见.txt", BOOK4_TXT, {"depth": "standard", "engine": "auto", "allow_cloud": True})
    b1 = run_book(bid1)
    eng1 = b1.get("engine") or {}
    units1 = b1.get("failed_units") or []
    check("D1a auto 模式第 4 章两引擎都失败：草稿照样产出，失败清单精确到章并带原因",
          b1["status"] == "draft" and (b1.get("stats") or {}).get("units") == 4
          and len(units1) == 1 and units1[0]["chapter"] == 4 and "补读" in units1[0]["title"]
          and "模拟这一章读失败" in units1[0]["error"] and (b1.get("stats") or {}).get("cards") == 4,
          [b1["status"], units1, (b1.get("stats") or {}).get("units")])
    check("D1b 引擎可见：主引擎云端、实际用本机、标明从云端回退与次数/事件",
          eng1.get("kind") == "local" and eng1.get("primary") == "cloud" and eng1.get("fallback_from") == "cloud"
          and eng1.get("fallback_count", 0) >= 1 and len(eng1.get("events") or []) >= 1
          and "reader_fallback" in log_actions(),
          [eng1, sorted(log_actions())[:12]])
    check("D1c 失败前已成功的章节卡走的是云端，第 4 章云端失败后本机也试过",
          any(x["who"] == "local" and POISON["mark"] in x["user"] for x in CALLS)
          and any(x["who"] == "cloud" and POISON["mark"] in x["user"] for x in CALLS), len(CALLS))

    # 继续读：只补失败章
    POISON["on"] = False
    CALLS.clear()
    rr = rd.restart_book(core, bid1, {"fresh": False})
    bq = get_book(bid1)
    check("D1d 继续读先清空失败清单与旧错误（状态回排队）",
          rr.get("started") is True and bq["status"] == "queued" and (bq.get("failed_units") or []) == []
          and not bq.get("error"), [bq["status"], bq.get("failed_units"), bq.get("error")])
    b1b = run_book(bid1)
    card_calls = [x for x in CALLS if "严谨的精读员" in x["sys"]]
    check("D1e 继续读只补第 4 章：已读好的 3 张卡命中缓存，模型调用 = 骨架1 + 补卡1 + 成稿2",
          b1b["status"] == "draft" and (b1b.get("failed_units") or []) == []
          and len(CALLS) == 4 and len(card_calls) == 1 and "补读" in card_calls[0]["user"]
          and (b1b.get("stats") or {}).get("fallback_count") == 0
          and (b1b.get("engine") or {}).get("kind") == "cloud"
          and (b1b.get("engine") or {}).get("fallback_from") == ""
          and "reader_rerun" in log_actions(),
          [b1b["status"], b1b.get("failed_units"), len(CALLS), len(card_calls), b1b.get("stats")])
    r = c.delete("/api/v1/reader/books/" + bid1)
    check("D1f 清理 D1 草稿", r.status_code == 200, r.text[:120])

    # ---- D2 显式只选云端 + 一章失败：不切换本机，但失败章照样可见
    CALLS.clear()
    POISON["on"] = True
    try:
        bid2 = new_book("四章只云端.txt", BOOK4_TXT + "\n\n（只云端附加说明。）".encode("utf-8"),
                        {"depth": "standard", "engine": "cloud", "allow_cloud": True})
        b2 = run_book(bid2)
    finally:
        POISON["on"] = False
    eng2 = b2.get("engine") or {}
    fu2 = b2.get("failed_units") or []
    check("D2 显式只选云端：不偷偷切本机；失败章仍列出来（原因写云端），无回退记录",
          b2["status"] == "draft" and len(fu2) == 1 and fu2[0]["chapter"] == 4
          and "云端" in fu2[0]["error"] and all(x["who"] == "cloud" for x in CALLS)
          and eng2.get("kind") == "cloud" and eng2.get("fallback_from") == ""
          and eng2.get("fallback_count") == 0 and len(eng2.get("events") or []) == 0,
          [b2["status"], fu2, eng2, len(CALLS)])
    c.delete("/api/v1/reader/books/" + bid2)

    # ---- D3 云端返回格式不对 → 自动降级本机
    CALLS.clear()
    BAD["garbage"] = True
    try:
        bid3 = new_book("四章格式回退.txt", BOOK4_TXT + "\n\n（格式回退附加说明。）".encode("utf-8"),
                        {"depth": "standard", "engine": "auto", "allow_cloud": True})
        b3 = run_book(bid3)
    finally:
        BAD["garbage"] = False
    cl3 = [x for x in CALLS if x["who"] == "cloud"]
    lo3 = [x for x in CALLS if x["who"] == "local"]
    eng3 = b3.get("engine") or {}
    check("D3 云端内容格式不对（非 JSON）：不整本失败，降级本机后后续调用直接走本机",
          b3["status"] == "draft" and (b3.get("failed_units") or []) == []
          and len(cl3) == 2 and len(lo3) == 6 and len(CALLS) == 8
          and eng3.get("kind") == "local" and eng3.get("primary") == "cloud"
          and eng3.get("fallback_from") == "cloud" and eng3.get("fallback_count") == 1
          and (b3.get("stats") or {}).get("fallback_count") == 1
          and eng3.get("events") and eng3["events"][0].get("reason") == "输出格式不对",
          [b3["status"], b3.get("failed_units"), len(cl3), len(lo3), eng3])
    c.delete("/api/v1/reader/books/" + bid3)

    # ============================================================ E 取字层（视觉模型兜底）
    jpeg_ink, jpeg_blank = _page_jpeg(True), _page_jpeg(False)
    check("E1 _jpeg_has_ink：有字/黑条图判有墨迹，纯白图判无墨迹，坏数据按「有墨迹」放行",
          RP._jpeg_has_ink(jpeg_ink) is True and RP._jpeg_has_ink(jpeg_blank) is False
          and RP._jpeg_has_ink(b"not-an-image") is True, [RP._jpeg_has_ink(jpeg_ink), RP._jpeg_has_ink(jpeg_blank)])

    pdf2 = make_pdf(2)
    tmp_ocr = os.path.join(tmp, "ocr")
    orig_ge = ocr_svc._get_engine
    DEAD = {"n": 0}

    def dead_engine():
        DEAD["n"] += 1
        raise ApiError("ocr_unavailable", "模拟：RapidOCR 依赖未安装", 503)

    try:
        # E2 OCR 整机不可用 → 视觉模型逐页兜底
        ocr_svc._get_engine = dead_engine
        DEAD["n"] = 0
        vcalls = []

        def vf(jpg):
            vcalls.append(len(jpg))
            return "视觉第%d页" % len(vcalls)

        w2, prog2, cache2 = [], [], os.path.join(tmp_ocr, "e2")
        texts2 = RP._pdf_ocr(pdf2, w2, on_progress=lambda d, t: prog2.append((d, t)), cache_dir=cache2, vision_fn=vf)
        check("E2 OCR 不可用且配了视觉函数：改用本机视觉模型逐页读图转写，结果写缓存 + 明确警告",
              texts2 == ["视觉第1页", "视觉第2页"] and len(vcalls) == 2 and DEAD["n"] == 1
              and any("本机 OCR 不可用" in w for w in w2) and any("本机视觉模型读图转写" in w for w in w2)
              and any("其中 2 页由本机视觉模型兜底" in w for w in w2)
              and prog2 == [(1, 2), (2, 2)]
              and open(os.path.join(cache2, "p_0001.txt"), encoding="utf-8").read() == "视觉第1页",
              [texts2, len(vcalls), DEAD["n"], w2, prog2])

        vcalls.clear()
        DEAD["n"] = 0
        w2b = []
        texts2b = RP._pdf_ocr(pdf2, w2b, cache_dir=cache2, vision_fn=vf)
        check("E2b 二次打开命中视觉兜底写下的页缓存：不再调视觉模型、不再探 OCR 引擎",
              texts2b == texts2 and vcalls == [] and DEAD["n"] == 0, [texts2b, vcalls, DEAD["n"]])

        # E3 没配视觉函数 → 照旧报 ocr_unavailable
        ok3, g3 = raises_code(lambda: RP._pdf_ocr(pdf2, [], cache_dir=os.path.join(tmp_ocr, "e3"), vision_fn=None),
                              "ocr_unavailable")
        check("E3 OCR 不可用且没配视觉函数：仍然如实抛 ocr_unavailable（旧行为不变）", ok3, g3)

        # E4 真实 recognizer 认不出字（空结果）+ 页面有墨迹 → 视觉模型只救有墨迹的页
        orig_rec = ocr_svc.recognize
        pdf3 = make_pdf(3, blank_idx=(1,))   # 第 2 页纯空白
        try:
            ocr_svc.recognize = lambda raw: {"text": "", "lines": [], "count": 0, "elapsed_ms": 1}
            vc = []

            def vf4(jpg):
                vc.append(1)
                return "看出来的字%d" % len(vc)

            w4, cache4 = [], os.path.join(tmp_ocr, "e4")
            texts4 = RP._pdf_ocr(pdf3, w4, cache_dir=cache4, vision_fn=vf4)
            check("E4 OCR 返回空：有墨迹的页交视觉模型救回，纯空白页跳过（不瞎猜）",
                  texts4 == ["看出来的字1", "", "看出来的字2"] and len(vc) == 2
                  and any("其中 2 页改由本机视觉模型读图转写" in w for w in w4),
                  [texts4, len(vc), w4])
        finally:
            ocr_svc.recognize = orig_rec

        # E5 页数封顶 + 视觉也没读出的页计入失败提示
        old_max = RP.MAX_VISION_OCR_PAGES
        try:
            RP.MAX_VISION_OCR_PAGES = 2
            pdf4 = make_pdf(4)
            calls5 = []

            def vf5(jpg):
                calls5.append(1)
                return "" if len(calls5) == 1 else "视觉字"

            w5, cache5 = [], os.path.join(tmp_ocr, "e5")
            texts5 = RP._pdf_ocr(pdf4, w5, cache_dir=cache5, vision_fn=vf5)
            check("E5 视觉兜底封顶（MAX_VISION_OCR_PAGES）：最多处理前 N 页其余留空并警告；没读出的页计数提示",
                  len(calls5) == 2 and texts5 == ["", "视觉字", "", ""]
                  and any("最多处理前 2 页" in w for w in w5)
                  and any("1 页没读出文字" in w for w in w5),
                  [texts5, len(calls5), w5])
        finally:
            RP.MAX_VISION_OCR_PAGES = old_max

        # E6 parse_document 全链路：扫描版 PDF + OCR 不可用 → 视觉模型读图成书
        page_txt = ["第一章 视觉读图开始\n\n" + "这是本机视觉模型读出来的第一页正文。" * 8,
                    "第二章 视觉读图继续\n\n" + "这是本机视觉模型读出来的第二页正文。" * 8]
        idx6 = [0]

        def vf6(jpg):
            t = page_txt[min(idx6[0], 1)]
            idx6[0] += 1
            return t

        r6 = RP.parse_document(pdf2, "扫描书.pdf", ocr_cache_dir=os.path.join(tmp_ocr, "e6"), vision_fn=vf6)
        check("E6 parse_document 全链路：扫描 PDF → OCR 不可用 → 视觉模型转写 → 正常解析出正文与提示",
              r6["format"] == "pdf" and r6["ocr"] is True and r6["ocr_pages"] == 2 and r6["chapters_count"] >= 1
              and "视觉模型读出来" in r6["fulltext"]
              and any("视觉模型" in w for w in r6["warnings"]),
              [r6.get("format"), r6.get("ocr"), r6.get("ocr_pages"), r6.get("chapters_count"), r6.get("warnings")])
    finally:
        ocr_svc._get_engine = orig_ge

    # E7 _vision_ocr_fn 开关 / 地址 / 回环校验
    class _FakeCore:
        def __init__(self, vc):
            self.vc = vc

        def get_vision_config(self):
            return self.vc

    base_vc = {"vision_enabled": True, "vision_base_url": "http://127.0.0.1:11434", "vision_model": "gemma3:4b",
               "outbound_enabled": False}
    f_dis = rd._vision_ocr_fn(_FakeCore(dict(base_vc, vision_enabled=False)))
    f_loop = rd._vision_ocr_fn(_FakeCore(base_vc))
    f_remote_nc = rd._vision_ocr_fn(_FakeCore(dict(base_vc, vision_base_url="http://192.168.1.9:11434")))
    f_remote_ok = rd._vision_ocr_fn(_FakeCore(dict(base_vc, vision_base_url="http://192.168.1.9:11434",
                                                   outbound_enabled=True)))
    f_badurl = rd._vision_ocr_fn(_FakeCore(dict(base_vc, vision_base_url="ftp://x")))
    f_nomodel = rd._vision_ocr_fn(_FakeCore(dict(base_vc, vision_model="")))
    f_real = rd._vision_ocr_fn(core)
    check("E7 _vision_ocr_fn：关闭/没模型/非 http 地址返回 None；本机回环可用；局域网模型需允许出站；真实配置可用",
          f_dis is None and callable(f_loop) and f_remote_nc is None and callable(f_remote_ok)
          and f_badurl is None and f_nomodel is None and callable(f_real),
          [f_dis, bool(f_loop), f_remote_nc, bool(f_remote_ok), f_badurl, f_nomodel, bool(f_real)])

    # E8 _vision_page_text 请求体
    class _VResp:
        def __init__(self, status, text="", body=None):
            self.status_code = status
            self.text = text
            self._body = body or {}

        def json(self):
            return self._body

    class _VClient:
        posts = []
        reply = {}

        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, url, json=None, headers=None):
            _VClient.posts.append({"url": url, "json": json})
            return _VResp(_VClient.reply.get("status", 200), _VClient.reply.get("text", ""),
                          _VClient.reply.get("body", {}))

    orig_client = rd.httpx.Client
    rd.httpx.Client = _VClient
    try:
        _VClient.posts.clear()
        _VClient.reply = {"status": 200, "body": {"message": {"content": "\u003cthink\u003e\u601d\u8003\u8fc7\u7a0b\u003c/think\u003e\u9010\u5b57\u8f6c\u5199\u7684\u6b63\u6587"}}}
        out8 = rd._vision_page_text({"vision_base_url": "http://127.0.0.1:11434/", "vision_model": "qwen3-vl:4b",
                                     "vision_timeout": 5}, b"jpegbytes")
        p8 = _VClient.posts[0]
        j8 = p8["json"]
        _VClient.reply = {"status": 200, "body": {"message": {"content": "\u666e\u901a\u8f6c\u5199"}}}
        out8b = rd._vision_page_text({"vision_base_url": "http://127.0.0.1:11434", "vision_model": "gemma3:4b",
                                      "vision_timeout": 5}, b"jpegbytes")
        j8b = _VClient.posts[1]["json"]
        _VClient.reply = {"status": 500, "text": "boom"}
        err8 = ""
        try:
            rd._vision_page_text({"vision_base_url": "http://127.0.0.1:11434", "vision_model": "gemma3:4b",
                                  "vision_timeout": 5}, b"jpegbytes")
        except RuntimeError as e:
            err8 = str(e)
        check("E8 _vision_page_text：POST /api/chat，图片 base64 放 messages[].images，num_ctx 8192 / num_predict 2048，"
              "qwen3 关思考并剥离思考块；HTTP 500 报中文错误",
              out8 == "\u9010\u5b57\u8f6c\u5199\u7684\u6b63\u6587" and out8b == "\u666e\u901a\u8f6c\u5199"
              and p8["url"] == "http://127.0.0.1:11434/api/chat"
              and j8["model"] == "qwen3-vl:4b"
              and j8["messages"][0]["images"] == [base64.b64encode(b"jpegbytes").decode("ascii")]
              and j8["messages"][0]["content"] == rd._VISION_OCR_PROMPT
              and j8["options"] == {"temperature": 0, "num_ctx": 8192, "num_predict": 2048}
              and j8.get("think") is False and "think" not in j8b
              and "HTTP 500" in err8 and "本机视觉模型" in err8,
              [out8, out8b, p8["url"], j8.get("options"), j8.get("think"), err8])
    finally:
        rd.httpx.Client = orig_client

    shutil.rmtree(tmp, ignore_errors=True)

    print("\n========================================================")
    print("PASS %d / FAIL %d" % (len(PASS), len(FAIL)))
    if FAIL:
        print("FAILED:", FAIL)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
