# -*- coding: utf-8 -*-
"""归墟 v0.1.0 冒烟测试：真实启动本地服务（临时数据目录），走通 入库→检索→白名单→出站判定→库敏感→日志链。"""
import os, sys, json, time, socket, tempfile, shutil, subprocess, urllib.request, urllib.error, urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.join(HERE, "..", "server", "main.py")
PASS, FAIL = [], []


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)) if (extra and not cond) else ""))


class Client:
    def __init__(self, base):
        self.base = base

    def call(self, method, path, body=None):
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                raw = r.read().decode("utf-8")
                try:
                    return r.status, json.loads(raw)
                except Exception:
                    return r.status, raw
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8")
            try:
                return e.code, json.loads(raw)
            except Exception:
                return e.code, raw


def main():
    port = free_port()
    data = tempfile.mkdtemp(prefix="gx_test_")
    proc = subprocess.Popen([sys.executable, SERVER, "--port", str(port), "--data", data],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    base = f"http://127.0.0.1:{port}"
    c = Client(base)
    try:
        ok = False
        for _ in range(60):
            try:
                st, h = c.call("GET", "/api/v1/health")
                if st == 200 and h.get("ok"):
                    ok = True; break
            except Exception:
                time.sleep(0.15)
        check("服务启动 /health", ok, h if ok else "未就绪")
        st, html = c.call("GET", "/")
        check("静态首页可访问", st == 200 and "归墟" in html)

        # 库与种子
        st, libs = c.call("GET", "/api/v1/libraries")
        names = {l["name"]: l for l in libs["libraries"]}
        check("预置两个库（通用+敏感）", st == 200 and "电商视觉知识库" in names and "客户合同库" in names, names)
        std = names["电商视觉知识库"]; sens = names["客户合同库"]
        check("敏感库生效模式为 sensitive 且校验通过", sens["mode"] == "sensitive" and sens["verified"])
        st, its = c.call("GET", "/api/v1/items?library_id=" + std["library_id"])
        check("种子库 3 条条目", len(its["items"]) == 3, len(its["items"]))

        # 检索
        st, r = c.call("GET", "/api/v1/search?q=" + urllib.parse.quote("精修") + "&library_id=" + std["library_id"])
        check("短词（<3 字）LIKE 检索命中", st == 200 and r["hits"] >= 1, r)
        st, r = c.call("GET", "/api/v1/search?q=" + urllib.parse.quote("材质光学") + "&library_id=" + std["library_id"])
        check("FTS5 trigram 检索命中", st == 200 and r["hits"] >= 1, r)

        # 新建
        st, x = c.call("POST", "/api/v1/items", {"library_id": std["library_id"], "title": "测试条目：出站白名单验证", "category": "测试", "topic": "自动化", "tags": "测试, 白名单", "body": "## 一、用途\n用于冒烟测试。\n"})
        check("新建条目成功 v1", st == 201 and x["item"]["version"] == 1, x)
        it = x["item"]; iid = it["id"]
        folder = os.path.join(data, *it["folder"].split("/"))
        check("条目文件夹/正文/快照/清单/操作日志齐全",
              all(os.path.exists(os.path.join(folder, n)) for n in ("正文.md", "清单.json", "操作日志.jsonl", os.path.join("版本", "v0001.md"))), folder)
        import re as _re
        check("四层目录 库/类别/主题/条目", bool(_re.match(r"知识库/电商视觉知识库/\d{2}_测试/自动化/", it["folder"])), it["folder"])
        st, e = c.call("POST", "/api/v1/items", {"library_id": std["library_id"], "title": "缺主题", "body": "x"})
        check("缺主题被拒（决策 45-B）", st == 400 and e["error"]["code"] == "topic_required", e)
        st, e = c.call("POST", "/api/v1/items", {"library_id": sens["library_id"], "title": "敏感库测试条目", "topic": "T", "body": "敏感内容"})
        sid = e["item"]["id"]
        check("敏感库内可新建条目", st == 201)

        # 设置：出站总开关（默认关闭；开启后写 ai_switch_on）
        st, s0 = c.call("GET", "/api/v1/settings")
        check("设置默认出站总开关关闭", st == 200 and s0["settings"]["outbound_enabled"] is False, s0)
        st, s1 = c.call("PATCH", "/api/v1/settings", {"outbound_enabled": "yes"})
        check("设置类型错误 → 400", st == 400 and s1["error"]["code"] == "bad_request", s1)
        st, g0 = c.call("POST", "/api/v1/egress/check", {"library_id": std["library_id"], "item_ids": [iid], "purpose": "ai_analysis"})
        check("总开关关闭 → 出站一律拒绝 outbound_disabled", st == 200 and g0["allowed"] is False and g0["reason"] == "outbound_disabled", g0)
        st, s1 = c.call("PATCH", "/api/v1/settings", {"outbound_enabled": True})
        check("开启出站总开关并落盘", st == 200 and s1["settings"]["outbound_enabled"] is True and os.path.isfile(os.path.join(data, "设置", "设置.json")), s1)
        st, g0 = c.call("POST", "/api/v1/egress/check", {"library_id": std["library_id"], "item_ids": [iid], "purpose": "ai_analysis"})
        check("通用库 + 未受保护 + 总开关开启 → 允许出站", st == 200 and g0["allowed"] is True and g0["reason"] == "allowed", g0)

        # 保密级别默认 public / 非法值被拒
        check("条目默认密级 public", it.get("security_level") == "public" and it.get("security_label") == "公开" and it.get("protected") is False, it.get("security_level"))
        st, e = c.call("POST", "/api/v1/items", {"library_id": std["library_id"], "title": "非法密级条目", "topic": "自动化", "body": "## 一\n\n" + "正" * 60, "security_level": "top-secret"})
        check("非法密级 → 400 bad_security_level", st == 400 and e["error"]["code"] == "bad_security_level", e)
        st, e = c.call("POST", "/api/v1/items", {"library_id": std["library_id"], "title": "私密未确认条目", "topic": "自动化", "body": "## 一\n\n" + "密" * 60, "security_level": "private"})
        check("私密未确认 → 409 confirm_required（不落盘）", st == 409 and e["error"]["code"] == "confirm_required", e)

        # 白名单 = 受软件保护（禁止导出、不被外部 AI 引用；scopes 固定 protect）
        st, w = c.call("POST", f"/api/v1/items/{iid}/whitelist", {"reason": "冒烟测试"})
        wl = w["item"]["whitelist"]
        check("加入白名单 → active 且受保护（scopes 固定 protect）", st == 200 and wl["state"] == "active" and wl["protected"] is True and wl["scopes"] == ["protect"], wl)
        check("标记不升版本、不改 updated", w["item"]["version"] == 1 and w["item"]["updated"] == it["updated"])
        with open(os.path.join(folder, "正文.md"), encoding="utf-8") as f:
            md = f.read()
        check("标记持久化在 正文.md frontmatter", "whitelist:" in md and wl["mark_id"] in md and "bound_content_hash" in md and "scopes: [\"protect\"]" in md, md[:300])
        check("标记后 content_hash 不变", w["item"]["content_hash"] == it["content_hash"])
        st, ex = c.call("GET", f"/api/v1/items/{iid}/export?format=md")
        check("受保护条目禁止导出 → 403 export_blocked", st == 403 and ex["error"]["code"] == "export_blocked", ex)

        # 出站判定（v0.3 口径：受保护一律拒绝）
        st, g = c.call("POST", "/api/v1/egress/check", {"library_id": std["library_id"], "item_ids": [iid], "purpose": "ai_analysis"})
        check("受保护（白名单）条目 → 出站拒绝 protected_whitelist", st == 200 and g["allowed"] is False and g["items"][0]["reason"] == "protected_whitelist", g)
        st, g2 = c.call("POST", "/api/v1/egress/check", {"library_id": std["library_id"], "item_ids": [iid], "purpose": "other_purpose"})
        check("非法用途被拒", g2["allowed"] is False and g2["reason"] == "invalid_purpose", g2)
        st, g3 = c.call("POST", "/api/v1/egress/check", {"library_id": std["library_id"], "item_ids": ["kb_19990101_0001"], "purpose": "ai_analysis"})
        check("不存在条目被拒", g3["allowed"] is False)

        # 修改 → 保护转 stale（仍不许出站）
        st, u = c.call("PATCH", f"/api/v1/items/{iid}", {"body": "## 一、用途\n正文被修改。\n", "expected_version": 1})
        check("编辑升到 v2 且保护状态转 stale", st == 200 and u["item"]["version"] == 2 and u["item"]["whitelist"]["state"] == "stale", u.get("item", {}).get("whitelist"))
        st, g = c.call("POST", "/api/v1/egress/check", {"library_id": std["library_id"], "item_ids": [iid], "purpose": "ai_analysis"})
        check("stale → 出站拒绝 protected_stale", g["allowed"] is False and g["items"][0]["reason"] == "protected_stale", g)
        st, e = c.call("PATCH", f"/api/v1/items/{iid}", {"body": "x", "expected_version": 1})
        check("旧版本号写入冲突 409", st == 409 and e["error"]["code"] == "version_conflict", e)
        st, w = c.call("POST", f"/api/v1/items/{iid}/whitelist", {})
        check("重新标记 → active", w["item"]["whitelist"]["state"] == "active" and w["item"]["whitelist"]["scopes"] == ["protect"], w["item"]["whitelist"])

        # 外部篡改 → pending（仍视为受保护）
        mp = os.path.join(folder, "清单.json")
        m = json.load(open(mp, encoding="utf-8"))
        m["whitelist"]["mark_id"] = "wl_tampered_0000"
        json.dump(m, open(mp, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        st, it2 = c.call("GET", f"/api/v1/items/{iid}")
        check("只改清单镜像 → pending", it2["item"]["whitelist"]["state"] == "pending" and it2["item"]["protected"] is True, it2["item"]["whitelist"])
        st, g = c.call("POST", "/api/v1/egress/check", {"library_id": std["library_id"], "item_ids": [iid], "purpose": "ai_analysis"})
        check("pending → 出站拒绝 protected_pending", g["allowed"] is False and g["items"][0]["reason"] == "protected_pending", g)
        st, w = c.call("POST", f"/api/v1/items/{iid}/whitelist", {})
        check("重新标记修复 pending → active", w["item"]["whitelist"]["state"] == "active", w["item"]["whitelist"])

        # 移出白名单 = 解除保护：必须选新密级（默认内部；不能选机密）
        st, e = c.call("DELETE", f"/api/v1/items/{iid}/whitelist?new_security_level=confidential")
        check("移出白名单不能直接选机密 → 400", st == 400 and e["error"]["code"] == "bad_security_level", e)
        st, cl = c.call("DELETE", f"/api/v1/items/{iid}/whitelist?new_security_level=internal")
        check("移出白名单（选内部）→ 解除保护且密级=内部", st == 200 and cl["item"]["whitelist"]["state"] == "unmarked" and cl["item"]["protected"] is False and cl["item"]["security_level"] == "internal", cl.get("item", {}).get("whitelist"))
        st, g = c.call("POST", "/api/v1/egress/check", {"library_id": std["library_id"], "item_ids": [iid], "purpose": "ai_analysis"})
        check("解除保护后 → 允许出站", g["allowed"] is True, g)
        st, ex = c.call("GET", f"/api/v1/items/{iid}/export?format=md")
        check("解除保护后可导出（含 YAML 头与新密级）", st == 200 and ex.get("ok") is True and 'security_level: "internal"' in ex.get("content", "") and ex.get("sha256", "").startswith("sha256:"), str(ex)[:120])

        # 敏感库
        st, w2 = c.call("POST", f"/api/v1/items/{sid}/whitelist", {"reason": "敏感库内也可加"})
        check("敏感库内条目也可加入受保护白名单", w2["item"]["whitelist"]["state"] == "active", w2.get("item", {}).get("whitelist"))
        st, r = c.call("POST", "/api/v1/items", {"library_id": sens["library_id"], "title": "敏感库未保护条目", "topic": "T", "body": "敏感库内的普通条目正文，用于导出拦截与改回通用库测试。"})
        sid2 = r["item"]["id"]
        st, e = c.call("GET", f"/api/v1/items/{sid2}/export")
        check("敏感库条目禁止导出 → 403 export_blocked", st == 403 and e["error"]["code"] == "export_blocked", e)
        st, g = c.call("POST", "/api/v1/egress/check", {"library_id": sens["library_id"], "item_ids": [sid], "purpose": "ai_analysis"})
        check("敏感库 → 一律拒绝", g["allowed"] is False and g["reason"] == "library_sensitive", g)
        st, e = c.call("POST", f"/api/v1/libraries/{sens['library_id']}/egress", {"mode": "standard"})
        check("敏感→通用未输库名 → 拒绝", st == 400 and e["error"]["code"] == "confirm_name_required", e)
        st, e = c.call("POST", f"/api/v1/libraries/{sens['library_id']}/egress", {"mode": "standard", "confirm_name": "错名"})
        check("库名不对 → 拒绝", st == 400)
        st, l = c.call("POST", f"/api/v1/libraries/{sens['library_id']}/egress", {"mode": "standard", "confirm_name": "客户合同库"})
        check("输入库名确认 → 改为通用库 gen+1", st == 200 and next(x for x in l["libraries"] if x["library_id"] == sens["library_id"])["mode"] == "standard", l)
        st, g = c.call("POST", "/api/v1/egress/check", {"library_id": sens["library_id"], "item_ids": [sid], "purpose": "ai_analysis"})
        check("改回通用后，受保护条目仍被拒绝", g["allowed"] is False and g["items"][0]["reason"] == "protected_whitelist", g)
        st, g = c.call("POST", "/api/v1/egress/check", {"library_id": sens["library_id"], "item_ids": [sid2], "purpose": "ai_analysis"})
        check("改回通用后，未受保护条目允许出站", g["allowed"] is True, g)

        # 库策略双源不一致 → fail-closed
        lp = os.path.join(data, "知识库", "客户合同库", "库信息.json")
        info = json.load(open(lp, encoding="utf-8"))
        info["egress"]["generation"] += 1
        json.dump(info, open(lp, "w", encoding="utf-8"), ensure_ascii=False, indent=2)  # 只改库信息不改镜像 → 代次/哈希不符
        st, g = c.call("POST", "/api/v1/egress/check", {"library_id": sens["library_id"], "item_ids": [sid], "purpose": "ai_analysis"})
        check("库策略双源不一致 → 按敏感库拒绝", g["allowed"] is False and g["effective_mode"] == "sensitive" and g["policy_verified"] is False, g)
        st, w = c.call("POST", f"/api/v1/libraries/{sens['library_id']}/egress", {"mode": "standard", "confirm_name": "客户合同库"})
        check("策略异常时可重新写入策略修复", st == 200)

        # 日志链
        st, lv = c.call("GET", "/api/v1/logs/verify")
        check("软件日志哈希链完整", st == 200 and lv["software_log"]["ok"] is True and lv["software_log"]["events"] >= 10, lv)
        check("条目日志哈希链全部完整", lv["item_logs_bad"] == [], lv["item_logs_bad"])
        st, lg = c.call("GET", "/api/v1/logs?limit=300")
        acts = [x["action"] for x in lg["logs"]]
        for a in ("whitelist_mark", "whitelist_unmark", "egress_blocked", "egress_allowed", "export_ok", "export_blocked",
                  "security_level_change", "ai_switch_on", "library_egress_change", "item_create", "search"):
            check("软件日志含动作 " + a, a in acts)

        # Origin 防护
        req = urllib.request.Request(base + "/api/v1/libraries", data=b"{}", method="POST", headers={"Content-Type": "application/json", "Origin": "http://evil.example"})
        try:
            urllib.request.urlopen(req); st = 200
        except urllib.error.HTTPError as e:
            st = e.code
        check("拒绝跨站 Origin 写入", st == 403)

        # ---------- 回归：本次代码走查修复的缺陷 ----------
        # 1) PATCH 传逗号字符串标签应拆成数组，而不是逐字符
        st, u = c.call("PATCH", f"/api/v1/items/{iid}", {"tags": "精修, SOP、验收", "expected_version": u["item"]["version"]})
        check("PATCH 字符串标签被正确拆分", st == 200 and u["item"]["tags"] == ["精修", "SOP", "验收"], u.get("item", {}).get("tags"))
        # 2) expected_version 非整数 → 400 而非 500
        st, e = c.call("PATCH", f"/api/v1/items/{iid}", {"body": "x", "expected_version": "abc"})
        check("expected_version 非法 → 400", st == 400 and e["error"]["code"] == "bad_request", e)
        # 3) limit 参数非法 → 400；超大被钳制
        st, e = c.call("GET", "/api/v1/logs?limit=abc")
        check("logs limit 非整数 → 400", st == 400, e)
        st, e = c.call("GET", "/api/v1/logs?limit=-5")
        check("logs limit 负数 → 400", st == 400, e)
        st, lg2 = c.call("GET", "/api/v1/logs?limit=99999")
        check("logs limit 过大被钳制", st == 200 and 0 < len(lg2["logs"]) <= 1000, len(lg2.get("logs", [])))
        # 4) egress/check 的 item_ids 非数组 → 400
        st, e = c.call("POST", "/api/v1/egress/check", {"library_id": std["library_id"], "item_ids": 123, "purpose": "ai_analysis"})
        check("item_ids 非数组 → 400", st == 400 and e["error"]["code"] == "bad_request", e)
        # 5) Host 非本机（DNS Rebinding）→ 403
        import http.client
        hc = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        hc.request("GET", "/api/v1/health", headers={"Host": "evil.example"})
        r = hc.getresponse(); body = r.read().decode("utf-8")
        check("拒绝非本机 Host（DNS Rebinding）", r.status == 403 and "bad_host" in body, (r.status, body[:80]))
        hc.request("GET", "/", headers={"Host": "evil.example"})
        r = hc.getresponse(); r.read()
        check("非本机 Host 访问静态页也拒绝", r.status == 403, r.status)
        hc.close()
        # 6) 静态目录穿越
        hc = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        hc.request("GET", "/..%2fserver%2fmain.py")
        r = hc.getresponse(); r.read()
        check("静态路径穿越被拒", r.status in (403, 404), r.status)
        hc.close()
        # 7) LIKE 通配符注入：搜 % 不应命中全部
        st, rg = c.call("GET", "/api/v1/search?q=" + urllib.parse.quote("%") + "&library_id=" + std["library_id"])
        check("检索 % 通配符被转义（不返回全量）", st == 200 and rg["hits"] == 0, rg.get("hits"))
        # 8) 日志尾部损坏后：写入仍可用（不崩 500），且校验能发现断链
        with open(os.path.join(data, "日志", "软件日志.jsonl"), "a", encoding="utf-8") as f:
            f.write("{broken json line\n")
        st, x2 = c.call("POST", "/api/v1/items", {"library_id": std["library_id"], "title": "尾部损坏后的新条目", "category": "测试", "topic": "自动化", "tags": "a,b", "body": "## 一\n\n损坏恢复测试正文。"})
        check("日志尾部损坏后新建条目仍成功", st == 201 and x2["item"]["title"] == "尾部损坏后的新条目", (st, str(x2)[:120]))
        st, h2 = c.call("GET", "/api/v1/health")
        check("日志尾部损坏后 /health 仍可用且报链异常", st == 200 and h2["ok"] is True and h2["stats"]["log_chain"]["ok"] is False, h2.get("stats", {}).get("log_chain"))

        check("全部通过", not FAIL, FAIL)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
        shutil.rmtree(data, ignore_errors=True)
    print(f"\n合计 PASS {len(PASS)} / FAIL {len(FAIL)}")
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
