# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""图片文字识别（OCR）：RapidOCR（Apache-2.0，ONNX Runtime 离线推理，仅本机 CPU）。

- 完全离线：模型随 rapidocr 安装包内置（PP-OCR 系列转 ONNX），不联网、不调用外部服务；
- 懒加载：首次调用才初始化引擎（约 1 秒），之后复用同一实例；
- 依赖缺失（未装 rapidocr / onnxruntime）不影响服务启动，调用接口返回 503 ocr_unavailable。
"""
import base64
import binascii
import io
import re
import threading
import time

from core import ApiError

MAX_IMAGE_BYTES = 30 * 1024 * 1024   # 单张图片原始字节上限（约 30 MB，与正文插图 ≤100 MB 相比留足余量）
MAX_IMAGE_PIXELS = 80_000_000        # 解码后像素上限，防超大图撑爆内存
_DATA_URL_RE = re.compile(r"^data:image/[a-z0-9.+-]+;base64,(.+)$", re.I | re.S)

_engine = None
_engine_lock = threading.Lock()
_run_lock = threading.Lock()         # RapidOCR 实例串行推理，避免并发调用互相干扰
_tls = threading.local()             # 并行批量 OCR：每个工作线程一个独立 RapidOCR 实例


def _new_engine(threads=None):
    """构造一个 RapidOCR 实例；threads 指定 ONNX intra-op 线程数（批量并行时限制线程数，避免多实例开爆 CPU 线程）。"""
    try:
        from rapidocr import RapidOCR
    except Exception as e:
        raise ApiError("ocr_unavailable",
                       "OCR 组件未安装：请在项目虚拟环境执行 pip install rapidocr onnxruntime（" + str(e)[:120] + "）", 503) from None
    try:
        params = None
        if threads:
            params = {"EngineConfig.onnxruntime.intra_op_num_threads": max(1, int(threads)),
                      "EngineConfig.onnxruntime.inter_op_num_threads": 1}
        return RapidOCR(params=params)
    except Exception as e:
        raise ApiError("ocr_unavailable", "OCR 引擎初始化失败：" + str(e)[:200], 503) from None


def use_thread_engine(threads=2):
    """为当前线程准备独立的 RapidOCR 实例（扫描版 PDF 多页并行识别用）。
    与全局单例 _engine 分开：不抢 _run_lock，线程退出后实例随线程回收。"""
    eng = getattr(_tls, "engine", None)
    if eng is not None:
        return eng
    eng = _new_engine(threads)
    _tls.engine = eng
    return eng


def _get_engine():
    """懒加载 RapidOCR 单例；未安装依赖时给可执行指引（503，不影响其它接口）。"""
    global _engine
    if _engine is not None:
        return _engine
    with _engine_lock:
        if _engine is not None:
            return _engine
        try:
            from rapidocr import RapidOCR
        except Exception as e:
            raise ApiError("ocr_unavailable",
                           "OCR 组件未安装：请在项目虚拟环境执行 pip install rapidocr onnxruntime（" + str(e)[:120] + "）", 503) from None
        try:
            _engine = RapidOCR()
        except Exception as e:
            raise ApiError("ocr_unavailable", "OCR 引擎初始化失败：" + str(e)[:200], 503) from None
    return _engine


def decode_data_url(image):
    """校验并解码 data:image/...;base64,... 形式的图片数据，返回原始字节。"""
    s = str(image or "").strip()
    m = _DATA_URL_RE.match(s)
    if not m:
        raise ApiError("bad_request", "image 需为 data:image/...;base64,... 形式的图片数据", 400)
    b64 = re.sub(r"\s+", "", m.group(1))
    if len(b64) > (MAX_IMAGE_BYTES * 4) // 3 + 8:
        raise ApiError("bad_request", "图片过大（上限 %d MB），请压缩后再识别" % (MAX_IMAGE_BYTES // (1024 * 1024)), 413)
    try:
        raw = base64.b64decode(b64, validate=True)
    except (binascii.Error, ValueError):
        raise ApiError("bad_request", "图片 base64 数据不合法", 400) from None
    if not raw:
        raise ApiError("bad_request", "图片内容为空", 400)
    if len(raw) > MAX_IMAGE_BYTES:
        raise ApiError("bad_request", "图片过大（上限 %d MB），请压缩后再识别" % (MAX_IMAGE_BYTES // (1024 * 1024)), 413)
    return raw


def _prepare_image(raw):
    """解码为 RGB 的 PIL.Image：处理 EXIF 方向、透明背景铺白底，并限制像素总量。"""
    from PIL import Image, ImageOps, UnidentifiedImageError
    try:
        im = Image.open(io.BytesIO(raw))
        w, h = im.size
        if w <= 0 or h <= 0 or w * h > MAX_IMAGE_PIXELS:
            raise ApiError("bad_request", "图片尺寸过大（超过 %d 像素），请压缩后再识别" % MAX_IMAGE_PIXELS, 413)
        im.load()
    except ApiError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise ApiError("bad_request", "无法解析图片（仅支持 PNG / JPG / WebP / BMP / GIF 等常见位图）", 400) from None
    try:
        im = ImageOps.exif_transpose(im)
    except Exception:
        pass
    if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
        rgba = im.convert("RGBA")
        bg = Image.new("RGB", rgba.size, (255, 255, 255))
        bg.paste(rgba, mask=rgba.split()[-1])
        im = bg
    elif im.mode != "RGB":
        im = im.convert("RGB")
    return im


def _is_cjk(ch):
    o = ord(ch)
    return (0x3400 <= o <= 0x9FFF) or (0xF900 <= o <= 0xFAFF) or (0x3000 <= o <= 0x303F) or (0xFF00 <= o <= 0xFFEF)


def _group_rows(items):
    """把识别框按视觉行分组：纵向重叠超过较矮框高度 50% 且两框高度相近（≤2.2 倍，避免大字标题吞并旁边小字）视为同一行，行内按 x 从左到右。"""
    rows = []   # 每项 {"items": [...], "y0": min, "y1": max}
    for it in sorted(items, key=lambda x: (x["cy"], x["x0"])):
        placed = None
        ih = max(1e-6, it["y1"] - it["y0"])
        for row in rows:
            rh = max(1e-6, row["y1"] - row["y0"])
            if max(ih, rh) / min(ih, rh) > 2.2:
                continue
            ov = min(it["y1"], row["y1"]) - max(it["y0"], row["y0"])
            if ov > 0.5 * min(ih, rh):
                placed = row
                break
        if placed is None:
            rows.append({"items": [it], "y0": it["y0"], "y1": it["y1"]})
        else:
            placed["items"].append(it)
            placed["y0"] = min(placed["y0"], it["y0"])
            placed["y1"] = max(placed["y1"], it["y1"])
    rows.sort(key=lambda r: (r["y0"] + r["y1"]) / 2.0)
    out = []
    for row in rows:
        segs = sorted(row["items"], key=lambda x: x["x0"])
        line = ""
        prev = None
        for seg in segs:
            if prev is not None:
                a, b = prev["text"][-1], seg["text"][0]
                gap = seg["x0"] - prev["x1"]
                # 同一行被切成多个框：间距明显且不是「中文接中文」时补一个空格，避免把两段粘成一个词
                if gap > 0.5 * max(prev["y1"] - prev["y0"], seg["y1"] - seg["y0"]) and not (_is_cjk(a) and _is_cjk(b)):
                    line += " "
            line += seg["text"]
            prev = seg
        line = line.strip()
        if line:
            out.append(line)
    return out


def recognize(raw):
    """识别图片字节里的文字，返回 {"text", "lines", "count", "elapsed_ms"}（从上到下、从左到右）。"""
    t0 = time.time()
    tls_engine = getattr(_tls, "engine", None)
    engine = tls_engine if tls_engine is not None else _get_engine()
    im = _prepare_image(raw)
    try:
        if tls_engine is not None:
            res = engine(im)
        else:
            with _run_lock:
                res = engine(im)
    except Exception as e:
        raise ApiError("ocr_failed", "图片文字识别失败：" + str(e)[:160], 500) from None
    txts = list(getattr(res, "txts", None) or [])
    boxes = getattr(res, "boxes", None)
    scores = list(getattr(res, "scores", None) or [])
    items = []
    if boxes is not None and txts:
        for box, txt, _sc in zip(boxes, txts, scores, strict=False):
            t = str(txt or "").strip()
            if not t:
                continue
            xs = [float(p[0]) for p in box]
            ys = [float(p[1]) for p in box]
            items.append({"x0": min(xs), "x1": max(xs), "y0": min(ys), "y1": max(ys),
                          "cy": (min(ys) + max(ys)) / 2.0, "text": t})
    lines = _group_rows(items)
    return {"text": "\n".join(lines), "lines": lines, "count": len(items),
            "elapsed_ms": int(round((time.time() - t0) * 1000))}


_ORIGINAL_RECOGNIZE = recognize   # 供 reader_parse 判断 recognize 是否被测试替身替换（替换后走串行兼容路径）
