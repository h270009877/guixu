# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""图文总结笔记 HTML 模板（v2.0 · 杂志式长文）。

设计基线：工作区《海报风格库_知识笔记.html》——纸感底 + 金棕点缀 + 深色章节 +
超大章节编号 + 卡片 / 对比表 / 色板 / 提示词卡 / 勾选清单 / 避坑卡 / 落地计划。

自包含：样式内联、图片 data URI、仅内联交互脚本（复制 / 放大 / 进度条 / iframe 高度上报）。
所有来自模型或正文的文本均经 html.escape 转义；颜色值仅接受 #RRGGBB。
"""
import html as _html
import re

_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def _e(s):
    return _html.escape(str(s if s is not None else ""), quote=True)


def _ml(s):
    return _e(s).replace("\n", "<br>")


def _clip(s, n):
    s = str(s or "").strip()
    if len(s) <= n:
        return s
    return s[: max(1, n - 1)].rstrip() + "…"


def _lead_split(s, max_head=22):
    """把「小标题：正文」或「小标题——正文」拆成 (小标题, 正文)；拆不出时小标题为空。"""
    s = str(s or "").strip()
    for sep in ("：", ":", "——", "—"):
        i = s.find(sep)
        if 2 <= i <= max_head:
            return s[:i].strip(), s[i + len(sep):].strip()
    return "", s


CSS = r"""
:root{
  --paper:#f7f5ef;--paper-2:#fffdf8;--paper-3:#efeade;
  --ink:#181613;--ink-2:#4b463d;--ink-3:#8a8274;
  --line:#e4dccd;--line-2:#d6cbb6;
  --gold:#a97a44;--gold-2:#c9a36c;--gold-3:#ecd9ba;
  --dark:#14120f;--dark-2:#1d1a15;--dark-line:#332c23;
  --red:#c0392b;
  --serif:Georgia,"Times New Roman","Noto Serif SC","Songti SC",SimSun,serif;
  --sans:"PingFang SC","Noto Sans SC","HarmonyOS Sans SC","Microsoft YaHei",system-ui,-apple-system,"Segoe UI",sans-serif;
  --mono:"JetBrains Mono","Cascadia Mono",Consolas,"Liberation Mono",monospace;
}
*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{margin:0;background:var(--paper);color:var(--ink);font-family:var(--sans);font-size:16px;line-height:1.8;-webkit-font-smoothing:antialiased;text-rendering:optimizeLegibility}
img{display:block;max-width:100%}
a{color:inherit}
::selection{background:var(--gold-3)}
.progress{position:fixed;top:0;left:0;height:2px;width:0;background:linear-gradient(90deg,var(--gold-2),var(--gold));z-index:60}
.nav{position:sticky;top:0;z-index:50;background:rgba(247,245,239,.9);backdrop-filter:blur(12px);-webkit-backdrop-filter:blur(12px);border-bottom:1px solid var(--line)}
.nav-in{max-width:1180px;margin:0 auto;padding:0 28px;display:flex;align-items:center;gap:24px;height:54px}
.nav-brand{font-size:13px;font-weight:700;letter-spacing:.08em;white-space:nowrap;color:var(--ink)}
.nav-brand i{display:inline-block;width:7px;height:7px;border-radius:50%;background:var(--gold);margin-right:8px;vertical-align:1px}
.nav-links{display:flex;gap:4px;overflow-x:auto;scrollbar-width:none;margin-left:auto}
.nav-links::-webkit-scrollbar{display:none}
.nav-links a{font-size:13px;color:var(--ink-2);text-decoration:none;padding:6px 11px;border-radius:99px;white-space:nowrap;transition:.2s}
.nav-links a:hover{color:var(--ink);background:var(--paper-3)}
.hero{position:relative;overflow:hidden;color:#f3eee3;
  background:radial-gradient(900px 460px at 88% -8%,rgba(201,163,108,.26),transparent 62%),radial-gradient(760px 420px at -5% 108%,rgba(201,163,108,.12),transparent 60%),#14120f}
.hero::after{content:"";position:absolute;inset:0;pointer-events:none;opacity:.35;
  background-image:radial-gradient(rgba(255,255,255,.10) 1px,transparent 1px);background-size:26px 26px}
.hero-in{position:relative;z-index:1;max-width:1180px;margin:0 auto;padding:74px 28px 56px}
.kicker{display:inline-block;padding:6px 14px;border:1px solid rgba(201,163,108,.45);border-radius:99px;font-size:12.5px;letter-spacing:.14em;color:var(--gold-2);font-weight:700}
.hero h1{margin:22px 0 0;font-size:clamp(34px,5.2vw,64px);line-height:1.1;font-weight:900;letter-spacing:.01em;word-break:break-word}
.hero h1 em{font-style:normal;color:var(--gold-2)}
.hero-sub{margin:22px 0 0;max-width:760px;font-size:clamp(15.5px,1.5vw,18.5px);line-height:1.85;color:#cdc5b5}
.hero-sub b{color:#fff;font-weight:600}
.hero-meta{display:flex;flex-wrap:wrap;gap:10px;margin-top:28px}
.chip{display:inline-flex;align-items:center;gap:6px;padding:6px 14px;border:1px solid rgba(201,163,108,.36);border-radius:99px;font-size:13px;color:#d9d0be;background:rgba(255,255,255,.03)}
.chip b{color:var(--gold-2);font-weight:600}
.chip.solid{background:var(--gold-2);border-color:var(--gold-2);color:#1a1611;font-weight:700}
.hero-strip{display:flex;gap:14px;margin-top:38px;overflow-x:auto;padding-bottom:10px;scrollbar-width:thin}
.hero-strip::-webkit-scrollbar{height:5px}
.hero-strip::-webkit-scrollbar-thumb{background:#3a332a;border-radius:9px}
.strip-item{flex:0 0 auto;width:118px;text-decoration:none}
.strip-item img{width:118px;aspect-ratio:524/736;object-fit:cover;border-radius:5px;border:1px solid rgba(255,255,255,.12);box-shadow:0 14px 28px rgba(0,0,0,.45)}
.strip-item span{display:block;margin-top:9px;font-size:12px;color:#a79d8b;letter-spacing:.04em}
.strip-item span b{color:var(--gold-2);font-family:var(--serif);margin-right:5px}
.sec{padding:78px 0 18px}
.sec+.sec{margin-top:54px}
.wrap{max-width:1080px;margin:0 auto;padding:0 28px}
.sec-head{display:grid;grid-template-columns:88px 1fr;gap:20px;align-items:start;margin-bottom:38px}
.sec-no{font-family:var(--serif);font-size:56px;line-height:1;color:var(--gold);font-weight:400;letter-spacing:-.02em;padding-top:4px}
.sec-head h2{margin:8px 0 0;font-size:clamp(25px,3.3vw,36px);line-height:1.24;font-weight:800;letter-spacing:.01em}
.lead{margin:14px 0 0;font-size:16px;color:var(--ink-2);max-width:820px}
.lead b{color:var(--ink)}
.sec.dark{background:var(--dark);color:#efe9dc;margin:0;padding:84px 0 88px;position:relative;overflow:hidden}
.sec.dark::before{content:"";position:absolute;inset:0;pointer-events:none;background:radial-gradient(800px 420px at 82% 0%,rgba(201,163,108,.14),transparent 60%)}
.sec.dark .wrap{position:relative;z-index:1}
.sec.dark .sec-no{color:var(--gold-2)}
.sec.dark .lead{color:#bdb3a1}
.sec.dark .lead b{color:#fff}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:20px}
.grid3{display:grid;grid-template-columns:repeat(3,1fr);gap:16px}
.card{background:var(--paper-2);border:1px solid var(--line);border-radius:14px;padding:22px 24px}
.card h3,.card .ch{margin:0 0 8px;font-size:16.5px;font-weight:800}
.card p{margin:0;font-size:14.5px;color:var(--ink-2);line-height:1.78}
.card p b,.card p strong{color:var(--ink)}
.sub-h{margin:38px 0 12px;font-size:20px;font-weight:800;letter-spacing:.02em}
.sub-h small{margin-left:8px;font-size:13px;font-weight:500;color:var(--ink-3)}
.muted-note{padding:14px 18px;border:1px dashed var(--line-2);border-radius:12px;color:var(--ink-3);font-size:13.5px;background:var(--paper-2)}
.card p.muted{color:var(--ink-3)}
.tldr{display:grid;grid-template-columns:repeat(3,1fr);gap:16px}
.tldr-card{position:relative;background:var(--paper-2);border:1px solid var(--line);border-radius:14px;padding:22px 22px 20px;overflow:hidden}
.tldr-card::before{content:attr(data-n);position:absolute;right:14px;top:4px;font-family:var(--serif);font-size:52px;line-height:1;color:var(--gold-3);font-weight:700}
.tldr-card h4{margin:0 0 8px;font-size:16.5px;font-weight:800;letter-spacing:.01em;padding-right:36px}
.tldr-card p{margin:0;font-size:14.5px;color:var(--ink-2);line-height:1.78}
.tldr-card p b{color:var(--ink)}
.tldr-card.dark{background:var(--dark);border-color:var(--dark);color:#eee8da}
.tldr-card.dark::before{color:rgba(201,163,108,.38)}
.tldr-card.dark p{color:#b9b0a0}
.tldr-card.dark p b{color:var(--gold-2)}
.insight{display:flex;gap:12px;align-items:flex-start;margin-top:16px;padding:15px 20px;background:linear-gradient(90deg,rgba(201,163,108,.12),rgba(201,163,108,.02));border-left:3px solid var(--gold-2);border-radius:0 10px 10px 0;font-size:14.5px;color:var(--ink-2)}
.insight b{color:var(--ink)}
.quote{margin:24px 0 0;padding:24px 28px 22px;background:var(--dark);color:#eee7d8;border-radius:16px;position:relative;overflow:hidden}
.quote::before{content:"\201C";position:absolute;left:18px;top:-8px;font-family:var(--serif);font-size:92px;color:rgba(201,163,108,.35);line-height:1}
.quote p{margin:0;font-size:16.5px;line-height:1.9;font-weight:500;position:relative}
.quote em{font-style:normal;color:var(--gold-2)}
.tbl-wrap{overflow-x:auto;margin-top:22px;border:1px solid var(--line);border-radius:14px;background:var(--paper-2)}
table{border-collapse:collapse;width:100%;font-size:13.5px;min-width:680px}
th,td{padding:10px 12px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top;line-height:1.65}
thead th{background:var(--paper-3);font-size:12px;letter-spacing:.08em;color:var(--ink-3);font-weight:700}
tbody th{white-space:nowrap;color:var(--ink);font-weight:700}
tbody tr:last-child th,tbody tr:last-child td{border-bottom:0}
td em{font-style:normal;color:var(--gold);font-weight:600}
.plate{display:grid;grid-template-columns:minmax(0,340px) minmax(0,1fr);gap:40px;align-items:start;padding:46px 0;border-top:1px solid var(--line)}
.plate:first-of-type{border-top:0;padding-top:8px}
.plate-fig{position:sticky;top:76px;margin:0}
.plate-fig .zoom{display:block;border-radius:8px;overflow:hidden;box-shadow:0 22px 44px -18px rgba(28,22,12,.45),0 4px 10px rgba(28,22,12,.12);cursor:zoom-in;transition:transform .35s ease}
.plate-fig .zoom:hover{transform:translateY(-3px)}
.plate-fig img{width:100%}
.plate-fig figcaption{display:flex;justify-content:space-between;align-items:center;gap:8px;margin-top:12px;font-size:12.5px;color:var(--ink-3)}
.plate-fig figcaption b{font-weight:600;color:var(--ink-2)}
.plate-fig figcaption i{font-style:normal;font-family:var(--serif);color:var(--gold);white-space:nowrap}
.plate-head{display:flex;align-items:center;gap:12px;margin-bottom:6px;flex-wrap:wrap}
.plate-no{display:inline-flex;align-items:center;justify-content:center;height:26px;padding:0 12px;border-radius:99px;background:var(--dark);color:var(--gold-2);font-family:var(--serif);font-size:12.5px;letter-spacing:.08em;font-weight:700}
.plate-tag{font-size:12px;letter-spacing:.1em;color:var(--ink-3);font-weight:600}
.plate h3{margin:0 0 6px;font-size:clamp(19px,2.2vw,25px);line-height:1.34;font-weight:800}
.plate-desc{margin:10px 0 0;font-size:14px;color:var(--ink-2)}
.plate-desc b{color:var(--ink)}
.quad{display:grid;grid-template-columns:1fr 1fr;gap:1px;background:var(--line);border:1px solid var(--line);border-radius:12px;overflow:hidden;margin:18px 0 0}
.quad>div{background:var(--paper-2);padding:12px 15px}
.quad dt{font-size:11.5px;letter-spacing:.16em;color:var(--gold);font-weight:700;margin-bottom:3px}
.quad dd{margin:0;font-size:13.5px;color:var(--ink-2);line-height:1.7}
.quad dd b{color:var(--ink)}
.layers{margin:16px 0 0;padding:0;list-style:none}
.layers li{position:relative;padding:4px 0 4px 34px;font-size:13.5px;color:var(--ink-2);line-height:1.7}
.layers li::before{content:attr(data-ly);position:absolute;left:0;top:5px;width:22px;height:22px;border-radius:50%;background:var(--paper-3);border:1px solid var(--line-2);color:var(--gold);font-family:var(--serif);font-size:11.5px;font-weight:700;display:flex;align-items:center;justify-content:center}
.layers li b{color:var(--ink)}
.swatches{display:flex;flex-wrap:wrap;gap:8px;margin-top:16px}
.sw{display:inline-flex;align-items:center;gap:7px;font-family:var(--mono);font-size:11px;color:var(--ink-3);border:1px solid var(--line);border-radius:99px;padding:3px 10px 3px 4px;background:var(--paper-2)}
.sw i{width:16px;height:16px;border-radius:50%;display:inline-block;border:1px solid rgba(0,0,0,.12)}
.takeaway{margin:16px 0 0;padding:12px 18px;background:linear-gradient(90deg,rgba(201,163,108,.14),rgba(201,163,108,.03));border-left:3px solid var(--gold-2);border-radius:0 10px 10px 0;font-size:14px;color:var(--ink-2)}
.takeaway b{color:var(--ink);letter-spacing:.04em}
.annot{display:grid;grid-template-columns:minmax(0,400px) minmax(0,1fr);gap:36px;align-items:start;margin:4px 0 28px;padding:26px;border:1px solid var(--line);border-radius:16px;background:var(--paper-2)}
.annot-fig{margin:0;border-radius:10px;overflow:hidden;box-shadow:0 22px 44px -20px rgba(28,22,12,.4);cursor:zoom-in}
.annot h4{margin:0 0 6px;font-size:18px;font-weight:800}
.annot p{margin:0 0 12px;font-size:14px;color:var(--ink-2)}
.legend{list-style:none;margin:0;padding:0}
.legend li{display:flex;gap:12px;padding:9px 0;border-top:1px dashed var(--line);font-size:13.5px;line-height:1.6;color:var(--ink-2)}
.legend li:first-child{border-top:0}
.legend .ln{flex:0 0 24px;width:24px;height:24px;border-radius:50%;background:var(--red);color:#fff;font-family:var(--serif);font-size:12.5px;font-weight:700;display:flex;align-items:center;justify-content:center;margin-top:1px}
.legend b{color:var(--ink)}
.annot-mini{display:grid;grid-template-columns:minmax(0,210px) minmax(0,1fr);gap:20px;align-items:start;margin-top:18px;padding:16px;border:1px solid var(--line);border-radius:12px;background:#fbf9f4}
.annot-mini .annot-fig{box-shadow:0 10px 24px -14px rgba(28,22,12,.35)}
.rc-grid{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:22px}
.rc{border:1px solid var(--dark-line);border-radius:12px;padding:14px 18px;background:#1b1813}
.rc-k{font-size:11.5px;letter-spacing:.14em;color:var(--gold-2);font-weight:700}
.rc-v{margin-top:4px;font-size:14px;line-height:1.7;color:#e7e0d2}
.rc-name{margin:0 0 4px;font-size:19px;font-weight:800;color:#fff}
.prompt{margin-top:16px;border:1px solid var(--line);border-radius:14px;overflow:hidden;background:var(--paper-2)}
.prompt-head{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:11px 18px;background:var(--paper-3);border-bottom:1px solid var(--line);flex-wrap:wrap}
.prompt-head b{font-size:13.5px;letter-spacing:.04em}
.prompt-head span{font-size:12px;color:var(--ink-3);flex:1;min-width:120px}
.prompt pre{margin:0;padding:16px 20px;font-family:var(--mono);font-size:13px;line-height:1.85;color:#2c2820;white-space:pre-wrap;word-break:break-word;background:#fbf9f3}
button.copy{appearance:none;border:1px solid var(--line-2);background:var(--paper-2);color:var(--ink-2);font-size:12px;border-radius:99px;padding:4px 12px;cursor:pointer;transition:.18s;white-space:nowrap}
button.copy:hover{border-color:var(--gold);color:var(--gold)}
button.copy.ok{background:var(--gold);border-color:var(--gold);color:#fff}
.prompt-note{margin:10px 0 0;font-size:12.5px;color:var(--ink-3)}
.check{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin:18px 0 0;padding:0;list-style:none;counter-reset:ck}
.check li{counter-increment:ck;position:relative;padding:12px 16px 12px 46px;background:var(--paper-2);border:1px solid var(--line);border-radius:10px;font-size:13.5px;color:var(--ink-2);line-height:1.65}
.check li::before{content:counter(ck);position:absolute;left:14px;top:12px;width:22px;height:22px;border-radius:7px;border:1px solid var(--gold-2);color:var(--gold);font-family:var(--serif);font-weight:700;font-size:12px;display:flex;align-items:center;justify-content:center}
.check li b{color:var(--ink)}
.pits{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin-top:8px}
.pit{padding:22px 24px;border-radius:14px;border:1px solid var(--line);background:var(--paper-2)}
.pit .pn{font-family:var(--serif);font-size:13px;color:var(--gold);font-weight:700;letter-spacing:.08em}
.pit h4{margin:6px 0 8px;font-size:16.5px;font-weight:800;line-height:1.4}
.pit p{margin:0;font-size:14px;color:var(--ink-2);line-height:1.78}
.pit .fix{margin-top:12px;padding-top:12px;border-top:1px dashed var(--line);font-size:13.5px;color:var(--ink-2)}
.pit .fix b{color:var(--gold)}
.plan{display:grid;grid-template-columns:repeat(3,1fr);gap:16px;margin-top:20px}
.plan-card{padding:22px;border-radius:14px;background:var(--dark);color:#eee7d8;position:relative;overflow:hidden}
.plan-card::after{content:attr(data-d);position:absolute;right:12px;bottom:-14px;font-family:var(--serif);font-size:72px;line-height:1;color:rgba(201,163,108,.16);font-weight:700}
.plan-card h4{margin:0 0 8px;font-size:15.5px;color:var(--gold-2);font-weight:800}
.plan-card p{margin:0;font-size:13.5px;color:#bdb3a1;line-height:1.75}
.plan-card p b{color:#fff}
.trynow{margin-top:18px;display:grid;grid-template-columns:1fr 1fr;gap:16px}
.try{padding:18px 20px;border:1px dashed var(--line-2);border-radius:12px;background:var(--paper-2);font-size:14px;color:var(--ink-2)}
.try b{display:block;color:var(--ink);margin-bottom:4px;font-size:14px}
.appendix{background:var(--paper-3);border-radius:18px;padding:30px 34px;margin-top:34px}
.appendix h3{margin:0 0 14px;font-size:17px}
.orig{font-size:14px;color:var(--ink-2);line-height:2;white-space:pre-line;word-break:break-word}
.foot{margin-top:36px;padding:30px 0 56px;border-top:1px solid var(--line);font-size:12.5px;color:var(--ink-3);line-height:1.9}
.foot b{color:var(--ink-2)}
.lb{position:fixed;inset:0;z-index:99;background:rgba(12,10,8,.92);display:none;align-items:center;justify-content:center;padding:28px;cursor:zoom-out}
.lb.on{display:flex}
.lb img{max-width:min(92vw,820px);max-height:92vh;border-radius:8px;box-shadow:0 30px 80px rgba(0,0,0,.6)}
.lb .lb-x{position:absolute;top:16px;right:24px;color:#e8dfcd;font-size:30px;line-height:1;font-family:var(--serif);cursor:pointer;opacity:.85}
@media (max-width:900px){
  .sec-head{grid-template-columns:1fr;gap:2px}
  .sec-no{font-size:40px}
  .tldr,.grid3,.plan{grid-template-columns:1fr 1fr}
  .plate{grid-template-columns:1fr;gap:24px}
  .plate-fig{position:static;max-width:400px}
  .annot{grid-template-columns:1fr}
  .rc-grid{grid-template-columns:1fr}
  .check,.pits,.trynow{grid-template-columns:1fr}
  .quad{grid-template-columns:1fr}
}
@media (max-width:640px){
  .tldr,.grid2,.grid3,.plan{grid-template-columns:1fr}
  .nav-brand{display:none}
  .hero-in{padding:52px 20px 42px}
  .wrap{padding:0 20px}
  .sec{padding:56px 0 10px}
  .sec+.sec{margin-top:30px}
  .sec.dark{padding:60px 0 64px}
  .annot{padding:18px}
  .annot-mini{grid-template-columns:1fr}
  .appendix{padding:22px 18px}
}
@media print{
  @page{margin:14mm 12mm}
  html,body{background:#fff}
  .nav,.progress,.lb,button.copy,.hero-strip{display:none!important}
  .hero,.sec.dark,.quote,.plan-card,.tldr-card.dark{ -webkit-print-color-adjust:exact;print-color-adjust:exact }
  .wrap{max-width:none;padding:0}
  .sec{padding:24px 0 4px}
  .sec+.sec{margin-top:10px}
  .sec.dark{padding:32px 0 34px;margin:14px 0}
  .plate{grid-template-columns:minmax(0,270px) minmax(0,1fr);gap:22px;padding:22px 0;break-inside:avoid-page}
  .plate-fig{position:static}
  .tldr,.pits,.check,.grid3{grid-template-columns:1fr 1fr}
  .prompt,.card,.pit,.tldr-card,.annot,.appendix{break-inside:avoid}
  .hero h1{font-size:38px}
  a{text-decoration:none}
}
"""


JS = r"""
(function(){
  var doc=document.documentElement, bar=document.getElementById('xaProgress');
  function prog(){
    if(!bar) return;
    var h=doc.scrollHeight-window.innerHeight, y=window.pageYOffset||doc.scrollTop||0;
    bar.style.width=(h>0?Math.min(100,y/h*100):0)+'%';
  }
  window.addEventListener('scroll',prog,{passive:true});
  window.addEventListener('resize',prog);
  prog();
  var btns=document.querySelectorAll('button.copy');
  for(var i=0;i<btns.length;i++){
    btns[i].addEventListener('click',function(){
      var card=this.closest('.prompt'), pre=card?card.querySelector('pre'):null; if(!pre) return;
      var txt=pre.innerText||pre.textContent||'', self=this;
      function ok(){ self.textContent='已复制'; self.className='copy ok'; setTimeout(function(){ self.textContent='复制'; self.className='copy'; },1500); }
      function fb(){ try{ var ta=document.createElement('textarea'); ta.value=txt; ta.style.position='fixed'; ta.style.top='-999px'; document.body.appendChild(ta); ta.select(); document.execCommand('copy'); document.body.removeChild(ta); ok(); }catch(e){} }
      try{ if(navigator.clipboard&&navigator.clipboard.writeText){ navigator.clipboard.writeText(txt).then(ok,fb); } else { fb(); } }catch(e){ fb(); }
    });
  }
  var lb=document.getElementById('xaLb'), lbi=document.getElementById('xaLbImg');
  var zooms=document.querySelectorAll('[data-zoom] img');
  for(var j=0;j<zooms.length;j++){
    zooms[j].addEventListener('click',function(){ if(!lb||!lbi) return; lbi.src=this.currentSrc||this.src; lb.className='lb on'; });
  }
  if(lb){
    lb.addEventListener('click',function(){ lb.className='lb'; if(lbi) lbi.removeAttribute('src'); });
    document.addEventListener('keydown',function(e){ if(e.key==='Escape'){ lb.className='lb'; } });
  }
  function post(){
    try{ if(window.parent&&window.parent!==window){ window.parent.postMessage({type:'gx-xa-height',h:doc.scrollHeight},'*'); } }catch(e){}
  }
  window.addEventListener('load',post);
  window.addEventListener('resize',post);
  setTimeout(post,350); setTimeout(post,1200);
  var imgs=document.querySelectorAll('img');
  for(var k=0;k<imgs.length;k++){ if(!imgs[k].complete){ imgs[k].addEventListener('load',post); } }
})();
"""


def _swatches(palette):
    out = []
    for h in palette or []:
        h = str(h or "").strip()
        if _HEX.match(h):
            out.append(f'<span class="sw"><i style="background:{h}"></i>{_e(h.upper())}</span>')
    return f'<div class="swatches">{"".join(out)}</div>' if out else ""


def _layers(items, letter=False):
    li = []
    for i, it in enumerate(items or []):
        n = ("ABCDEFGHJK"[i] if (letter and i < 10) else str(i + 1))
        li.append(f'<li data-ly="{n}">{_e(it)}</li>')
    return f'<ol class="layers">{"".join(li)}</ol>' if li else ""


def _sec_head(no, title, lead=""):
    lh = f'<p class="lead">{_e(lead)}</p>' if lead else ""
    return (f'<div class="sec-head"><div class="sec-no">{_e(no)}</div>'
            f'<div><h2>{_e(title)}</h2>{lh}</div></div>')


def _tldr_cards(text_res):
    cards = []
    for v in text_res.get("viewpoints") or []:
        h, p = _lead_split(v, 18)
        cards.append((h, p if h else v))
    for c in text_res.get("concepts") or []:
        cards.append((c.get("term") or "", c.get("definition") or ""))
    for v in text_res.get("conclusions") or []:
        h, p = _lead_split(v, 18)
        cards.append((h, p if h else v))
    cards = [(h, p) for (h, p) in cards if str(p or "").strip()][:6]
    out = []
    for i, (h, p) in enumerate(cards):
        cls = "tldr-card dark" if i == 1 else "tldr-card"
        hh = f"<h4>{_e(h)}</h4>" if h else ""
        out.append(f'<div class="{cls}" data-n="{i + 1}">{hh}<p>{_ml(p)}</p></div>')
    return f'<div class="tldr">{"".join(out)}</div>' if out else ""


def _legend(pts):
    return "".join(
        f'<li><span class="ln">{p.get("no", i + 1)}</span><span><b>{_e(p.get("label"))}</b>　{_e(p.get("desc"))}</span></li>'
        for i, p in enumerate(pts or []))


def _annot_block(r, title="先看地图"):
    pts = r.get("points") or []
    if not r.get("ann_uri") or not pts:
        return ""
    return (f'<div class="annot"><figure class="annot-fig" data-zoom><img src="{r["ann_uri"]}" alt="图 {r.get("no")} 要点标注图"></figure>'
            f'<div><h4>{_e(title)}：图 {r.get("no")} · {_e(_clip(r.get("caption"), 22))}</h4>'
            f'<p>红色序号与下面的图例一一对应，直接对照原图看。</p><ol class="legend">{_legend(pts)}</ol></div></div>')


def _plate(r):
    no = int(r.get("no") or 0)
    cap = str(r.get("caption") or "").strip() or f"图 {no}"
    left = ""
    if r.get("orig_uri"):
        left = ('<figure class="plate-fig"><span class="zoom" data-zoom>'
                f'<img src="{r["orig_uri"]}" alt="图 {no}：{_e(cap)}"></span>'
                f'<figcaption><b>图 {no:02d} · {_e(_clip(cap, 16))}</b><i>点击放大</i></figcaption></figure>')
    body = [f'<div class="plate-head"><span class="plate-no">FIG {no:02d}</span>'
            f'<span class="plate-tag">{_e(_clip(cap, 16))}</span></div>',
            f'<h3>{_e(cap)}</h3>']
    quad = []
    for k, lb in (("layout", "版式"), ("composition", "构图"), ("light", "光影"), ("color", "配色")):
        v = r.get(k)
        if v:
            quad.append(f'<div><dt>{lb}</dt><dd>{_ml(v)}</dd></div>')
    if quad:
        body.append(f'<dl class="quad">{"".join(quad)}</dl>')
    if r.get("copy_levels"):
        body.append(f'<p class="plate-desc"><b>文案层级：</b>{_e(" ／ ".join(r["copy_levels"]))}</p>')
    pts = r.get("points") or []
    if r.get("ann_uri") and pts:
        body.append('<div class="annot-mini"><figure class="annot-fig" data-zoom>'
                    f'<img src="{r["ann_uri"]}" alt="图 {no} 要点标注图"></figure>'
                    f'<ol class="legend">{_legend(pts)}</ol></div>')
    elif pts:
        li = "".join(f'<li data-ly="{p.get("no", i + 1)}"><b>{_e(p.get("label"))}</b>　{_e(p.get("desc"))}</li>'
                     for i, p in enumerate(pts))
        body.append(f'<ol class="layers">{li}</ol>')
    body.append(_swatches(r.get("palette")))
    if r.get("steal_points"):
        body.append(f'<p class="takeaway"><b>可抄：</b>{_e("；".join(r["steal_points"]))}</p>')
    return f'<article class="plate" id="fig{no:02d}">{left}<div class="plate-body">{"".join(body)}</div></article>'


def _compare_table(imgs):
    if not imgs:
        return ""
    rows = []
    for r in imgs:
        dots = "".join(
            f'<i style="display:inline-block;width:11px;height:11px;border-radius:50%;background:{h};border:1px solid rgba(0,0,0,.12);margin-right:3px"></i>'
            for h in (r.get("palette") or []) if _HEX.match(str(h)))
        rows.append(f'<tr><th>图 {r.get("no")}</th><td>{_e(_clip(r.get("caption"), 22))}</td>'
                    f'<td>{_e(_clip(r.get("layout"), 36))}</td><td>{_e(_clip(r.get("light"), 30))}</td>'
                    f'<td>{dots or "—"}</td></tr>')
    return ('<div class="tbl-wrap"><table><thead><tr><th>图</th><th>画面</th><th>版式</th><th>光影</th><th>主色</th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>')


def _pit_card(s, i):
    s = str(s or "").strip()
    fix = ""
    for sep in ("——解法：", "—— 解法：", "解法：", "解决："):
        if sep in s:
            s, fix = s.split(sep, 1)
            break
    h, rest = _lead_split(s, 24)
    if not h:
        m = re.match(r"^(.{4,22}?)[。；;!！?？]", s)
        if m:
            h, rest = m.group(1), s[m.end():].strip()
        else:
            h, rest = (s if len(s) <= 48 else s[:47].rstrip() + "…"), ""
    fix_html = f'<div class="fix"><b>解法：</b>{_e(fix)}</div>' if fix else ""
    p_html = f"<p>{_e(rest)}</p>" if rest else ""
    return f'<div class="pit"><span class="pn">PIT {i + 1:02d}</span><h4>{_e(h)}</h4>{p_html}{fix_html}</div>'


def _check_item(a):
    txt = a.get("text") if isinstance(a, dict) else str(a)
    txt = str(txt or "").strip()
    h, rest = _lead_split(txt, 16)
    if h and rest:
        return f'<li><b>{_e(h)}</b>：{_e(rest)}</li>'
    return f"<li>{_e(txt)}</li>"


def _prompt_hint(name):
    nm = str(name or "")
    if "拆解" in nm:
        return "发给能看图的多模态 AI（人工智能），同时附上参考图"
    if "沉淀" in nm or "规则" in nm:
        return "把拆解结果压成一页规则卡"
    if "出图" in nm or "生成" in nm:
        return "换产品只换括号里的内容"
    return "可直接复制"


def build_html(title, meta_line, text_res, imgs, synth, actions, related, src_summary, model, extra=None):
    """生成自包含的杂志式图文笔记 HTML（样式内联、图片 data URI、仅内联脚本）。"""
    extra = extra or {}
    text_res = text_res or {}
    synth = synth or {}
    imgs = [r for r in (imgs or []) if isinstance(r, dict)]
    actions = actions or []
    related = related or []
    writer_label = str(extra.get("writer_label") or "").strip()
    generated_at = str(extra.get("generated_at") or "").strip()
    category = str(extra.get("category") or "").strip()
    source_text = str(extra.get("source_text") or "").strip()
    n = len(imgs)
    try:
        img_total = max(int(extra.get("img_total") or n), n)
    except Exception:
        img_total = n
    one = str(text_res.get("one_liner") or "").strip()
    sr = text_res.get("source_review") or {}
    P = []
    P.append('<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">'
             '<meta name="viewport" content="width=device-width,initial-scale=1">')
    P.append(f'<title>{_e(title)} · 图文总结（精读）</title>')
    P.append(f"<style>{CSS}</style></head><body>")
    P.append('<div class="progress" id="xaProgress"></div>')
    # 顶部导航
    nav = [("s01", "速览"), ("s02", "原文复盘"), ("s03", "逐图拆解"), ("s04", "横向对比"), ("s05", "规则卡"),
           ("s06", "提示词"), ("s07", "验收清单"), ("s08", "避坑"), ("s09", "落地")]
    P.append('<nav class="nav" aria-label="章节导航"><div class="nav-in">'
             '<span class="nav-brand"><i></i>图文总结（精读） · 知识笔记</span><div class="nav-links">'
             + "".join(f'<a href="#{i}">{l}</a>' for i, l in nav) + "</div></div></nav>")
    # 封面
    chips = ['<span class="chip solid">图文总结（精读）</span>']
    if model:
        chips.append(f'<span class="chip">视觉模型 <b>{_e(model)}</b></span>')
    if writer_label:
        chips.append(f'<span class="chip">写作 <b>{_e(writer_label)}</b></span>')
    chips.append(f'<span class="chip">图 <b>{n}</b> 张</span>')
    if generated_at:
        chips.append(f'<span class="chip">生成 <b>{_e(generated_at)}</b></span>')
    if category:
        chips.append(f'<span class="chip">{_e(category)}</span>')
    strip = ""
    if any(r.get("orig_uri") for r in imgs):
        items = []
        for r in imgs:
            if not r.get("orig_uri"):
                continue
            no = int(r.get("no") or 0)
            items.append(f'<a class="strip-item" href="#fig{no:02d}"><img src="{r["orig_uri"]}" alt="图 {no}">'
                         f'<span><b>{no:02d}</b>{_e(_clip(r.get("caption"), 11))}</span></a>')
        strip = f'<div class="hero-strip" aria-label="配图缩略">{"".join(items)}</div>'
    P.append('<header class="hero"><div class="hero-in"><div class="kicker">知识笔记 · 视觉设计 / AIGC 工作流</div>'
             f'<h1>{_e(title)}</h1>'
             + (f'<p class="hero-sub"><b>{_e(one)}</b></p>' if one else "")
             + f'<div class="hero-meta">{"".join(chips)}</div>{strip}</div></header>')
    P.append("<main>")

    # 01 速览
    P.append('<section class="sec" id="s01"><div class="wrap">')
    P.append(_sec_head("01", "30 秒看懂这篇笔记", one or "先看结论，再看逐图拆解与可复用的规则卡。"))
    P.append(_tldr_cards(text_res))
    if sr.get("key_insight"):
        P.append(f'<div class="insight"><span>💡</span><div><b>一句话记住：</b>{_e(sr["key_insight"])}</div></div>')
    P.append("</div></section>")

    # 02 原文复盘
    P.append('<section class="sec" id="s02"><div class="wrap">')
    P.append(_sec_head("02", "原文复盘：作者原来的做法与新做法", text_res.get("overview") or "先把原文讲了什么说清楚，再看图。"))
    g2 = []
    if sr.get("old_flow"):
        g2.append(f'<div class="card"><h3>旧做法 / 痛点</h3><p>{_ml(sr["old_flow"])}</p></div>')
    elif sr.get("new_flow"):
        g2.append('<div class="card"><h3>旧做法 / 痛点</h3><p class="muted">原文没有交代（原帖没有写旧做法或痛点，下面只录新做法）。</p></div>')
    if sr.get("new_flow"):
        g2.append(f'<div class="card"><h3>新做法 / 变化</h3><p>{_ml(sr["new_flow"])}</p></div>')
    if g2:
        P.append(f'<div class="grid2">{"".join(g2)}</div>')
    if sr.get("key_insight"):
        P.append(f'<blockquote class="quote"><p>「{_e(sr["key_insight"])}」</p></blockquote>')
    concepts = text_res.get("concepts") or []
    if concepts:
        P.append('<h3 class="sub-h">关键概念<small>看懂原文需要的几个词</small></h3>')
        P.append('<div class="grid3">' + "".join(
            f'<div class="card"><h3>{_e(c.get("term"))}</h3><p>{_e(c.get("definition"))}</p></div>' for c in concepts) + "</div>")
    if text_res.get("conclusions"):
        P.append('<h3 class="sub-h">重要结论<small>可以直接拿去用的话</small></h3>')
        P.append(_layers(text_res["conclusions"]))
    P.append("</div></section>")

    # 03 逐图拆解
    P.append('<section class="sec" id="s03"><div class="wrap">')
    lead03 = "每张图给出四维拆解、文案层级、主色板与标注图；点任意图片可放大，可抄点直接写在图后面。"
    if img_total > n:
        lead03 = (f"原帖正文共 {img_total} 张配图，本笔记按正文出现顺序分析前 {n} 张（程序单次最多读 12 张）；"
                  + lead03)
    P.append(_sec_head("03", f"逐图拆解：{n} 张图按「版式 · 构图 · 光影 · 配色」四维来读", lead03))
    if imgs:
        first_ann = next((r for r in imgs if r.get("ann_uri") and r.get("points")), None)
        if first_ann:
            P.append(_annot_block(first_ann))
        P.append("".join(_plate(r) for r in imgs))
    else:
        P.append('<p class="muted-note">本条目没有本地图片，只做了文字复盘与规则归纳。</p>')
    P.append("</div></section>")

    # 04 横向对比
    P.append('<section class="sec" id="s04"><div class="wrap">')
    P.append(_sec_head("04", "横向对比：哪些「锁死」，哪些「放开」",
                       "把每张图放进同一张表里看：不变量越多风格越稳，变量越少越不用抽卡。"))
    P.append(_compare_table(imgs))
    inv, var = synth.get("invariants") or [], synth.get("variables") or []
    cards = []
    if inv:
        cards.append(f'<div class="card"><h3>不变量 · 锁死不动（{len(inv)} 条）</h3>{_layers(inv)}</div>')
    else:
        cards.append('<div class="card"><h3>不变量 · 锁死不动</h3><p class="muted-note">本次归纳没有给出不变量，可点「重新生成（图文总结）」再试一次。</p></div>')
    if var:
        cards.append(f'<div class="card"><h3>变量 · 每张只动 1–2 个（{len(var)} 条）</h3>{_layers(var, letter=True)}</div>')
    else:
        cards.append('<div class="card"><h3>变量 · 每张只动 1–2 个</h3><p class="muted-note">本次归纳没有给出变量，可点「重新生成（图文总结）」再试一次。</p></div>')
    if imgs:
        P.append(f'<div class="grid2" style="margin-top:22px">{"".join(cards)}</div>')
    else:
        P.append(f'<div class="grid2" style="margin-top:22px">{"".join(cards)}</div>')
    P.append("</div></section>")

    # 05 规则卡（深色章节）
    rc = synth.get("rule_card") or {}
    fields = rc.get("fields") or []
    P.append('<section class="sec dark" id="s05"><div class="wrap">')
    P.append(_sec_head("05", "反推一张可复用的规则卡",
                       "把前面这些图的共性写成一张「一页纸」：换任何产品，填变量槽位就能用；卡与卡之间靠命名和版本管理。"))
    if fields:
        P.append(f'<h3 class="rc-name">{_e(rc.get("name") or "风格规则卡")}</h3>')
        P.append('<div class="rc-grid">' + "".join(
            f'<div class="rc"><div class="rc-k">{_e(f.get("k"))}</div><div class="rc-v">{_e(f.get("v"))}</div></div>'
            for f in fields) + "</div>")
    else:
        P.append('<p class="muted-note" style="background:#1b1813;border-color:#332c23;color:#bdb3a1">本次归纳没有给出规则卡字段，可点「重新生成（图文总结）」再试一次。</p>')
    P.append("</div></section>")

    # 06 提示词
    prompts = synth.get("prompts") or []
    P.append('<section class="sec" id="s06"><div class="wrap">')
    P.append(_sec_head("06", "照抄即用：可直接复制的提示词",
                       "每段右侧都有「复制」按钮；把提示词存进备忘录或输入法短语，下次直接调用。"))
    if prompts:
        for i, p in enumerate(prompts):
            P.append('<div class="prompt"><div class="prompt-head">'
                     f'<b>{i + 1} · {_e(p.get("name"))}</b><span>{_e(_prompt_hint(p.get("name")))}</span>'
                     '<button class="copy" type="button">复制</button></div>'
                     f'<pre>{_e(str(p.get("text") or "").strip())}</pre></div>')
        P.append('<p class="prompt-note">提示：把提示词里的「（产品名）」「（风格名）」换成你的实际产品即可复用。</p>')
    else:
        P.append('<p class="muted-note">本次归纳没有给出可直接复制的提示词，可点「重新生成（图文总结）」再试一次。</p>')
    P.append("</div></section>")

    # 07 验收清单
    P.append('<section class="sec" id="s07"><div class="wrap">')
    P.append(_sec_head("07", "验收清单：出图后逐条打勾",
                       "AI（人工智能）出图快，验收才是「能交付」和「只能看」的分界线。"))
    if actions:
        P.append('<ul class="check">' + "".join(_check_item(a) for a in actions) + "</ul>")
    else:
        P.append('<p class="muted-note">本次没有生成验收清单，可点「重新生成（图文总结）」再试一次。</p>')
    P.append("</div></section>")

    # 08 避坑
    pits = []
    for x in list(text_res.get("pitfalls") or []) + list(synth.get("pitfalls") or []):
        if x and x not in pits:
            pits.append(x)
    P.append('<section class="sec" id="s08"><div class="wrap">')
    P.append(_sec_head("08", f"冷静一下：这套方法有 {len(pits)} 个坑" if pits else "冷静一下：使用时要注意什么",
                       "把没说透的边界补上，方法才能真的用在交付上。"))
    if pits:
        P.append('<div class="pits">' + "".join(_pit_card(x, i) for i, x in enumerate(pits)) + "</div>")
    else:
        P.append('<p class="muted-note">本次没有给出避坑提示。</p>')
    P.append("</div></section>")

    # 09 落地
    scen = synth.get("scenarios") or []
    src_actions = text_res.get("actions") or []
    P.append('<section class="sec" id="s09"><div class="wrap">')
    P.append(_sec_head("09", "落到你的电商视觉工作里",
                       "把上面的规则卡换成你自己的品类：先照搬 1 张卡，跑通一个真实产品，再开第二张。"))
    if scen:
        P.append('<div class="plan">' + "".join(
            f'<div class="plan-card" data-d="{i + 1}"><h4>{_e(s.get("title"))}</h4><p>{_e(s.get("how"))}</p></div>'
            for i, s in enumerate(scen)) + "</div>")
    if related:
        P.append('<div class="tbl-wrap"><table><thead><tr><th>关联条目</th><th>关系</th><th>为什么</th></tr></thead><tbody>'
                 + "".join(
                     f'<tr><th>{_e(r.get("title") or r.get("item_id"))}</th><td>{_e(r.get("relation_label") or "")}</td>'
                     f'<td>{_e(r.get("why") or "")}</td></tr>' for r in related)
                 + "</tbody></table></div>")
    if src_actions:
        P.append('<div class="trynow">' + "".join(
            f'<div class="try"><b>原文建议 · {i + 1}</b>{_e(x)}</div>' for i, x in enumerate(src_actions)) + "</div>")
    if not (scen or related or src_actions):
        P.append('<p class="muted-note">本次没有给出落地场景与相关建议。</p>')
    # 附录
    if source_text:
        P.append('<div class="appendix" id="appendix"><h3>附录 · 原文照录</h3>'
                 f'<div class="orig">{_e(source_text)}</div>'
                 '<div class="insight" style="margin-top:18px;background:rgba(255,255,255,.4)"><span>📌</span><div>'
                 f'<b>哪些是原文、哪些是延伸：</b>原文照录来自条目正文；速览、拆解、不变量 / 变量、规则卡、提示词、验收清单与避坑，'
                 f'是图文总结（精读）基于正文与 {n} 张配图做的整理与推演，不代表原作者观点。</div></div></div>')
    P.append("</div></section>")
    P.append("</main>")

    P.append('<footer class="foot"><div class="wrap">'
             f'<p><b>关于这份笔记</b>　{_e(meta_line)}　{_e(src_summary or "")}</p>'
             '<p>本笔记由归墟 · 图文总结（精读）生成（图片已内嵌，可离线打开）；分析要点为 AI（人工智能）整理，以原文为准，请点「确认总结」前人工过一遍。</p>'
             "</div></footer>")
    P.append('<div class="lb" id="xaLb" role="dialog" aria-modal="true" aria-label="图片放大预览">'
             '<span class="lb-x" aria-hidden="true">×</span><img id="xaLbImg" alt=""></div>')
    P.append(f"<script>{JS}</script></body></html>")
    return "\n".join(P)
