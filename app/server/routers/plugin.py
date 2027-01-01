# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟 v0.9.0 · 浏览器采集插件接口（仅本机；配对令牌鉴权）。

两类入口：
  · 网页端（同源页面）调用：POST /plugin/pair-code、GET /plugin/devices、DELETE /plugin/devices/{id}
  · 插件（chrome-extension:// Origin + X-Guixu-Token）调用：
      POST /plugin/pair（用 6 位配对码换令牌，无需令牌）
      GET  /plugin/status、POST /plugin/precheck、POST /plugin/capture、POST /plugin/capture-document
      POST /plugin/auto-learn（后台自动学习页面结构并保存规则；不抓取）
      GET  /plugin/rules、POST /plugin/rules（只保存规则不入库）、PATCH /plugin/rules/{rule_id}、DELETE /plugin/rules/{rule_id}
"""
from fastapi import APIRouter, Body, Depends, Query, Request, Response

from config import RuntimeConfig
from core import ApiError, Core
from deps import get_cfg, get_core
from services import asset_repair, plugin_auth, plugin_capture, plugin_faults as PF, sniff_rules

router = APIRouter(prefix="/api/v1/plugin", tags=["plugin"])


def require_plugin(request: Request, core: Core = Depends(get_core)):
    """校验插件设备令牌（X-Guixu-Token，或 Authorization: Bearer <token>）。"""
    token = (request.headers.get("x-guixu-token") or "").strip()
    if not token:
        auth = (request.headers.get("authorization") or "").strip()
        if auth.lower().startswith("bearer "):
            token = auth[7:].strip()
    device = plugin_auth.verify_token(core, token)
    if not device:
        raise ApiError("plugin_unauthorized", "插件令牌无效或已撤销，请在归墟网页端「设置 → 浏览器插件」重新生成配对码后再配对", 401)
    return device


# ---------------- 配对（网页端生成配对码 / 插件提交配对码） ----------------

@router.post("/pair-code")
def plugin_pair_code(core: Core = Depends(get_core)):
    """网页端：生成 6 位配对码（5 分钟有效、一次有效；重新生成会作废旧码）。"""
    return plugin_auth.generate_pair_code(core)


@router.post("/pair")
def plugin_pair(payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    """插件：用配对码换长期设备令牌；同时返回服务状态（库列表 / 总开关 / 规则数）。"""
    b = payload or {}
    r = plugin_auth.pair_device(core, code=b.get("code"), device_name=b.get("device_name"))
    st = plugin_capture.plugin_status(core)
    st.update({"ok": True, "paired": True, "token": r["token"], "device": r["device"]})
    return st


# ---------------- 设备管理（网页端） ----------------

@router.get("/devices")
def plugin_devices(core: Core = Depends(get_core)):
    rows = plugin_auth.list_devices(core)
    return {"ok": True, "count": len(rows), "devices": rows}


@router.delete("/devices/{device_id}")
def plugin_device_revoke(device_id: str, core: Core = Depends(get_core)):
    return plugin_auth.revoke_device(core, device_id)


# ---------------- 插件运行接口（需令牌） ----------------

@router.get("/status")
def plugin_state(request: Request, device: dict = Depends(require_plugin), core: Core = Depends(get_core)):
    st = plugin_capture.plugin_status(core)
    st["paired"] = True
    st["device"] = device
    try:
        scan = PF.scan_unresolved(request.app.state.fault_store, max_items=10)
        st["faults"] = {"unresolved": scan["count"], "scanned_at": scan["scanned_at"],
                        "items": [{"id": x.get("id"), "title": x.get("title"), "at": x.get("at"),
                                   "category": x.get("category")} for x in scan["items"][:10]]}
    except Exception:
        st["faults"] = {"unresolved": 0, "items": []}
    return st


@router.post("/precheck")
def plugin_precheck(payload: dict | None = Body(default=None), device: dict = Depends(require_plugin),
                    core: Core = Depends(get_core), cfg: RuntimeConfig = Depends(get_cfg)):
    """只读预检：当前页 HTML → 模块清单 + 规则命中 + 库 / 总开关 / 重复链接（通过闸门时后台预取正文图片）。"""
    b = payload or {}
    return plugin_capture.plugin_precheck(core, url=b.get("url"), html=b.get("html"),
                                          library_id=b.get("library_id") or None, cfg=cfg)


@router.post("/auto-learn")
def plugin_auto_learn_endpoint(payload: dict | None = Body(default=None),
                               device: dict = Depends(require_plugin), core: Core = Depends(get_core),
                               cfg: RuntimeConfig = Depends(get_cfg)):
    """后台静默学习当前页结构：分析并保存站点规则，不抓取、不入库、不下载素材（命中规则时后台预取图片）。"""
    b = payload or {}
    return plugin_capture.plugin_auto_learn(core, url=b.get("url"), html=b.get("html"), device=device, cfg=cfg)


@router.post("/faults/report")
def plugin_fault_report_endpoint(request: Request, payload: dict | None = Body(default=None),
                                 device: dict = Depends(require_plugin), core: Core = Depends(get_core)):
    """插件运行故障自动上报：只收阶段/错误码/状态码/消息/堆栈等诊断信息，绝不收 HTML。"""
    b = payload or {}
    if not (b.get("code") or b.get("message") or b.get("http_status") or b.get("status")):
        raise ApiError("bad_request", "缺少插件故障代码或现象描述", 400)
    r = PF.report_plugin_fault(request.app.state.fault_store, b, device)
    try:
        core.log("plugin_fault_report", "插件自动上报故障：" + r["record"]["title"],
                 {"id": r["record"]["id"], "code": b.get("code") or "",
                  "stage": b.get("stage") or "", "auto_heal": r["auto_heal"].get("available") is True})
    except Exception:
        pass
    return r


@router.post("/faults/{fid}/resolve")
def plugin_fault_resolve_endpoint(fid: str, request: Request, payload: dict | None = Body(default=None),
                                   device: dict = Depends(require_plugin), core: Core = Depends(get_core)):
    """插件回报自愈结果（只允许插件来源的故障记录）。"""
    r = PF.resolve_plugin_fault(request.app.state.fault_store, fid, payload or {})
    if r is None:
        raise ApiError("not_found", "插件故障记录不存在", 404)
    try:
        core.log("plugin_fault_resolve", "插件自动重试已登记结果：" + r["title"],
                 {"id": fid, "result": r["resolution"]["result"], "action": r["resolution"]["action"]})
    except Exception:
        pass
    return {"ok": True, "record": r}


@router.post("/capture")
def plugin_capture_endpoint(response: Response, request: Request, payload: dict | None = Body(default=None),
                            device: dict = Depends(require_plugin), core: Core = Depends(get_core),
                            cfg: RuntimeConfig = Depends(get_cfg)):
    """按浏览器已渲染 HTML 采集入库（不重新访问目标网页；图片 / 内嵌附件仍受出站总开关约束）。"""
    b = payload or {}
    r = plugin_capture.plugin_capture(
        core, cfg, url=b.get("url"), html=b.get("html"),
        module_ids=b.get("module_ids") if "module_ids" in b else None,
        library_id=b.get("library_id") or None, category=b.get("category"),
        topic=b.get("topic"), tags=b.get("tags"),
        on_duplicate=b.get("on_duplicate") or "skip",
        localize_images=True if b.get("localize_images") is None else bool(b.get("localize_images")),
        split_sections=bool(b.get("split_sections")),
        save_rule=bool(b.get("save_rule")), rule_name=b.get("rule_name"), device=device,
        fault_store=request.app.state.fault_store)
    response.status_code = 201 if r.get("status") == "created" else 200
    return r


@router.post("/refetch-assets")
def plugin_refetch_assets_endpoint(request: Request, payload: dict | None = Body(default=None),
                                   device: dict = Depends(require_plugin), core: Core = Depends(get_core)):
    """浏览器现场补采：接收当前页上下文取回的图片字节，替换条目正文里的外链图片并登记自愈结果。"""
    b = payload or {}
    item_id = str(b.get("item_id") or "").strip()
    if not item_id:
        raise ApiError("bad_request", "缺少 item_id", 400)
    r = asset_repair.apply_browser_assets(core, item_id, b.get("assets"),
                                          store=request.app.state.fault_store)
    try:
        core.log("plugin_asset_refetch", "浏览器现场补采图片：" + item_id,
                 {"item_id": item_id, "received": r.get("received", 0), "replaced": r.get("replaced", 0),
                  "remaining": r.get("remaining", 0),
                  "device_id": (device or {}).get("device_id") or ""})
    except Exception:
        pass
    return r


@router.post("/capture-document")
def plugin_capture_document_endpoint(response: Response, payload: dict | None = Body(default=None),
                                     device: dict = Depends(require_plugin), core: Core = Depends(get_core),
                                     cfg: RuntimeConfig = Depends(get_cfg)):
    """当前标签页是 PDF / Office / TXT 时直接按文档采集（由本机下载并抽取）。"""
    b = payload or {}
    r = plugin_capture.plugin_capture_document(
        core, cfg, url=b.get("url"), library_id=b.get("library_id") or None,
        category=b.get("category"), topic=b.get("topic"), tags=b.get("tags"),
        on_duplicate=b.get("on_duplicate") or "skip", device=device)
    response.status_code = 201 if r.get("status") == "created" else 200
    return r


@router.get("/rules")
def plugin_rules(device: dict = Depends(require_plugin), core: Core = Depends(get_core),
                 site: str | None = Query(default=None), q: str | None = Query(default=None)):
    rows = sniff_rules.list_rules_public(core, site=site, q=q)
    return {"ok": True, "count": len(rows), "rules": rows}


@router.post("/rules")
def plugin_rule_save(payload: dict | None = Body(default=None), device: dict = Depends(require_plugin),
                     core: Core = Depends(get_core)):
    """只保存站点规则（v0.13.5：插件弹窗「保存规则」按钮）：当前页 HTML + 勾选模块 → 规则库，不抓取、不入库。"""
    b = payload or {}
    return plugin_capture.plugin_save_rule(core, url=b.get("url"), html=b.get("html"),
                                           module_ids=b.get("module_ids"), rule_name=b.get("rule_name"), device=device)


@router.patch("/rules/{rule_id}")
def plugin_rule_patch(rule_id: str, payload: dict | None = Body(default=None),
                      device: dict = Depends(require_plugin), core: Core = Depends(get_core)):
    b = payload or {}
    rule, total = sniff_rules.update_rule(core, rule_id, name=b.get("name"), enabled=b.get("enabled"))
    return {"ok": True, "rule": rule, "rules_count": total}


@router.delete("/rules/{rule_id}")
def plugin_rule_delete(rule_id: str, device: dict = Depends(require_plugin), core: Core = Depends(get_core)):
    rule, total = sniff_rules.delete_rule(core, rule_id)
    return {"ok": True, "deleted": True, "rule": rule, "rules_count": total}
