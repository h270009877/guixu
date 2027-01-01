# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""办公文件（v0.10.0）公共工具：类型映射、颜色 / 数值清洗、图片资产存取、ID 生成。

八类办公块与原件格式的对应关系（v0.12.0 起加入 图表 / 思维导图；v0.19.0 起加入 画板）：
  doc   文档    → .docx  Word 文档（OOXML，WPS / Office 可直接打开）
  sheet 表格    → .xlsx  Excel 工作簿（OOXML）
  chart 图表    → .xlsx  Excel 原生图表（OOXML，openpyxl 生成 Bar/Line/Area/Pie/Doughnut 图表）
  draw  画图    → .pptx  单页矢量画布（WPS 演示 / PowerPoint 打开编辑）
  table 数据表  → .xlsx  带表头、下拉选项、日期格式的 Excel 工作表（含隐藏字段说明页）
  mind  思维导图 → .xmind XMind 思维导图（ZIP：XMind 2020+ content.json + XMind 8 content.xml）
  board 画板    → .drawio draw.io 画板（未压缩 XML，架构图 / 流程图 / 自由布局，draw.io 可直接打开）
  ppt   PPT     → .pptx  多页演示文稿
"""
import base64
import hashlib
import os
import re
import secrets
import string

from errors import ApiError

# 新建弹窗里的五类
KINDS = {
    "doc": {"label": "文档", "ext": ".docx", "type": "doc", "format": "docx", "mime": "Word（.docx）", "footer": "用 WPS 文字 / Microsoft Word 打开继续编辑"},
    "sheet": {"label": "表格", "ext": ".xlsx", "type": "xlsx", "format": "xlsx", "mime": "Excel（.xlsx）", "footer": "用 WPS 表格 / Microsoft Excel 打开继续编辑"},
    "chart": {"label": "图表", "ext": ".xlsx", "type": "chart", "format": "xlsx-chart", "mime": "Excel 图表（.xlsx）", "footer": "用 WPS 表格 / Microsoft Excel 打开，图表与数据可继续编辑"},
    "mind": {"label": "思维导图", "ext": ".xmind", "type": "mind", "format": "xmind", "mime": "XMind 思维导图（.xmind）", "footer": "用 XMind / WPS 思维导图打开继续编辑"},
    "draw": {"label": "画图", "ext": ".pptx", "type": "draw", "format": "pptx-draw", "mime": "单页画布（.pptx）", "footer": "保存为单页 .pptx 画布，用 WPS 演示 / Microsoft PowerPoint 打开编辑"},
    "table": {"label": "数据表", "ext": ".xlsx", "type": "dtable", "format": "xlsx-table", "mime": "Excel 数据表（.xlsx）", "footer": "用 WPS 表格 / Microsoft Excel 打开，下拉选项与日期格式均保留"},
    "board": {"label": "画板", "ext": ".drawio", "type": "board", "format": "drawio", "mime": "draw.io 画板（.drawio）", "footer": "保存为 .drawio 画板，可用 draw.io / diagrams.net 打开继续编辑，也可在归墟导出 SVG / PNG"},
    "ppt": {"label": "PPT", "ext": ".pptx", "type": "pptx", "format": "pptx", "mime": "PowerPoint 演示（.pptx）", "footer": "用 WPS 演示 / Microsoft PowerPoint 打开继续编辑"},
}
# 旧版（v0.9.1）新建文件类型：继续支持新建 / 下载，但不再出现在新建弹窗
LEGACY_KINDS = {"docx", "xlsx", "csv", "chart"}

# 条目 type 字段 → 办公 kind（历史条目没有 manifest.office 时用于兜底识别）
TYPE_TO_KIND = {"doc": "doc", "xlsx": "sheet", "draw": "draw", "dtable": "table", "pptx": "ppt", "board": "board"}

MAX_TITLE = 120
MAX_BLOCKS = 500
MAX_CELLS = 6000
MAX_ASSET_BYTES = 6 * 1024 * 1024
ASSET_DIR = "附件/assets"
_DATA_URL_RE = re.compile(r"^data:image/(png|jpe?g|gif|webp|bmp);base64,([A-Za-z0-9+/=\s]+)$", re.I | re.S)
_IMG_EXT = {"png": "png", "jpeg": "jpg", "jpg": "jpg", "gif": "gif", "webp": "webp", "bmp": "bmp"}

PALETTE = {
    "ink": "#1F2933", "muted": "#6B7280", "line": "#D8D5CC", "soft": "#F3F1EA",
    "accent": "#2E4642", "gold": "#B8863B", "blue": "#3B6FD8", "red": "#C0392B",
    "green": "#2F855A", "white": "#FFFFFF",
}


def new_id(prefix="e"):
    """短随机 ID（仅字母数字，前后端都安全）。"""
    alphabet = string.ascii_lowercase + string.digits
    return prefix + "_" + "".join(secrets.choice(alphabet) for _ in range(8))


def clip_text(v, n=2000):
    s = "" if v is None else str(v)
    s = s.replace("\x00", "")
    return s[:n]


def clean_hex(v, default=None):
    """把 #RGB / #RRGGBB / RRGGBB 规范成 #RRGGBB；非法返回 default。"""
    s = str(v or "").strip()
    if not s or s.lower() in ("none", "transparent"):
        return default
    if re.fullmatch(r"#[0-9a-fA-F]{3}", s):
        s = "#" + "".join(c * 2 for c in s[1:])
    if re.fullmatch(r"#[0-9a-fA-F]{6}", s):
        return s.upper()
    if re.fullmatch(r"[0-9a-fA-F]{6}", s):
        return "#" + s.upper()
    return default


def hex6(v, default="000000"):
    h = clean_hex(v, None)
    return h[1:] if h else default


def clamp(v, lo, hi, default=None):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return default if default is not None else lo
    if x != x:  # NaN
        return default if default is not None else lo
    return max(lo, min(hi, x))


def to_int(v, default=0, lo=None, hi=None):
    try:
        x = int(round(float(v)))
    except (TypeError, ValueError):
        x = default
    if lo is not None:
        x = max(lo, x)
    if hi is not None:
        x = min(hi, x)
    return x


def to_number(v):
    """尝试把值转成 int / float；失败返回 None。空串 / 布尔不算数字。"""
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        if v != v:
            return None
        return int(v) if isinstance(v, int) or float(v).is_integer() else float(v)
    s = str(v if v is not None else "").strip().replace(",", "").replace("，", "")
    if not s or s in ("-", "+", "."):
        return None
    try:
        f = float(s)
    except ValueError:
        return None
    if f != f or f in (float("inf"), float("-inf")):
        return None
    return int(f) if f.is_integer() and "." not in s and "e" not in s.lower() else f


# ---------------- 图片资产（附件/assets/） ----------------
def assets_dir(folder):
    p = os.path.join(folder, "附件", "assets")
    os.makedirs(p, exist_ok=True)
    return p


def asset_abs(folder, rel):
    """把模型里的 附件/assets/xxx 解析为绝对路径；非法或不存在返回 None。"""
    s = str(rel or "").replace("\\", "/")
    parts = [p for p in s.split("/") if p]
    if len(parts) != 3 or parts[0] != "附件" or parts[1] != "assets":
        return None
    name = parts[2]
    if name in (".", "..") or any(ch in name for ch in '/\\:\x00'):
        return None
    base = os.path.realpath(os.path.join(folder, "附件", "assets"))
    full = os.path.realpath(os.path.join(base, name))
    if not full.startswith(base + os.sep) or not os.path.isfile(full):
        return None
    return full


def store_data_url(folder, src):
    """把 data:image/...;base64 写入 附件/assets/，返回 '附件/assets/of_xxx.ext'；不合法返回 None。"""
    m = _DATA_URL_RE.match(str(src or "").strip())
    if not m:
        return None
    kind = m.group(1).lower()
    try:
        data = base64.b64decode(re.sub(r"\s+", "", m.group(2)), validate=True)
    except Exception:
        return None
    if not data or len(data) > MAX_ASSET_BYTES:
        return None
    ext = _IMG_EXT.get(kind, "png")
    name = "of_" + hashlib.sha1(data).hexdigest()[:16] + "." + ext
    d = assets_dir(folder)
    p = os.path.join(d, name)
    if not os.path.isfile(p):
        tmp = p + ".tmp"
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, p)
    return ASSET_DIR + "/" + name


def store_image_bytes(folder, data, ext="png", prefix="of"):
    """把解析 Office 文件时读出的图片字节存入 附件/assets/，返回相对路径。"""
    ext = (ext or "png").lower().lstrip(".")
    if ext == "jpeg":
        ext = "jpg"
    if ext not in ("png", "jpg", "jpeg", "gif", "webp", "bmp"):
        ext = "png"
    if not data or len(data) > MAX_ASSET_BYTES:
        return None
    name = f"{prefix}_" + hashlib.sha1(data).hexdigest()[:16] + "." + ext
    p = os.path.join(assets_dir(folder), name)
    if not os.path.isfile(p):
        tmp = p + ".tmp"
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, p)
    return ASSET_DIR + "/" + name


def normalize_asset_src(folder, src):
    """模型里的图片 src：data URL → 落盘；已落盘的合法路径 → 原样返回；其余 → None。"""
    s = str(src or "").strip()
    if s.lower().startswith("data:image/"):
        return store_data_url(folder, s)
    if asset_abs(folder, s):
        return s.replace("\\", "/")
    return None


def clean_image_ext(content_type, name=""):
    ct = str(content_type or "").lower()
    for k, v in (("png", "png"), ("jpeg", "jpg"), ("jpg", "jpg"), ("gif", "gif"), ("webp", "webp"), ("bmp", "bmp")):
        if k in ct:
            return v
    e = os.path.splitext(str(name or ""))[1].lower().lstrip(".")
    return {"jpeg": "jpg"}.get(e, e or "png")


def bad(code, msg, status=400):
    return ApiError(code, msg, status)
