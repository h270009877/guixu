# -*- coding: utf-8 -*-
"""归墟 v0.3 · M2 测试：受保护白名单 / 条目保密级别 / 导出拦截 / 16 项合规与重构 / 启动补标。

运行：app/.venv/Scripts/python app/tests/test_protect.py
"""
import hashlib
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
from core import Core, dump_md, parse_md               # noqa: E402
from seed import seed_if_empty                         # noqa: E402

PASS, FAIL = [], []


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:300]) if (extra and not cond) else ""))


def main():
    tmp = tempfile.mkdtemp(prefix="gx_protect_")
    core = Core(tmp)
    seed_if_empty(core)
    app = create_app(core, RuntimeConfig())
    c = TestClient(app, base_url="http://127.0.0.1")
    try:
        libs = c.get("/api/v1/libraries").json()["libraries"]
        std = next(l for l in libs if l["name"] == "电商视觉知识库")
        sens = next(l for l in libs if l["name"] == "客户合同库")
        assert c.patch("/api/v1/settings", json={"outbound_enabled": True}).status_code == 200
        BODY = "## 一、适用范围\n\n本条目用于 v0.3 受保护语义与保密级别的自动化测试，正文长度足够通过完整性规则检查。\n"

        # ---------- 1. 默认密级 / 落盘 ----------
        r = c.post("/api/v1/items", json={"library_id": std["library_id"], "title": "保护测试条目", "category": "测试", "topic": "保护", "tags": "测试, 保护", "body": BODY})
        check("新建条目 201", r.status_code == 201, r.text[:200])
        it = r.json()["item"]
        iid = it["id"]
        check("默认 security_level=public、未受保护、不拦导出", it["security_level"] == "public" and it["protected"] is False and it["export_blocked"] is False, it.get("security_level"))
        folder = os.path.join(tmp, *it["folder"].split("/"))
        md = open(os.path.join(folder, "正文.md"), encoding="utf-8").read()
        check("正文.md 写入 security_level", 'security_level: "public"' in md, md[:260])
        man = json.load(open(os.path.join(folder, "清单.json"), encoding="utf-8"))
        check("清单.json 记录 security_level", man.get("security_level") == "public", man.get("security_level"))
        fm, _ = parse_md(md)
        check("frontmatter 解析回读 security_level", fm.get("security_level") == "public", fm.get("security_level"))

        # ---------- 2. 改密级：内部 / 私密 / 机密 ----------
        r = c.post(f"/api/v1/items/{iid}/security", json={"level": "internal"})
        check("改内部：仅提示不拦截、不搬家", r.status_code == 200 and r.json()["item"]["security_level"] == "internal" and r.json()["item"]["library_id"] == std["library_id"], r.text[:200])
        r = c.post(f"/api/v1/items/{iid}/security", json={"level": "private"})
        check("改私密未确认 → 409 confirm_required", r.status_code == 409 and r.json()["error"]["code"] == "confirm_required", r.text[:200])
        r = c.post(f"/api/v1/items/{iid}/security", json={"level": "top-secret"})
        check("非法密级 → 400 bad_security_level", r.status_code == 400 and r.json()["error"]["code"] == "bad_security_level", r.text[:200])
        r = c.post(f"/api/v1/items/{iid}/security", json={"level": "private", "confirm": True})
        check("改私密确认 → 自动移入敏感资料库", r.status_code == 200 and r.json()["item"]["library_mode"] == "sensitive" and r.json()["item"]["library_name"] == "敏感资料库", r.text[:200])
        check("私密条目导出被拦（export_blocked=true）", r.json()["item"]["export_blocked"] is True and r.json()["item"]["export_blocked_reason"] == "library_sensitive", r.json()["item"].get("export_blocked_reason"))
        r2 = c.get(f"/api/v1/items/{iid}/export")
        check("私密条目导出 → 403 export_blocked", r2.status_code == 403 and r2.json()["error"]["code"] == "export_blocked", r2.text[:200])
        libs = c.get("/api/v1/libraries").json()["libraries"]
        vault = next((l for l in libs if l["name"] == "敏感资料库"), None)
        check("自动创建「敏感资料库」且为 sensitive", vault is not None and vault["mode"] == "sensitive" and vault["verified"] is True, vault)

        # 机密：自动加入受保护白名单
        r = c.post("/api/v1/items", json={"library_id": std["library_id"], "title": "机密测试条目", "category": "测试", "topic": "保护", "body": BODY})
        tid2 = r.json()["item"]["id"]
        r = c.post(f"/api/v1/items/{tid2}/security", json={"level": "confidential", "confirm": True})
        j = r.json()["item"]
        check("改机密确认 → 入敏感库 + 自动受保护", r.status_code == 200 and j["library_mode"] == "sensitive" and j["protected"] is True and j["whitelist"]["state"] == "active" and j["whitelist"]["scopes"] == ["protect"], j.get("whitelist"))
        f2 = os.path.join(tmp, *j["folder"].split("/"))
        evs2 = [json.loads(l)["action"] for l in open(os.path.join(f2, "操作日志.jsonl"), encoding="utf-8") if l.strip()]
        check("条目事件链：security_level_change → move_library → whitelist_set", evs2[-4:] == ["create", "security_level_change", "move_library", "whitelist_set"], evs2)
        r = c.delete(f"/api/v1/items/{tid2}/whitelist")
        check("机密级不能直接移出白名单 → 400 confidential_locked", r.status_code == 400 and r.json()["error"]["code"] == "confidential_locked", r.text[:200])
        # 降级机密 → 私密（仍受保护），再移出保护
        r = c.post(f"/api/v1/items/{tid2}/security", json={"level": "private", "confirm": True})
        check("机密降为私密仍受保护", r.status_code == 200 and r.json()["item"]["security_level"] == "private" and r.json()["item"]["protected"] is True, r.text[:200])
        r = c.delete(f"/api/v1/items/{tid2}/whitelist?new_security_level=internal")
        j = r.json()["item"]
        check("私密移出保护（选内部）→ 解除保护并转回通用库", r.status_code == 200 and j["protected"] is False and j["security_level"] == "internal" and j["library_mode"] == "standard", j.get("whitelist"))
        r3 = c.get(f"/api/v1/items/{tid2}/export")
        check("解除保护且回到通用库后可导出", r3.status_code == 200 and r3.json().get("ok") is True, r3.text[:200])

        # 移出保护选私密：不转出，归入敏感库；选公开/内部：转出通用库
        r = c.post("/api/v1/items", json={"library_id": std["library_id"], "title": "移出选密级条目", "category": "测试", "topic": "保护", "body": BODY})
        tid3 = r.json()["item"]["id"]
        c.post(f"/api/v1/items/{tid3}/whitelist", json={"reason": "测试"})
        r = c.delete(f"/api/v1/items/{tid3}/whitelist?new_security_level=private")
        j = r.json()["item"]
        check("移出保护选私密 → 仍受敏感库约束（移入敏感资料库）", r.status_code == 200 and j["security_level"] == "private" and j["library_mode"] == "sensitive" and j["protected"] is False, j.get("library_name"))
        r = c.delete(f"/api/v1/items/{tid3}/whitelist")
        check("未加保护时移出 → 400 not_whitelisted", r.status_code == 400 and r.json()["error"]["code"] == "not_whitelisted", r.text[:160])

        # 直接创建私密 / 机密
        r = c.post("/api/v1/items", json={"library_id": std["library_id"], "title": "直接建私密", "category": "测试", "topic": "保护", "body": BODY, "security_level": "private"})
        check("直接建私密未确认 → 409", r.status_code == 409 and r.json()["error"]["code"] == "confirm_required", r.text[:160])
        r = c.post("/api/v1/items", json={"library_id": std["library_id"], "title": "直接建私密确认", "category": "测试", "topic": "保护", "body": BODY, "security_level": "private", "confirm_sensitive": True})
        j = r.json()["item"]
        check("直接建私密（确认）→ 入敏感资料库、不自动保护", r.status_code == 201 and j["library_mode"] == "sensitive" and j["security_level"] == "private" and j["protected"] is False, j.get("library_id"))
        r = c.post("/api/v1/items", json={"library_id": std["library_id"], "title": "直接建机密", "category": "测试", "topic": "保护", "body": BODY, "security_level": "confidential", "confirm_sensitive": True})
        j = r.json()["item"]
        check("直接建机密（确认）→ 入敏感资料库 + 自动受保护 + 清单镜像一致", r.status_code == 201 and j["protected"] is True and j["whitelist"]["state"] == "active", j.get("whitelist"))
        fq = os.path.join(tmp, *j["folder"].split("/"))
        mq = json.load(open(os.path.join(fq, "清单.json"), encoding="utf-8"))
        check("机密条目 清单.json whitelist 镜像 = [protect]", (mq.get("whitelist") or {}).get("scopes") == ["protect"] and mq.get("security_level") == "confidential", mq.get("whitelist"))
        evq = [json.loads(l) for l in open(os.path.join(fq, "操作日志.jsonl"), encoding="utf-8") if l.strip()]
        check("直接建机密的条目事件链：create → whitelist_set(auto)", [e["action"] for e in evq] == ["create", "whitelist_set"] and evq[-1]["detail"].get("auto") is True, [e["action"] for e in evq])

        # ---------- 3. 受保护语义与旧数据兼容 ----------
        r = c.post("/api/v1/items", json={"library_id": std["library_id"], "title": "兼容旧数据条目", "category": "测试", "topic": "保护", "body": BODY})
        tid4 = r.json()["item"]["id"]
        f4 = os.path.join(tmp, *r.json()["item"]["folder"].split("/"))
        r = c.post(f"/api/v1/items/{tid4}/whitelist", json={})
        check("加入白名单默认 scopes=[protect]", r.json()["item"]["whitelist"]["scopes"] == ["protect"], r.json()["item"]["whitelist"])
        # 模拟旧数据：frontmatter 与清单镜像都写成旧 scopes
        p_md = os.path.join(f4, "正文.md")
        fm, body = parse_md(open(p_md, encoding="utf-8").read())
        fm["whitelist"]["scopes"] = ["ai_analysis"]
        open(p_md, "w", encoding="utf-8").write(dump_md(fm, body))
        m4 = json.load(open(os.path.join(f4, "清单.json"), encoding="utf-8"))
        m4["whitelist"]["scopes"] = ["ai_analysis"]
        json.dump(m4, open(os.path.join(f4, "清单.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        j = c.get(f"/api/v1/items/{tid4}").json()["item"]
        check("旧 scopes 数据仍按受保护处理（scopes 归一 protect）", j["whitelist"]["state"] == "active" and j["protected"] is True and j["whitelist"]["scopes"] == ["protect"], j["whitelist"])
        r = c.post("/api/v1/egress/check", json={"library_id": std["library_id"], "item_ids": [tid4], "purpose": "ai_analysis"})
        check("旧数据受保护 → 出站拒绝", r.status_code == 200 and r.json()["allowed"] is False and r.json()["items"][0]["reason"] == "protected_whitelist", r.text[:200])
        r = c.post("/api/v1/egress/check", json={"library_id": std["library_id"], "item_ids": [tid4], "purpose": "ai_analysis"})
        check("出站判定 base 含 outbound_enabled", r.json().get("outbound_enabled") is True and r.json().get("network") == "none", r.json())
        r = c.post("/api/v1/egress/check", json={"library_id": std["library_id"], "item_ids": ["kb_19990101_0001"], "purpose": "ai_analysis"})
        check("不存在条目 → 拒绝 item_not_found", r.json()["allowed"] is False and r.json()["reason"] == "item_not_found", r.text[:160])

        # ---------- 4. 导出 ----------
        r = c.post("/api/v1/items", json={"library_id": std["library_id"], "title": "可导出条目", "category": "测试", "topic": "保护", "body": BODY})
        tid5 = r.json()["item"]["id"]
        r = c.get(f"/api/v1/items/{tid5}/export?format=md")
        j = r.json()
        check("通用库未受保护 → 可导出 md", r.status_code == 200 and j["format"] == "md" and j["filename"].endswith(".md") and j["sha256"] == "sha256:" + hashlib.sha256(j["content"].encode("utf-8")).hexdigest() and "可导出条目" in j["content"], r.text[:200])
        r = c.get(f"/api/v1/items/{tid5}/export?format=txt")
        check("可导出 txt（纯正文，无 YAML 头）", r.status_code == 200 and r.json()["content"].startswith("## 一、适用范围") and "security_level" not in r.json()["content"], r.text[:120])
        r = c.get(f"/api/v1/items/{tid5}/export?format=exe")
        check("非法 format → 400", r.status_code == 400 and r.json()["error"]["code"] == "bad_request", r.text[:120])
        c.post(f"/api/v1/items/{tid5}/whitelist", json={})
        r = c.get(f"/api/v1/items/{tid5}/export")
        check("受保护后导出 → 403 export_blocked（提示解除方式）", r.status_code == 403 and r.json()["error"]["code"] == "export_blocked" and "移出白名单" in r.json()["error"]["message"], r.text[:200])
        r = c.post("/api/v1/items", json={"library_id": sens["library_id"], "title": "敏感库普通条目", "category": "测试", "topic": "保护", "body": BODY})
        tid6 = r.json()["item"]["id"]
        r = c.get(f"/api/v1/items/{tid6}/export")
        check("敏感库未受保护条目导出 → 403 export_blocked", r.status_code == 403 and r.json()["error"]["code"] == "export_blocked" and "敏感库" in r.json()["error"]["message"], r.text[:200])
        r = c.post(f"/api/v1/items/{tid6}/whitelist", json={})
        check("敏感库内也可加入受保护白名单", r.status_code == 200 and r.json()["item"]["whitelist"]["state"] == "active", r.text[:160])

        # ---------- 5. 出站判定：总开关 ----------
        c.patch("/api/v1/settings", json={"outbound_enabled": False})
        r = c.post("/api/v1/egress/check", json={"library_id": std["library_id"], "item_ids": [tid5], "purpose": "ai_analysis"})
        check("总开关关闭 → outbound_disabled", r.json()["allowed"] is False and r.json()["reason"] == "outbound_disabled", r.text[:160])
        c.patch("/api/v1/settings", json={"outbound_enabled": True})

        # ---------- 6. 启动补标 reconcile ----------
        # 6a) 机密但白名单被移除（模拟外改）：reconcile 补标
        r = c.post("/api/v1/items", json={"library_id": std["library_id"], "title": "补标测试条目", "category": "测试", "topic": "保护", "body": BODY})
        bid = r.json()["item"]["id"]
        bf = os.path.join(tmp, *r.json()["item"]["folder"].split("/"))
        p_b = os.path.join(bf, "正文.md")
        fmb, bodyb = parse_md(open(p_b, encoding="utf-8").read())
        fmb["security_level"] = "confidential"
        fmb.pop("whitelist", None)
        open(p_b, "w", encoding="utf-8").write(dump_md(fmb, bodyb))
        mb = json.load(open(os.path.join(bf, "清单.json"), encoding="utf-8"))
        mb["security_level"] = "confidential"; mb["whitelist"] = None
        json.dump(mb, open(os.path.join(bf, "清单.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        # 移出索引再重建，让内核重新按磁盘为准
        core.reindex()
        rb = core.reconcile_protection()
        j = c.get(f"/api/v1/items/{bid}").json()["item"]
        check("reconcile：机密未受保护 → 自动补标并移入敏感库", bid in rb["backfilled"] and bid in rb["moved"] and j["protected"] is True and j["library_mode"] == "sensitive", {"rb": rb, "item": {k: j.get(k) for k in ("protected", "library_name")}})
        logs = c.get("/api/v1/logs?limit=300").json()["logs"]
        acts = [x["action"] for x in logs]
        check("reconcile 写 whitelist_backfill 日志", "whitelist_backfill" in acts and "security_sensitive_move" in acts, acts[:20])

        # ---------- 7. 合规校验（16 条规则） ----------
        r = c.get("/api/v1/compliance/rules")
        check("规则清单 16 条 kb-rules@1.0.0", r.status_code == 200 and r.json()["ruleset"] == "kb-rules@1.0.0" and len(r.json()["rules"]) == 16, r.text[:160])
        clean = {"library_id": std["library_id"], "title": "净水器滤芯更换周期说明", "category": "设计规范", "topic": "测试",
                 "tags": "维护, 验收", "body": "## 一、适用范围\n\n本说明适用于家用净水器滤芯的更换周期判断，包含前置滤芯、活性炭滤芯与反渗透膜的日常检查要点。\n\n## 二、更换周期\n\n前置滤芯建议每三个月更换一次；活性炭滤芯建议每六个月更换一次；反渗透膜根据水质与用水量每两年至三年更换一次。", "summary": ["适用范围：家用净水器滤芯", "更换周期：3 / 6 / 24 个月"]}
        r = c.post("/api/v1/compliance/check", json=clean)
        rpt = r.json()["report"]
        check("干净草案（带摘要）→ decision=pass", r.status_code == 200 and rpt["decision"] == "pass" and rpt["summary"]["total"] == 16 and rpt["summary"]["fail"] == 0 and rpt["summary"]["warn"] == 0, rpt["summary"])
        clean2 = dict(clean); clean2.pop("summary")
        rpt2 = c.post("/api/v1/compliance/check", json=clean2).json()["report"]
        ai2 = next(x for x in rpt2["items"] if x["rule_id"] == "AI-002")
        check("缺摘要 → AI-002 warn、decision=pass_with_warnings（不阻断）", rpt2["decision"] == "pass_with_warnings" and ai2["level"] == "warn" and ai2["fixable"] is True, rpt2["decision"])

        long_para = "镜面小家电的白底图审核对色温一致性要求很高，" * 20
        dirty_body = ("登录 | 注册 | 分享到：微信\r\n"
                      "未命名\r\n"
                      "# 白底图验收总结 - 登录 - 官网\r\n"
                      "<script>alert('x')</script><p onclick=\"evil()\">点击这里</p>\r\n"
                      "凭据：api_key = sk-demo1234567890abcd\r\n"
                      "联系方式：13800138000，身份证 110105199003071234\r\n\r\n"
                      + long_para + "   ") 
        dirty = {"library_id": std["library_id"], "title": "未命名笔记 - 登录 - 官网", "category": "", "topic": "测试",
                 "tags": "#a, a, b, b, ,c, d, e, f, g, h, i, j, k, l", "body": dirty_body, "security_level": "public"}
        r = c.post("/api/v1/compliance/check", json=dirty)
        rpt = r.json()["report"]
        lv = {x["rule_id"]: x["level"] for x in rpt["items"]}
        check("脏草案：16 条全给出且 total=16", len(rpt["items"]) == 16 and rpt["summary"]["total"] == 16, len(rpt["items"]))
        for rid in ("FMT-001", "SEC-001", "SEC-002", "SEC-003", "META-001", "WEB-001"):
            check(f"脏草案 {rid} → fail", lv.get(rid) == "fail", lv)
        for rid in ("META-002", "META-003", "STRUCT-001", "AI-001"):
            check(f"脏草案 {rid} → warn", lv.get(rid) == "warn", lv)
        check("脏草案 decision=needs_refactor（全部可自动修）", rpt["decision"] == "needs_refactor" and rpt["summary"]["manual"] == 0 and rpt["summary"]["auto_fixable"] >= 8, rpt["summary"])
        sec2 = next(x for x in rpt["items"] if x["rule_id"] == "SEC-002")
        check("SEC-002 证据已截断不外泄原值", "sk-demo1234567890abcd" not in json.dumps(rpt, ensure_ascii=False), sec2.get("evidence"))
        # 非公开密级 SEC-002 改判通过
        dirty_priv = dict(dirty); dirty_priv["security_level"] = "internal"
        rpt3 = c.post("/api/v1/compliance/check", json=dirty_priv).json()["report"]
        sec2p = next(x for x in rpt3["items"] if x["rule_id"] == "SEC-002")
        check("非公开密级下 SEC-002 改判通过（不改判脱敏）", sec2p["level"] == "pass" and "非公开" in sec2p["message"], sec2p)
        # 拒绝类：短正文 / 危险文件类型 / 内容红线
        rpt4 = c.post("/api/v1/compliance/check", json={"library_id": std["library_id"], "title": "短", "category": "测试", "topic": "T", "body": "太短", "filename": "hack.ps1"}).json()["report"]
        lv4 = {x["rule_id"]: x for x in rpt4["items"]}
        check("短正文 CONT-001 fail 不可修 → decision=rejected", lv4["CONT-001"]["level"] == "fail" and lv4["CONT-001"]["fixable"] is False and rpt4["decision"] == "rejected", rpt4["decision"])
        check("脚本文件 TYPE-001 fail 不可修", lv4["TYPE-001"]["level"] == "fail" and lv4["TYPE-001"]["fixable"] is False, lv4["TYPE-001"])
        rpt5 = c.post("/api/v1/compliance/check", json={"library_id": std["library_id"], "title": "红线测试", "category": "测试", "topic": "T", "body": "这里讲解如何制成炸弹的步骤，内容仅用于规则测试，不含任何真实做法，正文需要超过四十个字。"}).json()["report"]
        check("内容红线 SEC-004 fail 不可修（人工复核）", next(x for x in rpt5["items"] if x["rule_id"] == "SEC-004")["level"] == "fail" and rpt5["decision"] == "rejected", rpt5["decision"])

        # ---------- 8. 重构 → 复检 → 入库留存报告 ----------
        r = c.post("/api/v1/compliance/refactor", json=dirty)
        j = r.json()
        d = j["draft"]; rr = j["report"]
        rules = {x["rule_id"]: x for x in rr["items"]}
        check("重构接口 200 且返回 changes", r.status_code == 200 and len(j["changes"]) >= 6, j.get("changes"))
        check("重构后：无 script / 事件属性", "<script" not in d["body"] and "onclick" not in d["body"] and "alert" not in d["body"], d["body"][:120])
        check("重构后：凭据脱敏为 [已脱敏:凭据]", "[已脱敏:凭据]" in d["body"] and "sk-demo1234567890abcd" not in d["body"], d["body"][:160])
        check("重构后：手机号与身份证已掩码", "138****8000" in d["body"] and "13800138000" not in d["body"] and "110105199003071234" not in d["body"], d["body"][:200])
        check("重构后：标题去噪并截断", "登录" not in d["title"] and "官网" not in d["title"] and 2 <= len(d["title"]) <= 48, d["title"])
        check("重构后：标签去 # / 去重 / ≤12", all(not t.startswith("#") for t in d["tags"]) and len(set(d["tags"])) == len(d["tags"]) and len(d["tags"]) <= 12, d["tags"])
        check("重构后：H1 降为 H2、超长段已分段、摘要已生成", "## 白底图验收总结" in d["body"] and not any(l.startswith("# ") for l in d["body"].split("\n")) and isinstance(d.get("summary"), list) and len(d["summary"]) >= 1, d.get("summary"))
        check("复检：SEC/FMT/WEB/META-001 全部不再 fail", all(rules[k]["level"] != "fail" for k in ("FMT-001", "SEC-001", "SEC-002", "SEC-003", "META-001", "WEB-001")), {k: rules[k]["level"] for k in ("FMT-001", "SEC-001", "SEC-002", "SEC-003", "META-001", "WEB-001")})
        check("复检 decision=pass_with_warnings（仅剩 META-002 未选分类）", rr["decision"] == "pass_with_warnings", rr["decision"])
        # 带上分类与报告入库
        d2 = dict(d); d2.update({"library_id": std["library_id"], "category": "设计规范", "topic": "测试", "compliance_report": rr})
        r = c.post("/api/v1/items", json=d2)
        check("重构稿带报告入库 201", r.status_code == 201, r.text[:200])
        jd = r.json()["item"]
        fd = os.path.join(tmp, *jd["folder"].split("/"))
        check("落盘 扩展/合规报告.json 存在且 ruleset 正确", os.path.isfile(os.path.join(fd, "扩展", "合规报告.json")) and json.load(open(os.path.join(fd, "扩展", "合规报告.json"), encoding="utf-8"))["ruleset"] == "kb-rules@1.0.0")
        mdj = json.load(open(os.path.join(fd, "清单.json"), encoding="utf-8"))
        check("清单.json 记录 compliance（ruleset/decision/sha256）", (mdj.get("compliance") or {}).get("ruleset") == "kb-rules@1.0.0" and str((mdj.get("compliance") or {}).get("report_sha256", "")).startswith("sha256:"), mdj.get("compliance"))
        check("入库正文不含原凭据且密级默认 public", "sk-demo" not in c.get(f"/api/v1/items/{jd['id']}").json()["item"]["body"] and jd["security_level"] == "public")

        # ---------- 9. DUP-001 疑似重复 ----------
        dup_draft = dict(clean); dup_draft["title"] = jd["title"]
        rpt6 = c.post("/api/v1/compliance/check", json=dup_draft).json()["report"]
        dup = next(x for x in rpt6["items"] if x["rule_id"] == "DUP-001")
        check("DUP-001 同标题 → warn 且给出条目 ID", dup["level"] == "warn" and "kb_" in dup["evidence"], dup)

        # ---------- 10. 日志链 ----------
        lv = c.get("/api/v1/logs/verify").json()
        check("软件日志哈希链完整", lv["software_log"]["ok"] is True, lv)
        check("全部条目日志链完整", lv["item_logs_bad"] == [], lv["item_logs_bad"])
        logs = c.get("/api/v1/logs?limit=500").json()["logs"]
        acts = set(x["action"] for x in logs)
        for a in ("whitelist_mark", "whitelist_unmark", "security_level_change", "security_sensitive_move", "item_move",
                  "export_ok", "export_blocked", "whitelist_backfill", "compliance_check", "compliance_refactor"):
            check("软件日志含动作 " + a, a in acts, sorted(acts))
        check("全部通过", not FAIL, FAIL)
    finally:
        core.close()
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n合计 PASS {len(PASS)} / FAIL {len(FAIL)}")
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
