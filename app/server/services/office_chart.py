# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""图表（.xlsx 原生图表）模型读写（v0.12.0）：openpyxl 3.1.5（MIT 许可证，可免费商用）。

原件是标准 Excel 工作簿（.xlsx）：
  · 可见工作表「图表」：A 列类别、B 列起各系列（第 1 行是系列名），右侧 H2 锚定一张 Excel 原生图表
    （BarChart / LineChart / AreaChart / PieChart / DoughnutChart），WPS 表格 / Microsoft Excel 打开即可看到图表，
    改表格里的数字图表会跟着变、也可在 Excel 里改图表样式。
  · 隐藏工作表「归墟图表配置」A1：JSON（type / title / showLegend），用于精确读回归墟的图表类型与标题。

内部模型：
  {
    "title": "图表标题", "type": "bar", "showLegend": true,
    "categories": ["1月", "2月", ...],
    "series": [{"name": "销售额", "values": [12, 18, ...]}]
  }
  type：bar（柱状图）/ barH（条形图）/ line（折线图）/ area（面积图）/ pie（饼图）/ doughnut（环形图）
"""
import io
import json

from openpyxl import Workbook, load_workbook
from openpyxl.chart import AreaChart, BarChart, DoughnutChart, LineChart, PieChart, Reference
from openpyxl.chart.label import DataLabelList
from openpyxl.chart.legend import Legend
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.styles import Alignment, Font, PatternFill

from services.office_common import clip_text, to_number

CHART_TYPES = {
    "bar": {"label": "柱状图", "xl": "col"},
    "barH": {"label": "条形图", "xl": "bar"},
    "line": {"label": "折线图"},
    "area": {"label": "面积图"},
    "pie": {"label": "饼图"},
    "doughnut": {"label": "环形图"},
}
_PIE_TYPES = ("pie", "doughnut")
SERIES_COLORS = ["2E4642", "B8863B", "3B6FD8", "C0392B", "2F855A", "7C5CBF", "4F7CAC", "A14B38"]
MAX_CATEGORIES = 60
MAX_SERIES = 8
MAX_NAME = 60
DATA_SHEET = "图表"
CFG_SHEET = "归墟图表配置"


def _clean_text(v, default="", limit=MAX_NAME):
    s = "" if v is None else str(v)
    s = s.replace("\x00", "").replace("\r", " ").replace("\n", " ")
    s = " ".join(s.split()).strip()
    return clip_text(s, limit).strip() or default


def clean_chart_title(v):
    return _clean_text(v, "图表标题", 120)


def default_chart_model(title="图表"):
    return {"title": clean_chart_title(title if title and title != "图表" else "图表标题"), "type": "bar",
            "showLegend": True,
            "categories": ["1月", "2月", "3月", "4月", "5月", "6月"],
            "series": [{"name": "销售额", "values": [12, 18, 15, 24, 20, 28]}]}


def sanitize_chart_model(model, title="图表"):
    """规范化图表模型：类型白名单；类别 ≤ 60，系列 ≤ 8；数值非法记 0；饼图 / 环形图只保留第 1 个系列。"""
    m = model if isinstance(model, dict) else {}
    ctype = m.get("type") if m.get("type") in CHART_TYPES else "bar"
    cats_in = m.get("categories") if isinstance(m.get("categories"), list) else []
    cats = []
    for i, c in enumerate(cats_in[:MAX_CATEGORIES]):
        cats.append(_clean_text(c, "类别 " + str(i + 1), 40))
    if not cats:
        cats = ["类别 1", "类别 2", "类别 3"]
    series_in = m.get("series") if isinstance(m.get("series"), list) else []
    if ctype in _PIE_TYPES:
        series_in = series_in[:1]
    series = []
    for i, s in enumerate(series_in[:MAX_SERIES]):
        sd = s if isinstance(s, dict) else {}
        name = _clean_text(sd.get("name"), "系列 " + str(i + 1), 40)
        vals_in = sd.get("values") if isinstance(sd.get("values"), list) else []
        vals = []
        for j in range(len(cats)):
            n = to_number(vals_in[j]) if j < len(vals_in) else None
            vals.append(0 if n is None else n)
        series.append({"name": name, "values": vals})
    if not series:
        series = [{"name": "系列 1", "values": [0] * len(cats)}]
    show_legend = m.get("showLegend")
    show_legend = True if show_legend is None else bool(show_legend)
    out_title = clean_chart_title(m.get("title") or title)
    return {"title": out_title, "type": ctype, "showLegend": show_legend, "categories": cats, "series": series}


def _new_chart(m):
    ctype = m["type"]
    if ctype in ("bar", "barH"):
        ch = BarChart()
        ch.type = "col" if ctype == "bar" else "bar"
        ch.grouping = "clustered"
        ch.gapWidth = 80
    elif ctype == "line":
        ch = LineChart()
        ch.grouping = "standard"
    elif ctype == "area":
        ch = AreaChart()
        ch.grouping = "standard"
    elif ctype == "pie":
        ch = PieChart()
    else:
        ch = DoughnutChart()
        ch.holeSize = 55
    return ch


def _style_series(ch, ctype):
    colors = SERIES_COLORS
    for i, s in enumerate(ch.series):
        color = colors[i % len(colors)]
        try:
            if ctype in ("line", "area"):
                s.graphicalProperties = GraphicalProperties()
                s.graphicalProperties.line.solidFill = color
                s.graphicalProperties.line.width = 28575
                if ctype == "line":
                    s.marker.symbol = "circle"
                    s.marker.size = 6
            elif ctype in ("bar", "barH"):
                s.graphicalProperties = GraphicalProperties(solidFill=color)
                s.graphicalProperties.line.solidFill = color
        except Exception:  # noqa: BLE001 —— 样式失败不影响图表本体
            pass


def build_chart_xlsx_bytes(model, title="图表"):
    """模型 → .xlsx（数据表 + Excel 原生图表 + 隐藏配置页）。"""
    m = sanitize_chart_model(model, title)
    ctype = m["type"]
    cats, series = m["categories"], m["series"]
    wb = Workbook()
    ws = wb.active
    ws.title = DATA_SHEET
    ws["A1"] = "类别"
    hfont = Font(bold=True, color="FFFFFF")
    hfill = PatternFill("solid", fgColor="2E4642")
    for c in range(1, 2 + len(series)):
        cell = ws.cell(row=1, column=c)
        cell.font = hfont
        cell.fill = hfill
        cell.alignment = Alignment(horizontal="center", vertical="center")
    for j, s in enumerate(series):
        ws.cell(row=1, column=2 + j, value=s["name"])
    for i, cat in enumerate(cats):
        ws.cell(row=2 + i, column=1, value=cat)
        for j, s in enumerate(series):
            ws.cell(row=2 + i, column=2 + j, value=s["values"][i])
    ws.column_dimensions["A"].width = max(10, min(30, max(len(str(c)) for c in cats) * 2 + 4))
    for j in range(len(series)):
        ws.column_dimensions[chr(ord("B") + j) if j < 25 else "Z"].width = 14
    ws.freeze_panes = "B2"

    ch = _new_chart(m)
    ch.title = m["title"]
    ch.style = 2
    if ctype in ("bar", "barH", "line", "area"):
        data = Reference(ws, min_col=2, max_col=1 + len(series), min_row=1, max_row=1 + len(cats))
        ch.add_data(data, titles_from_data=True)
        ch.set_categories(Reference(ws, min_col=1, min_row=2, max_row=1 + len(cats)))
        ch.x_axis.title = None
        ch.y_axis.title = None
        ch.y_axis.majorGridlines = None
        ch.x_axis.delete = False
        ch.y_axis.delete = False
        _style_series(ch, ctype)
    else:
        data = Reference(ws, min_col=2, max_col=2, min_row=1, max_row=1 + len(cats))
        ch.add_data(data, titles_from_data=True)
        ch.set_categories(Reference(ws, min_col=1, min_row=2, max_row=1 + len(cats)))
        ch.dataLabels = DataLabelList()
        ch.dataLabels.showPercent = True
    if m["showLegend"]:
        ch.legend = Legend()
        ch.legend.position = "b"
    else:
        ch.legend = None
    ch.width = 16
    ch.height = 9
    ws.add_chart(ch, "H2")

    cfg = {"type": ctype, "title": m["title"], "showLegend": m["showLegend"]}
    ws2 = wb.create_sheet(CFG_SHEET)
    ws2["A1"] = json.dumps(cfg, ensure_ascii=False)
    ws2.sheet_state = "hidden"

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _chart_kind(ch):
    """openpyxl 图表对象 → 归墟图表类型代码。"""
    name = type(ch).__name__
    if name == "BarChart":
        return "barH" if getattr(ch, "type", None) == "bar" else "bar"
    if name == "LineChart":
        return "line"
    if name == "AreaChart":
        return "area"
    if name == "PieChart":
        return "pie"
    if name == "DoughnutChart":
        return "doughnut"
    return ""


def _chart_title_text(ch):
    try:
        if ch.title is None:
            return ""
        tx = ch.title.tx
        if tx is None:
            return ""
        rich = getattr(tx, "rich", None)
        if rich is not None and getattr(rich, "p", None):
            parts = []
            for p in rich.p:
                for r in (getattr(p, "r", None) or []):
                    if isinstance(getattr(r, "t", None), str):
                        parts.append(r.t)
                if not parts and isinstance(p, str):
                    parts.append(p)
            if parts:
                return "".join(parts)
        s = getattr(tx, "strRef", None)
        if s is not None and isinstance(getattr(s, "f", None), str) and not s.f:
            return ""
        return ""
    except Exception:  # noqa: BLE001
        return ""


def _read_cfg(wb):
    try:
        if CFG_SHEET in wb.sheetnames:
            raw = wb[CFG_SHEET]["A1"].value
            if isinstance(raw, str) and raw.strip():
                d = json.loads(raw)
                if isinstance(d, dict):
                    return d
    except Exception:  # noqa: BLE001
        pass
    return {}


def parse_chart_xlsx_bytes(data, fallback_title="图表"):
    """读取 .xlsx → 内部模型：从可见工作表读数据矩阵；图表类型以文件里实际图表对象为准，配置页兜底。"""
    try:
        wb = load_workbook(io.BytesIO(data), data_only=False)
    except Exception as e:  # noqa: BLE001
        raise ValueError("不是有效的 .xlsx 文件：" + str(e)[:80])
    wb_val = None
    try:
        wb_val = load_workbook(io.BytesIO(data), data_only=True)
    except Exception:  # noqa: BLE001
        wb_val = None
    ws, wsv, ws_idx = None, None, -1
    for idx, cand in enumerate(wb.worksheets):
        if cand.sheet_state == "visible":
            ws, ws_idx = cand, idx
            break
    if ws is None:
        raise ValueError("工作簿里没有可见工作表")
    if wb_val is not None and 0 <= ws_idx < len(wb_val.worksheets):
        wsv = wb_val.worksheets[ws_idx]

    def cellv(r, c):
        raw = ws.cell(row=r, column=c).value
        if isinstance(raw, str) and raw.startswith("=") and wsv is not None:
            return wsv.cell(row=r, column=c).value
        return raw
    max_row = ws.max_row or 1
    max_col = ws.max_column or 1
    # 第 1 行 B 列起：系列名
    s_names = []
    for c in range(2, min(max_col, 1 + MAX_SERIES) + 1):
        v = cellv(1, c)
        if v is None or str(v).strip() == "":
            break
        s_names.append(_clean_text(v, "系列 " + str(c - 1), 40))
    if not s_names:
        s_names = ["系列 1"]
    # A 列第 2 行起：类别（到空行为止，最多 MAX_CATEGORIES 行）
    cats = []
    for r in range(2, min(max_row, 1 + MAX_CATEGORIES) + 1):
        v = cellv(r, 1)
        if v is None or str(v).strip() == "":
            break
        cats.append(_clean_text(v, "类别 " + str(r - 1), 40))
    if not cats:
        raise ValueError("图表数据为空：工作表 A 列没有类别数据")
    # 若 A 列都没数据但 B 列有数字（外部文件格式不同），按行号补齐类别
    series = []
    for j, nm in enumerate(s_names):
        vals = []
        for i in range(len(cats)):
            n = to_number(cellv(2 + i, 2 + j))
            vals.append(0 if n is None else n)
        series.append({"name": nm, "values": vals})
    cfg = _read_cfg(wb)
    charts = list(getattr(ws, "_charts", None) or [])
    ch0 = charts[0] if charts else None
    ctype = _chart_kind(ch0) if ch0 is not None else ""
    if ctype not in CHART_TYPES:
        ctype = cfg.get("type") if cfg.get("type") in CHART_TYPES else ""
    if ctype not in CHART_TYPES:
        ctype = "bar"
    if ctype in _PIE_TYPES:
        series = series[:1]
        if not isinstance(cfg.get("showLegend"), bool):
            cfg["showLegend"] = bool(ch0 is not None and ch0.legend is not None)
    # 标题：配置页 → 图表对象标题 → 兜底
    title = ""
    if isinstance(cfg.get("title"), str) and cfg["title"].strip():
        title = cfg["title"]
    elif ch0 is not None:
        title = _chart_title_text(ch0)
    if not title.strip():
        title = fallback_title if fallback_title and fallback_title != "图表" else "图表标题"
    show_legend = cfg.get("showLegend")
    if not isinstance(show_legend, bool):
        show_legend = bool(ch0 is not None and ch0.legend is not None)
    return sanitize_chart_model({"title": title, "type": ctype, "showLegend": show_legend,
                                 "categories": cats, "series": series}, title)


def _fmt_num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return "0"
    if f == int(f) and abs(f) < 1e15:
        return str(int(f))
    return ("%.2f" % f).rstrip("0").rstrip(".")


def chart_preview_md(model, filename="", limit=8):
    """正文预览（Markdown 片段）：类型 + 类别/系列数 + 每个系列前几个数值。"""
    m = model if isinstance(model, dict) else {}
    t = (CHART_TYPES.get(m.get("type")) or CHART_TYPES["bar"])["label"]
    cats = m.get("categories") or []
    ss = m.get("series") or []
    lines = [f"{t} · {len(cats)} 个类别 · {len(ss)} 个系列"]
    for s in ss[:2]:
        vals = s.get("values") or []
        show = "、".join(_fmt_num(v) for v in vals[:limit]) + ("…" if len(vals) > limit else "")
        lines.append(f"{s.get('name') or '系列'}：{show}")
    return "\n".join(lines)
