# -*- coding: utf-8 -*-
"""归墟 v0.52 · 智能分析：从当前库不选资料，仅凭「分析项目」占位文件也能生成确认卡并分析。

覆盖：
  · /ai/context 仅占位文件（item_ids=[] + attachments）可构造上下文；两者皆空仍 400 no_items
  · attachments 归一化（去路径、大小、类型、数量上限、非法参数 400）
  · /ai/confirm 仅占位文件 → 确认卡含 attachments / counts.attachments / 警告 / 说明文案
  · 资料 + 占位文件混合确认卡
  · mock provider 真实走通 确认 → 发送 → 记录（含 attachments）→ 台账链完整
  · 敏感库仍拒绝（即便只有占位文件）；确认后附件清单被篡改 → 发送被拒（no_items）
  · 前端接线：确认按钮仅以「分析项目有内容」为启用条件、payload 带 attachments、确认卡展示占位文件

运行：app/.venv/Scripts/python app/tests/test_ai_project_only_v052.py
"""
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
sys.path.insert(0, SERVER)

from fastapi.testclient import TestClient              # noqa: E402

from app import create_app                             # noqa: E402
from config import RuntimeConfig                       # noqa: E402
from core import Core                                  # noqa: E402
from seed import seed_if_empty                         # noqa: E402
from services import ai_gateway as gw                  # noqa: E402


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
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:360]) if (extra and not cond) else ""))


def read_json(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def body_of(title):
    return (
        f"## 一、要点\n\n{title} 的第一段正文，包含足够的字数用于构造上下文与分析。\n\n"
        f"## 二、结论\n\n- 结论一：{title} 的核心判断需要人工复核。\n"
    )


ATT = {"name": "【经济为什么】.pdf", "size": 26726, "ext": "pdf", "kind": "pdf"}


def main():
    data = tempfile.mkdtemp(prefix="gx_ai_proj_test_")
    core = Core(data)
    seed_if_empty(core)
    app = create_app(core, RuntimeConfig(allow_private_fetch=False))
    c = TestClient(app, base_url="http://127.0.0.1")
    try:
        libs = c.get("/api/v1/libraries").json()["libraries"]
        std = next(l for l in libs if l["mode"] == "standard")
        sens = next(l for l in libs if l["mode"] == "sensitive")
        std_id, sens_id = std["library_id"], sens["library_id"]

        r = c.post("/api/v1/items", json={"library_id": std_id, "title": "项目资料A", "topic": "AI验收",
                                          "body": body_of("项目资料A"), "tags": "AI验收"})
        assert r.status_code == 201, r.text
        A = r.json()["item"]

        # ---------- 1) 上下文包：仅占位文件 ----------
        r = c.post("/api/v1/ai/context", json={"library_id": std_id, "item_ids": [],
                                               "attachments": [ATT], "direction": "精读，生成读书笔记确认后入库"})
        ctx = (r.json().get("context") or {}) if r.status_code == 200 else {}
        txt = ctx.get("text") or ""
        check("A1 仅占位文件可构造上下文（item_ids=[]）→ 200",
              r.status_code == 200 and (ctx.get("totals") or {}).get("items") == 0
              and (ctx.get("totals") or {}).get("attachments") == 1
              and ctx.get("security_level") == "public" and ctx.get("network") == "none",
              (r.status_code, r.text[:200]))
        check("A2 上下文含分析方向 + 占位文件段（文件名 / 大小，不读内容）",
              "## 分析方向" in txt and "精读，生成读书笔记确认后入库" in txt
              and "## 分析项目占位文件" in txt and "【经济为什么】.pdf" in txt and "26.1 KB" in txt
              and "未读取也不上传文件内容" in txt and "未选择知识库资料" in txt, txt[:300])
        check("A3 上下文记录 attachments 清单（名称/大小/扩展名）",
              (ctx.get("attachments") or [{}])[0].get("name") == "【经济为什么】.pdf"
              and (ctx.get("attachments") or [{}])[0].get("size") == 26726
              and (ctx.get("attachments") or [{}])[0].get("ext") == "pdf", ctx.get("attachments"))

        r = c.post("/api/v1/ai/context", json={"library_id": std_id, "item_ids": [], "attachments": []})
        check("A4 资料与占位文件都为空 → 仍 400 no_items",
              r.status_code == 400 and r.json()["error"]["code"] == "no_items", (r.status_code, r.text[:160]))

        r = c.post("/api/v1/ai/context", json={"library_id": std_id, "item_ids": [A["id"]],
                                               "attachments": [ATT], "direction": "资料加文件"})
        ctx2 = (r.json().get("context") or {}) if r.status_code == 200 else {}
        t2 = ctx2.get("text") or ""
        check("A5 资料 + 占位文件混合上下文：两段都在",
              r.status_code == 200 and "资料 [1]" in t2 and "项目资料A" in t2
              and "## 分析项目占位文件" in t2 and "【经济为什么】.pdf" in t2
              and (ctx2.get("totals") or {}).get("items") == 1
              and (ctx2.get("totals") or {}).get("attachments") == 1, t2[:200])

        # ---------- 2) attachments 归一化与校验 ----------
        r = c.post("/api/v1/ai/context", json={"library_id": std_id, "item_ids": [],
                                               "attachments": [{"name": "C:\\Users\\x\\报告 终稿.PDF", "size": "2048"}]})
        ctx3 = (r.json().get("context") or {}) if r.status_code == 200 else {}
        at3 = (ctx3.get("attachments") or [{}])[0]
        check("A6 attachments 去目录路径 / 大小字符串转数字 / 扩展名小写",
              r.status_code == 200 and at3.get("name") == "报告 终稿.PDF" and at3.get("size") == 2048
              and at3.get("ext") == "pdf" and "2.0 KB" in (ctx3.get("text") or ""), (r.status_code, at3))
        r = c.post("/api/v1/ai/context", json={"library_id": std_id, "item_ids": [], "attachments": ["纯文件名.txt"]})
        check("A7 attachments 允许字符串数组", r.status_code == 200
              and (r.json()["context"].get("attachments") or [{}])[0].get("name") == "纯文件名.txt", r.text[:160])
        for bad, code, nm in [
            ({"not": "list"}, "bad_request", "非数组"),
            ([123], "bad_request", "条目非对象/字符串"),
            ([{"name": "   "}], "bad_request", "空文件名"),
            ([{"name": f"f{i}.pdf"} for i in range(gw.MAX_ATTACHMENTS + 1)], "too_many_attachments", "超过上限"),
        ]:
            rr = c.post("/api/v1/ai/context", json={"library_id": std_id, "item_ids": [], "attachments": bad})
            check(f"A8 非法 attachments（{nm}）→ 400 {code}",
                  rr.status_code == 400 and rr.json()["error"]["code"] == code, (rr.status_code, rr.text[:160]))

        # ---------- 3) 确认卡 ----------
        r = c.post("/api/v1/ai/confirm", json={"library_id": std_id, "item_ids": [],
                                               "attachments": [ATT], "direction": "精读，生成读书笔记确认后入库"})
        cf = r.json() if r.status_code == 200 else {}
        card = cf.get("confirm_card") or {}
        check("B1 仅占位文件可生成确认卡（不联网 / 0 条资料 + 1 个占位文件）",
              r.status_code == 200 and str(cf.get("confirm_token", "")).startswith("cf_")
              and (card.get("counts") or {}).get("items") == 0 and (card.get("counts") or {}).get("included") == 0
              and (card.get("counts") or {}).get("attachments") == 1 and (card.get("counts") or {}).get("chars", 0) > 20
              and len(card.get("attachments") or []) == 1
              and (card.get("attachments") or [{}])[0].get("name") == "【经济为什么】.pdf",
              (r.status_code, r.text[:260]))
        check("B2 确认卡 warning 说明未选资料、仅占位文件（只发文件名与大小）",
              any("未选择知识库资料" in w and "只发送文件名与大小" in w for w in (card.get("warnings") or [])),
              card.get("warnings"))
        check("B3 确认卡 message 提到占位文件与「确认前不会发出任何数据」",
              "1 个外部占位文件" in (card.get("message") or "") and "不含文件内容" in (card.get("message") or "")
              and "确认前不会发出任何数据" in (card.get("message") or ""), card.get("message"))
        rec_path = os.path.join(data, "AI", "待确认", cf.get("confirm_token", "") + ".json")
        rec = read_json(rec_path) if os.path.isfile(rec_path) else {}
        check("B4 待确认记录保存 attachments 与空 item_ids",
              rec.get("item_ids") == [] and len(rec.get("attachments") or []) == 1
              and (rec.get("attachments") or [{}])[0].get("name") == "【经济为什么】.pdf", rec.get("attachments"))

        r = c.post("/api/v1/ai/confirm", json={"library_id": std_id, "item_ids": [A["id"]],
                                               "attachments": [ATT], "direction": "混合确认"})
        card2 = (r.json().get("confirm_card") or {}) if r.status_code == 200 else {}
        check("B5 资料 + 占位文件混合确认卡：counts 与文案同时包含两者",
              r.status_code == 200 and (card2.get("counts") or {}).get("items") == 1
              and (card2.get("counts") or {}).get("attachments") == 1
              and "1 条资料及 1 个外部占位文件" in (card2.get("message") or "")
              and not any("未选择知识库资料" in w for w in (card2.get("warnings") or [])),
              card2.get("message"))

        r = c.post("/api/v1/ai/confirm", json={"library_id": sens_id, "item_ids": [], "attachments": [ATT]})
        check("B6 敏感库即便只有占位文件仍 403 library_sensitive（零出站）",
              r.status_code == 403 and r.json()["error"]["code"] == "library_sensitive", (r.status_code, r.text[:160]))

        # ---------- 4) mock provider 全链路：确认 → 发送 ----------
        r = c.patch("/api/v1/settings", json={"ai_provider": "mock", "ai_model": "mock-model",
                                              "ai_enabled": True, "outbound_enabled": True})
        check("C0 切换到 mock 并开启 AI/出站开关",
              r.status_code == 200 and c.get("/api/v1/ai/status").json().get("can_send") is True, r.text[:160])
        r = c.post("/api/v1/ai/confirm", json={"library_id": std_id, "item_ids": [],
                                               "attachments": [ATT, {"name": "参考图.png", "size": 512000, "ext": "png"}],
                                               "direction": "精读，生成读书笔记确认后入库"})
        cf3 = r.json() if r.status_code == 200 else {}
        tok = cf3.get("confirm_token") or ""
        r = c.post("/api/v1/ai/send", json={"confirm_token": tok, "confirm": True})
        res = r.json() if r.status_code == 200 else {}
        mp = (res.get("result") or {}).get("parsed") or {}
        check("C1 仅占位文件：mock 发送成功，结果提到占位文件数量与文件名",
              r.status_code == 200 and res.get("ok") is True and mp.get("mock") is True
              and "2 个占位文件（仅文件名与大小）" in (mp.get("summary") or "")
              and "【经济为什么】.pdf" in (mp.get("summary") or "")
              and "精读，生成读书笔记确认后入库" in (mp.get("summary") or ""), (r.status_code, r.text[:260]))
        check("C2 发送结果 context 携带 attachments 计数（totals.attachments=2）",
              ((res.get("context") or {}).get("totals") or {}).get("attachments") == 2, res.get("context"))
        aid = res.get("analysis_id") or ""
        rp = os.path.join(data, "AI", "记录", f"{aid}.json")
        recd = read_json(rp) if os.path.isfile(rp) else {}
        check("C3 分析记录落盘且 context.attachments 保留文件名/大小（不含文件内容字段）",
              os.path.isfile(rp) and len(((recd.get("context") or {}).get("attachments") or [])) == 2
              and not any(k in json.dumps((recd.get("context") or {}).get("attachments"), ensure_ascii=False)
                          for k in ("content", "base64", "bytes")),
              list(recd.keys()))
        led = c.get("/api/v1/ai/ledger?limit=20").json()
        check("C4 台账链完整且含成功记录",
              led.get("chain", {}).get("ok") is True and led["entries"][0].get("status") == "ok"
              and led["entries"][0].get("analysis_id") == aid, led.get("chain"))
        check("C5 确认令牌一次性核销", not os.path.exists(os.path.join(data, "AI", "待确认", tok + ".json")))

        # ---------- 5) 确认后篡改附件清单 → 发送被拒 ----------
        r = c.post("/api/v1/ai/confirm", json={"library_id": std_id, "item_ids": [],
                                               "attachments": [ATT], "direction": "篡改测试"})
        tok2 = r.json().get("confirm_token") or ""
        p2 = os.path.join(data, "AI", "待确认", tok2 + ".json")
        tampered = read_json(p2)
        tampered["attachments"] = []
        with open(p2, "w", encoding="utf-8") as f:
            json.dump(tampered, f, ensure_ascii=False)
        r = c.post("/api/v1/ai/send", json={"confirm_token": tok2, "confirm": True})
        check("D1 确认后附件清单被清空 → 发送被拒（no_items，未出站）",
              r.status_code == 400 and r.json()["error"]["code"] == "no_items", (r.status_code, r.text[:160]))
        led_d = c.get("/api/v1/ai/ledger?limit=3").json()
        check("D2 被拒请求写入台账 blocked",
              led_d["entries"][0].get("status") == "blocked" and led_d["entries"][0].get("reason") == "no_items",
              led_d["entries"][0])

        # ---------- 6) 前端接线静态检查 ----------
        here = os.path.dirname(os.path.abspath(__file__))
        js = _web_js()
        rt = open(os.path.normpath(os.path.join(here, "..", "server", "routers", "ai.py")), encoding="utf-8").read()
        check("E1 生成确认卡按钮启用条件只看「分析项目」占位池是否为空",
              "(!cd || !pool.length || s.busy) ? 'disabled' : ''" in js
              and "!s.picked.size || s.busy" not in js, "")
        check("E2 点击校验：未选资料但分析项目有占位文件时放行",
              "if (!aiState.picked.size && !locals.length) { toast('请先在「分析项目」放入至少一个文件" in js
              and "const locals = aiState.local || [];" in js, "")
        check("E3 /ai/confirm 请求体携带 attachments（仅 name/size/ext/kind，不含文件内容）",
              "locals.map(f => ({ name: f.name, size: f.size || 0, ext: f.ext || '', kind: f.kind || '' }))" in js
              and "item_ids: [...aiState.picked], attachments, direction: dir" in js, "")
        check("E4 确认卡展示占位文件（数量 / 清单 / 说明）",
              "const ccAtt = cc.attachments || [];" in js and "ccAtt.map(a =>" in js
              and "占位文件 ${esc(ccAtt.length)} 个" in js and "外部占位文件 · ${esc(aipFmtSize(a.size || 0))} · 仅文件名与大小" in js, "")
        check("E5 选择资料区与占位区文案说明「可不选，只要分析项目有内容即可」",
              "（可不选；只要上方「分析项目」中有内容即可确认）" in js
              and "「从当前库选择资料」可以不选——只要这里的占位框中有内容，就能点「生成确认卡」" in js, "")
        check("E6 文案不再声称文件名不随请求发送（改为文件本身不随请求发送）",
              "文件本身不随本次请求发送" in js and "不读取真实内容（不随本次请求发送）" not in js, "")
        check("E7 路由 /ai/context 与 /ai/confirm 透传 attachments",
              rt.count("b.get(\"attachments\")") == 2, rt.count("b.get(\"attachments\")"))
        check("全部通过", not FAIL, FAIL)
    finally:
        core.close()
        shutil.rmtree(data, ignore_errors=True)

    print(f"\n合计 PASS {len(PASS)} / FAIL {len(FAIL)}")
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
