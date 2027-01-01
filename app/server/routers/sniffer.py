# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟 v0.9.0 · 页面结构嗅探与规则管理路由（采集前置环节；结果可被其他模块复用）。"""
from fastapi import APIRouter, Body, Depends, Query

from config import RuntimeConfig
from core import Core
from deps import get_cfg, get_core, parse_limit
from services.sniff_rules import delete_rule, update_rule
from services.sniffer import get_sniff, list_sniffs, save_sniff_rule, sniff_url
from services import sniff_rules

router = APIRouter(prefix="/api/v1/sniff", tags=["sniff"])


@router.post("")
def sniff_endpoint(payload: dict | None = Body(default=None),
                   core: Core = Depends(get_core), cfg: RuntimeConfig = Depends(get_cfg)):
    """嗅探一个网址的页面结构（只读探测，不写入知识库）。
    成功返回 200 + 完整嗅探结果（含 sniff_id、页面类型、布局、区块、导航、资料分布、preview.svg，
    以及 M6.6（v0.8.0）的 modules 模块清单与 rule 规则匹配信息）；
    失败返回明确错误码与中文提示（见 services/sniffer.py 顶部异常表）。"""
    b = payload or {}
    return sniff_url(core, cfg, url=b.get("url"), library_id=b.get("library_id") or None)


@router.post("/rules")
def sniff_rule_save_endpoint(payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    """把一次嗅探的模块「采用 / 排除」录入规则库（同名站点 + 同结构覆盖）。
    body: {sniff_id, name?, adopted?: [m01...], excluded?: [m02...]}；name 留空则自动命名「网站名-提取模块」。"""
    b = payload or {}
    return save_sniff_rule(core, sniff_id=b.get("sniff_id"), name=b.get("name"),
                           adopted=b.get("adopted"), excluded=b.get("excluded"))


@router.get("/rules")
def sniff_rules_list(site: str | None = Query(default=None, description="只列出该站点（site key）的规则"),
                     q: str | None = Query(default=None, description="按规则名 / 站点关键字过滤"),
                     core: Core = Depends(get_core)):
    """站点规则库列表（v0.9.0）：按更新时间倒序；可 ?site= 精确过滤、?q= 模糊搜索。"""
    rows = sniff_rules.list_rules_public(core, site=site, q=q)
    return {"ok": True, "count": len(rows), "rules": rows}


@router.patch("/rules/{rule_id}")
def sniff_rule_patch(rule_id: str, payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    """修改站点规则：改名 / 启停（body: {name?, enabled?}）。"""
    b = payload or {}
    rule, total = update_rule(core, rule_id, name=b.get("name"), enabled=b.get("enabled"))
    return {"ok": True, "rule": rule, "rules_count": total}


@router.delete("/rules/{rule_id}")
def sniff_rule_delete(rule_id: str, core: Core = Depends(get_core)):
    """删除站点规则（下次遇到该结构会回到「嗅探 → 勾选」流程）。"""
    rule, total = delete_rule(core, rule_id)
    return {"ok": True, "deleted": True, "rule": rule, "rules_count": total}


@router.get("/history")
def sniff_history(limit: str | None = Query(default=None, description="返回条数上限（1–50）"),
                  core: Core = Depends(get_core)):
    """最近嗅探记录（摘要，按时间倒序；不含 SVG，需要时用 /{sniff_id} 取完整结果）。"""
    n = parse_limit(limit, default=10, lo=1, hi=50)
    rows = list_sniffs(core, limit=n)
    return {"ok": True, "count": len(rows), "sniffs": rows}


@router.get("/{sniff_id}")
def sniff_detail(sniff_id: str, core: Core = Depends(get_core)):
    """按 sniff_id 读取已落盘的嗅探结果（供采集确认与后续模块复用）。"""
    return get_sniff(core, sniff_id)
