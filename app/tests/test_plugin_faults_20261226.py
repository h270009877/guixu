# -*- coding: utf-8 -*-
"""归墟 · 插件故障上报 / 经验自愈 / 启动扫描接口回归测试。

只使用临时目录与本机 TestClient，不访问外部网络、不写真实故障库。
运行：app/.venv/Scripts/python.exe app/tests/test_plugin_faults_20261226.py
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

import app as app_mod                                  # noqa: E402
from config import RuntimeConfig                       # noqa: E402
from core import Core                                  # noqa: E402

PASS, FAIL = [], []
EX_ORIGIN = "chrome-extension://abcdefghijklmnopabcdefghijklmnop"


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name +
          (("  -> " + str(extra)[:360]) if (extra and not cond) else ""))


def main():
    core = None
    data = tempfile.mkdtemp(prefix="gx_plugin_fault_test_")
    fault_dir = os.path.join(data, "faults")
    old_env = os.environ.get("GX_FAULT_DIR")
    os.environ["GX_FAULT_DIR"] = fault_dir
    try:
        core = Core(os.path.join(data, "data"))
        lib_id = core.create_library("插件故障测试库")["library_id"]
        core.switch_library(lib_id)
        c = TestClient(app_mod.create_app(core, RuntimeConfig(allow_private_fetch=True)),
                       base_url="http://127.0.0.1")
        store = c.app.state.fault_store

        def h(token=None, origin=EX_ORIGIN):
            headers = {"Origin": origin}
            if token:
                headers["X-Guixu-Token"] = token
            return headers

        pair_code = c.post("/api/v1/plugin/pair-code").json()
        paired = c.post("/api/v1/plugin/pair",
                        json={"code": pair_code["code"], "device_name": "插件故障测试设备"},
                        headers=h()).json()
        token = paired.get("token", "")
        check("前置：测试设备配对成功", token.startswith("gxp_"), paired)

        report_url = "/api/v1/plugin/faults/report"
        sample = {
            "stage": "precheck", "code": "not_guixu", "http_status": 404,
            "message": "页面预检请求失败（HTTP 404）", "error_log": "stack: 页面预检 404\nat background.js:42",
            "url": "https://shop.example.com/product/123?token=SECRET_QUERY",
            "plugin_version": "1.2.3", "browser": "Chrome 143",
            "html": "SECRET_HTML_MARKER", "page_html": "SECRET_HTML_MARKER",
            "screenshot": "SECRET_SCREENSHOT_MARKER", "cookies": "SECRET_COOKIE_MARKER",
            "client_event_id": "evt-1",
        }

        # ---------- 入口守卫与安全边界 ----------
        r = c.post(report_url, json=sample)
        check("无令牌上报 → 401", r.status_code == 401, r.text[:180])
        r = c.post(report_url, json=sample, headers=h(token, "https://evil.example"))
        check("非扩展 Origin 上报 → 403 bad_origin",
              r.status_code == 403 and (r.json().get("error") or {}).get("code") == "bad_origin", r.text[:180])
        r = c.post(report_url, json={}, headers=h(token))
        check("缺少故障代码/描述 → 400 bad_request",
              r.status_code == 400 and (r.json().get("error") or {}).get("code") == "bad_request", r.text[:180])

        # ---------- 首报：持久化、脱敏、不可自愈 ----------
        base_unresolved = store.stats()["unresolved"]
        r = c.post(report_url, json=sample, headers=h(token))
        first = r.json()
        rec1 = first.get("record") or {}
        fid1 = rec1.get("id", "")
        ev = rec1.get("evidence") or {}
        dumped = json.dumps(rec1, ensure_ascii=False)
        check("首报成功并得到未解决插件记录",
              r.status_code == 200 and first.get("ok") is True and rec1.get("source") == "plugin"
              and rec1.get("status") == "unresolved" and rec1.get("category") == "plugin_connection"
              and rec1.get("signature") == "plugin_precheck_not_guixu" and fid1.startswith("FR-"),
              first)
        check("首报无历史经验不自动执行", (first.get("auto_heal") or {}).get("available") is False, first.get("auto_heal"))
        check("原始日志/故障现象/设备证据已记录",
              "stack: 页面预检 404" in (rec1.get("error_log") or "")
              and "页面预检" in (rec1.get("symptom") or "")
              and ev.get("stage") == "precheck" and ev.get("code") == "not_guixu"
              and ev.get("http_status") == 404 and ev.get("host") == "shop.example.com"
              and ev.get("plugin_version") == "1.2.3"
              and ev.get("device_id") == (paired.get("device") or {}).get("device_id"),
              (rec1, ev))
        check("故障证据白名单脱敏：不含 HTML/截图/Cookie/查询参数",
              all(x not in dumped for x in
                  ("SECRET_HTML_MARKER", "SECRET_SCREENSHOT_MARKER", "SECRET_COOKIE_MARKER", "SECRET_QUERY")),
              dumped[:500])
        check("故障文件真实落盘、索引包含该记录",
              os.path.exists(os.path.join(store.records_dir, fid1 + ".json"))
              and any(x.get("id") == fid1 for x in store.list(limit=300)))

        # ---------- 未解决同指纹去重、扫描与插件状态 ----------
        r = c.post(report_url, json=sample, headers=h(token))
        dup = r.json()
        check("同一未解决故障再次上报：合并次数而不新增记录",
              r.status_code == 200 and (dup.get("record") or {}).get("id") == fid1
              and int((dup.get("record") or {}).get("occurrences") or 0) == 2
              and dup.get("auto_heal", {}).get("available") is False, dup)
        scan = c.get("/api/v1/faults/scan").json()
        scan_ids = [x.get("id") for x in scan.get("items") or []]
        check("启动/手动扫描返回未解决详情并带完整统计",
              scan.get("ok") is True and fid1 in scan_ids and scan.get("count") == store.stats()["unresolved"]
              and scan.get("returned") == len(scan.get("items") or [])
              and any(x.get("id") == fid1 and "error_log" in x for x in scan.get("items") or []),
              {"count": scan.get("count"), "fid1": fid1})
        status = c.get("/api/v1/plugin/status", headers=h(token)).json()
        fsum = status.get("faults") or {}
        check("插件状态返回未解决故障数与摘要",
              fsum.get("unresolved") == store.stats()["unresolved"]
              and any(x.get("id") == fid1 for x in fsum.get("items") or []), fsum)
        listing = c.get("/api/v1/faults?status=unresolved&category=plugin_connection&limit=200").json()
        check("故障列表可按未解决/类别筛选",
              listing.get("ok") is True and any(x.get("id") == fid1 for x in listing.get("records") or [])
              and all(x.get("status") == "unresolved" and x.get("category") == "plugin_connection"
                      for x in listing.get("records") or []), listing.get("stats"))

        # ---------- 人工解决、经验命中、自动重试失败/成功 ----------
        unresolved_before_manual = store.stats()["unresolved"]
        r = c.post("/api/v1/faults", json={"title": "手工记录（不能由插件接口解决）",
                                            "symptom": "手工测试故障"})
        manual_id = (r.json().get("record") or {}).get("id", "")
        r = c.post("/api/v1/plugin/faults/" + manual_id + "/resolve", json={"result": "ok"},
                   headers=h(token))
        check("插件解决接口拒绝非插件来源记录（404）", r.status_code == 404, r.text[:200])
        check("手工记录本身仍为未解决", (store.get(manual_id) or {}).get("status") == "unresolved")

        r = c.post("/api/v1/plugin/faults/" + fid1 + "/resolve",
                   json={"result": "ok", "automatic": False, "action": "retry_once",
                         "steps": ["确认 8765 是归墟服务", "重新预检当前页"],
                         "notes": "用户确认后当前页预检成功"},
                   headers=h(token))
        solved1 = (r.json().get("record") or {})
        check("用户重试成功 → resolved 且记录人工解决步骤",
              r.status_code == 200 and solved1.get("status") == "resolved"
              and (solved1.get("resolution") or {}).get("type") == "manual"
              and (solved1.get("resolution") or {}).get("action") == "retry_once"
              and (solved1.get("resolution") or {}).get("result") == "ok"
              and len((solved1.get("resolution") or {}).get("steps") or []) == 2, solved1)
        check("解决后未解决数恢复（不含随后新增的手工记录）",
              store.stats()["unresolved"] == unresolved_before_manual, store.stats())

        r = c.post(report_url, json=sample, headers=h(token))
        second = r.json()
        rec2 = second.get("record") or {}
        plan2 = second.get("auto_heal") or {}
        fid2 = rec2.get("id", "")
        check("相同故障再发生：新建记录并关联已解决案例",
              r.status_code == 200 and fid2 != fid1 and rec2.get("status") == "unresolved"
              and fid1 in (rec2.get("related") or []), rec2)
        check("命中成功历史 → 下发白名单 retry_once 与来源证据",
              plan2.get("available") is True and plan2.get("action") == "retry_once"
              and plan2.get("history_id") == fid1 and plan2.get("score") == 1
              and len(plan2.get("steps") or []) == 2, plan2)

        r = c.post("/api/v1/plugin/faults/" + fid2 + "/resolve",
                   json={"result": "failed", "automatic": True, "action": "retry_once",
                         "notes": "按历史经验自动重试一次仍失败"},
                   headers=h(token))
        failed2 = (r.json().get("record") or {})
        check("自动重试一次仍失败 → 保持 unresolved 并累计尝试",
              r.status_code == 200 and failed2.get("status") == "unresolved"
              and (failed2.get("resolution") or {}).get("type") == "auto"
              and (failed2.get("resolution") or {}).get("result") == "failed"
              and int(failed2.get("attempts") or 0) == 1, failed2)

        r = c.post(report_url, json=sample, headers=h(token))
        third = r.json()
        rec3 = third.get("record") or {}
        check("失败后的相同故障仍可再次命中历史经验并合并次数",
              rec3.get("id") == fid2 and int(rec3.get("occurrences") or 0) == 2
              and (third.get("auto_heal") or {}).get("available") is True
              and (third.get("auto_heal") or {}).get("history_id") == fid1, third)
        r = c.post("/api/v1/plugin/faults/" + fid2 + "/resolve",
                   json={"result": "ok", "automatic": True, "action": "retry_once",
                         "notes": "本次自动重试成功"},
                   headers=h(token))
        healed = (r.json().get("record") or {})
        check("自动重试成功 → resolved，保留自动解决证据",
              healed.get("status") == "resolved" and (healed.get("resolution") or {}).get("type") == "auto"
              and (healed.get("resolution") or {}).get("result") == "ok"
              and int(healed.get("attempts") or 0) == 2, healed)

        # ---------- allow_heal=false、相似检索与人工解决闭环 ----------
        c.post("/api/v1/plugin/faults/" + fid2 + "/resolve",
               json={"result": "failed", "automatic": True}, headers=h(token))
        quiet = dict(sample, allow_heal=False)
        r = c.post(report_url, json=quiet, headers=h(token))
        quiet_body = r.json()
        check("补报历史故障 allow_heal=false → 不返回可自动执行方案",
              r.status_code == 200 and (quiet_body.get("auto_heal") or {}).get("available") is False
              and "不触发自动重试" in str((quiet_body.get("auto_heal") or {}).get("reason")), quiet_body)

        sr = c.post("/api/v1/faults/search",
                    json={"text": "页面预检 404 无法连接归墟", "category": "plugin_connection",
                          "signature": "plugin_precheck_not_guixu", "limit": 10}).json()
        sm = sr.get("matches") or []
        check("历史相似检索返回已解决成功案例且带得分/解决步骤",
              sr.get("ok") is True and any(x.get("id") == fid1 and x.get("status") == "resolved"
                                             and x.get("score", 0) > 0 for x in sm), sm[:2])

        r = c.post("/api/v1/faults/" + manual_id + "/resolve",
                   json={"result": "ok", "action": "confirm_and_retry",
                         "steps": ["检查端口占用", "重新打开页面"], "notes": "人工在网页端登记"})
        check("网页端可人工登记未解决故障的解决方法",
              r.status_code == 200 and (r.json().get("record") or {}).get("status") == "resolved", r.text[:220])
        scan2 = c.get("/api/v1/faults/scan").json()
        check("已解决记录不再出现在启动扫描列表",
              all(x.get("id") not in (fid1, manual_id) for x in scan2.get("items") or []),
              [x.get("id") for x in scan2.get("items") or []])

        logs = c.get("/api/v1/logs?limit=200").json().get("logs") or []
        actions = [x.get("action") for x in logs]
        check("插件故障上报/解决动作均写审计日志",
              "plugin_fault_report" in actions and "plugin_fault_resolve" in actions, actions[-10:])
        web_dir = os.path.normpath(os.path.join(SERVER, "..", "web"))
        with open(os.path.join(web_dir, "fault-panel.js"), "r", encoding="utf-8") as f:
            panel_js = f.read()
        with open(os.path.join(web_dir, "fault-panel.css"), "r", encoding="utf-8") as f:
            panel_css = f.read()
        check("故障记录卡片使用独立类名，避免被查找面板的 .fp-item 样式污染",
              'class="fp-card"' in panel_js and ".fp-card{" in panel_css and ".fp-item{" not in panel_css)
        check("故障弹窗按内容自然撑开，卡片列表使用非收缩的独立滚动区",
              ".modal.fault-modal{display:block" in panel_css
              and ".fp-list{display:flex;flex-direction:column;gap:9px;flex:none;max-height:48vh;overflow:auto" in panel_css)
        ext_dir = os.path.normpath(os.path.join(SERVER, "..", "extension"))
        with open(os.path.join(ext_dir, "popup.js"), "r", encoding="utf-8") as f:
            popup_js = f.read()
        with open(os.path.join(ext_dir, "popup.css"), "r", encoding="utf-8") as f:
            popup_css = f.read()
        check("popup 未解决故障判定同时覆盖后台未解决数与当前会话待解决数",
              "function hasUnresolvedFaults()" in popup_js
              and "n > 0 || S.faultPending === true" in popup_js)
        check("popup 顶部黄条与故障处理入口存在且 render 已接入",
              'id="faultTopWarn"' in popup_js and 'role="alert"' in popup_js
              and "function faultTopWarningHtml()" in popup_js
              and 'headerHtml() + faultTopWarningHtml() + `<div class="pop-body"' in popup_js
              and "'#btnFaults', '#btnFaultsTop', '#brandFaultBang'" in popup_js)
        check("LOGO 右上角红色感叹号随未解决故障显示并带无障碍名称",
              'class="brand-fault-bang"' in popup_js
              and 'aria-label="存在未解决的插件故障"' in popup_js
              and "const faultMark = hasUnresolvedFaults()" in popup_js)
        check("黄条位于头部与主体之间并采用明黄警示配色",
              ".pop-faultwarn {" in popup_css and "background: #FFF4C7" in popup_css
              and "border-bottom: 1px solid #E7C45B" in popup_css
              and ".brand-fault-bang {" in popup_css and "background: #D13F32" in popup_css
              and "position: absolute; top: -5px" in popup_css)
        check("故障解除只减少一次计数且失败分支不清警示",
              "const ok = !!(info && info.result === 'ok');" in popup_js
              and "if (ok) S.faultPending = false;" in popup_js
              and "if (ok && S.status && S.status.faults)" in popup_js
              and "S.status.faults.unresolved = Math.max(0, (Number(S.status.faults.unresolved) || 0) - 1);" in popup_js)
    finally:
        if old_env is None:
            os.environ.pop("GX_FAULT_DIR", None)
        else:
            os.environ["GX_FAULT_DIR"] = old_env
        if core is not None:
            try:
                core.close()
            except Exception:
                pass
        shutil.rmtree(data, ignore_errors=True)

    total = len(PASS) + len(FAIL)
    print(f"\n合计 PASS {len(PASS)} / FAIL {len(FAIL)}（共 {total} 项）")
    if FAIL:
        print("失败项：")
        for name in FAIL:
            print("  - " + name)
        sys.exit(1)


if __name__ == "__main__":
    main()
