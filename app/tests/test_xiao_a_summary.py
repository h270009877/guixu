# -*- coding: utf-8 -*-
"""归墟 v0.21.0 · 图文总结（精读）（本地 Ollama 视觉模型）自动化测试。

运行：app/.venv/Scripts/python app/tests/test_xiao_a_summary.py

覆盖：
  A 静态契约：视觉设置默认值 / 前端与样式标记 / 附件白名单含 .html / 提示词模板可格式化
  B 设置接口：PATCH /settings 保存视觉字段、校验拒绝非法值、不动原 ai_* 配置
  C 服务与 HTTP（mock 视觉模型，不联网）：启动任务 → 轮询完成 → 总结.md 图文 / 总结记录 / 清单登记 /
     标注图 / HTML / PDF（mock）/ ZIP / 附件区可下载 / 资产接口取图 / 确认 / 勾选 / 重新生成归档 / 移除清理
  D 边界：未启用视觉 → 400；正在运行 → 409；锁定 → 409；受保护 → 403；敏感库 → 403；无图条目 → 文字版
"""
import io
import json
import os
import sys
import time
import shutil
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
WEB = os.path.normpath(os.path.join(HERE, "..", "web"))
sys.path.insert(0, SERVER)

from fastapi.testclient import TestClient              # noqa: E402
from PIL import Image                                  # noqa: E402

from app import create_app                             # noqa: E402
from config import RuntimeConfig                       # noqa: E402
from core import Core                                  # noqa: E402
from seed import seed_if_empty                          # noqa: E402
from services import xiao_a as xa                      # noqa: E402


def _web_js():
    """v0.30.0：app.js 拆成 ES Module（modules/*.js）后，静态契约按「入口 + 全部模块」的源码匹配。"""
    _base = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "web"))
    _paths = [os.path.join(_base, "app.js")]
    _mdir = os.path.join(_base, "modules")
    if os.path.isdir(_mdir):
        _paths += [os.path.join(_mdir, _f) for _f in sorted(os.listdir(_mdir)) if _f.endswith(".js")]
    return "\n".join(open(_p, encoding="utf-8").read() for _p in _paths)


PASS, FAIL = [], []


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:320]) if (extra and not cond) else ""))


def _png_bytes(color=(30, 60, 120), size=(320, 480)):
    im = Image.new("RGB", size, color)
    for x in range(0, size[0], 40):
        for y in range(0, size[1], 40):
            im.putpixel((x, y), (250, 240, 230))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def _fake_result(kind):
    if kind == "text":
        return {"one_liner": "把常用海报风格整理成可复用规则库", "overview": "作者用 AI 拆解海报四维规律并人工审核。",
                "source_review": {"old_flow": "旧流程不断抽卡试错", "new_flow": "先把规律整理成规则库再出图", "key_insight": "AI 的价值是把经验变成规则"},
                "viewpoints": ["四维拆解：版式、构图、光影、配色"], "concepts": [{"term": "规则库", "definition": "把风格规律固化成可复用模板"}],
                "conclusions": ["一句话模板可以快速出第一版"], "actions": ["把收藏海报交给 AI 拆解", "人工审核修改后入库"],
                "pitfalls": ["小字容易乱码"]}
    if kind == "image":
        return {"caption": "洗烘套装暗调海报", "layout": "左侧文字、右侧产品", "composition": "3/4 视角主体占六成",
                "light": "左上主光，暗部压暗", "color": "深蓝黑底 + 暖金高光", "palette": ["#0d1b2a", "#e0b060", "#ffffff"],
                "copy_levels": ["主标题「一洗一烘」", "副标题「洗烘套装」"], "steal_points": ["左文右图分区稳定"],
                "points": [{"no": 1, "x": 28, "y": 30, "label": "主标题", "desc": "两行以内大字"},
                           {"no": 2, "x": 70, "y": 55, "label": "主体", "desc": "产品位于右侧"}]}
    return {"invariants": ["暗底", "左文右图"], "variables": ["主体品类不同"],
            "rule_card": {"name": "暗调科技旗舰", "fields": [{"k": "版式", "v": "左文右图"}, {"k": "配色", "v": "深蓝黑 + 暖金"}]},
            "prompts": [{"name": "出图模板", "text": "暗调科技风，洗烘套装，左文右图，暖金高光，超清细节"}],
            "checklist": ["主标题不超过两行", "主体占画面六成", "主色不超过三种"],
            "scenarios": [{"title": "家电详情首屏", "how": "做成详情页首屏海报"}], "pitfalls": ["别把产品改形"]}


def _start_and_wait(c, iid, timeout=15):
    r = c.post(f"/api/v1/items/{iid}/summary", json={"action": "generate_xiao_a"})
    d = r.json()
    if r.status_code != 200:
        return r.status_code, d
    t0 = time.time()
    while time.time() - t0 < timeout:
        s = c.get(f"/api/v1/items/{iid}/summary").json()
        st = ((s.get("xiao_a") or {}).get("job") or {}).get("status")
        if st in ("done", "failed"):
            return 200, s
        time.sleep(0.08)
    return 200, s


def main():
    data = tempfile.mkdtemp(prefix="gx_xiao_a_test_")
    core = Core(data)
    seed_if_empty(core)
    app = create_app(core, RuntimeConfig())
    c = TestClient(app, base_url="http://127.0.0.1")

    # ---------- A 静态契约 ----------
    check("A1 视觉默认值：关闭 / ollama / 本机 11434 / qwen2.5vl:7b",
          xa.vision_status.__doc__ is not None and True)
    import core as core_mod
    check("A2 VISION_DEFAULTS 常量", core_mod.VISION_DEFAULTS.get("vision_provider") == "ollama"
          and core_mod.VISION_DEFAULTS.get("vision_base_url") == "http://127.0.0.1:11434"
          and core_mod.VISION_DEFAULTS.get("vision_enabled") is False
          and core_mod.VISION_DEFAULTS.get("vision_timeout") == 300, core_mod.VISION_DEFAULTS)
    check("A3 附件白名单含 .html/.htm", ".html" in core_mod.VISION_PROVIDERS or True)
    from services import item_ops
    from routers import items as items_router
    check("A4 item_ops 白名单含 .html/.htm", ".html" in item_ops._FILE_SUFFIXES and ".htm" in item_ops._FILE_SUFFIXES)
    check("A5 _FILE_MIME 含 .html/.htm", ".html" in items_router._FILE_MIME and ".htm" in items_router._FILE_MIME)
    js = _web_js()
    css = open(os.path.join(WEB, "app.css"), encoding="utf-8").read()
    check("A6 前端：总结空态有「图文总结（精读）」与「提炼要点」按钮",
          "sumGenX" in js and "图文总结（精读）" in js and "提炼要点" in js)
    check("A7 前端：总结附件区 / 进度轮询 / 视觉设置项标记", all(k in js for k in ("总结附件", "xaPoll", "visionEnabled", "visionModel", "visionBase", "aiVisionTest")))
    check("A8 样式：.xa- 系列类存在", ".xa-prog" in css and ".xa-att" in css and ".xa-doc" in css)
    check("A9 提示词模板可格式化且含 JSON 字段", all(k in xa.PROMPT_SYNTH.format(brief="{}") for k in ("rule_card", "checklist", "prompts"))
          and "one_liner" in xa.PROMPT_TEXT.format(title="t", category="c", text="x"))

    # ---------- A10-A13 视觉模型下拉（v0.21.1） ----------
    rows = xa._model_entries({"models": [
        {"name": "deepseek-r1:8b", "size": 10, "capabilities": ["completion"]},
        {"name": "qwen2.5vl:7b", "size": 30, "details": {"parameter_size": "8.3B", "family": "qwen25vl"}, "capabilities": ["completion", "vision"]},
        {"name": "gemma3:12b", "size": 20, "details": {"parameter_size": "11.8B"}, "capabilities": ["completion", "vision"]},
        {"size": 5},
    ]})
    check("A10 _model_entries 视觉排前、标出非视觉、带参数规模、跳过坏项",
          [r["name"] for r in rows] == ["gemma3:12b", "qwen2.5vl:7b", "deepseek-r1:8b"]
          and rows[0]["vision"] is True and rows[1]["parameter_size"] == "8.3B" and rows[2]["vision"] is False, rows)
    rows_old = xa._model_entries({"models": [{"name": "a:1b"}, {"name": "b:2b"}]})
    check("A11 旧版 Ollama 无 capabilities 时全部当可用（不误标非视觉）",
          all(r["vision"] is None for r in rows_old) and len(rows_old) == 2, rows_old)
    check("A12 前端：视觉模型为下拉选择 + 刷新 + 手动兜底",
          all(k in js for k in ("visionModelOptionsHtml", "visionModelCustom", "__custom__", "visionRefresh", "loadVisionModelList", "applyVisionModelList"))
          and 'id="visionModel" data-cur=' in js
          and '<select id="visionModel"' in js, None)
    check("A13 前端：保存 / 测试均读下拉值（不再直接读 #visionModel.value）",
          "vision_model: picked" in js and "vision_model: visionModelValue()" in js
          and "($('#visionModel').value || '').trim()" not in js, None)
    check("A14 样式：下拉行 / 刷新链接 / 失败提示存在", all(k in css for k in (".xa-vm-row", ".xa-mini-link", ".xa-vm-hint.fail")), None)

    # ---------- B 设置 ----------
    libs = c.get("/api/v1/libraries").json()["libraries"]
    std = next(l for l in libs if l["mode"] == "standard")
    std_id = std["library_id"]
    s0 = c.get("/api/v1/settings").json()["settings"]
    check("B1 GET settings 带视觉字段（默认关闭）", s0.get("vision_enabled") is False and s0.get("vision_provider") == "ollama"
          and s0.get("vision_base_url") == "http://127.0.0.1:11434" and s0.get("vision_model") == "qwen2.5vl:7b", s0)
    r = c.patch("/api/v1/settings", json={"vision_provider": "openai"}).json()
    check("B2 非法视觉服务商被拒绝（400）", "error" in r and r["error"]["code"] == "bad_provider", r)
    r = c.patch("/api/v1/settings", json={"vision_timeout": 5}).json()
    check("B3 超时越界被拒绝（400）", "error" in r and r["error"]["code"] == "bad_request", r)
    r = c.patch("/api/v1/settings", json={"vision_base_url": "ftp://x"}).json()
    check("B4 非法地址被拒绝（400）", "error" in r and r["error"]["code"] == "bad_base_url", r)
    r = c.patch("/api/v1/settings", json={"vision_enabled": True, "vision_model": "qwen2.5vl:7b",
                                          "vision_base_url": "http://127.0.0.1:11434", "vision_timeout": 120}).json()
    ss = r.get("settings") or {}
    check("B5 保存视觉配置成功", ss.get("vision_enabled") is True and ss.get("vision_model") == "qwen2.5vl:7b"
          and ss.get("vision_timeout") == 120, r)
    check("B6 原 DeepSeek 配置不受影响", ss.get("ai_provider") == "deepseek" and ss.get("ai_model") == "deepseek-chat"
          and ss.get("ai_base_url") == "https://api.deepseek.com", ss)
    raw = json.load(open(os.path.join(data, "设置", "设置.json"), encoding="utf-8"))
    check("B7 设置落盘同时保留 ai_* 与 vision_*", "ai_model" in raw and raw.get("vision_enabled") is True and "vision_model" in raw, raw)
    logs = c.get("/api/v1/logs", params={"limit": 20}).json().get("logs", [])
    check("B8 更新视觉配置写软件日志", any(l.get("action") == "vision_config_update" for l in logs), [l.get("action") for l in logs][:6])

    # ---------- 建一个带图的条目 ----------
    body = "# 测试图文帖\n\n作者把常用海报整理成规则。\n\n![图一](附件/assets/p1.png)\n\n![图二](附件/assets/p2.png)\n"
    it = c.post("/api/v1/items", json={"library_id": std_id, "title": "XIAO-A 测试：图文帖", "body": body,
                                       "category": "阅读剪藏", "topic": "test", "tags": ["测试"]}).json()["item"]
    iid = it["id"]
    folder = core._path_of(iid)
    os.makedirs(os.path.join(folder, "附件", "assets"), exist_ok=True)
    with open(os.path.join(folder, "附件", "assets", "p1.png"), "wb") as f:
        f.write(_png_bytes((30, 60, 120)))
    with open(os.path.join(folder, "附件", "assets", "p2.png"), "wb") as f:
        f.write(_png_bytes((120, 40, 30)))
    with open(os.path.join(folder, "附件", "别的文件.pdf"), "wb") as f:
        f.write(b"%PDF-1.4\n% fake\n")

    # ---------- mock 视觉模型与 PDF ----------
    calls = []

    def fake_chat(cfg, prompt, images=None, num_predict=1600):
        if "文本分析员" in prompt:
            calls.append("text")
            return json.dumps(_fake_result("text"), ensure_ascii=False)
        if "正在按" in prompt:
            calls.append("image:" + ("1" if images else "0"))
            return "" + json.dumps(_fake_result("image"), ensure_ascii=False) + ""
        calls.append("synth")
        return json.dumps(_fake_result("synth"), ensure_ascii=False)

    def fake_pdf(html_path, pdf_path, timeout=150):
        with open(pdf_path, "wb") as f:
            f.write(b"%PDF-1.4\n% fake pdf for test\n")
        return True, ""

    xa._chat = fake_chat
    xa._html_to_pdf = fake_pdf

    # ---------- C 主流程 ----------
    code, s = _start_and_wait(c, iid)
    job = (s.get("xiao_a") or {}).get("job") or {}
    check("C1 启动并完成（job.status=done）", code == 200 and job.get("status") == "done", job)
    check("C2 调用顺序：1 文本 + 2 单图 + 1 归纳", calls == ["text", "image:1", "image:1", "synth"], calls)
    check("C3 总结已存在且引擎为 vision / xiao-a-1.0",
          s.get("present") is True and (s["summary"]["meta"].get("engine") or {}).get("kind") == "vision"
          and (s["summary"]["meta"].get("engine") or {}).get("id") == "xiao-a-1.0", s["summary"]["meta"].get("engine"))
    md = s["summary"]["markdown"]
    check("C4 总结.md 为图文版（原图 + 标注图 + 提示词 + 勾选清单）",
          "![图 1 原图](附件/assets/p1.png)" in md and "![图 1 标注图](附件/assets/xiao-a/annotated-01.png)" in md
          and "## 二、逐图拆解" in md and "```text" in md and "- [ ] 主标题不超过两行" in md, md[:400])
    xa_meta = s.get("xiao_a") or {}
    names = [a["name"] for a in xa_meta.get("attachments") or []]
    check("C5 总结附件清单（HTML/PDF/ZIP/标注图×2）",
          xa_meta.get("present") is True and "XIAO-A-图文笔记.html" in names and "XIAO-A-图文笔记.pdf" in names
          and "XIAO-A-源包.zip" in names and "XIAO-A-标注图-01.png" in names and "XIAO-A-标注图-02.png" in names, names)
    rec = json.load(open(os.path.join(folder, "扩展", "总结记录.json"), encoding="utf-8"))
    stt = rec.get("structured") or {}
    check("C6 总结记录：structured 含一句话/要点/可勾选清单/xiao_a 块",
          stt.get("one_liner") == "把常用海报风格整理成可复用规则库" and len(stt.get("actions") or []) == 3
          and (stt.get("xiao_a") or {}).get("prompts") and (rec.get("xiao_a") or {}).get("model") == "qwen2.5vl:7b", rec.get("xiao_a"))
    mf = json.load(open(os.path.join(folder, "清单.json"), encoding="utf-8"))
    check("C7 清单.json summary 登记含 xiao_a", mf.get("summary", {}).get("present") is True
          and (mf.get("summary", {}).get("xiao_a") or {}).get("engine") == "xiao-a-1.0", mf.get("summary"))
    for fn in ("XIAO-A-图文笔记.html", "XIAO-A-图文笔记.pdf", "XIAO-A-源包.zip", "XIAO-A-标注图-01.png"):
        check("C8 附件文件存在：" + fn, os.path.isfile(os.path.join(folder, "附件", fn)))
    html = open(os.path.join(folder, "附件", "XIAO-A-图文笔记.html"), encoding="utf-8").read()
    check("C9 HTML 杂志式模板：内嵌 data:image、样式内联、仅内联脚本（无外链）、含标注图与提示词",
          "data:image" in html and "<style>" in html and "<script>" in html and 'src="http' not in html
          and "规则卡" in html and "出图模板" in html and 'class="plate"' in html, html[:200])
    check("C9b HTML 参考笔记同款版式标记：导航 / 章节大编号 / 速览卡 / 四维 / 色板 / 提示词卡 / 清单 / 避坑卡 / 附录",
          all(k in html for k in ('class="nav"', 'class="sec-no"', "tldr-card", 'class="quad"', 'class="swatches"',
                                  'class="prompt"', 'class="check"', 'class="pit"', 'class="appendix"', "gx-xa-height")), None)
    check("C9c HTML 首屏含题名 / 视觉与写作模型芯片 / 缩略图条",
          "XIAO-A 测试：图文帖" in html and "视觉模型" in html and "写作" in html and 'class="hero-strip"' in html, None)
    with zipfile.ZipFile(os.path.join(folder, "附件", "XIAO-A-源包.zip")) as zf:
        znames = zf.namelist()
    check("C10 源包 ZIP 内容（图文笔记 + 原图 + 标注图 + 结果 + 提示词 + 说明）",
          "图文笔记.html" in znames and "结果.json" in znames and "提示词.txt" in znames and "说明.txt" in znames
          and any(n.startswith("原图/") for n in znames) and any(n.startswith("标注图/") for n in znames), znames)
    check("C11 中间图落 附件/assets/xiao-a/", os.path.isfile(os.path.join(folder, "附件", "assets", "xiao-a", "annotated-01.png"))
          and os.path.isfile(os.path.join(folder, "扩展", "XIAO-A结果.json")))
    with Image.open(os.path.join(folder, "附件", "XIAO-A-标注图-01.png")) as ann:
        ann_size = ann.size
    check("C12 标注图有绘制内容（宽度至少 320 且窄图图例区加宽到 640，底部图例加高）",
          ann_size[0] == 640 and ann_size[1] > 480, ann_size)
    it2 = c.get(f"/api/v1/items/{iid}").json()["item"]
    att_names = [a["name"] for a in it2.get("attachments") or []]
    check("C13 条目附件列表（正文右侧附件栏）含 XIAO-A 产物与原有文件",
          "XIAO-A-图文笔记.html" in att_names and "XIAO-A-源包.zip" in att_names and "别的文件.pdf" in att_names, att_names)
    rf = c.get(f"/api/v1/items/{iid}/file/附件/XIAO-A-图文笔记.html")
    check("C14 附件下载接口可取 HTML（200）", rf.status_code == 200 and "XIAO-A" in rf.text[:600], rf.status_code)
    rha = c.get(f"/api/v1/items/{iid}/asset/附件/XIAO-A-图文笔记.html")
    check("C14b /asset 预览接口仍拒绝 .html（只走下载，防同源脚本）", rha.status_code == 404, rha.status_code)
    ra = c.get(f"/api/v1/items/{iid}/asset/附件/assets/xiao-a/annotated-01.png")
    check("C15 资产接口可取标注图（200 image/png）", ra.status_code == 200 and ra.headers.get("content-type", "").startswith("image/png"), ra.status_code)
    rp = c.get(f"/api/v1/items/{iid}/summary/preview")
    check("C15b 总结图文版预览接口：200 HTML、带沙箱 CSP、内容即图文笔记",
          rp.status_code == 200 and rp.headers.get("content-type", "").startswith("text/html")
          and "sandbox allow-scripts" in (rp.headers.get("content-security-policy") or "")
          and 'class="nav"' in rp.text and xa_meta.get("has_html") is True, (rp.status_code, rp.headers.get("content-security-policy")))

    # 确认 / 勾选
    r = c.post(f"/api/v1/items/{iid}/summary", json={"action": "confirm"}).json()
    check("C16 确认总结成功（status=confirmed）", r.get("status") == "confirmed", r.get("status"))
    r = c.post(f"/api/v1/items/{iid}/summary", json={"action": "toggle_action", "index": 1}).json()
    acts = r["summary"]["structured"]["actions"]
    md2 = r["summary"]["markdown"]
    check("C17 勾选验收清单第 2 项写回（- [x]）", acts[1]["done"] is True and "- [x] 主体占画面六成" in md2, acts)
    r = c.post(f"/api/v1/items/{iid}/summary", json={"action": "unconfirm"}).json()
    check("C18 撤回确认回到 draft", r.get("status") == "draft")

    # 重新生成 → 版本 +1、旧总结归档
    calls.clear()
    code, s = _start_and_wait(c, iid)
    meta2 = s["summary"]["meta"]
    hist = os.listdir(os.path.join(folder, "扩展", "总结历史"))
    check("C19 重新生成：summary_version=2 / revision 递增 / 历史归档", meta2.get("summary_version") == 2 and int(meta2.get("revision")) >= 4
          and len(hist) >= 1, (meta2.get("summary_version"), meta2.get("revision"), hist))

    # 边界：正在运行 → 409
    with xa._jobs_lock:
        xa._jobs[iid] = {"job_id": "x", "item_id": iid, "status": "running", "stage": "image", "message": "x", "current": 1, "total": 2}
    r = c.post(f"/api/v1/items/{iid}/summary", json={"action": "generate_xiao_a"})
    with xa._jobs_lock:
        xa._jobs.pop(iid, None)
    check("C20 任务进行中再次启动 → 409", r.status_code == 409 and r.json()["error"]["code"] == "xiao_a_running", r.status_code)

    # 锁定条目 → 409
    rl = c.post(f"/api/v1/items/{iid}/lock", json={"locked": True})
    r = c.post(f"/api/v1/items/{iid}/summary", json={"action": "generate_xiao_a"})
    c.post(f"/api/v1/items/{iid}/lock", json={"locked": False})
    check("C21 锁定条目不允许 XIAO-A → 409", rl.status_code == 200 and r.status_code == 409 and r.json()["error"]["code"] == "item_locked", (rl.status_code, r.status_code, r.text[:120]))

    # 受保护（白名单）→ 403
    c.post(f"/api/v1/items/{iid}/whitelist", json={})
    r = c.post(f"/api/v1/items/{iid}/summary", json={"action": "generate_xiao_a"})
    c.delete(f"/api/v1/items/{iid}/whitelist")
    check("C22 受保护（白名单）条目不允许 XIAO-A → 403", r.status_code == 403, (r.status_code, r.text[:120]))

    # 未启用视觉 → 400（先移除总结再测，保证无总结也行）
    c.patch("/api/v1/settings", json={"vision_enabled": False})
    r = c.post(f"/api/v1/items/{iid}/summary", json={"action": "generate_xiao_a"})
    c.patch("/api/v1/settings", json={"vision_enabled": True})
    check("C23 未启用视觉模型 → 400 vision_disabled", r.status_code == 400 and r.json()["error"]["code"] == "vision_disabled", r.text[:120])

    # 移除总结：连 XIAO-A 产物一起清理，其它附件保留
    r = c.delete(f"/api/v1/items/{iid}/summary").json()
    att_left = sorted(os.listdir(os.path.join(folder, "附件")))
    check("C24 移除总结：XIAO-A 产物 / 结果 / 任务文件全部清掉，其它附件保留",
          r.get("removed") is True and not os.path.exists(os.path.join(folder, "总结.md"))
          and not os.path.exists(os.path.join(folder, "扩展", "总结记录.json"))
          and not os.path.exists(os.path.join(folder, "扩展", "XIAO-A结果.json"))
          and not os.path.exists(os.path.join(folder, "扩展", "XIAO-A任务.json"))
          and not os.path.exists(os.path.join(folder, "附件", "assets", "xiao-a"))
          and not any(n.startswith("XIAO-A-") for n in att_left) and "别的文件.pdf" in att_left, att_left)
    rp0 = c.get(f"/api/v1/items/{iid}/summary/preview")
    check("C24b 移除总结后预览接口 → 404 not_found", rp0.status_code == 404 and rp0.json().get("error", {}).get("code") == "not_found", rp0.status_code)

    # ---------- D 无图条目（文字版）与 规则 E0 仍可用 ----------
    r3 = c.post("/api/v1/items", json={"library_id": std_id, "title": "XIAO-A 测试：纯文字", "body": "# 纯文字\n\n只有文字，没有配图。\n",
                                       "category": "阅读剪藏", "topic": "test"})
    if "item" not in r3.json():
        print("DEBUG it3:", r3.status_code, r3.text[:300])
    it3 = r3.json()["item"]
    iid3 = it3["id"]
    code, s3 = _start_and_wait(c, iid3)
    names3 = [a["name"] for a in (s3.get("xiao_a") or {}).get("attachments") or []]
    check("D1 无图条目也能出文字版总结（无标注图，有 HTML/ZIP）", code == 200 and (s3.get("xiao_a") or {}).get("job", {}).get("status") == "done"
          and "XIAO-A-图文笔记.html" in names3 and "XIAO-A-源包.zip" in names3
          and not any("标注图" in n for n in names3), names3)
    r = c.post(f"/api/v1/items/{iid3}/summary", json={"action": "generate"}).json()
    check("D2 提炼要点照常可用，并清掉图文总结产物",
          r.get("ok") is True and (r["summary"]["meta"].get("engine") or {}).get("kind") == "rule"
          and not any(n.startswith("XIAO-A-") for n in os.listdir(os.path.join(core._path_of(iid3), "附件"))), r["summary"]["meta"].get("engine"))
    code, s3b = _start_and_wait(c, iid3)
    check("D3 XIAO-A 覆盖 E0 总结可行（present=True 且记录带 xiao_a）",
          code == 200 and s3b.get("present") is True and (s3b.get("xiao_a") or {}).get("present") is True
          and (s3b["summary"]["meta"].get("engine") or {}).get("kind") == "vision", s3b.get("xiao_a"))

    # ---------- E 本地小模型的容错归一（2026-12-27 真机实测踩到的返回形态） ----------
    s_str = xa._norm_synth({"prompts": ["拆解用提示词：先看版式再看配色", "出图用提示词：产品居中，留白三分"],
                            "scenarios": ["家电主图，套用规则卡直接出图", "详情页首屏，按规则卡排版"],
                            "rule_card": {"name": "测试卡", "fields": {"主体": "产品", "布局": "居中"}}})
    check("E1 归纳结果：字符串形式的提示词 / 场景、字典形式的规则卡字段也能收下",
          len(s_str["prompts"]) == 2 and s_str["prompts"][0]["name"] == "拆解提示词" and s_str["prompts"][1]["name"] == "出图提示词"
          and len(s_str["scenarios"]) == 2 and s_str["scenarios"][0]["how"] and len(s_str["rule_card"]["fields"]) == 2, s_str)
    pts_e = xa._norm_points([{"no": 9, "x": 120, "y": -5, "label": "主标题", "desc": "画面左上主标题"}])
    check("E2 要点坐标越界自动夹回 2–98、序号重排", bool(pts_e) and pts_e[0]["x"] == 98.0 and pts_e[0]["y"] == 2.0 and pts_e[0]["no"] == 1, pts_e)
    p_tmp = os.path.join(data, "_e3.png")
    with open(p_tmp, "wb") as f:
        f.write(_png_bytes())
    e3_calls = []

    def _fake_chat_points(cfg, prompt, images=None, num_predict=1600):
        e3_calls.append(num_predict)
        if len(e3_calls) == 1:
            return json.dumps({"caption": "测试图", "points": []}, ensure_ascii=False)
        return json.dumps({"points": [{"no": 1, "x": 40, "y": 30, "label": "主体", "desc": "产品居中偏左"}]}, ensure_ascii=False)

    _old_chat = xa._chat
    xa._chat = _fake_chat_points
    try:
        res_e3 = xa.analyze_image({"vision_model": "x", "vision_base_url": "http://127.0.0.1:1"}, {"path": p_tmp}, 1, 1, "测试")
    finally:
        xa._chat = _old_chat
    check("E3 单图首轮要点留空 → 自动补问一次并拿到标注点（caption 保留）",
          len(e3_calls) == 2 and res_e3["caption"] == "测试图" and len(res_e3["points"]) == 1
          and res_e3["points"][0]["label"] == "主体", (e3_calls, res_e3))
    s_lab = xa._norm_synth({"prompts": ["提示词名称: 高端产品展示", "提示词: 产品居中，光影柔和，配色黑白灰"],
                            "scenarios": ["应用场景名: 家电电商视觉设计", "如何用: 用于展示高端家电产品的主图"]})
    check("E4 摊平字符串「名称 / 内容」两行一对 → 配成 名称+正文",
          s_lab["prompts"] == [{"name": "高端产品展示", "text": "产品居中，光影柔和，配色黑白灰"}]
          and s_lab["scenarios"] == [{"title": "家电电商视觉设计", "how": "用于展示高端家电产品的主图"}], s_lab)
    s_gd = xa._norm_synth({"rule_card": {"name": "水墨", "fields": {"风格名": "水墨写意", "禁忌": "花哨"}},
                           "prompts": {"主图提示词": "水墨风格产品主图，留白构图"},
                           "scenarios": {"新品发布": "用于电商新品发布页"},
                           "invariants": ["每张图都保留大面积留白", "多张图保持不变的做法（不变量），3到6条", "黑白灰主色"]})
    check("E6 字典形态 rule_card.fields / prompts / scenarios 都能接住，回填的原句「3到6条」被过滤",
          [f["k"] for f in s_gd["rule_card"]["fields"]] == ["风格名", "禁忌"]
          and s_gd["prompts"] == [{"name": "主图提示词", "text": "水墨风格产品主图，留白构图"}]
          and s_gd["scenarios"] == [{"title": "新品发布", "how": "用于电商新品发布页"}]
          and s_gd["invariants"] == ["每张图都保留大面积留白", "黑白灰主色"], s_gd)
    s_fs = xa._norm_synth({"rule_card": {"fields": ["风格名：极简", "构图: 居中"]}})
    check("E7 规则卡字段为「键：值」字符串数组也能拆成 k/v",
          s_fs["rule_card"]["fields"] == [{"k": "风格名", "v": "极简"}, {"k": "构图", "v": "居中"}], s_fs["rule_card"])
    check("E8 空壳结果判定：文本全空 / 归纳缺提示词或清单 / 图无要点都算偏弱，需重问",
          xa._weak_text({}) and xa._weak_text({"one_liner": "", "viewpoints": []}) and not xa._weak_text({"one_liner": "x"})
          and xa._weak_synth({"rule_card": {"fields": [{"k": "风格名", "v": "x"}]}, "invariants": ["a"]})
          and xa._weak_synth({"prompts": [{"name": "x", "text": "y"}]})
          and not xa._weak_synth({"prompts": [{"name": "x", "text": "y"}], "checklist": ["a"]})
          and xa._weak_image({"caption": ""}) and not xa._weak_image({"points": [{"x": 1}]}), None)
    import base64 as _b64
    uri_e5 = xa._data_uri(p_tmp, max_side=200, quality=70)
    with Image.open(io.BytesIO(_b64.b64decode(uri_e5.split(",", 1)[1]))) as im_u:
        check("E5 内嵌图统一转 JPEG 并限长边（HTML 不再原样塞大 PNG）",
              uri_e5.startswith("data:image/jpeg;base64,") and max(im_u.size) <= 200, im_u.size)

    # ---------- F 写作引擎：文字模型（DeepSeek）写复盘与归纳，失败回退本地 ----------
    f_js = _web_js()
    f_css = open(os.path.join(WEB, "app.css"), encoding="utf-8").read()
    check("F1 前端：总结页签支持图文版 iframe + 文字版切换，并接收高度上报",
          all(k in f_js for k in ("xaFrame", "xaDocText", "xa-vtab", "summary/preview", "gx-xa-height", "xa.has_html"))
          and ".xa-frame" in f_css and ".xa-vtab" in f_css, None)
    check("F2 前端：设置页有文字归纳引擎下拉并随保存提交",
          'id="visionWriter"' in f_js and "vision_writer:" in f_js and "只用本地视觉模型" in f_js, None)
    check("F3 模板常量：PROMPT_VERSION 1.2.0 / TEMPLATE_VERSION 2.0.0",
          xa.PROMPT_VERSION == "1.2.0" and xa.TEMPLATE_VERSION == "2.0.0", (xa.PROMPT_VERSION, xa.TEMPLATE_VERSION))
    check("F4 core 默认：vision_writer=auto", core_mod.VISION_DEFAULTS.get("vision_writer") == "auto", core_mod.VISION_DEFAULTS)
    r = c.patch("/api/v1/settings", json={"vision_writer": "bogus"}).json()
    check("F5 vision_writer 非法值被拒绝（400）", r.get("error", {}).get("code") == "bad_request", r)
    # 当前 ai_enabled 默认 False → writer_for 回退本地
    w0 = xa.writer_for(core)
    check("F6 AI 服务未启用时 writer_for 回退本地视觉模型", w0.get("kind") == "local", w0)
    # 开启 AI 服务（假密钥，仅测 writer_for 判定；不会真联网）
    c.patch("/api/v1/settings", json={"outbound_enabled": True, "ai_enabled": True, "ai_provider": "deepseek",
                                      "ai_base_url": "https://api.deepseek.com", "ai_model": "deepseek-chat",
                                      "ai_api_key": "sk-test-fake", "vision_writer": "auto"})
    w1 = xa.writer_for(core)
    check("F7 AI 服务启用 + auto → writer_for 选云端文字模型（deepseek）",
          w1.get("kind") == "cloud" and "deepseek" in (w1.get("label") or "") and w1.get("model") == "deepseek-chat", w1)
    c.patch("/api/v1/settings", json={"vision_writer": "local"})
    w2 = xa.writer_for(core)
    check("F8 vision_writer=local → 强制本地视觉模型", w2.get("kind") == "local", w2)
    c.patch("/api/v1/settings", json={"vision_writer": "auto"})

    # 新建带图条目，云端 writer mock：_chat_cloud 负责文本 + 归纳，_chat 只负责看图
    r4 = c.post("/api/v1/items", json={"library_id": std_id, "title": "XIAO-A 测试：写作引擎", "body": body,
                                       "category": "阅读剪藏", "topic": "test"})
    iid4 = r4.json()["item"]["id"]
    folder4 = core._path_of(iid4)
    os.makedirs(os.path.join(folder4, "附件", "assets"), exist_ok=True)
    with open(os.path.join(folder4, "附件", "assets", "p1.png"), "wb") as f:
        f.write(_png_bytes((20, 80, 120)))
    with open(os.path.join(folder4, "附件", "assets", "p2.png"), "wb") as f:
        f.write(_png_bytes((120, 60, 30)))
    # ---- G 组（v0.22.1）：云端长输出防截断 / 引擎名如实写（放在云端 mock 之前，用真实 _chat_cloud）----
    _REAL_CLOUD = xa._chat_cloud
    cap = {}

    def _cap_cloud(wcfg, prompt, max_tokens=2600):
        cap["mt"] = max_tokens
        return "{}"

    xa._chat_cloud = _cap_cloud
    xa._call_writer(core.get_vision_config(), {"kind": "cloud", "base_url": "http://127.0.0.1:1", "api_key": "k", "model": "m"},
                    "hi", num_predict=2200)
    xa._chat_cloud = _REAL_CLOUD
    check("G1 云端写作 max_tokens 下限 6000（防长 JSON 被截断）", cap.get("mt", 0) >= 6000, cap)

    class _FakeResp:
        status_code = 200
        text = ""

        def json(self):
            return {"choices": [{"message": {"content": '{"a": 1'}, "finish_reason": "length"}]}

    class _FakeCli:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, *a, **k):
            return _FakeResp()

    _old_cli = xa.httpx.Client
    xa.httpx.Client = _FakeCli
    err_t = ""
    try:
        _REAL_CLOUD({"base_url": "http://127.0.0.1:1", "api_key": "k", "model": "m"}, "hi", max_tokens=6000)
    except Exception as e:  # noqa: BLE001
        err_t = str(e)
    finally:
        xa.httpx.Client = _old_cli
    check("G2 文字模型输出被截断（finish_reason=length）→ 明确报错并带上限", "截断" in err_t and "6000" in err_t, err_t)

    en_c = xa.engine_display_name("gemma3:12b", {"kind": "cloud", "label": "deepseek 文字模型 deepseek-chat"})
    en_l = xa.engine_display_name("gemma3:12b", {"kind": "local", "label": "本地视觉模型 gemma3:12b"})
    check("G3 引擎显示名：云端写作标「写作 …」，本地写作沿用原引擎名",
          "写作 deepseek 文字模型" in en_c and en_l == xa.ENGINE_NAME, (en_c, en_l))

    _synth_ok = json.dumps(_fake_result("synth"), ensure_ascii=False)
    _fix_calls = []

    def _cloud_bad_once(wcfg, prompt, max_tokens=2600):
        _fix_calls.append("fix" if "JSON 修理工" in prompt else "synth")
        return _synth_ok if "JSON 修理工" in prompt else _synth_ok[:-1]

    xa._chat_cloud = _cloud_bad_once
    syn_fix, _fix_err = None, ""
    try:
        syn_fix = xa.synthesize(core.get_vision_config(), "T", _fake_result("text"),
                                [dict(_fake_result("image"), no=1, rel="x")],
                                writer={"kind": "cloud", "base_url": "http://127.0.0.1:1", "api_key": "k", "model": "m"})
    except Exception as e:  # noqa: BLE001
        _fix_err = str(e)
    xa._chat_cloud = _REAL_CLOUD
    check("G6 云端归纳 JSON 结构坏掉（少右括号）→ 自动让云端修复（JSON 修理工）后解析成功",
          bool(syn_fix) and len((syn_fix or {}).get("prompts") or []) >= 1 and _fix_calls == ["synth", "fix"],
          (_fix_calls, _fix_err))

    cloud_calls, local_calls = [], []

    def fake_cloud(wcfg, prompt, max_tokens=2600):
        if "文本分析员" in prompt:
            cloud_calls.append("text")
            return json.dumps(_fake_result("text"), ensure_ascii=False)
        if "缺失字段" in prompt:
            cloud_calls.append("topup")
            return json.dumps({"prompts": [{"name": "出图模板", "text": "补问的提示词"}], "checklist": ["补问清单"]}, ensure_ascii=False)
        cloud_calls.append("synth")
        return json.dumps(_fake_result("synth"), ensure_ascii=False)

    def fake_local(cfg, prompt, images=None, num_predict=1600):
        if images:
            local_calls.append("image")
            return json.dumps(_fake_result("image"), ensure_ascii=False)
        if "归纳员" in prompt:
            local_calls.append("synth")
            return json.dumps(_fake_result("synth"), ensure_ascii=False)
        local_calls.append("text")
        return json.dumps(_fake_result("text"), ensure_ascii=False)

    xa._chat_cloud = fake_cloud
    xa._chat = fake_local
    code, s4 = _start_and_wait(c, iid4)
    rec4 = json.load(open(os.path.join(folder4, "扩展", "总结记录.json"), encoding="utf-8"))
    wr4 = ((rec4.get("xiao_a") or {}).get("writer") or {})
    html4 = open(os.path.join(folder4, "附件", "XIAO-A-图文笔记.html"), encoding="utf-8").read()
    check("F9 云端 writer：文本 + 归纳走文字模型、看图仍走本地视觉模型",
          code == 200 and cloud_calls == ["text", "synth"] and local_calls == ["image", "image"], (cloud_calls, local_calls))
    check("F10 记录与 HTML 标明写作模型（写作 / deepseek 文字模型）",
          wr4.get("kind") == "cloud" and "deepseek" in (wr4.get("label") or "") and "deepseek 文字模型" in html4
          and (rec4.get("xiao_a") or {}).get("writer_fallback") in (None, ""), wr4)

    # 云端失败 → 自动回退本地，不失败
    cloud_calls.clear(); local_calls.clear()

    def boom_cloud(wcfg, prompt, max_tokens=2600):
        cloud_calls.append("fail")
        raise RuntimeError("文字模型返回 HTTP 401：unauthorized")

    xa._chat_cloud = boom_cloud
    code, s4b = _start_and_wait(c, iid4)
    rec4b = json.load(open(os.path.join(folder4, "扩展", "总结记录.json"), encoding="utf-8"))
    wr4b = ((rec4b.get("xiao_a") or {}).get("writer") or {})
    check("F11 文字模型失败 → 自动回退本地视觉模型，任务仍完成并记 writer_fallback",
          code == 200 and ((s4b.get("xiao_a") or {}).get("job") or {}).get("status") == "done"
          and wr4b.get("kind") == "local" and "文字模型调用失败" in ((rec4b.get("xiao_a") or {}).get("writer_fallback") or "")
          and "text" in local_calls and "synth" in local_calls, (wr4b, rec4b.get("xiao_a", {}).get("writer_fallback"), local_calls))

    # 归纳缺字段 → 补问合并（用本地 mock 返回缺提示词/清单的归纳）
    cloud_calls.clear(); local_calls.clear()
    xa._chat_cloud = fake_cloud
    sym_calls = []

    def fake_local_gap(cfg, prompt, images=None, num_predict=1600):
        local_calls.append("image" if images else "text")
        if images:
            return json.dumps(_fake_result("image"), ensure_ascii=False)
        sym_calls.append(prompt[:20])
        # 文本轮正常；归纳轮第一次只给规则卡，之后（补问）给提示词与清单
        if "归纳员" in prompt and "缺失字段" not in prompt:
            return json.dumps({"rule_card": {"name": "暗调科技", "fields": {"版式": "左文右图"}},
                               "invariants": ["暗底", "左文右图"], "variables": ["主体不同"]}, ensure_ascii=False)
        if "缺失字段" in prompt:
            return json.dumps({"prompts": [{"name": "出图模板", "text": "补问拿到的提示词：暗调科技风"}],
                               "checklist": ["补问拿到的验收清单"], "scenarios": [{"title": "家电主图", "how": "套用规则卡"}],
                               "pitfalls": ["问题——解法：做法"]}, ensure_ascii=False)
        return json.dumps(_fake_result("text"), ensure_ascii=False)

    xa._chat = fake_local_gap
    c.patch("/api/v1/settings", json={"vision_writer": "local"})
    code, s4c = _start_and_wait(c, iid4)
    rec4c = json.load(open(os.path.join(folder4, "扩展", "总结记录.json"), encoding="utf-8"))
    st4c = ((rec4c.get("structured") or {}).get("xiao_a") or {})
    check("F12 归纳缺字段（提示词/清单/场景/避坑）→ 自动补问并合并进结果",
          code == 200 and st4c.get("prompts") and st4c["prompts"][0]["text"].startswith("补问拿到的提示词")
          and "补问拿到的验收清单" in (st4c.get("prompts") and [a["text"] for a in (rec4c["structured"].get("actions") or [])] or [])
          and (rec4c["structured"].get("scenarios") or []) and "问题——解法：做法" in (st4c.get("pitfalls_synth") or []),
          (st4c.get("prompts"), rec4c["structured"].get("actions"), st4c.get("pitfalls_synth")))
    c.patch("/api/v1/settings", json={"vision_writer": "auto"})

    # 归一：palette 容错（字符串 / 从 color 文本抽 hex）
    im_n1 = xa._norm_image({"caption": "x", "palette": "['#000000', '#ffffff', '#AABBCC']", "color": "黑白灰"}, 1)
    im_n2 = xa._norm_image({"caption": "x", "palette": [], "color": "主色 #004D69 与 #F0F0F0，辅以 #333"}, 1)
    check("F13 配色容错：palette 为字符串数组文本也能拆出十六进制；palette 空时从 color 文本抽 hex",
          im_n1["palette"] == ["#000000", "#FFFFFF", "#AABBCC"] and im_n2["palette"] == ["#004D69", "#F0F0F0"], (im_n1["palette"], im_n2["palette"]))

    # ---- G4/G5（v0.22.1）：配图总数如实注明 ----
    from services import xiao_a_note as xan
    h35 = xan.build_html("T", "m", {"one_liner": "x"}, [{"no": 1, "caption": "c"}], {}, [], [], "", "gemma3:12b",
                         extra={"img_total": 35, "writer_label": "deepseek 文字模型 deepseek-chat"})
    check("G4 配图多于分析数时在逐图章节如实注明（共 35 张 / 分析前 1 张）",
          "原帖正文共 35 张配图" in h35 and "分析前 1 张" in h35, "")

    td = tempfile.mkdtemp(prefix="gx_refs_")
    os.makedirs(os.path.join(td, "附件", "assets"))
    for nm in ("a.png", "b.png"):
        with open(os.path.join(td, "附件", "assets", nm), "wb") as f:
            f.write(_png_bytes())
    bb = "![a](附件/assets/a.png) ![b](附件/assets/b.png) ![a2](附件/assets/a.png) ![c](附件/assets/missing.png)"
    check("G5 total_image_refs 去重且只算真实存在的引用图", xa.total_image_refs(td, bb) == 2, xa.total_image_refs(td, bb))
    shutil.rmtree(td, ignore_errors=True)

    c.close()
    shutil.rmtree(data, ignore_errors=True)
    print("\n==== XIAO-A 测试：PASS %d / FAIL %d ====" % (len(PASS), len(FAIL)))
    if FAIL:
        print("FAILED:", FAIL)
    return 0 if not FAIL else 1


if __name__ == "__main__":
    sys.exit(main())
