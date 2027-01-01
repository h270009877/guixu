# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""网页抽取共用的轻量 DOM / 文本工具（纯函数，不读写文件、不联网）。"""
import re
from urllib.parse import unquote, urlsplit


def tag_name(el):
    """安全读取小写标签名；非元素节点返回空串。"""
    t = getattr(el, "tag", None)
    return t.lower() if isinstance(t, str) else ""


def clean_text(s):
    return re.sub(r"\s+", " ", s or "").strip()


def nonws_len(s):
    return len(re.sub(r"\s+", "", s or ""))


def clip_text(s, n):
    s = (s or "").strip()
    return s if len(s) <= n else s[: max(0, n - 1)].rstrip() + "…"


def node_text(el):
    try:
        return clean_text(el.text_content())
    except Exception:
        return ""


def id_class(el):
    return ((el.get("id") or "") + " " + (el.get("class") or "")).strip()


def url_host(url):
    try:
        return (urlsplit(url).hostname or "").lower()
    except Exception:
        return ""


def url_filename(url):
    try:
        seg = urlsplit(url).path.rsplit("/", 1)[-1]
        return unquote(seg)[:80]
    except Exception:
        return ""


def strip_dom_noise(doc):
    """移除注释与脚本/样式等不可见节点（保留 tail 文本）。"""
    for c in doc.xpath("//comment()"):
        p = c.getparent()
        if p is not None:
            p.remove(c)
    for el in doc.xpath("//script | //style | //noscript | //template | //svg | //canvas"):
        try:
            el.drop_tree()
        except Exception:
            p = el.getparent()
            if p is not None:
                p.remove(el)


def has_ancestor(el, roots):
    node = el
    while node is not None:
        if node in roots:
            return True
        node = node.getparent()
    return False
