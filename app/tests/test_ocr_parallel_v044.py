# -*- coding: utf-8 -*-
"""归墟 · 扫描版 PDF 逐页 OCR 加速（v0.44）回归测试（不联网）
覆盖：
  A 静态契约：每线程独立 OCR 引擎（不抢全局锁）、ONNX 线程数上限、多页并行、逐页缓存与断点续跑
  B 并发行为（假 recognizer）：多页并行确实并发、按原页序拼回、进度单调递增
  C 缓存与续跑：逐页落盘；二次打开全部命中缓存不重复识别；缺页只补缺页；缓存版本/页数不符自动作废
  D 阅读室接入：reader.process_book 把草稿目录下 ocr/ 作为缓存目录传入
  E 真实 OCR 冒烟：3 页扫描 PDF 并行真实识别，按顺序拿到三页文字且写出缓存
"""
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SERVER = os.path.join(ROOT, "app", "server")
TESTS = os.path.join(ROOT, "app", "tests")
sys.path.insert(0, SERVER)
sys.path.insert(0, TESTS)

PASS, FAIL = [], []


def check(name, ok, detail=None):
    if ok:
        PASS.append(name)
        print("PASS", name)
    else:
        FAIL.append(name)
        print("FAIL", name, "->", detail)


from services import reader_parse as RP  # noqa: E402
from services import ocr as ocr_svc  # noqa: E402

GRAYS = [60, 95, 130, 165, 200, 235]


def make_gray_pdf(n=4):
    """生成 n 页纯灰图 PDF（每页灰度不同，供假 recognizer 判断页序号）。"""
    from PIL import Image
    ims = [Image.new("RGB", (420, 560), (v, v, v)) for v in GRAYS[:n]]
    buf = io.BytesIO()
    ims[0].save(buf, format="PDF", save_all=True, append_images=ims[1:])
    return buf.getvalue()


def _font_path():
    for c in (r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\msyhbd.ttc",
              "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"):
        if os.path.isfile(c):
            return c
    return ""


def make_text_pdf(lines, size=(760, 240)):
    from PIL import Image, ImageDraw, ImageFont
    fp = _font_path()
    ims = []
    for ln in lines:
        im = Image.new("RGB", size, (255, 255, 255))
        d = ImageDraw.Draw(im)
        try:
            font = ImageFont.truetype(fp, 54) if fp else ImageFont.load_default(size=54)
        except Exception:  # noqa: BLE001
            font = ImageFont.load_default()
        d.text((40, 84), ln, font=font, fill=(15, 15, 15))
        ims.append(im)
    buf = io.BytesIO()
    ims[0].save(buf, format="PDF", save_all=True, append_images=ims[1:])
    return buf.getvalue()


class Interrupt(BaseException):
    pass


def main():
    rp_py = open(os.path.join(SERVER, "services", "reader_parse.py"), encoding="utf-8").read()
    ocr_py = open(os.path.join(SERVER, "services", "ocr.py"), encoding="utf-8").read()
    reader_py = open(os.path.join(SERVER, "services", "reader.py"), encoding="utf-8").read()

    # ------------------------------------------------------------ A 静态契约
    check("A1 ocr.py：每线程独立引擎 use_thread_engine + 限制 ONNX intra_op 线程；全局单例仍保留 _run_lock 串行",
          all(k in ocr_py for k in ("def use_thread_engine", "_tls = threading.local()", "_new_engine(threads)",
                                    "EngineConfig.onnxruntime.intra_op_num_threads", "EngineConfig.onnxruntime.inter_op_num_threads",
                                    "def _get_engine", "with _run_lock:", "if tls_engine is not None:",
                                    "else:\n            with _run_lock:")), None)
    check("A2 reader_parse.py：多页并行（ThreadPoolExecutor + FIRST_COMPLETED）按页序写回 texts[idx]，并限制并行路数",
          all(k in rp_py for k in ("OCR_MAX_WORKERS = 8", "OCR_ENGINE_THREADS = 2", "OCR_RENDER_SCALE = 1.5",
                                   "def _ocr_workers(", "ThreadPoolExecutor(max_workers=workers",
                                   "FIRST_COMPLETED", "texts[idx] = text", "use_thread_engine(OCR_ENGINE_THREADS)",
                                   "ocr_svc.recognize(buf.getvalue())")), None)
    check("A3 reader_parse.py：逐页 OCR 缓存（meta.json 记 total/scale/v，p_0001.txt 原子写入；校验不符清理旧页）",
          all(k in rp_py for k in ("OCR_CACHE_VERSION", "def _ocr_cache_load(", "def _ocr_cache_init(",
                                   "def _ocr_cache_save(", "meta.json", "p_%04d.txt", "os.replace(",
                                   "OCR 续跑：复用上次已识别的", "cache_dir=ocr_cache_dir")), None)
    check("A4 reader.py：process_book 传入草稿目录下 ocr/ 作为缓存目录（并兼容旧测试替身签名）",
          'os.path.join(ddir, "ocr")' in reader_py and 'if "ocr_cache_dir" not in str(_e):' in reader_py, None)
    check("A5 并行路数自适应：cpu≤2→1；cpu≤4→≤2；封顶 OCR_MAX_WORKERS=8；不超过待识别页数",
          RP._ocr_workers(0) == 1 and RP._ocr_workers(1) == 1 and RP._ocr_workers(2) == 1
          and 1 <= RP._ocr_workers(100) <= RP.OCR_MAX_WORKERS
          and (os.cpu_count() or 0) <= 2 or RP._ocr_workers(100) <= max(2, (os.cpu_count() or 2) // 2),
          [RP._ocr_workers(k) for k in (0, 1, 2, 3, 100)])

    # ------------------------------------------------------------ B 并发与按页序拼回
    pdf4 = make_gray_pdf(4)
    calls = []
    lock = threading.Lock()
    active = [0]
    max_active = [0]

    def fake_recognize(raw):
        from PIL import Image, ImageStat
        with lock:
            active[0] += 1
            max_active[0] = max(max_active[0], active[0])
        try:
            im = Image.open(io.BytesIO(raw)).convert("L").resize((24, 24))
            mean = ImageStat.Stat(im).mean[0]
            idx = min(range(len(GRAYS)), key=lambda i: abs(GRAYS[i] - mean))
            with lock:
                calls.append(idx)
            time.sleep(0.06 + (len(GRAYS) - idx) * 0.03)   # 后页故意更快完成，检验拼回顺序
            return {"text": "第%d页 OCR 正文" % (idx + 1), "lines": [], "count": 0, "elapsed_ms": 1}
        finally:
            with lock:
                active[0] -= 1

    orig_rec, orig_use, orig_mark = ocr_svc.recognize, ocr_svc.use_thread_engine, ocr_svc._ORIGINAL_RECOGNIZE
    ocr_svc.recognize = fake_recognize
    ocr_svc._ORIGINAL_RECOGNIZE = fake_recognize   # 让 reader_parse 认为这是「真实 recognizer」，从而走并行分支
    ocr_svc.use_thread_engine = lambda threads=2: None
    tmp = tempfile.mkdtemp(prefix="gx_ocr_par_")
    try:
        cache = os.path.join(tmp, "ocr")
        prog = []
        w1 = []
        texts = RP._pdf_ocr(pdf4, w1, on_progress=lambda d, t: prog.append((d, t)), cache_dir=cache)
        check("B1 4 页并行 OCR：结果按原页序 1→4 拼回（后页先完成也不乱序）",
              texts == ["第%d页 OCR 正文" % i for i in range(1, 5)], texts)
        check("B2 确实并发执行（最大同时在跑 > 1）", max_active[0] > 1, max_active[0])
        check("B3 进度回调单调覆盖 1..4（每次 +1，最终 4/4）",
              [d for d, _ in prog] == [1, 2, 3, 4] and all(t == 4 for _, t in prog), prog)
        check("B4 逐页缓存落盘：meta.json 记 total=4 / scale=1.5 / v=v1，且 p_0001..p_0004.txt 齐全",
              json.load(open(os.path.join(cache, "meta.json"), encoding="utf-8")) == {
                  "v": RP.OCR_CACHE_VERSION, "total": 4, "scale": RP.OCR_RENDER_SCALE}
              and all(os.path.isfile(os.path.join(cache, "p_%04d.txt" % i)) for i in range(1, 5)), os.listdir(cache))

        # ------------------------------------------------------------ C 缓存与续跑
        with lock:
            calls.clear()
        prog2 = []
        texts2 = RP._pdf_ocr(pdf4, [], on_progress=lambda d, t: prog2.append((d, t)), cache_dir=cache)
        check("C1 二次打开全命中缓存：不调用 recognizer，结果与首次一致，进度直接报 4/4",
              calls == [] and texts2 == texts and prog2 == [(4, 4)], [calls, prog2])

        # 造「只识别了前 2 页」的缓存，再续跑应只补后 2 页
        cache2 = os.path.join(tmp, "ocr2")
        RP._ocr_cache_init(cache2, 4)
        RP._ocr_cache_save(cache2, 0, "第1页 OCR 正文")
        RP._ocr_cache_save(cache2, 1, "第2页 OCR 正文")
        with lock:
            calls.clear()
        prog3 = []
        texts3 = RP._pdf_ocr(pdf4, [], on_progress=lambda d, t: prog3.append((d, t)), cache_dir=cache2)
        check("C2 断点续跑：已有 2 页缓存只识别剩余 2 页（recognizer 只被调用 2 次），最终 4 页顺序完整",
              texts3 == texts and sorted(calls) == [2, 3] and len(calls) == 2
              and prog3[0] == (2, 4) and prog3[-1] == (4, 4), [calls, prog3])

        # 中断（on_progress 抛 BaseException）→ 已完成页已落盘
        cache3 = os.path.join(tmp, "ocr3")
        with lock:
            calls.clear()
        got = {"n": 0}

        def stop_after_two(done, total):
            got["n"] += 1
            if got["n"] >= 2:
                raise Interrupt()

        raised = False
        try:
            RP._pdf_ocr(pdf4, [], on_progress=stop_after_two, cache_dir=cache3)
        except Interrupt:
            raised = True
        cached_files = [f for f in os.listdir(cache3) if f.startswith("p_") and f.endswith(".txt")]
        check("C3 中途强行停止：抛出中断且已完成的页写入缓存（至少 2 页），便于下次续跑",
              raised and len(cached_files) >= 2 and len(cached_files) < 4, cached_files)

        # 缓存页数 / 倍率不符 → 作废并清掉旧页
        stale = os.path.join(tmp, "ocr4")
        os.makedirs(stale)
        with open(os.path.join(stale, "meta.json"), "w", encoding="utf-8") as f:
            json.dump({"v": RP.OCR_CACHE_VERSION, "total": 9, "scale": 2.0}, f)
        with open(os.path.join(stale, "p_0001.txt"), "w", encoding="utf-8") as f:
            f.write("旧版本缓存")
        got_cache, got_n = RP._ocr_cache_load(stale, 4)
        check("C4 缓存校验：页数 / 渲染倍率 / 版本不符 → 返回空缓存并清掉旧页文件",
              got_cache == {} and got_n == 0 and not os.path.exists(os.path.join(stale, "p_0001.txt")),
              [got_cache, got_n, os.listdir(stale)])

        # ------------------------------------------------------------ E 真实 OCR 冒烟（3 页小图并行）
        if _font_path():
            imgs_texts = ["归墟阅读测试第一页", "归墟阅读测试第二页", "归墟阅读测试第三页"]
            pdf3 = make_text_pdf(imgs_texts)
            ocr_svc.recognize = orig_rec
            ocr_svc._ORIGINAL_RECOGNIZE = orig_mark
            ocr_svc.use_thread_engine = orig_use
            cache_real = os.path.join(tmp, "ocr_real")
            prog4 = []
            real_texts = RP._pdf_ocr(pdf3, [], on_progress=lambda d, t: prog4.append((d, t)), cache_dir=cache_real)
            ok_order = (len(real_texts) == 3
                        and all(("第%s页" % c) in real_texts[i] for i, c in enumerate(("一", "二", "三"))))
            check("E1 真实 OCR 冒烟：3 页扫描 PDF 并行识别 → 按序拿到 3 页文字，进度到 3/3，缓存写出",
                  ok_order and prog4[-1] == (3, 3)
                  and len([f for f in os.listdir(cache_real) if f.startswith("p_")]) == 3,
                  [t[:60] for t in real_texts])
        else:
            check("E1 真实 OCR 冒烟（跳过：未找到中文字体）", True, "")
    finally:
        ocr_svc.recognize, ocr_svc.use_thread_engine = orig_rec, orig_use
        ocr_svc._ORIGINAL_RECOGNIZE = orig_mark
        shutil.rmtree(tmp, ignore_errors=True)

    print("\n==== SUMMARY: pass=%d fail=%d ====" % (len(PASS), len(FAIL)))
    if FAIL:
        print("FAILED:", FAIL)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
