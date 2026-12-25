# -*- coding: utf-8 -*-
"""归墟 v0.9.0 · 浏览器采集插件接口（仅本机；配对令牌鉴权）。

两类入口：
  · 网页端（同源页面）调用：POST /plugin/pair-code、GET /plugin/devices、DELETE /plugin/devices/{id}
  · 插件（chrome-extension:// Origin + X-Guixu-Token）调用：
      POST /plugin/pair（用 6 位配对码换令牌，无需令牌）
      GET  /plugin/status、POST /plugin/precheck、POST /plugin/capture、POST /plugin/capture-document
      GET  /plugin/rules、POST /plugin/rules（只保存规则不入库）、PATCH /plugin/rules/{rule_id}、DELETE /plugin/rules/{rule_id}
"""
from fastapi import APIRouter, Body, Depends, Query, Request, Response

from config import RuntimeConfig
from core import ApiError, Core
from deps import get_cfg, get_core
from services import plugin_auth, plugin_capture, sniff_rules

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
def plugin_state(device: dict = Depends(require_plugin), core: Core = Depends(get_core)):
    st = plugin_capture.plugin_status(core)
    st["paired"] = True
    st["device"] = device
    return st


@router.post("/precheck")
def plugin_precheck(payload: dict | None = Body(default=None), device: dict = Depends(require_plugin),
                    core: Core = Depends(get_core)):
    """只读预检：当前页 HTML → 模块清单 + 规则命中 + 库 / 总开关 / 重复链接。"""
    b = payload or {}
    return plugin_capture.plugin_precheck(core, url=b.get("url"), html=b.get("html"),
                                          library_id=b.get("library_id") or None)


@router.post("/capture")
def plugin_capture_endpoint(response: Response, payload: dict | None = Body(default=None),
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
        save_rule=bool(b.get("save_rule")), rule_name=b.get("rule_name"), device=device)
    response.status_code = 201 if r.get("status") == "created" else 200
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
