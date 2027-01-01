# -*- coding: utf-8 -*-
"""归墟 v0.23.0 · 图片悬浮工具栏「OCR」→ 图片下方图注（gx-cap）测试（不联网）：

  A 静态契约：
     A1 后端：routers/ocr.py 存在并在 app.py 注册；services/ocr.py 用 RapidOCR（Apache-2.0）离线识别；requirements 固定版本
     A2 前端：body-edit.js 工具栏「描述」后紧跟「OCR」；点击走 runFigOcr → POST /ocr；序列化图片下一行写 <!--gx-cap …-->
     A3 读模式：notes.py 识别 gx-cap 注释并把图注写进 <figcaption>（无图注时沿用 alt）
  B OCR 服务纯逻辑（不启动引擎）：
     B1 data URL 校验与解码（合法 / 非 data URL / 坏 base64 / 空 / 超限 → 400/413）
     B2 图片预处理：坏图 400；透明 PNG 铺白底转 RGB；像素超限 413
     B3 行分组：同行按 x 排序、远间距补空格、中文相接不补空格；大字标题不吞并旁边小字；从上到下排序
  C 真实识别（本地 RapidOCR，不联网）：
     C1 生成含中文的样张 PNG → 识别出对应文字，返回 text / lines / count / elapsed_ms
     C2 纯白图 → 识别不到文字（text=""、lines=[]、count=0）
     C3 HTTP：POST /api/v1/ocr 合法 → 200；缺参 / 非 data URL → 400 {"error":{"code":"bad_request"}}
  D 读模式渲染（notes.md_to_html）：
     D1 有图注 → figcaption 用图注文字、alt 保持原样；无图注 → figcaption 沿用 alt（旧行为不变）
     D2 图注 HTML 转义、含 --> 也能保留；孤立 gx-cap 注释行被忽略、不显示成正文

运行：app/.venv/Scripts/python.exe app/tests/test_ocr_caption_v0210.py
"""
import base64
import io
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.normpath(os.path.join(HERE, ".."))
SERVER = os.path.join(APP, "server")
sys.path.insert(0, SERVER)

from fastapi.testclient import TestClient              # noqa: E402

from app import create_app                             # noqa: E402
from config import RuntimeConfig                       # noqa: E402
from core import ApiError, Core                        # noqa: E402
from seed import seed_if_empty                         # noqa: E402
from services import notes                             # noqa: E402
from services import ocr                               # noqa: E402

PASS, FAIL = [], []



def _gx_web_js(web_dir):
    """v0.30.0：前端拆为 app.js + modules/*.js（ES Module），契约串在合并文本中查找。"""
    paths = [os.path.join(web_dir, "app.js")]
    mdir = os.path.join(web_dir, "modules")
    if os.path.isdir(mdir):
        paths += [os.path.join(mdir, _f) for _f in sorted(os.listdir(mdir)) if _f.endswith(".js")]
    return "\n".join(open(_p, encoding="utf-8").read() for _p in paths)


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:320]) if (extra and not cond) else ""))


def _read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as f:
        return f.read()


def _err(fn, *a, **k):
    try:
        fn(*a, **k)
        return None
    except ApiError as e:
        return (e.code, e.status, str(e))


def _fonts():
    for c in (r"C:\Windows\Fonts\msyhbd.ttc", r"C:\Windows\Fonts\msyh.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"):
        if os.path.isfile(c):
            return c
    return ""


def _text_png(lines, size=(760, 260), bg=(255, 255, 255)):
    from PIL import Image, ImageDraw, ImageFont
    im = Image.new("RGB", size, bg)
    d = ImageDraw.Draw(im)
    fp = _fonts()
    try:
        font = ImageFont.truetype(fp, 54) if fp else ImageFont.load_default(size=54)
    except Exception:
        font = ImageFont.load_default()
    y = 30
    for ln in lines:
        d.text((40, y), ln, font=font, fill=(15, 15, 15))
        y += 95
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


# ============================================================ A 静态契约
def test_static():
    ocr_py = _read(SERVER, "services", "ocr.py")
    router_py = _read(SERVER, "routers", "ocr.py")
    app_py = _read(SERVER, "app.py")
    req = _read(APP, "requirements.txt")
    be = _read(APP, "web", "body-edit.js")
    app_js = _gx_web_js(os.path.join(APP, "web"))
    css = _read(APP, "web", "app.css")
    notes_py = _read(SERVER, "services", "notes.py")

    check("A1a services/ocr.py 使用 RapidOCR（Apache-2.0）、离线说明、懒加载单例与串行推理锁",
          "from rapidocr import RapidOCR" in ocr_py and "Apache-2.0" in ocr_py and "离线" in ocr_py
          and "def _get_engine" in ocr_py and "_run_lock" in ocr_py)
    check("A1b routers/ocr.py 定义 POST /api/v1/ocr 并在 app.py 注册",
          'APIRouter(prefix="/api/v1"' in router_py and '@router.post("/ocr")' in router_py
          and "from routers import ai, backup, capture, categories, compliance, egress, faults, health, items, kbpack, libraries, logs, mind, ocr, plugin, presentation, search, sniffer, trash" in app_py
          and "ocr.router" in app_py and "include_router" in app_py)
    check("A1c requirements.txt 固定 rapidocr==3.10.1 与 onnxruntime==1.32.0，并注明免费商用许可",
          "rapidocr==3.10.1" in req and "onnxruntime==1.32.0" in req and "Apache-2.0" in req.split("rapidocr==3.10.1")[0][-260:])
    alt = be.index('data-fig="alt"')
    btn = be.index('data-fig="ocr"')
    align = be.index('data-fig="align"')
    check("A2a 图片悬浮工具栏：「描述」按钮后紧跟「OCR」按钮（label=OCR），位于「对齐」之前",
          alt < btn < align and "<span>OCR</span>" in be[btn:btn + 560] and "FIG_ICO.ocr" in be)
    check("A2b 点击 OCR → closeFigPops + runFigOcr；请求本地接口 api('/ocr')，超时 120s，失败提示",
          "if (act === 'ocr') { closeFigPops(); runFigOcr(); return; }" in be
          and "api('/ocr', {" in be and "timeout: 120000" in be and "图片文字识别失败" in be)
    check("A2c 序列化：图片上一行 gx-img 注释、下一行 gx-cap 图注（从 figcaption.fig-cap-live 取文字）",
          "'<!--gx-img ' + gm + '-->\\n'" in be and "'\\n<!--gx-cap ' + capTx + '-->'" in be
          and "c.classList.contains('fig-cap-live')" in be)
    check("A2d 编辑器内图注节点 figcaption.fig-cap-live，编辑确认后才写入并标记未保存",
          "live.className = 'fig-cap-live'" in be and "figCapOpen(fig, 'cap', initial, old)" in be
          and "已更新图片图注，保存后写入正文" in be)
    check("A3a app.js 定义 GX_CAP_RE 且 mdImageBlock 支持 caption，无图注时不追加空 figcaption",
          "const GX_CAP_RE = /^\\s*<!--\\s*gx-cap[ \\t]+([\\s\\S]*?)\\s*-->\\s*$/;" in app_js
          and "function mdImageBlock(line, itemId, edit, meta, caption)" in app_js
          and "(capTxt ? '<figcaption class=\"fig-cap-live\">' + esc(capTxt) + '</figcaption>' : '')" in app_js)
    check("A3b notes.py 识别 gx-cap 注释并把图注写进 figcaption（有图注用图注，否则沿用 alt）",
          "_CAP_RE = re.compile" in notes_py and "<!--\\s*gx-cap" in notes_py and "cap_txt = cap or alt" in notes_py
          and "not lines[j].strip()" in notes_py)
    check("A3c app.css 提供图注显示样式（图下 / 居中 / 跟随左右对齐）与 OCR 忙碌态",
          ".md figure.md-figure > figcaption.fig-cap-live{" in css and 'figure.md-figure[style*="text-align:left"] > figcaption.fig-cap-live' in css
          and ".fb-btn.is-busy{" in css)


# ============================================================ B 纯逻辑
def test_logic():
    png = _text_png(["TEST"])
    du = "data:image/png;base64," + base64.b64encode(png).decode()
    check("B1a decode_data_url 合法 data:image/png → 还原原始字节", ocr.decode_data_url(du) == png)
    for label, bad in [("None", None), ("空串", ""), ("非图片 data URL", "data:text/plain;base64,AAAA"),
                       ("坏 base64", "data:image/png;base64,@@@"), ("空数据", "data:image/png;base64,"),
                       ("非 data URL", "http://x/a.png")]:
        e = _err(ocr.decode_data_url, bad)
        check("B1b 非法入参（%s）→ 400 bad_request" % label, e and e[0] == "bad_request" and e[1] == 400, e)
    old = ocr.MAX_IMAGE_BYTES
    try:
        ocr.MAX_IMAGE_BYTES = 32
        big = "data:image/png;base64," + base64.b64encode(b"x" * 64).decode()
        e = _err(ocr.decode_data_url, big)
        check("B1c 图片超过字节上限 → 413（提示上限 MB）", e and e[1] == 413 and "过大" in e[2], e)
    finally:
        ocr.MAX_IMAGE_BYTES = old

    from PIL import Image
    e = _err(ocr._prepare_image, b"not an image at all")
    check("B2a 损坏 / 非图片字节 → 400 bad_request", e and e[0] == "bad_request" and e[1] == 400, e)
    rgba = Image.new("RGBA", (40, 30), (0, 0, 0, 0))
    for x in range(10, 20):
        for y in range(10, 16):
            rgba.putpixel((x, y), (255, 0, 0, 255))
    buf = io.BytesIO()
    rgba.save(buf, "PNG")
    im = ocr._prepare_image(buf.getvalue())
    check("B2b 透明 PNG → 转 RGB 白底合成（透明处 (255,255,255)、不透明红字保留）",
          im.mode == "RGB" and im.size == (40, 30) and im.getpixel((0, 0)) == (255, 255, 255) and im.getpixel((12, 12)) == (255, 0, 0),
          (im.mode, im.getpixel((0, 0)), im.getpixel((12, 12))))
    old_px = ocr.MAX_IMAGE_PIXELS
    try:
        ocr.MAX_IMAGE_PIXELS = 100
        e = _err(ocr._prepare_image, buf.getvalue())
        check("B2c 解码像素超过上限 → 413", e and e[1] == 413 and "像素" in e[2], e)
    finally:
        ocr.MAX_IMAGE_PIXELS = old_px

    def box(x0, y0, x1, y1, t):
        return {"x0": x0, "x1": x1, "y0": y0, "y1": y1, "cy": (y0 + y1) / 2.0, "text": t}
    items = [
        box(310, 150, 400, 172, "Second"), box(10, 150, 120, 172, "First"),      # 同一行英文两段（与大标题纵向重叠但字高相差 5 倍）
        box(10, 30, 200, 36, "小字第一行"),                                          # 小字行（高 6）
        box(10, 60, 900, 180, "木质材质产品精修"),                                   # 大字标题（高 120，纵向压过英文行与小字）
        box(10, 200, 200, 206, "小字第二行"),
        box(10, 240, 120, 264, "精修前"), box(140, 240, 240, 264, "精修后"),       # 同一行中文两段，间距明显
    ]
    rows = ocr._group_rows(items)
    check("B3a 行分组：从上到下排序，大字标题独立成行不吞并旁边小字",
          rows == ["小字第一行", "木质材质产品精修", "First Second", "小字第二行", "精修前精修后"], rows)
    check("B3b 行分组：空文本 / 空白文字被丢弃", ocr._group_rows([box(0, 0, 10, 10, "  ")]) == [])


# ============================================================ C 真实识别 + HTTP
def test_recognize_and_http():
    from PIL import Image
    cn = bool(_fonts())
    lines = ["木质材质产品精修", "限时特惠 199"] if cn else ["WOOD TEXTURE", "PRICE 199"]
    png = _text_png(lines)
    res = ocr.recognize(png)
    want1, want2 = ("木质材质产品精修", "199") if cn else ("WOOD", "199")
    check("C1 真实识别：含中文样张 PNG → 返回 text / lines / count / elapsed_ms，识别出目标文字",
          set(res.keys()) == {"text", "lines", "count", "elapsed_ms"} and res["count"] >= 2
          and want1 in res["text"] and want2 in res["text"] and isinstance(res["lines"], list) and res["elapsed_ms"] >= 0,
          res)
    blank = io.BytesIO()
    Image.new("RGB", (320, 160), (255, 255, 255)).save(blank, "PNG")
    r0 = ocr.recognize(blank.getvalue())
    check("C2 纯白图 → 没有识别到文字（text 为空、lines 为空、count=0）", r0["text"] == "" and r0["lines"] == [] and r0["count"] == 0, r0)

    data = tempfile.mkdtemp(prefix="gx_ocr_")
    try:
        core = Core(data)
        seed_if_empty(core)
        client = TestClient(create_app(core, RuntimeConfig()), base_url="http://127.0.0.1")
        du = "data:image/png;base64," + base64.b64encode(png).decode()
        r = client.post("/api/v1/ocr", json={"image": du})
        d = r.json() if r.status_code == 200 else {}
        check("C3a POST /api/v1/ocr 合法图片 → 200，返回识别文字",
              r.status_code == 200 and want1 in (d.get("text") or "") and d.get("count", 0) >= 2, (r.status_code, str(d)[:200]))
        r2 = client.post("/api/v1/ocr", json={"image": "hello"})
        e2 = (r2.json() or {}).get("error", {})
        r3 = client.post("/api/v1/ocr", json={})
        e3 = (r3.json() or {}).get("error", {})
        check("C3b 非 data URL → 400 bad_request；缺 image → 400 bad_request（统一错误格式）",
              r2.status_code == 400 and e2.get("code") == "bad_request" and r3.status_code == 400 and e3.get("code") == "bad_request",
              (r2.status_code, e2, r3.status_code, e3))
    finally:
        try:
            core.close()
        except Exception:
            pass
        shutil.rmtree(data, ignore_errors=True)


# ============================================================ D 读模式渲染
def test_notes_render():
    d = tempfile.mkdtemp(prefix="gx_cap_")
    try:
        os.makedirs(os.path.join(d, "附件", "assets"))
        with open(os.path.join(d, "附件", "assets", "a.png"), "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\n" + b"0" * 40)
        h, _ctx = notes.md_to_html("![alt文字](附件/assets/a.png)\n<!--gx-cap 图注文字 <b>一</b> -->\n\n正文", d)
        check("D1a 有图注：figcaption 用图注文字（已转义），alt 保持原样，注释行不残留",
              '<figcaption>图注文字 &lt;b&gt;一&lt;/b&gt;</figcaption>' in h and 'alt="alt文字"' in h
              and h.count("<figcaption>") == 1 and "gx-cap" not in h and "<b>一</b>" not in h, h)
        h2, _c = notes.md_to_html("![alt文字](附件/assets/a.png)\n", d)
        check("D1b 无图注：figcaption 仍沿用 alt（旧行为不变）",
              '<figure><img src="data:image/png;base64,' in h2 and '<figcaption>alt文字</figcaption></figure>' in h2, h2)
        h3, _c = notes.md_to_html("![图](附件/assets/a.png)\n<!--gx-cap 第一段 --> 第二 -->", d)
        check("D2a 图注含 --> 时完整保留到行尾结束符",
              "<figcaption>第一段 --&gt; 第二</figcaption>" in h3, h3)
        h4, _c = notes.md_to_html("正文前\n\n<!--gx-cap 孤立图注 -->\n\n正文后", d)
        check("D2b 孤立 gx-cap 注释行被忽略（不显示为正文文字，也不产生图注）",
              "孤立图注" not in h4 and "gx-cap" not in h4 and "<p>正文前</p>" in h4 and "<p>正文后</p>" in h4, h4)
        h5, _c = notes.md_to_html("![缺图](附件/assets/missing.png)\n<!--gx-cap 缺图图注 -->", d)
        check("D2c 图片文件缺失时只显示「未随条目保存」占位，不把 gx-cap 当正文文字",
              "未随条目保存" in h5 and "gx-cap" not in h5 and "缺图图注" not in h5, h5)
    finally:
        shutil.rmtree(d, ignore_errors=True)


def main():
    test_static()
    test_logic()
    test_recognize_and_http()
    test_notes_render()
    total = len(PASS) + len(FAIL)
    print(f"\n合计 PASS {len(PASS)} / FAIL {len(FAIL)}（共 {total} 项）")
    if FAIL:
        print("失败项：")
        for x in FAIL:
            print("  - " + x)
        sys.exit(1)


if __name__ == "__main__":
    main()
