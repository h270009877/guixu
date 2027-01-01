/* ═══════════════════════════════════════════════════════════════
   外链交付 · 图文知识笔记（2026-12-24）
   入口：顶栏搜索框 / 工作台输入框 输入「链接 + 指令」，
   指令含「知识笔记 / 图文 / 拆解 / 海报 / 详细说明」等意图时，
   抓取完成后不再只生成知识库条目，而是产出：
   图文知识笔记（多页版式）· PDF（打印另存）· 可交互 HTML · 版式总览 · 封面预览
   原型不联网：内容与插图为内置示例解析结果，页面与导出均为真实 DOM / Blob。
   ═══════════════════════════════════════════════════════════════ */

/* ── 笔记页样式（内联到导出 HTML，与主界面样式隔离，全部以 .np- 前缀） ── */
const V5_NOTE_CSS = `
.np-frame{display:block;position:relative;overflow:hidden;background:#fff}
.np-frame>.np-page{position:absolute;left:0;top:0;transform-origin:top left}
.np-flow svg{width:100%;height:auto}
.np-page{width:794px;height:1123px;box-sizing:border-box;background:#FAF7F1;color:#1D1A15;font-family:"PingFang SC","Microsoft YaHei","Noto Sans SC","Source Han Sans SC",system-ui,-apple-system,sans-serif;position:relative;overflow:hidden;padding:54px 56px 38px;display:flex;flex-direction:column;font-size:14px;line-height:1.65;-webkit-font-smoothing:antialiased;text-align:left}
.np-page *{box-sizing:border-box}
.np-page h1,.np-page h2,.np-page h3,.np-page h4,.np-page p,.np-page ul,.np-page ol,.np-page li{margin:0;padding:0;font-family:inherit}
.np-page ul,.np-page ol{list-style:none}
.np-page em,.np-page i{font-style:normal}
.np-page svg{display:block}
.np-foot{margin-top:auto;padding-top:15px;border-top:1px solid rgba(29,26,21,.12);display:flex;justify-content:space-between;align-items:center;gap:14px;font-size:10px;color:#9A8F7E;letter-spacing:.06em;flex:none}
.np-foot span:first-child{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.np-foot span:last-child{font-weight:800;color:#A8763A;letter-spacing:.14em}
.np-kicker{font-size:10.5px;font-weight:800;letter-spacing:.22em;color:#A8763A;text-transform:uppercase}
.np-h2{font-size:36px;font-weight:800;line-height:1.22;letter-spacing:-.01em;margin-top:8px;color:#1B1713}
.np-subt{font-size:13px;color:#7D7263;margin-top:8px;line-height:1.6}
.np-rule{width:46px;height:4px;border-radius:4px;background:linear-gradient(90deg,#DDB358,#8F5C2B);margin:18px 0 22px;flex:none}
.np-lead{font-size:15.5px;line-height:1.95;color:#3B342B}
.np-note{margin-top:auto;background:#F3EEE5;border-left:4px solid #C9A25E;border-radius:0 12px 12px 0;padding:14px 18px;font-size:12.5px;line-height:1.8;color:#5E5344}
.np-note b{color:#8F5C2B}
.np-note.gap{margin-top:22px}

/* 封面 / 封底 */
.np-page.np-cover-page,.np-page.np-back-page{padding:0}
.np-cover{flex:1;display:flex;flex-direction:column;padding:50px 56px 38px;min-height:0}
.np-cover-top{display:flex;justify-content:space-between;align-items:center;font-size:11px;font-weight:800;letter-spacing:.16em;color:#8C6A3C}
.np-cover-top .np-no{letter-spacing:.2em;color:#A8947A;font-weight:700}
.np-cover-body{margin-top:52px}
.np-cover-body .np-kicker{font-size:11px}
.np-cover-body h1{font-size:56px;line-height:1.22;font-weight:800;letter-spacing:-.02em;margin-top:18px;color:#191612}
.np-cover-body h1 em{background:linear-gradient(120deg,#C9954B,#8F5C2B);-webkit-background-clip:text;background-clip:text;color:transparent}
.np-cover-sub{font-size:15px;color:#7D7263;margin-top:20px;letter-spacing:.02em}
.np-cover-art{margin-top:auto;padding-top:26px}
.np-cover-art svg{width:100%;height:auto}
.np-cover-bot{margin-top:20px;padding-top:16px;border-top:1px solid rgba(29,26,21,.12);display:flex;justify-content:space-between;align-items:center;gap:18px;font-size:11.5px;color:#8A7E6C}
.np-cover-bot span:first-child{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.np-cover-bot b{color:#8F5C2B;font-weight:800;letter-spacing:.06em;white-space:nowrap}
.np-back{flex:1;display:flex;flex-direction:column;padding:50px 56px 38px;min-height:0;background:linear-gradient(155deg,#1B1713 0%,#2B2219 58%,#3A2C1D 100%);color:#F3EADB}
.np-back-top{display:flex;justify-content:space-between;align-items:center;font-size:11px;font-weight:800;letter-spacing:.18em;color:#D2B07A}
.np-back-top span:last-child{color:#9A8465;letter-spacing:.24em}
.np-back-mid{margin-top:150px}
.np-back-mid h2{font-size:46px;line-height:1.34;font-weight:800;letter-spacing:-.01em;color:#F7EFE0}
.np-back-mid p{margin-top:20px;font-size:13px;color:#B7A489;letter-spacing:.08em}
.np-src{margin-top:auto;border-top:1px solid rgba(243,234,219,.16)}
.np-src>div{display:grid;grid-template-columns:128px minmax(0,1fr);gap:16px;padding:13px 0;border-bottom:1px solid rgba(243,234,219,.1);align-items:start}
.np-src span{font-size:11px;letter-spacing:.12em;color:#A28E71;padding-top:2px}
.np-src b{font-size:12.5px;font-weight:600;color:#EFE4D0;line-height:1.6;word-break:break-all}
.np-back-foot{margin-top:22px;font-size:10.5px;line-height:1.7;color:#8E7A60}

/* 导读 */
.np-stats{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin:22px 0}
.np-stat{background:#fff;border:1px solid #EDE6DA;border-radius:18px;padding:20px 20px 16px}
.np-stat b{display:block;font-size:40px;font-weight:800;line-height:1;letter-spacing:-.02em;color:#1B1713}
.np-stat b i{font-size:15px;font-weight:700;color:#A8763A;margin-left:3px}
.np-stat span{display:block;font-size:12px;color:#7D7263;margin-top:10px}
.np-quotecard{margin-top:18px;background:#F1ECE2;border-radius:18px;padding:18px 22px}
.np-quotecard-k{font-size:10.5px;font-weight:800;letter-spacing:.18em;color:#A8763A}
.np-quotecard-t{font-size:16px;font-weight:700;color:#2A241D;margin-top:8px;line-height:1.7}
.np-pathtitle{font-size:12px;font-weight:800;letter-spacing:.14em;color:#A8763A;margin:24px 0 12px}
.np-path{display:flex;flex-direction:column;gap:10px}
.np-pathrow{display:flex;gap:14px;align-items:center;background:#fff;border:1px solid #EDE6DA;border-radius:14px;padding:13px 18px}
.np-pathrow b{width:34px;height:34px;border-radius:11px;background:linear-gradient(135deg,#DDB358,#9A6429);color:#fff;font-size:12px;font-weight:800;display:flex;align-items:center;justify-content:center;flex:none}
.np-pathrow strong{display:block;font-size:13.5px;font-weight:800;color:#1B1713}
.np-pathrow span{display:block;font-size:12px;color:#7D7263;margin-top:2px}

/* 核心分析 */
.np-corenums{display:flex;flex-direction:column;gap:16px}
.np-corenums li{display:flex;gap:16px;align-items:flex-start}
.np-corenums li>b{width:34px;height:34px;flex:none;border-radius:11px;background:linear-gradient(135deg,#DDB358,#9A6429);color:#fff;display:flex;align-items:center;justify-content:center;font-size:12px;font-weight:800;margin-top:2px}
.np-corenums li strong{display:block;font-size:15.5px;font-weight:800;color:#1B1713;line-height:1.6}
.np-corenums li p{font-size:13.5px;line-height:1.85;color:#4E463B;margin-top:4px}

/* 四步 / 卡片 */
.np-steps4{display:grid;grid-template-columns:1fr 1fr;gap:14px}
.np-step4{background:#fff;border:1px solid #EDE6DA;border-radius:18px;padding:20px 20px 18px;position:relative}
.np-step4 b{display:block;font-size:11px;font-weight:800;letter-spacing:.14em;color:#A8763A}
.np-step4 strong{display:block;font-size:16px;font-weight:800;color:#1B1713;margin-top:8px}
.np-step4 span{display:block;font-size:12.5px;line-height:1.75;color:#6B6053;margin-top:6px}
.np-template{margin-top:22px;background:linear-gradient(135deg,#F5EFE4,#EFE6D6);border-radius:20px;padding:24px 26px 22px;border:1px solid #E9DFCC}
.np-tpl-k{font-size:10.5px;font-weight:800;letter-spacing:.2em;color:#A8763A}
.np-tpl-t{font-size:21px;font-weight:800;line-height:1.6;color:#241D15;margin-top:10px}
.np-tpl-d{font-size:12.5px;color:#7D7263;margin-top:10px}

/* 共性总览 */
.np-minigrid{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}
.np-minicase{background:#fff;border:1px solid #EDE6DA;border-radius:16px;overflow:hidden}
.np-minicase .np-mini svg{width:100%;height:auto}
.np-minicase span{display:flex;align-items:center;gap:6px;padding:8px 12px 9px;font-size:11.5px;font-weight:800;color:#3B342B}
.np-minicase span i{font-size:10px;font-weight:800;color:#A8763A;letter-spacing:.06em}
.np-bullets{display:flex;flex-direction:column;gap:10px;margin-top:6px}
.np-bullets li{display:flex;gap:12px;align-items:baseline}
.np-bullets li b{flex:none;width:88px;font-size:12.5px;font-weight:800;color:#8F5C2B}
.np-bullets li span{font-size:12.5px;line-height:1.7;color:#4E463B}

/* 案例页 */
.np-casehead{display:flex;gap:16px;align-items:flex-start}
.np-caseno{width:52px;height:52px;border-radius:16px;background:linear-gradient(135deg,#DDB358,#9A6429);color:#fff;font-size:19px;font-weight:800;display:flex;align-items:center;justify-content:center;flex:none;margin-top:4px;letter-spacing:.02em}
.np-casehead .np-h2{font-size:31px;margin-top:6px}
.np-poster{margin-top:16px;border-radius:18px;overflow:hidden;flex:none;box-shadow:0 12px 26px rgba(40,30,16,.14)}
.np-poster svg{width:100%;height:auto}
.np-caserows{margin-top:16px;display:flex;flex-direction:column}
.np-cr{display:grid;grid-template-columns:84px minmax(0,1fr);gap:14px;padding:8.5px 2px;border-bottom:1px solid #ECE5D9;align-items:baseline}
.np-cr:last-child{border-bottom:none}
.np-cr b{font-size:11.5px;font-weight:800;letter-spacing:.06em;color:#A8763A}
.np-cr span{font-size:12.5px;line-height:1.65;color:#3B342B}
.np-casetags{display:flex;flex-wrap:wrap;gap:8px;margin-top:10px}
.np-casetags span{font-size:11px;font-weight:700;color:#8F5C2B;background:#F1EADF;border-radius:999px;padding:4px 12px}
.np-casetip{margin-top:14px;background:#F3EEE5;border-left:4px solid #C9A25E;border-radius:0 12px 12px 0;padding:11px 16px;font-size:12.5px;line-height:1.7;color:#5E5344}
.np-casetip b{color:#8F5C2B}

/* 配色与文字层级 */
.np-swatches{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}
.np-sw{border-radius:16px;background:#fff;border:1px solid #EDE6DA;padding:8px 8px 12px}
.np-sw i{display:block;height:96px;border-radius:11px;border:1px solid rgba(29,26,21,.06)}
.np-sw b{display:block;font-size:12.5px;font-weight:800;color:#1B1713;margin:9px 4px 0}
.np-sw span{display:block;font-size:10.5px;color:#8A7E6C;margin:2px 4px 0;letter-spacing:.02em}
.np-minih{font-size:12px;font-weight:800;letter-spacing:.12em;color:#A8763A;margin-bottom:12px}
.np-twocol{display:grid;grid-template-columns:1fr 1fr;gap:22px;margin-top:24px}
.np-type-row{display:flex;align-items:baseline;justify-content:space-between;gap:10px;padding:9px 0;border-bottom:1px solid #ECE5D9}
.np-type-row:last-child{border-bottom:none}
.np-type-row em{font-size:10.5px;color:#8A7E6C;letter-spacing:.02em;white-space:nowrap}
.np-bars{display:flex;flex-direction:column;gap:14px}
.np-bar-row span{display:flex;justify-content:space-between;font-size:11.5px;font-weight:700;color:#4E463B;margin-bottom:6px}
.np-bar-row span i{font-weight:700;color:#8A7E6C}
.np-bar-row u{display:block;height:10px;border-radius:999px;background:#EEE7DA;overflow:hidden;text-decoration:none}
.np-bar-row u i{display:block;height:100%;border-radius:999px;background:linear-gradient(90deg,#DDB358,#9A6429)}

/* 版式模板 / 清单 / 边界 */
.np-wire{margin-top:4px}
.np-wire svg{width:100%;height:auto}
.np-grid4{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:18px}
.np-g4{background:#fff;border:1px solid #EDE6DA;border-radius:14px;padding:14px 16px}
.np-g4 b{display:block;font-size:12.5px;font-weight:800;color:#1B1713}
.np-g4 span{display:block;font-size:11.5px;line-height:1.65;color:#6B6053;margin-top:4px}
.np-checks{display:grid;grid-template-columns:1fr 1fr;gap:10px 16px}
.np-check{display:flex;gap:10px;align-items:flex-start;background:#fff;border:1px solid #EDE6DA;border-radius:12px;padding:11px 14px}
.np-check i{width:19px;height:19px;border-radius:6px;background:linear-gradient(135deg,#DDB358,#9A6429);color:#fff;font-size:11px;font-weight:800;display:flex;align-items:center;justify-content:center;flex:none;margin-top:1px}
.np-check span{font-size:12.5px;line-height:1.6;color:#3B342B}
.np-bound{border-radius:18px;padding:20px 22px;background:#fff;border:1px solid #EDE6DA}
.np-bound h4{font-size:13px;font-weight:800;letter-spacing:.08em;margin-bottom:10px}
.np-bound.ok h4{color:#3E7A54}
.np-bound.no h4{color:#A94C3B}
.np-bound li{display:flex;gap:8px;font-size:12.5px;line-height:1.7;color:#3B342B;margin-bottom:6px}
.np-bound li::before{content:"";width:5px;height:5px;border-radius:50%;background:#C9A25E;flex:none;margin-top:8px}
.np-ext3{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin-top:10px}
.np-ext{background:#fff;border:1px solid #EDE6DA;border-radius:16px;padding:16px 16px 14px}
.np-ext b{display:block;font-size:12.5px;font-weight:800;color:#1B1713}
.np-ext span{display:block;font-size:11.5px;line-height:1.65;color:#6B6053;margin-top:6px}

/* 文章主题补充 */
.np-cards3{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}
.np-card3{background:#fff;border:1px solid #EDE6DA;border-radius:16px;padding:16px 16px 14px}
.np-card3 b{display:block;font-size:12.5px;font-weight:800;color:#1B1713}
.np-card3 span{display:block;font-size:11.5px;line-height:1.65;color:#6B6053;margin-top:6px}
.np-card3 em{display:inline-flex;width:26px;height:26px;border-radius:8px;background:linear-gradient(135deg,#DDB358,#9A6429);color:#fff;font-size:11px;font-weight:800;align-items:center;justify-content:center;margin-bottom:8px}
.np-compare{display:flex;flex-direction:column;gap:10px}
.np-cmp{display:grid;grid-template-columns:44px 1fr 1fr;gap:12px;align-items:stretch;background:#fff;border:1px solid #EDE6DA;border-radius:14px;overflow:hidden;padding:0}
.np-cmp b{display:flex;align-items:center;justify-content:center;font-size:11px;font-weight:800;color:#A8763A;background:#F5EFE4}
.np-cmp .no{padding:12px 14px;font-size:12.5px;color:#8B5A4C;background:#FBF3EF;line-height:1.6}
.np-cmp .yes{padding:12px 14px;font-size:12.5px;color:#335B43;background:#F1F6F2;line-height:1.6;border-left:1px solid #E3EDE6}
.np-cmp-head{display:grid;grid-template-columns:44px 1fr 1fr;gap:12px;font-size:10.5px;font-weight:800;letter-spacing:.14em;color:#A8763A;padding:0 0 2px}
.np-cmp-head span:first-child{text-align:center}
.np-cmp-head span:nth-child(2){padding-left:14px}
.np-cmp-head span:nth-child(3){padding-left:14px}
.np-srccard{background:#fff;border:1px solid #EDE6DA;border-radius:18px;padding:18px 22px;margin-top:18px}
.np-srccard>div{display:grid;grid-template-columns:86px minmax(0,1fr);gap:14px;padding:9px 0;border-bottom:1px solid #F0EAE0;font-size:12px;align-items:baseline}
.np-srccard>div:last-child{border-bottom:none}
.np-srccard span{color:#8A7E6C}
.np-srccard b{font-weight:700;color:#2A241D;word-break:break-all;line-height:1.6}
.np-funnel{margin:6px 0 4px}
.np-funnel svg{width:100%;height:auto}
`;

/* ── 六个案例海报（内容 + SVG 画面） ── */
const V5_POSTER_CASES = [
  {
    no: '01', name: '手环', en: 'SMART BAND', title: '留白，让轻盈被看见', tone: '暖白棚拍 · 大留白',
    tags: ['棚拍', '暖白底', '大留白', '弧形构图'],
    tip: '留白给到 40% 以上，产品只占右侧三分之一，轻盈感自然出现。',
    rows: [
      ['版式', '左文右图：文案占左侧 1/3，右侧产品四周留白 ≥ 40%'],
      ['构图', '表盘落在右三分之一线，表带绕出弧线带出动势'],
      ['光影', '右上 45° 柔光 + 桌面漫反射，阴影短而软'],
      ['配色', '暖白底 + 砂金表带 + 墨棕文字，低饱和同色系'],
      ['文字层级', '主标两行 46px → 卖点 15px → 价格 30px，三级封顶'],
      ['复用方法', '小体积、卖点是「轻」的穿戴品类可直接套用']
    ],
    art: function (p) {
      return '<defs>'
        + '<linearGradient id="' + p + 'bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#F6EFE4"/><stop offset="1" stop-color="#E1D1BA"/></linearGradient>'
        + '<radialGradient id="' + p + 'hl" cx=".78" cy=".26" r=".58"><stop offset="0" stop-color="#FFF9EC" stop-opacity=".95"/><stop offset="1" stop-color="#FFF9EC" stop-opacity="0"/></radialGradient>'
        + '<linearGradient id="' + p + 'band" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#E0BC82"/><stop offset=".55" stop-color="#B58A52"/><stop offset="1" stop-color="#8A6237"/></linearGradient>'
        + '<linearGradient id="' + p + 'scr" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#2B251E"/><stop offset="1" stop-color="#0D0B09"/></linearGradient>'
        + '<linearGradient id="' + p + 'fl" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#D5C2A7"/><stop offset="1" stop-color="#C3AF90"/></linearGradient>'
        + '</defs>'
        + '<rect width="680" height="430" fill="url(#' + p + 'bg)"/>'
        + '<rect width="680" height="430" fill="url(#' + p + 'hl)"/>'
        + '<rect y="322" width="680" height="108" fill="url(#' + p + 'fl)" opacity=".62"/>'
        + '<ellipse cx="498" cy="334" rx="118" ry="13" fill="#6B5535" opacity=".18"/>'
        + '<ellipse cx="488" cy="226" rx="92" ry="138" fill="none" stroke="url(#' + p + 'band)" stroke-width="34"/>'
        + '<path d="M 426 122 C 452 92 496 82 530 96" fill="none" stroke="#FFF3DC" stroke-opacity=".55" stroke-width="5" stroke-linecap="round"/>'
        + '<rect x="400" y="152" width="114" height="140" rx="44" fill="url(#' + p + 'scr)"/>'
        + '<rect x="408" y="160" width="98" height="124" rx="38" fill="#15120E" stroke="#6B5A44" stroke-width="2"/>'
        + '<text x="457" y="210" text-anchor="middle" font-size="31" font-weight="700" fill="#F3E4C8" font-family="Arial,Helvetica,sans-serif">08:24</text>'
        + '<text x="457" y="238" text-anchor="middle" font-size="10.5" fill="#B99A6A" letter-spacing="1.5" font-family="Arial,Helvetica,sans-serif">12,480 STEPS</text>'
        + '<path d="M 428 254 h 58" stroke="#B99A6A" stroke-width="3" stroke-linecap="round" opacity=".6"/>'
        + '<rect x="400" y="152" width="114" height="140" rx="44" fill="none" stroke="#F0E2C8" stroke-opacity=".6" stroke-width="2"/>'
        + '<text x="52" y="76" font-size="11.5" font-weight="700" letter-spacing="3.5" fill="#9A6B33" font-family="Arial,Helvetica,sans-serif">LUMEN BAND  /  轻量系列</text>'
        + '<text x="52" y="146" font-size="46" font-weight="800" fill="#221C15">轻一点，</text>'
        + '<text x="52" y="200" font-size="46" font-weight="800" fill="#9B6A38">自在一点。</text>'
        + '<path d="M 52 228 h 46" stroke="#B8874E" stroke-width="4" stroke-linecap="round"/>'
        + '<text x="52" y="266" font-size="14.5" fill="#5F5343">14g 无感机身 · 全天续航 · 5ATM 防水</text>'
        + '<text x="52" y="334" font-size="30" font-weight="800" fill="#221C15" font-family="Arial,Helvetica,sans-serif">¥ 399 <tspan font-size="14" font-weight="600" fill="#7D7263">起</tspan></text>'
        + '<text x="628" y="398" text-anchor="end" font-size="10.5" fill="#A1907A">棚拍 · 暖白底</text>';
    }
  },
  {
    no: '02', name: '手机', en: 'SMARTPHONE', title: '金属轮廓，一眼即识', tone: '暗场斜光 · 金属高光',
    tags: ['暗场', '斜光', '金属轮廓', '背屏'],
    tip: '把环境压到最暗，只留一道斜光扫过中框，金属感来自明暗交界。',
    rows: [
      ['版式', '左文右图；暗背景把右侧产品单独托出，边缘无杂物'],
      ['构图', '机身垂直居中偏右，微仰角让中框线条更挺拔'],
      ['光影', '左上方一束斜光扫过中框，背板留一道窄高光'],
      ['配色', '墨棕暗底 + 香槟金中框 + 暖白文字，对比强烈'],
      ['文字层级', '主标两行 → 金色第二行强调 → 价格与参数压底'],
      ['复用方法', '需要强调「质感、金属、旗舰感」的 3C 品类']
    ],
    art: function (p) {
      return '<defs>'
        + '<linearGradient id="' + p + 'bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#1D1814"/><stop offset="1" stop-color="#32271C"/></linearGradient>'
        + '<linearGradient id="' + p + 'gl" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#D9B478" stop-opacity="0"/><stop offset=".5" stop-color="#F0CF96" stop-opacity=".34"/><stop offset="1" stop-color="#D9B478" stop-opacity="0"/></linearGradient>'
        + '<linearGradient id="' + p + 'fr" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#E9D5B0"/><stop offset=".35" stop-color="#8A775D"/><stop offset=".7" stop-color="#D2B88F"/><stop offset="1" stop-color="#6E5C45"/></linearGradient>'
        + '<linearGradient id="' + p + 'bk" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#3A2F24"/><stop offset=".55" stop-color="#1E1812"/><stop offset="1" stop-color="#0F0C09"/></linearGradient>'
        + '<linearGradient id="' + p + 'rf" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#D9BE8F" stop-opacity=".26"/><stop offset="1" stop-color="#D9BE8F" stop-opacity="0"/></linearGradient>'
        + '</defs>'
        + '<rect width="680" height="430" fill="url(#' + p + 'bg)"/>'
        + '<polygon points="350,0 680,0 680,430 468,430" fill="url(#' + p + 'gl)"/>'
        + '<ellipse cx="502" cy="384" rx="104" ry="12" fill="#000" opacity=".5"/>'
        + '<rect x="420" y="54" width="164" height="312" rx="32" fill="url(#' + p + 'fr)"/>'
        + '<rect x="427" y="61" width="150" height="298" rx="26" fill="url(#' + p + 'bk)"/>'
        + '<path d="M 433 84 L 433 336" stroke="#F4E4C4" stroke-opacity=".3" stroke-width="3" stroke-linecap="round"/>'
        + '<path d="M 566 84 L 566 336" stroke="#F0D9AF" stroke-opacity=".18" stroke-width="2" stroke-linecap="round"/>'
        + '<rect x="443" y="80" width="66" height="68" rx="20" fill="#16120E" stroke="#7A6547" stroke-width="2"/>'
        + '<circle cx="461" cy="99" r="10.5" fill="#0C0A08" stroke="#8C7654" stroke-width="2.5"/><circle cx="489" cy="99" r="10.5" fill="#0C0A08" stroke="#8C7654" stroke-width="2.5"/>'
        + '<circle cx="461" cy="128" r="10.5" fill="#0C0A08" stroke="#8C7654" stroke-width="2.5"/><circle cx="490" cy="129" r="4.5" fill="#E8D3A6"/>'
        + '<text x="502" y="342" text-anchor="middle" font-size="9.5" font-weight="700" letter-spacing="4" fill="#C9AE84" font-family="Arial,Helvetica,sans-serif">AURA</text>'
        + '<rect x="420" y="376" width="164" height="30" rx="15" fill="url(#' + p + 'rf)"/>'
        + '<text x="52" y="76" font-size="11.5" font-weight="700" letter-spacing="3.5" fill="#D2AE74" font-family="Arial,Helvetica,sans-serif">AURA PHONE  /  年度旗舰</text>'
        + '<text x="52" y="148" font-size="46" font-weight="800" fill="#F6EBD6">金属轮廓，</text>'
        + '<text x="52" y="202" font-size="46" font-weight="800" fill="#D9B478">一眼即识。</text>'
        + '<path d="M 52 230 h 46" stroke="#C9A25E" stroke-width="4" stroke-linecap="round"/>'
        + '<text x="52" y="268" font-size="14.5" fill="#C9B99F">航空铝中框 · 双面玻璃 · 钛金配色</text>'
        + '<text x="52" y="336" font-size="30" font-weight="800" fill="#F6EBD6" font-family="Arial,Helvetica,sans-serif">¥ 4,999 <tspan font-size="14" font-weight="600" fill="#B7A489">起</tspan></text>'
        + '<text x="628" y="398" text-anchor="end" font-size="10.5" fill="#8F7B60">暗场 · 斜光</text>';
    }
  },
  {
    no: '03', name: '洗烘套装', en: 'LAUNDRY PAIR', title: '一洗一烘，自成风景', tone: '低饱和暖灰 · 体量落地',
    tags: ['暖灰底', '体量感', '落地阴影', '叠放构图'],
    tip: '先把体量画对：叠放、齐底、落地阴影，再让圆门成为唯一高光。',
    rows: [
      ['版式', '左文右图：产品以叠放双机占满右侧，体量一眼可见'],
      ['构图', '双机上下叠放、底边齐平，落地线压在画面下 1/5'],
      ['光影', '左侧大面积柔光，右侧留一道暗部压出体积'],
      ['配色', '低饱和暖灰墙地一体，金属圆门作唯一高光点'],
      ['文字层级', '主标两行 → 容量卖点一行 → 价格压底，克制不抢'],
      ['复用方法', '大家电、家居耐用品：先给体量，再谈功能']
    ],
    art: function (p) {
      return '<defs>'
        + '<linearGradient id="' + p + 'bg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#EFEAE0"/><stop offset=".82" stop-color="#DDD4C5"/><stop offset="1" stop-color="#CFC5B3"/></linearGradient>'
        + '<linearGradient id="' + p + 'm1" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#FBF8F2"/><stop offset=".55" stop-color="#E5DED2"/><stop offset="1" stop-color="#BFB5A4"/></linearGradient>'
        + '<linearGradient id="' + p + 'm2" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#F7F3EB"/><stop offset=".55" stop-color="#DDD5C7"/><stop offset="1" stop-color="#B3A896"/></linearGradient>'
        + '<radialGradient id="' + p + 'gl" cx=".5" cy=".45" r=".7"><stop offset="0" stop-color="#5F5648"/><stop offset=".7" stop-color="#241F19"/><stop offset="1" stop-color="#13100C"/></radialGradient>'
        + '<radialGradient id="' + p + 'sp" cx=".3" cy=".2" r=".9"><stop offset="0" stop-color="#FFFDF6" stop-opacity=".9"/><stop offset="1" stop-color="#FFFDF6" stop-opacity="0"/></radialGradient>'
        + '</defs>'
        + '<rect width="680" height="430" fill="url(#' + p + 'bg)"/>'
        + '<rect x="30" y="30" width="360" height="330" fill="url(#' + p + 'sp)"/>'
        + '<ellipse cx="516" cy="384" rx="142" ry="14" fill="#6B5D49" opacity=".26"/>'
        + '<rect x="412" y="86" width="208" height="138" rx="16" fill="url(#' + p + 'm1)"/>'
        + '<rect x="432" y="98" width="168" height="16" rx="8" fill="#00000014"/>'
        + '<circle cx="466" cy="106" r="3" fill="#8E8577"/><circle cx="478" cy="106" r="3" fill="#8E8577"/><circle cx="490" cy="106" r="3" fill="#C9A25E"/>'
        + '<circle cx="518" cy="170" r="42" fill="#221D17" stroke="#B9A88C" stroke-width="4"/>'
        + '<circle cx="518" cy="170" r="31" fill="url(#' + p + 'gl)"/>'
        + '<path d="M 500 158 A 24 24 0 0 1 532 152" fill="none" stroke="#FFF3DC" stroke-opacity=".55" stroke-width="4" stroke-linecap="round"/>'
        + '<rect x="412" y="230" width="208" height="146" rx="16" fill="url(#' + p + 'm2)"/>'
        + '<rect x="432" y="242" width="168" height="16" rx="8" fill="#00000014"/>'
        + '<circle cx="466" cy="250" r="3" fill="#8E8577"/><circle cx="478" cy="250" r="3" fill="#8E8577"/><circle cx="490" cy="250" r="3" fill="#C9A25E"/>'
        + '<circle cx="518" cy="308" r="48" fill="#221D17" stroke="#B9A88C" stroke-width="4.5"/>'
        + '<circle cx="518" cy="308" r="36" fill="url(#' + p + 'gl)"/>'
        + '<path d="M 497 294 A 28 28 0 0 1 535 286" fill="none" stroke="#FFF3DC" stroke-opacity=".55" stroke-width="4.5" stroke-linecap="round"/>'
        + '<path d="M 412 86 L 412 376" stroke="#FFFFFF" stroke-opacity=".5" stroke-width="2"/>'
        + '<text x="52" y="76" font-size="11.5" font-weight="700" letter-spacing="3.5" fill="#9A6B33" font-family="Arial,Helvetica,sans-serif">NORD LUXE  /  洗烘套装</text>'
        + '<text x="52" y="146" font-size="46" font-weight="800" fill="#221C15">一洗一烘，</text>'
        + '<text x="52" y="200" font-size="46" font-weight="800" fill="#9B6A38">自成风景。</text>'
        + '<path d="M 52 228 h 46" stroke="#B8874E" stroke-width="4" stroke-linecap="round"/>'
        + '<text x="52" y="266" font-size="14.5" fill="#5F5343">10kg + 10kg · 热泵柔烘 · 羊毛蓝标</text>'
        + '<text x="52" y="334" font-size="30" font-weight="800" fill="#221C15" font-family="Arial,Helvetica,sans-serif">¥ 6,999</text>'
        + '<text x="628" y="398" text-anchor="end" font-size="10.5" fill="#8F8270">低饱和暖灰 · 叠放</text>';
    }
  },
  {
    no: '04', name: '冰箱', en: 'REFRIGERATOR', title: '大容量，自有秩序', tone: '块面光影 · 镜面反射',
    tags: ['块面', '镜面反射', '嵌入式', '秩序感'],
    tip: '用一个大数字替你说容量，再用一条侧透视补出厚度。',
    rows: [
      ['版式', '左文右图；右侧整机占满高度，左侧用大字号数字压阵'],
      ['构图', '机身正面 + 右侧面微透视，给平面一个厚度'],
      ['光影', '顶部柔光沿门缝下行，地面留一层淡反射'],
      ['配色', '暖砂墙面 + 钛灰机身 + 古铜数字，冷静但有温度'],
      ['文字层级', '大数字 520L 作视觉锤 → 主标 → 卖点 → 价格'],
      ['复用方法', '大容量、嵌入式家电：用「数字 + 整机」说清卖点']
    ],
    art: function (p) {
      return '<defs>'
        + '<linearGradient id="' + p + 'bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#EBE5DA"/><stop offset="1" stop-color="#D2CABD"/></linearGradient>'
        + '<linearGradient id="' + p + 'm" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#F2EEE6"/><stop offset=".5" stop-color="#D5CEC1"/><stop offset="1" stop-color="#AFA695"/></linearGradient>'
        + '<linearGradient id="' + p + 'sd" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#B9AF9D"/><stop offset="1" stop-color="#8F8674"/></linearGradient>'
        + '<linearGradient id="' + p + 'rf" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#8C8270" stop-opacity=".34"/><stop offset="1" stop-color="#8C8270" stop-opacity="0"/></linearGradient>'
        + '</defs>'
        + '<rect width="680" height="430" fill="url(#' + p + 'bg)"/>'
        + '<rect y="356" width="680" height="74" fill="#C6BCAA"/>'
        + '<ellipse cx="508" cy="368" rx="122" ry="12" fill="#5F5545" opacity=".26"/>'
        + '<polygon points="590,72 616,60 616,356 590,362" fill="url(#' + p + 'sd)"/>'
        + '<rect x="408" y="56" width="184" height="308" rx="18" fill="url(#' + p + 'm)"/>'
        + '<path d="M 418 193 L 582 193" stroke="#00000030" stroke-width="3"/>'
        + '<rect x="492" y="158" width="7" height="46" rx="3.5" fill="#7E7566"/><rect x="492" y="206" width="7" height="52" rx="3.5" fill="#7E7566"/>'
        + '<text x="500" y="340" text-anchor="middle" font-size="9.5" font-weight="700" letter-spacing="4" fill="#7E7566" font-family="Arial,Helvetica,sans-serif">HALO</text>'
        + '<rect x="408" y="366" width="200" height="56" fill="url(#' + p + 'rf)"/>'
        + '<text x="52" y="76" font-size="11.5" font-weight="700" letter-spacing="3.5" fill="#9A6B33" font-family="Arial,Helvetica,sans-serif">HALO FRIDGE  /  嵌入式</text>'
        + '<text x="52" y="158" font-size="72" font-weight="800" fill="#8F5C2B" font-family="Arial,Helvetica,sans-serif" letter-spacing="-2">520<tspan font-size="28" font-weight="800" fill="#221C15" letter-spacing="0">L</tspan></text>'
        + '<text x="52" y="230" font-size="42" font-weight="800" fill="#221C15">大容量，</text>'
        + '<text x="52" y="282" font-size="42" font-weight="800" fill="#9B6A38">自有秩序。</text>'
        + '<path d="M 52 308 h 46" stroke="#B8874E" stroke-width="4" stroke-linecap="round"/>'
        + '<text x="52" y="342" font-size="13.5" fill="#5F5343">双循环风冷 · 零度保鲜 · 超薄嵌入</text>'
        + '<text x="52" y="380" font-size="26" font-weight="800" fill="#221C15" font-family="Arial,Helvetica,sans-serif">¥ 8,499</text>'
        + '<text x="628" y="412" text-anchor="end" font-size="10.5" fill="#8F8270">暖砂 · 块面光影</text>';
    }
  },
  {
    no: '05', name: '平板', en: 'TABLET', title: '一块屏，一整套生态', tone: '多视角 · 配件同框',
    tags: ['多视角', '配件生态', '斜置构图', '暖米底'],
    tip: '主机横放、副机斜退、配件入镜，一块屏才能讲出一套生态。',
    rows: [
      ['版式', '左文右图；右侧主副两台设备斜向错位，配件补全生态'],
      ['构图', '横屏主机作视觉中心，竖屏副机退后作陪体'],
      ['光影', '左上柔光勾出屏幕边框，键盘下方压一道短阴影'],
      ['配色', '暖米底 + 深空灰边框 + 香槟金配件，柔和统一'],
      ['文字层级', '主标两行 → 场景卖点一行 → 价格收尾'],
      ['复用方法', '需要展示「一整套生态」的数码组合品类']
    ],
    art: function (p) {
      return '<defs>'
        + '<linearGradient id="' + p + 'bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#F3EEE5"/><stop offset="1" stop-color="#E1D8C8"/></linearGradient>'
        + '<linearGradient id="' + p + 'fr" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#5A5148"/><stop offset="1" stop-color="#221E19"/></linearGradient>'
        + '<linearGradient id="' + p + 'sc" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#2E2822"/><stop offset=".6" stop-color="#3D342B"/><stop offset="1" stop-color="#1B1713"/></linearGradient>'
        + '<linearGradient id="' + p + 'pen" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#E4C892"/><stop offset="1" stop-color="#A47A44"/></linearGradient>'
        + '</defs>'
        + '<rect width="680" height="430" fill="url(#' + p + 'bg)"/>'
        + '<ellipse cx="500" cy="392" rx="150" ry="13" fill="#6B5D49" opacity=".2"/>'
        + '<g transform="rotate(7 590 128)"><rect x="552" y="70" width="84" height="122" rx="12" fill="url(#' + p + 'fr)"/><rect x="558" y="76" width="72" height="110" rx="8" fill="url(#' + p + 'sc)"/><rect x="568" y="88" width="30" height="5" rx="2.5" fill="#D9B478" opacity=".7"/><rect x="568" y="100" width="50" height="4" rx="2" fill="#FFF" opacity=".28"/><rect x="568" y="110" width="42" height="4" rx="2" fill="#FFF" opacity=".18"/></g>'
        + '<rect x="332" y="148" width="290" height="198" rx="18" fill="url(#' + p + 'fr)"/>'
        + '<rect x="342" y="158" width="270" height="178" rx="9" fill="url(#' + p + 'sc)"/>'
        + '<polygon points="342,158 500,158 400,336 342,336" fill="#FFFFFF" opacity=".07"/>'
        + '<rect x="366" y="184" width="86" height="10" rx="5" fill="#D9B478" opacity=".85"/><rect x="366" y="204" width="148" height="7" rx="3.5" fill="#FFF" opacity=".3"/><rect x="366" y="220" width="120" height="7" rx="3.5" fill="#FFF" opacity=".2"/>'
        + '<rect x="366" y="252" width="66" height="56" rx="10" fill="#D9B478" opacity=".22"/><rect x="444" y="252" width="66" height="56" rx="10" fill="#FFF" opacity=".1"/><rect x="522" y="252" width="54" height="56" rx="10" fill="#FFF" opacity=".07"/>'
        + '<rect x="332" y="352" width="290" height="22" rx="9" fill="#D9D1C3"/><rect x="352" y="360" width="250" height="5" rx="2.5" fill="#B9AF9E"/>'
        + '<line x1="622" y1="312" x2="588" y2="396" stroke="url(#' + p + 'pen)" stroke-width="8" stroke-linecap="round"/>'
        + '<line x1="590" y1="392" x2="586" y2="402" stroke="#5A5148" stroke-width="6" stroke-linecap="round"/>'
        + '<text x="52" y="76" font-size="11.5" font-weight="700" letter-spacing="3.5" fill="#9A6B33" font-family="Arial,Helvetica,sans-serif">SLATE PAD  /  全能平板</text>'
        + '<text x="52" y="146" font-size="46" font-weight="800" fill="#221C15">一块屏，</text>'
        + '<text x="52" y="200" font-size="46" font-weight="800" fill="#9B6A38">一整套生态。</text>'
        + '<path d="M 52 228 h 46" stroke="#B8874E" stroke-width="4" stroke-linecap="round"/>'
        + '<text x="52" y="266" font-size="14.5" fill="#5F5343">多视角展示 · 手写笔 · 磁吸键盘</text>'
        + '<text x="52" y="334" font-size="30" font-weight="800" fill="#221C15" font-family="Arial,Helvetica,sans-serif">¥ 3,299 <tspan font-size="14" font-weight="600" fill="#7D7263">起</tspan></text>'
        + '<text x="628" y="414" text-anchor="end" font-size="10.5" fill="#8F8270">多视角 · 配件同框</text>';
    }
  },
  {
    no: '06', name: '耳机', en: 'EARBUDS', title: '微距之下，质感自明', tone: '暗场微距 · 悬浮阴影',
    tags: ['微距', '暗场', '材质高光', '悬浮阴影'],
    tip: '暗场 + 微距 + 一圈柔光，小产品的「贵」写在材质高光里。',
    rows: [
      ['版式', '左文右图；深色底上只留产品和一圈柔光，信息极简'],
      ['构图', '充电盒居中偏右，两只耳机悬浮在上方形成三角'],
      ['光影', '顶部轮廓光勾边，盒盖与耳机表面留珠光高光'],
      ['配色', '深棕暗场 + 陶瓷白产品 + 暖金轮廓光'],
      ['文字层级', '主标两行 → 功能卖点 → 价格，白色只给最重要的字'],
      ['复用方法', '小巧高单价数码：用微距与材质赢下「贵得有理」']
    ],
    art: function (p) {
      return '<defs>'
        + '<radialGradient id="' + p + 'bg" cx=".72" cy=".46" r=".85"><stop offset="0" stop-color="#4A3B2C"/><stop offset=".55" stop-color="#2A2118"/><stop offset="1" stop-color="#15110D"/></radialGradient>'
        + '<radialGradient id="' + p + 'ha" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="#E2C58E" stop-opacity=".34"/><stop offset="1" stop-color="#E2C58E" stop-opacity="0"/></radialGradient>'
        + '<linearGradient id="' + p + 'ca" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#FBF7EF"/><stop offset=".55" stop-color="#E2D9C9"/><stop offset="1" stop-color="#A69A85"/></linearGradient>'
        + '<radialGradient id="' + p + 'hd" cx=".35" cy=".3" r=".8"><stop offset="0" stop-color="#FFFFFF"/><stop offset=".6" stop-color="#E9E0D0"/><stop offset="1" stop-color="#9C907B"/></radialGradient>'
        + '</defs>'
        + '<rect width="680" height="430" fill="url(#' + p + 'bg)"/>'
        + '<circle cx="520" cy="206" r="176" fill="url(#' + p + 'ha)"/>'
        + '<circle cx="520" cy="206" r="158" fill="none" stroke="#D9B478" stroke-opacity=".2" stroke-width="1.5"/>'
        + '<ellipse cx="520" cy="332" rx="112" ry="13" fill="#000" opacity=".5"/>'
        + '<g transform="rotate(-12 466 160)"><ellipse cx="466" cy="150" rx="27" ry="23" fill="url(#' + p + 'hd)"/><rect x="452" y="162" width="24" height="66" rx="12" fill="url(#' + p + 'ca)"/><ellipse cx="458" cy="142" rx="10" ry="7" fill="#FFF" opacity=".55"/></g>'
        + '<g transform="rotate(14 570 152)"><ellipse cx="570" cy="142" rx="27" ry="23" fill="url(#' + p + 'hd)"/><rect x="556" y="154" width="24" height="66" rx="12" fill="url(#' + p + 'ca)"/><ellipse cx="562" cy="134" rx="10" ry="7" fill="#FFF" opacity=".55"/></g>'
        + '<rect x="430" y="184" width="176" height="124" rx="46" fill="url(#' + p + 'ca)"/>'
        + '<path d="M 436 238 H 600" stroke="#8E816C" stroke-opacity=".55" stroke-width="2.5"/>'
        + '<circle cx="518" cy="244" r="3.5" fill="#D9B97F"/>'
        + '<path d="M 450 204 C 466 190 492 188 512 194" fill="none" stroke="#FFF" stroke-opacity=".6" stroke-width="4" stroke-linecap="round"/>'
        + '<text x="52" y="76" font-size="11.5" font-weight="700" letter-spacing="3.5" fill="#D2AE74" font-family="Arial,Helvetica,sans-serif">ECHO BUDS  /  主动降噪</text>'
        + '<text x="52" y="148" font-size="46" font-weight="800" fill="#F6EBD6">微距之下，</text>'
        + '<text x="52" y="202" font-size="46" font-weight="800" fill="#D9B478">质感自明。</text>'
        + '<path d="M 52 230 h 46" stroke="#C9A25E" stroke-width="4" stroke-linecap="round"/>'
        + '<text x="52" y="268" font-size="14.5" fill="#C9B99F">陶瓷白机身 · 32h 续航 · 空间音频</text>'
        + '<text x="52" y="336" font-size="30" font-weight="800" fill="#F6EBD6" font-family="Arial,Helvetica,sans-serif">¥ 899</text>'
        + '<text x="628" y="398" text-anchor="end" font-size="10.5" fill="#8F7B60">暗场 · 微距</text>';
    }
  }
];


/* ── 封面 / 封底 SVG ── */
function npCoverArtPoster() {
  let tiles = '';
  V5_POSTER_CASES.forEach(function (c, i) {
    const x = 32 + (i % 3) * 208, y = 30 + Math.floor(i / 3) * 160, w = 200, h = 148;
    tiles += '<svg x="' + x + '" y="' + y + '" width="' + w + '" height="' + h + '" viewBox="0 0 680 430" preserveAspectRatio="xMidYMid slice">' + c.art('cv' + i) + '</svg>'
      + '<rect x="' + x + '" y="' + y + '" width="' + w + '" height="' + h + '" rx="14" fill="none" stroke="#FFFFFF" stroke-opacity=".45" stroke-width="2"/>';
  });
  return '<svg viewBox="0 0 680 336" xmlns="http://www.w3.org/2000/svg">'
    + '<rect x="0" y="0" width="680" height="336" rx="26" fill="#EFE8DC"/>'
    + '<circle cx="602" cy="36" r="120" fill="#E6D6BC" opacity=".6"/>'
    + tiles
    + '</svg>';
}
function npCoverArtArticle() {
  return '<svg viewBox="0 0 680 336" xmlns="http://www.w3.org/2000/svg">'
    + '<defs><linearGradient id="acg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#DDB358"/><stop offset="1" stop-color="#8F5C2B"/></linearGradient></defs>'
    + '<rect x="0" y="0" width="680" height="336" rx="26" fill="#EFE8DC"/>'
    + '<circle cx="590" cy="58" r="130" fill="#E4D3B8" opacity=".65"/>'
    + '<rect x="58" y="86" width="212" height="170" rx="18" fill="#FFFFFF" stroke="#E5DCCB" stroke-width="2"/>'
    + '<rect x="82" y="112" width="56" height="8" rx="4" fill="#C9A25E"/>'
    + '<rect x="82" y="134" width="150" height="11" rx="5.5" fill="#2A241D" opacity=".82"/>'
    + '<rect x="82" y="156" width="118" height="11" rx="5.5" fill="#2A241D" opacity=".5"/>'
    + '<rect x="82" y="184" width="164" height="7" rx="3.5" fill="#8A7E6C" opacity=".55"/><rect x="82" y="200" width="140" height="7" rx="3.5" fill="#8A7E6C" opacity=".4"/><rect x="82" y="216" width="104" height="7" rx="3.5" fill="#8A7E6C" opacity=".3"/>'
    + '<rect x="200" y="120" width="212" height="170" rx="18" fill="#FFFFFF" stroke="#E5DCCB" stroke-width="2"/>'
    + '<rect x="224" y="146" width="56" height="8" rx="4" fill="#C9A25E"/>'
    + '<rect x="224" y="168" width="150" height="11" rx="5.5" fill="#2A241D" opacity=".82"/>'
    + '<rect x="224" y="190" width="126" height="11" rx="5.5" fill="#2A241D" opacity=".5"/>'
    + '<circle cx="404" cy="252" r="20" fill="url(#acg)"/><path d="M 396 252 l 6 6 l 10 -12" fill="none" stroke="#FFF" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>'
    + '<rect x="352" y="56" width="212" height="150" rx="18" fill="#FFFFFF" stroke="#E5DCCB" stroke-width="2"/>'
    + '<rect x="376" y="82" width="56" height="8" rx="4" fill="#C9A25E"/>'
    + '<rect x="376" y="104" width="150" height="11" rx="5.5" fill="#2A241D" opacity=".82"/>'
    + '<rect x="376" y="126" width="112" height="11" rx="5.5" fill="#2A241D" opacity=".5"/>'
    + '<rect x="376" y="154" width="164" height="7" rx="3.5" fill="#8A7E6C" opacity=".5"/><rect x="376" y="170" width="132" height="7" rx="3.5" fill="#8A7E6C" opacity=".35"/>'
    + '<path d="M 462 206 C 470 232 470 240 462 270" fill="none" stroke="#C9A25E" stroke-width="3" stroke-dasharray="2 7" stroke-linecap="round"/>'
    + '<circle cx="462" cy="276" r="5" fill="#C9A25E"/>'
    + '</svg>';
}

function npHead(kicker, title, sub) {
  return '<div class="np-head"><div class="np-kicker">' + esc(kicker) + '</div><h2 class="np-h2">' + esc(title) + '</h2>'
    + (sub ? '<p class="np-subt">' + esc(sub) + '</p>' : '') + '</div><div class="np-rule"></div>';
}

/* ═══════════════════════════════════════════════════════════════
   海报主题：16 页图文知识笔记（小红书图文笔记默认交付）
   ═══════════════════════════════════════════════════════════════ */
function v5PosterNote(info, meta, instruction, now) {
  const cases = V5_POSTER_CASES;
  const n = 16;
  const title = '从参考到首稿：6 张产品海报的视觉拆解';
  const subtitle = '版式 · 构图 · 光影 · 配色 · 文字层级 · 复用方法';
  const core = [
    { t: '真正的沉淀对象是规则，并非单张图', d: '原帖的路径是「收集参考海报 → 逐张拆解风格 → 沉淀为可复用规范 → 新稿从规则出发」。' },
    { t: '模板只负责调用，效果来自背后的规范与资料', d: '原帖公开的调用模板只有一句：「基于（你所分析的风格）规范，生成一张（产品名）海报。」真正决定效果的，是已经整理好的风格规范与产品资料。' },
    { t: '六张海报共用一套视觉语法', d: '左文右图、产品为视觉中心；用光晕、斜光与镜面反射塑造光影；以低饱和底与暖金 / 古铜文字拉开层级。' },
    { t: '不同品类会改变这套语法的参数', d: '手环靠留白营造轻盈感，手机强调金属轮廓与背屏，洗烘和冰箱强调体量与落地感，平板用多视角与配件展示生态，耳机用微距材质与悬浮阴影。' },
    { t: '原帖是方法分享，并非产品发布', d: '配图为辅助理解的效果样稿，型号、价格和参数仅用于解释视觉方法；笔记中已区分原文事实、读图分析与延伸建议。' }
  ];
  const toc = ['封面', '导读 · 一分钟看懂', '核心分析', '方法论 · 四步路径', '六张海报的共性',
    '案例 01 · 手环', '案例 02 · 手机', '案例 03 · 洗烘套装', '案例 04 · 冰箱', '案例 05 · 平板', '案例 06 · 耳机',
    '配色与文字层级', '版式模板 · 三栏骨架', '出稿前 12 项检查', '适用边界与延伸', '封底 · 来源与说明'];
  const pages = [];

  /* P1 封面 */
  pages.push({
    cls: 'np-cover-page',
    html: '<div class="np-cover">'
      + '<div class="np-cover-top"><span>归墟 · 图文知识笔记</span><span class="np-no">NO. 01 / 2026</span></div>'
      + '<div class="np-cover-body"><div class="np-kicker">来源 · 小红书 · xiaohongshu.com</div>'
      + '<h1>从参考到首稿：<br>6 张产品海报的<br><em>视觉拆解</em></h1>'
      + '<p class="np-cover-sub">' + esc(subtitle) + '</p></div>'
      + '<div class="np-cover-art">' + npCoverArtPoster() + '</div>'
      + '<div class="np-cover-bot"><span>你的指令：' + esc(instruction || '分析后生成知识笔记，图文详细说明。') + '</span><b>共 ' + n + ' 页</b></div>'
      + '</div>'
  });

  /* P2 导读 */
  pages.push({
    html: npHead('READING GUIDE', '一分钟看懂这篇笔记')
      + '<p class="np-lead">这篇笔记把一条小红书帖子拆成「核心分析 → 逐张拆解 → 方法复用」三层：先用 5 条结论回答它到底在讲什么，再用 6 张海报逐页示范版式与光影，最后沉淀成可以直接照着用的配色、模板与出稿清单。</p>'
      + '<div class="np-stats"><div class="np-stat"><b>16<i>页</i></b><span>图文知识笔记</span></div><div class="np-stat"><b>6<i>张</i></b><span>案例海报逐页拆解</span></div><div class="np-stat"><b>5<i>条</i></b><span>核心分析结论</span></div></div>'
      + '<div class="np-quotecard"><div class="np-quotecard-k">你的指令</div><div class="np-quotecard-t">“' + esc(instruction || '分析后生成知识笔记，图文详细说明。') + '”</div></div>'
      + '<div class="np-pathtitle">阅读路径</div>'
      + '<div class="np-path">'
      + '<div class="np-pathrow"><b>01</b><div><strong>核心分析 · P3</strong><span>先看 5 条结论，判断这篇值不值得细读</span></div></div>'
      + '<div class="np-pathrow"><b>02</b><div><strong>共性总览 · P5</strong><span>六张海报共用的一套视觉语法</span></div></div>'
      + '<div class="np-pathrow"><b>03</b><div><strong>逐张拆解 · P6–P11</strong><span>版式 / 构图 / 光影 / 配色 / 文字层级 / 复用方法</span></div></div>'
      + '<div class="np-pathrow"><b>04</b><div><strong>方法复用 · P12–P15</strong><span>配色与文字层级、版式模板、出稿检查清单与适用边界</span></div></div>'
      + '</div>'
  });

  /* P3 核心分析 */
  pages.push({
    html: npHead('KEY FINDINGS', '核心分析', '5 条结论来自原帖正文、配图与评论区的交叉核对。')
      + '<ol class="np-corenums">' + core.map(function (c, i) {
        return '<li><b>' + String(i + 1).padStart(2, '0') + '</b><div><strong>' + esc(c.t) + '</strong><p>' + esc(c.d) + '</p></div></li>';
      }).join('') + '</ol>'
      + '<div class="np-note"><b>一句话记住：</b>原帖真正值钱的不是「那六张图」，而是把参考拆成规则、再让规则生成新图的那套流程。</div>'
  });

  /* P4 方法论 */
  pages.push({
    html: npHead('METHOD', '从参考到首稿：四步路径')
      + '<div class="np-steps4">'
      + '<div class="np-step4"><b>STEP 01</b><strong>收集参考海报</strong><span>同一品类挑 6–10 张，统一审美口径，只留真正想学的。</span></div>'
      + '<div class="np-step4"><b>STEP 02</b><strong>逐张拆解风格</strong><span>按版式、构图、光影、配色、文字层级五个维度逐张记录。</span></div>'
      + '<div class="np-step4"><b>STEP 03</b><strong>沉淀为规则库</strong><span>把共性写成可执行的参数与检查项，不走「凭感觉」。</span></div>'
      + '<div class="np-step4"><b>STEP 04</b><strong>新品调用出首稿</strong><span>调用规则生成首稿，再由人工审核微调，而不是从零开始。</span></div>'
      + '</div>'
      + '<div class="np-template"><div class="np-tpl-k">一句调用模板</div><div class="np-tpl-t">“基于（你所分析的风格）规范，生成一张（产品名）海报。”</div><div class="np-tpl-d">模板本身不产生风格。先有规范，模板才有效。</div></div>'
      + '<div class="np-note"><b>判断标准：</b>换一个产品名，作品仍然成立 —— 说明沉淀下来的是可迁移的规则，而不是某一张图。</div>'
  });

  /* P5 共性 */
  pages.push({
    html: npHead('COMMON GRAMMAR', '六张海报的共性：一套视觉语法')
      + '<div class="np-minigrid">' + cases.map(function (c, i) {
        return '<div class="np-minicase"><div class="np-mini"><svg viewBox="0 0 680 430" xmlns="http://www.w3.org/2000/svg">' + c.art('m' + i) + '</svg></div><span><i>' + c.no + '</i>' + esc(c.name) + ' · ' + esc(c.tone.split(' · ')[0]) + '</span></div>';
      }).join('') + '</div>'
      + '<div class="np-rule" style="margin:20px 0 14px"></div>'
      + '<ul class="np-bullets">'
      + '<li><b>左文右图</b><span>文案固定在左侧三分之一，产品占右侧三分之二，阅读顺序一眼可辨。</span></li>'
      + '<li><b>低饱和底</b><span>底色都在暖白、暖灰与深棕之间，饱和度克制，让产品成为唯一亮色。</span></li>'
      + '<li><b>暖金与古铜</b><span>高光与重点文字统一使用暖金 / 古铜，暗场品类用金属反光提亮。</span></li>'
      + '<li><b>单一主光</b><span>每张只有一个主光方向，阴影短而软，与光源同向落地。</span></li>'
      + '<li><b>留白分级</b><span>主标题、卖点、价格之间保留固定间距，小体积品类留白更多。</span></li>'
      + '</ul>'
      + '<div class="np-note"><b>读图提示：</b>先把六张并排看，抽出共性；再进入 P6–P11 逐张拆解，最后用 P12–P15 的参数与清单出稿。</div>'
  });

  /* P6–P11 案例页 */
  cases.forEach(function (c) {
    pages.push({
      html: '<div class="np-casehead"><span class="np-caseno">' + c.no + '</span><div><div class="np-kicker">CASE STUDY · ' + esc(c.en) + '</div><h2 class="np-h2">' + esc(c.title) + '</h2></div></div>'
        + '<div class="np-poster"><svg viewBox="0 0 680 430" xmlns="http://www.w3.org/2000/svg">' + c.art('p' + c.no) + '</svg></div>'
        + '<div class="np-caserows">' + c.rows.map(function (r) { return '<div class="np-cr"><b>' + esc(r[0]) + '</b><span>' + esc(r[1]) + '</span></div>'; }).join('') + '</div>'
        + '<div class="np-casetags">' + c.tags.map(function (t) { return '<span># ' + esc(t) + '</span>'; }).join('') + '</div>'
        + '<div class="np-casetip"><b>复用口诀：</b>' + esc(c.tip || '') + '</div>'
    });
  });

  /* P12 配色与文字层级 */
  pages.push({
    html: npHead('COLOR & TYPE', '配色与文字层级', '把「好看」翻译成可以照着填的参数。')
      + '<div class="np-swatches">'
      + '<div class="np-sw"><i style="background:#F3ECE1"></i><b>暖白底</b><span>#F3ECE1 · 环境与留白</span></div>'
      + '<div class="np-sw"><i style="background:#D2B07A"></i><b>砂金</b><span>#D2B07A · 高光与小标题</span></div>'
      + '<div class="np-sw"><i style="background:#9B6A38"></i><b>古铜</b><span>#9B6A38 · 第二行强调</span></div>'
      + '<div class="np-sw"><i style="background:#241B14"></i><b>墨棕</b><span>#241B14 · 主文字与暗场底</span></div>'
      + '</div>'
      + '<div class="np-twocol">'
      + '<div><div class="np-minih">文字层级（按 1:2.4 缩放）</div>'
      + '<div class="np-type-row"><span style="font-size:29px;font-weight:800;line-height:1.2">主标题</span><em>44–52 px · 两行内</em></div>'
      + '<div class="np-type-row"><span style="font-size:21px;font-weight:800;line-height:1.3">副标题 / 场景词</span><em>20–24 px</em></div>'
      + '<div class="np-type-row"><span style="font-size:18px;font-weight:800;line-height:1.6">¥ 4,999</span><em>价格 26–30 px</em></div>'
      + '<div class="np-type-row"><span style="font-size:12.5px;color:#5F5343">卖点说明：航空铝中框 · 双面玻璃</span><em>13–15 px</em></div>'
      + '<div class="np-type-row"><span style="font-size:10.5px;color:#8A7E6C">脚注与免责声明</span><em>10–11 px</em></div>'
      + '</div>'
      + '<div><div class="np-minih">画面占比</div><div class="np-bars">'
      + '<div class="np-bar-row"><span>留白<i>55%</i></span><u><i style="width:55%"></i></u></div>'
      + '<div class="np-bar-row"><span>产品主体<i>25%</i></span><u><i style="width:25%"></i></u></div>'
      + '<div class="np-bar-row"><span>文案<i>15%</i></span><u><i style="width:15%"></i></u></div>'
      + '<div class="np-bar-row"><span>点缀与道具<i>5%</i></span><u><i style="width:5%"></i></u></div>'
      + '</div></div>'
      + '</div>'
      + '<div class="np-note"><b>配色原则：</b>底色低饱和、文字用暖金 / 古铜 / 墨棕；高光只留给产品，一屏文字不超过 3 个层级。</div>'
  });

  /* P13 版式模板 */
  pages.push({
    html: npHead('TEMPLATE', '版式模板：三栏骨架', '把左侧文案、右侧产品、四周留白固定成可复用的格子。')
      + '<div class="np-wire"><svg viewBox="0 0 680 400" xmlns="http://www.w3.org/2000/svg">'
      + '<rect x="6" y="6" width="668" height="388" rx="18" fill="#FFFFFF" stroke="#E2D8C6" stroke-width="2"/>'
      + '<rect x="34" y="42" width="204" height="316" rx="12" fill="#F7F1E6" stroke="#C9A25E" stroke-width="2" stroke-dasharray="6 6"/>'
      + '<rect x="52" y="64" width="70" height="7" rx="3.5" fill="#C9A25E"/>'
      + '<rect x="52" y="90" width="150" height="18" rx="5" fill="#2A241D" opacity=".82"/><rect x="52" y="118" width="112" height="18" rx="5" fill="#9B6A38" opacity=".85"/>'
      + '<rect x="52" y="158" width="152" height="7" rx="3.5" fill="#8A7E6C" opacity=".5"/><rect x="52" y="174" width="126" height="7" rx="3.5" fill="#8A7E6C" opacity=".38"/>'
      + '<rect x="52" y="276" width="92" height="24" rx="6" fill="#2A241D" opacity=".82"/>'
      + '<text x="116" y="390" text-anchor="middle" font-size="0" fill="#000"> </text>'
      + '<text x="34" y="26" font-size="10.5" font-weight="700" fill="#A8763A">文案栏 32%</text>'
      + '<text x="470" y="26" font-size="10.5" font-weight="700" fill="#A8763A">产品区 58%</text>'
      + '<ellipse cx="470" cy="300" rx="128" ry="20" fill="#C9A25E" opacity=".16"/>'
      + '<ellipse cx="470" cy="308" rx="84" ry="11" fill="#7A6547" opacity=".22"/>'
      + '<rect x="382" y="86" width="176" height="204" rx="30" fill="#F1E8D8" stroke="#C9A25E" stroke-width="2.5"/>'
      + '<circle cx="470" cy="170" r="40" fill="#DDB358" opacity=".55"/><rect x="440" y="142" width="60" height="56" rx="14" fill="#9B6A38" opacity=".5"/>'
      + '<path d="M 600 44 H 622 M 611 33 V 55" stroke="#C9A25E" stroke-width="2"/><path d="M 60 380 H 36 M 48 369 V 391" stroke="#C9A25E" stroke-width="2"/>'
      + '<path d="M 34 64 H 270" stroke="#00000000"/><path d="M 270 198 H 360" stroke="#C9A25E" stroke-width="2" stroke-dasharray="3 6"/>'
      + '</svg></div>'
      + '<div class="np-grid4">'
      + '<div class="np-g4"><b>一屏只讲一个卖点</b><span>主标题两行以内，第二行用古铜或暖金强调核心利益。</span></div>'
      + '<div class="np-g4"><b>产品落在右三分之一</b><span>产品中心放在画面右侧 1/3 线上，视觉重心更稳。</span></div>'
      + '<div class="np-g4"><b>底部留白 ≥ 12%</b><span>价格与参数不要贴底，给画面留出「呼吸位」。</span></div>'
      + '<div class="np-g4"><b>信息距边留足</b><span>文案离左边缘 ≥ 48px，产品离右边缘 ≥ 40px。</span></div>'
      + '</div>'
  });

  /* P14 检查清单 */
  const checks = ['主标题不超过两行', '产品占画面 25–40%', '画面只有一个主光方向', '阴影与主光同向落地', '底色饱和度低于 25%',
    '文字层级不超过 3 级', '价格与参数只出现一次', '周边留白 ≥ 45%', '没有第二个视觉中心', '品类特征被强化（不看 LOGO 也认得出）',
    '画面边缘没有杂线杂物', '遮住品牌名仍能读懂卖点'];
  pages.push({
    html: npHead('CHECKLIST', '出稿前 12 项检查', '每一次出稿前逐项打勾，把审美变成可执行的流程。')
      + '<div class="np-checks">' + checks.map(function (t) { return '<div class="np-check"><i>✓</i><span>' + esc(t) + '</span></div>'; }).join('') + '</div>'
      + '<div class="np-note"><b>用法：</b>每次出稿前逐项核对；连续两项不过，回到「六张海报的共性」检查主光方向与留白比例。</div>'
  });

  /* P15 适用边界与延伸 */
  pages.push({
    html: npHead('SCOPE & NEXT', '适用边界与延伸')
      + '<div class="np-twocol" style="margin-top:0">'
      + '<div class="np-bound ok"><h4>适用</h4><ul><li>需要质感背书的耐用消费品</li><li>家居家电、3C 穿戴、数码配件</li><li>新品首发 / 系列主视觉首稿</li><li>需要统一视觉语言的品牌素材</li></ul></div>'
      + '<div class="np-bound no"><h4>慎用</h4><ul><li>信息密集的大促促销图</li><li>需要真人场景与生活叙事的品类</li><li>必须出现资质、参数表与法规信息的物料</li><li>完全依赖实拍、不接受 AI 辅助的生产流程</li></ul></div>'
      + '</div>'
      + '<div class="np-minih" style="margin-top:22px">可以继续延伸的三个方向</div>'
      + '<div class="np-ext3">'
      + '<div class="np-ext"><b>换品类，不改语法</b><span>保持左文右图、单一主光与留白分级，只替换产品与场景道具。</span></div>'
      + '<div class="np-ext"><b>换节庆，只换色温</b><span>底色随节庆调暖或调冷，金棕高光与文字层级保持不变。</span></div>'
      + '<div class="np-ext"><b>系列化，做同构多图</b><span>六张海报共用一套骨架与色板，形成可识别的系列感。</span></div>'
      + '</div>'
      + '<div class="np-note"><b>说明：</b>本页为延伸建议，并非原帖内容；型号、价格和参数仅用于解释视觉方法，不代表真实产品数据。</div>'
  });

  /* P16 封底 */
  pages.push({
    cls: 'np-back-page',
    html: '<div class="np-back">'
      + '<div class="np-back-top"><span>归墟 · 图文知识笔记</span><span>FIN</span></div>'
      + '<div class="np-back-mid"><h2>把参考，<br>沉淀成可复用的规则。</h2><p>— 笔记完 · 共 ' + n + ' 页 —</p></div>'
      + '<div class="np-src">'
      + '<div><span>来源</span><b>' + esc(info.url) + '</b></div>'
      + '<div><span>站点</span><b>' + esc(meta.site) + ' · ' + esc(info.host) + '</b></div>'
      + '<div><span>你的指令</span><b>' + esc(instruction || '（使用默认图文笔记模板）') + '</b></div>'
      + '<div><span>抓取与生成</span><b>' + esc(now) + ' · 示例解析（原型不联网）</b></div>'
      + '</div>'
      + '<div class="np-back-foot">本笔记由归墟在本地生成：正文、配图与评论均为内置示例解析结果，仅用于演示图文知识笔记的版式与交付文件；真实抓取、图片下载与 PDF 渲染属于后端任务。</div>'
      + '</div>'
  });

  return {
    kind: 'poster', title: title, subtitle: subtitle, pageCount: n, toc: toc, core: core,
    lead: '已完成。知识笔记共 ' + n + ' 页，内嵌原帖的封面和 6 张案例海报，并逐页分析版式、构图、光影、配色、文字层级与复用方法。',
    tags: ['外链剪藏', '小红书', '图文笔记', '海报拆解'],
    commentCount: 128, imageCount: 7,
    pages: pages, sourceAt: now
  };
}

/* ═══════════════════════════════════════════════════════════════
   文章主题：12 页图文知识笔记（其它网站 + 笔记指令）
   ═══════════════════════════════════════════════════════════════ */
function v5ArticleNote(info, meta, instruction, now) {
  const n = 12;
  const title = meta.title;
  const core = [
    { t: '收藏不等于知识', d: '能被再次找到、直接拿来用的资料才算知识；躺在收藏夹里的链接只会越积越多。' },
    { t: '先收拢，再整理', d: '资料进来时只做最轻的归类，不急着打满标签；等真正要用时再补结构，维护成本最低。' },
    { t: '一篇只讲一件事', d: '每条笔记聚焦一个主题，标题直接写结论，正文用小节与要点展开，方便日后检索与引用。' },
    { t: '出处比结论更重要', d: '保留原文链接、站点与抓取时间；结论会过时，出处能让你随时回到源头核对。' },
    { t: '流程比工具更重要', d: '「收进来 → 理清楚 → 用得上」三步足够简单，才能长期坚持；工具只是载体。' }
  ];
  const toc = ['封面', '导读 · 一分钟看懂', '核心分析', '关键概念图', '要点拆解 A · 先收拢再整理',
    '要点拆解 B · 一篇只讲一件事', '要点拆解 C · 出处比结论重要', '实操四步', '每周整理清单',
    '常见误区对照', '适用边界与延伸', '封底 · 来源与说明'];
  const pages = [];

  /* P1 封面 */
  pages.push({
    cls: 'np-cover-page',
    html: '<div class="np-cover">'
      + '<div class="np-cover-top"><span>归墟 · 图文知识笔记</span><span class="np-no">NO. 02 / 2026</span></div>'
      + '<div class="np-cover-body"><div class="np-kicker">来源 · ' + esc(meta.site) + ' · ' + esc(info.host) + '</div>'
      + '<h1>' + esc(title.slice(0, 22)) + '<br><em>图文知识笔记</em></h1>'
      + '<p class="np-cover-sub">核心观点 · 概念图 · 要点拆解 · 实操步骤 · 检查清单</p></div>'
      + '<div class="np-cover-art">' + npCoverArtArticle() + '</div>'
      + '<div class="np-cover-bot"><span>你的指令：' + esc(instruction || '分析后生成知识笔记，图文详细说明。') + '</span><b>共 ' + n + ' 页</b></div>'
      + '</div>'
  });

  /* P2 导读 */
  pages.push({
    html: npHead('READING GUIDE', '一分钟看懂这篇笔记')
      + '<div class="np-lead">这篇笔记把来自' + esc(meta.site) + '的原文内容整理成「核心分析 → 分点拆解 → 实操步骤 → 检查清单」四层，共 12 页：先给 5 条结论，再逐点展开，最后落到一张可以每周照做的清单上。</div>'
      + '<div class="np-stats"><div class="np-stat"><b>12<i>页</i></b><span>图文知识笔记</span></div><div class="np-stat"><b>5<i>条</i></b><span>核心观点</span></div><div class="np-stat"><b>4<i>步</i></b><span>可直接照做的流程</span></div></div>'
      + '<div class="np-quotecard"><div class="np-quotecard-k">你的指令</div><div class="np-quotecard-t">“' + esc(instruction || '分析后生成知识笔记，图文详细说明。') + '”</div></div>'
      + '<div class="np-pathtitle">阅读路径</div>'
      + '<div class="np-path">'
      + '<div class="np-pathrow"><b>01</b><div><strong>核心分析与概念图 · P3–P4</strong><span>先看 5 条结论，再用一张图串起整条逻辑</span></div></div>'
      + '<div class="np-pathrow"><b>02</b><div><strong>要点拆解 · P5–P7</strong><span>收拢与整理、单篇结构、出处核对</span></div></div>'
      + '<div class="np-pathrow"><b>03</b><div><strong>实操与清单 · P8–P10</strong><span>四步流程、每周整理清单、常见误区对照</span></div></div>'
      + '<div class="np-pathrow"><b>04</b><div><strong>边界与延伸 · P11</strong><span>适合谁用、哪些场景慎用、还能怎么扩展</span></div></div>'
      + '</div>'
  });

  /* P3 核心分析 */
  pages.push({
    html: npHead('KEY FINDINGS', '核心分析', '5 条结论来自原文正文的抽取、去噪与要点归纳。')
      + '<ol class="np-corenums">' + core.map(function (c, i) {
        return '<li><b>' + String(i + 1).padStart(2, '0') + '</b><div><strong>' + esc(c.t) + '</strong><p>' + esc(c.d) + '</p></div></li>';
      }).join('') + '</ol>'
      + '<div class="np-note"><b>一句话记住：</b>知识库的价值不在「存了多少」，而在「下一次要用时能不能立刻找到并拿来用」。</div>'
  });

  /* P4 关键概念图 */
  pages.push({
    html: npHead('CONCEPT MAP', '关键概念图：三步闭环')
      + '<div class="np-flow"><svg viewBox="0 0 680 320" xmlns="http://www.w3.org/2000/svg">'
      + '<defs><linearGradient id="f1g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#DDB358"/><stop offset="1" stop-color="#9A6429"/></linearGradient><marker id="f1a" markerWidth="10" markerHeight="10" refX="7" refY="5" orient="auto"><path d="M0 0 L10 5 L0 10 z" fill="#B98A4E"/></marker></defs>'
      + '<rect x="24" y="64" width="188" height="128" rx="20" fill="#FFFFFF" stroke="#E5DCCB" stroke-width="2"/>'
      + '<text x="118" y="112" text-anchor="middle" font-size="21" font-weight="800" fill="#1D1A15">收进来</text>'
      + '<text x="118" y="144" text-anchor="middle" font-size="12" fill="#7D7263">剪藏 / 导入 / 粘贴</text>'
      + '<text x="118" y="166" text-anchor="middle" font-size="11" fill="#A8763A">只做最轻的归类</text>'
      + '<rect x="246" y="64" width="188" height="128" rx="20" fill="#FFFFFF" stroke="#D9C3A0" stroke-width="2.5"/>'
      + '<text x="340" y="112" text-anchor="middle" font-size="21" font-weight="800" fill="#8F5C2B">理清楚</text>'
      + '<text x="340" y="144" text-anchor="middle" font-size="12" fill="#7D7263">每周固定整理一次</text>'
      + '<text x="340" y="166" text-anchor="middle" font-size="11" fill="#A8763A">补标签 / 拆结构</text>'
      + '<rect x="468" y="64" width="188" height="128" rx="20" fill="url(#f1g)"/>'
      + '<text x="562" y="112" text-anchor="middle" font-size="21" font-weight="800" fill="#FFFFFF">用得上</text>'
      + '<text x="562" y="144" text-anchor="middle" font-size="12" fill="#FBF1DE">写作 / 决策 / 复用</text>'
      + '<text x="562" y="166" text-anchor="middle" font-size="11" fill="#F3E0BE">写清适用场景与步骤</text>'
      + '<path d="M 216 128 H 238" stroke="#B98A4E" stroke-width="3" marker-end="url(#f1a)"/>'
      + '<path d="M 438 128 H 460" stroke="#B98A4E" stroke-width="3" marker-end="url(#f1a)"/>'
      + '<path d="M 562 200 C 562 268 118 284 118 250" fill="none" stroke="#C9A25E" stroke-width="2.5" stroke-dasharray="5 7" marker-end="url(#f1a)"/>'
      + '<rect x="262" y="268" width="158" height="30" rx="15" fill="#F3EEE5"/>'
      + '<text x="341" y="288" text-anchor="middle" font-size="11.5" font-weight="700" fill="#8F5C2B">用过的经验回到收藏池</text>'
      + '</svg></div>'
      + '<div class="np-cards3">'
      + '<div class="np-card3"><em>1</em><b>入口足够轻</b><span>看到值得留的内容，一步收进来，不打断阅读。</span></div>'
      + '<div class="np-card3"><em>2</em><b>整理有固定节奏</b><span>每周固定时间清理，而不是等收藏夹爆掉。</span></div>'
      + '<div class="np-card3"><em>3</em><b>复用才会增值</b><span>写过的、用过的资料回到库里，下一次更快。</span></div>'
      + '</div>'
      + '<div class="np-note"><b>读图：</b>三步不是一次性的流水线，而是闭环 —— 用过的经验回到收藏池，库才会越用越顺手。</div>'
  });

  /* P5 要点拆解 A */
  pages.push({
    html: npHead('POINT A', '先收拢，再整理', '资料进来时只做最轻的归类，维护成本最低。')
      + '<div class="np-cards3">'
      + '<div class="np-card3"><em>01</em><b>进来只做最轻归类</b><span>只区分「材料 / 灵感 / 待办」这类粗类，不急着打满标签。</span></div>'
      + '<div class="np-card3"><em>02</em><b>每周固定整理一次</b><span>合并重复、补上标签、写清适用场景，集中处理比随手改更省力。</span></div>'
      + '<div class="np-card3"><em>03</em><b>常用的升级为正式条目</b><span>确定会反复使用的资料，才升级成正式条目并写清使用步骤。</span></div>'
      + '</div>'
      + '<div class="np-funnel"><svg viewBox="0 0 680 190" xmlns="http://www.w3.org/2000/svg">'
      + '<defs><linearGradient id="fg1" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#E3C48C"/><stop offset="1" stop-color="#B98A4E"/></linearGradient></defs>'
      + '<text x="24" y="38" font-size="12.5" font-weight="800" fill="#3B342B">收进来 · 剪藏区</text>'
      + '<rect x="190" y="18" width="440" height="28" rx="9" fill="url(#fg1)" opacity=".85"/>'
      + '<text x="410" y="37" text-anchor="middle" font-size="11.5" font-weight="700" fill="#FFFFFF">所有读过的、想留的</text>'
      + '<text x="24" y="96" font-size="12.5" font-weight="800" fill="#3B342B">每周整理 · 待归类</text>'
      + '<rect x="190" y="76" width="290" height="28" rx="9" fill="#D2B07A"/>'
      + '<text x="335" y="95" text-anchor="middle" font-size="11.5" font-weight="700" fill="#FFFFFF">合并 · 补标签 · 写清场景</text>'
      + '<text x="24" y="154" font-size="12.5" font-weight="800" fill="#3B342B">正式条目 · 复用</text>'
      + '<rect x="190" y="134" width="150" height="28" rx="9" fill="#9B6A38"/>'
      + '<text x="265" y="153" text-anchor="middle" font-size="11.5" font-weight="700" fill="#FFFFFF">确定会反复用的</text>'
      + '<text x="368" y="153" font-size="11.5" fill="#8A7E6C">← 越往下越少，但每一条都能直接拿来用</text>'
      + '</svg></div>'
      + '<div class="np-note"><b>关键：</b>不要在心流状态里做分类决策。收集时越无脑，整理时才越轻松。</div>'
  });

  /* P6 要点拆解 B */
  pages.push({
    html: npHead('POINT B', '一篇只讲一件事', '标题直接写结论，正文用小节与要点展开。')
      + '<div style="font-size:12px;font-weight:800;letter-spacing:.12em;color:#A8763A;margin-bottom:10px">标题对比</div>'
      + '<div class="np-compare">'
      + '<div class="np-cmp"><b>改写前</b><div class="no">✕ 关于知识管理的一些思考</div><div class="yes">✓ 收藏不等于知识：三步把资料变成可复用的条目</div></div>'
      + '<div class="np-cmp"><b>改写前</b><div class="no">✕ 效率工具推荐合集</div><div class="yes">✓ 只留 3 个入口：采集、整理、复用的工具组合</div></div>'
      + '</div>'
      + '<div class="np-twocol" style="margin-top:22px">'
      + '<div><div class="np-minih">正文结构（4 件事）</div><ul class="np-bullets">'
      + '<li><b>结论先行</b><span>开头两句话写清这篇能解决什么问题。</span></li>'
      + '<li><b>小节展开</b><span>3–5 个小节，每节只放一个要点。</span></li>'
      + '<li><b>要点化</b><span>能用列表就不用长段，单条不超过两行。</span></li>'
      + '<li><b>出处收尾</b><span>文末保留来源、作者与时间，方便回源。</span></li>'
      + '</ul></div>'
      + '<div><div class="np-minih">好条目的 3 个特征</div><ul class="np-bullets">'
      + '<li><b>可检索</b><span>标题里有具体名词，搜索时第一个跳出来。</span></li>'
      + '<li><b>可引用</b><span>每一节都能单独摘出来发给同事。</span></li>'
      + '<li><b>可执行</b><span>读完知道下一步做什么，而不是「有道理」。</span></li>'
      + '</ul></div>'
      + '</div>'
  });

  /* P7 要点拆解 C */
  pages.push({
    html: npHead('POINT C', '出处比结论更重要', '结论会过时，出处能让你随时回到源头核对。')
      + '<div class="np-srccard">'
      + '<div><span>原文链接</span><b>' + esc(info.url) + '</b></div>'
      + '<div><span>站点</span><b>' + esc(meta.site) + ' · ' + esc(info.host) + '</b></div>'
      + '<div><span>抓取时间</span><b>' + esc(now) + '</b></div>'
      + '<div><span>页面类型</span><b>' + esc(meta.kind) + ' · 正文抽取并去噪后入库</b></div>'
      + '</div>'
      + '<div class="np-minih" style="margin-top:24px">回源核对 4 件事</div>'
      + '<div class="np-checks">'
      + '<div class="np-check"><i>✓</i><span>结论与数字能在原文中找到对应段落</span></div>'
      + '<div class="np-check"><i>✓</i><span>区分原文观点与自己的延伸判断</span></div>'
      + '<div class="np-check"><i>✓</i><span>引用时带上出处链接与抓取时间</span></div>'
      + '<div class="np-check"><i>✓</i><span>超过半年的资料，使用前回源确认</span></div>'
      + '</div>'
      + '<div class="np-note"><b>说明：</b>本笔记正文为要点整理而非全文转载；涉及数字与结论的地方，建议在确认前对照原文核对。</div>'
  });

  /* P8 实操四步 */
  pages.push({
    html: npHead('ACTION', '实操四步：从收集到复用')
      + '<div class="np-steps4">'
      + '<div class="np-step4"><b>STEP 01</b><strong>收集</strong><span>只收「觉得会用上」的内容，一步入库，保留来源链接。</span></div>'
      + '<div class="np-step4"><b>STEP 02</b><strong>归类</strong><span>进来时只分粗类，不急着打满标签，降低决策成本。</span></div>'
      + '<div class="np-step4"><b>STEP 03</b><strong>整理</strong><span>每周固定一次：合并重复、补标签、写清适用场景。</span></div>'
      + '<div class="np-step4"><b>STEP 04</b><strong>复用</strong><span>写作、决策、分享时直接检索引用，用完的经验回到库里。</span></div>'
      + '</div>'
      + '<div class="np-template"><div class="np-tpl-k">一句提醒</div><div class="np-tpl-t">“收藏是成本，复用才是收益。”</div><div class="np-tpl-d">每一条资料都应该有下一次被打开的理由。</div></div>'
      + '<div class="np-note"><b>节奏建议：</b>收集随时做，归类十分钟内完成，整理固定在每周同一时间，复用跟着真实任务走。</div>'
  });

  /* P9 每周整理清单 */
  const checks2 = ['清空本周剪藏区', '合并重复的资料', '补齐缺失的标签', '为常用条目写清适用场景', '把确定反复用的升级为正式条目',
    '归档已过期的资料', '回源核对关键数字', '删除不再需要的链接'];
  pages.push({
    html: npHead('WEEKLY CHECKLIST', '每周整理清单', '十分钟能做完的 8 件事，比一次性大扫除更容易坚持。')
      + '<div class="np-checks">' + checks2.map(function (t) { return '<div class="np-check"><i>✓</i><span>' + esc(t) + '</span></div>'; }).join('') + '</div>'
      + '<div class="np-note" style="margin-top:22px"><b>用法：</b>把清单固定在每周同一时间（例如周五下班前 15 分钟），完成一项打一个勾；连续四周全勤后，再考虑增加标签体系。</div>'
  });

  /* P10 误区对照 */
  const cmps = [['收藏越多越好', '只留会反复使用的，其余定期清理'], ['分类越细越好', '先粗分，用到时再补细分与标签'], ['标题写主题词', '标题直接写结论，搜索时更准'], ['存下来就完事', '写清适用场景与下一步动作']];
  pages.push({
    html: npHead('MYTHS', '常见误区对照', '同样在攒资料，差别往往就在这几处。')
      + '<div class="np-cmp-head"><span>对照</span><span>常见误区</span><span>更有效的做法</span></div>'
      + '<div class="np-compare">' + cmps.map(function (c, i) {
        return '<div class="np-cmp"><b>' + String(i + 1).padStart(2, '0') + '</b><div class="no">✕ ' + esc(c[0]) + '</div><div class="yes">✓ ' + esc(c[1]) + '</div></div>';
      }).join('') + '</div>'
      + '<div class="np-note"><b>提醒：</b>以上对照由原文观点与读后归纳整理，落到自己的库时，请按实际使用频率取舍。</div>'
  });

  /* P11 边界与延伸 */
  pages.push({
    html: npHead('SCOPE & NEXT', '适用边界与延伸')
      + '<div class="np-twocol" style="margin-top:0">'
      + '<div class="np-bound ok"><h4>适合</h4><ul><li>个人知识库与阅读笔记</li><li>团队资料沉淀与交接</li><li>需要长期复用的方法、清单与模板</li><li>来源可追溯、允许要点整理的外部资料</li></ul></div>'
      + '<div class="np-bound no"><h4>慎用</h4><ul><li>时效极强、隔天就失效的资讯</li><li>需要全文转载或授权的内容</li><li>涉及敏感信息的内部资料</li><li>必须逐字引用原文的场景</li></ul></div>'
      + '</div>'
      + '<div class="np-minih" style="margin-top:22px">可以继续延伸的三个方向</div>'
      + '<div class="np-ext3">'
      + '<div class="np-ext"><b>主题化合辑</b><span>把同一主题的多条资料合并成一篇可分享的长文。</span></div>'
      + '<div class="np-ext"><b>每周复盘</b><span>用整理清单生成周报，记录本周收进与真正用上的内容。</span></div>'
      + '<div class="np-ext"><b>团队共读</b><span>给关键条目写清适用场景，作为新人上手材料。</span></div>'
      + '</div>'
      + '<div class="np-note"><b>说明：</b>本页为延伸建议，并非原文内容；请结合自己的使用频率判断是否值得执行。</div>'
  });

  /* P12 封底 */
  pages.push({
    cls: 'np-back-page',
    html: '<div class="np-back">'
      + '<div class="np-back-top"><span>归墟 · 图文知识笔记</span><span>FIN</span></div>'
      + '<div class="np-back-mid"><h2>把收藏，<br>变成用得上的知识。</h2><p>— 笔记完 · 共 ' + n + ' 页 —</p></div>'
      + '<div class="np-src">'
      + '<div><span>来源</span><b>' + esc(info.url) + '</b></div>'
      + '<div><span>站点</span><b>' + esc(meta.site) + ' · ' + esc(info.host) + '</b></div>'
      + '<div><span>你的指令</span><b>' + esc(instruction || '（使用默认图文笔记模板）') + '</b></div>'
      + '<div><span>抓取与生成</span><b>' + esc(now) + ' · 示例解析（原型不联网）</b></div>'
      + '</div>'
      + '<div class="np-back-foot">本笔记由归墟在本地生成：正文与配图为内置示例解析结果，仅用于演示图文知识笔记的版式与交付文件；真实抓取与 PDF 渲染属于后端任务。</div>'
      + '</div>'
  });

  return {
    kind: 'article', title: title, subtitle: '核心观点 · 概念图 · 要点拆解 · 实操步骤', pageCount: n, toc: toc, core: core,
    lead: '已完成。知识笔记共 ' + n + ' 页，围绕原文的核心观点与操作步骤逐页展开，配有概念示意图、对照表与检查清单，可直接复用。',
    tags: ['外链剪藏', meta.site, '图文笔记'],
    commentCount: 0, imageCount: 1,
    pages: pages, sourceAt: now
  };
}

/* ── 生成笔记对象（页壳统一包装） ── */
function v5NoteSpec(info, meta, instruction) {
  const now = fmtNow();
  const isPoster = /xiaohongshu|xhslink/i.test(info.host) || meta.site === '小红书';
  const note = isPoster ? v5PosterNote(info, meta, instruction, now) : v5ArticleNote(info, meta, instruction, now);
  const total = note.pages.length;
  const s = String(total).padStart(2, '0');
  note.tags = note.tags.filter(function (v, i, a) { return v && a.indexOf(v) === i; });
  note.pages = note.pages.map(function (p, i) {
    const cls = p.cls || '';
    const full = cls.indexOf('np-cover-page') >= 0 || cls.indexOf('np-back-page') >= 0;
    const no = String(i + 1).padStart(2, '0');
    const foot = full ? '' : '<div class="np-foot"><span>' + esc(note.title) + '</span><span>归墟 · 图文知识笔记</span><span>' + no + ' / ' + s + '</span></div>';
    return '<div class="np-page ' + cls + '" data-p="' + (i + 1) + '">' + p.html + foot + '</div>';
  });
  note.pageCount = total;
  note.source = { url: info.url, host: info.host, site: meta.site, at: now };
  note.instruction = instruction || '';
  note.meta = meta;
  return note;
}

/* ═══════════════════════════════════════════════════════════════
   视图：笔记页（#noteWrap）与缩放预览（#noteLight）
   ═══════════════════════════════════════════════════════════════ */
function v5EnsureNoteCss() {
  if (document.getElementById('v5NoteCss')) return;
  const st = document.createElement('style'); st.id = 'v5NoteCss'; st.textContent = V5_NOTE_CSS;
  document.head.appendChild(st);
}
function v5EnsureNoteDom() {
  const ws = $('#workspace'); if (!ws) return;
  if (!$('#noteWrap')) {
    const sec = document.createElement('section'); sec.className = 'note-wrap'; sec.id = 'noteWrap';
    ws.appendChild(sec);
  }
  if (!$('#noteLight')) {
    const lb = document.createElement('div'); lb.className = 'note-light'; lb.id = 'noteLight'; lb.hidden = true;
    lb.innerHTML = '<button class="note-light-close" type="button" title="关闭" data-v5act="note-zoom-close">×</button><div class="note-light-body" id="noteLightBody"></div><div class="note-light-cap" id="noteLightCap"></div>';
    ws.appendChild(lb);
    lb.addEventListener('click', function (e) {
      if (e.target && e.target.closest && e.target.closest('[data-v5act="note-zoom-close"]')) { lb.hidden = true; e.preventDefault(); e.stopPropagation(); return; }
      lb.hidden = true;
    });
  }
}

function v5NoteFilesHtml(note) {
  const n = note.pages.length;
  const rows = [
    { icon: 'i-doc', t: '图文知识笔记 PDF', m: n + ' 页 · A4 版式 · 打印对话框「另存为 PDF」', act: '<button class="note-fbtn primary" type="button" data-v5act="note-pdf">导出 PDF</button><button class="note-fbtn" type="button" data-v5act="note-zoom" data-i="0">预览</button>' },
    { icon: 'i-code', t: '可交互 HTML 版', m: '单文件 · 离线打开 · 点击图片放大', act: '<button class="note-fbtn" type="button" data-v5act="note-html">下载 HTML</button><button class="note-fbtn" type="button" data-v5act="note-tab" data-tab="single">查看</button>' },
    { icon: 'i-grid', t: n + ' 页版式总览', m: '缩略图总览 · 点击任意页跳转', act: '<button class="note-fbtn" type="button" data-v5act="note-tab" data-tab="grid">打开总览</button>' },
    { icon: 'i-note', t: '封面预览', m: '第 1 页 · 放大查看封面版式', act: '<button class="note-fbtn" type="button" data-v5act="note-zoom" data-i="0">查看封面</button>' }
  ];
  return rows.map(function (r) {
    return '<div class="note-file"><span class="note-fic"><svg class="ic"><use href="#' + r.icon + '"/></svg></span>'
      + '<div class="note-ftx"><b>' + esc(r.t) + '</b><span>' + esc(r.m) + '</span></div>'
      + '<div class="note-facts">' + r.act + '</div></div>';
  }).join('');
}

function v5NoteRender() {
  const wrap = $('#noteWrap'); if (!wrap) return;
  const note = V5.note;
  if (!note) { wrap.innerHTML = '<div class="note-miss">还没有生成图文知识笔记：在顶栏输入链接并附上指令「分析后生成知识笔记，图文详细说明。」即可。</div>'; return; }
  v5EnsureNoteCss(); v5EnsureNoteDom();
  const total = note.pages.length;
  const idx = Math.min(Math.max(0, V5.noteIdx || 0), total - 1);
  const tab = V5.noteTab === 'grid' ? 'grid' : 'single';
  const core = note.core.map(function (c, i) {
    return '<li><i>' + (i + 1) + '</i><span><b>' + esc(c.t) + '</b>' + esc(c.d) + '</span></li>';
  }).join('');
  wrap.innerHTML = '<div class="note-shell">'
    + '<aside class="note-answer">'
    + '<div class="note-ans-head"><button class="note-back" type="button" data-v5act="note-home" title="返回工作台"><svg class="ic"><use href="#i-chevron-right"/></svg>工作台</button><span class="note-badge">图文知识笔记</span></div>'
    + '<div class="note-ask"><div class="note-ask-tx">' + esc(note.source.url) + (note.instruction ? '<br><span>' + esc(note.instruction) + '</span>' : '') + '</div><div class="note-ask-meta"><span>' + esc(note.source.site) + ' · ' + esc(note.source.host) + '</span><span>' + esc(shortDate(note.source.at)) + '</span></div></div>'
    + '<div class="note-done"><span class="note-ok"><svg class="ic"><use href="#i-check"/></svg>已完成</span><span>' + esc(note.lead) + '</span></div>'
    + '<h3 class="note-h3">核心分析</h3><ul class="note-core">' + core + '</ul>'
    + '<h3 class="note-h3">交付文件</h3><div class="note-files">' + v5NoteFilesHtml(note) + '</div>'
    + '<div class="note-ans-foot"><button class="btn-line note-entry-btn" type="button" data-v5act="note-entry"><svg class="ic"><use href="#i-db"/></svg>存入知识库（走合规检查）</button></div>'
    + '<div class="note-demo">原型演示：不发起真实网络请求，正文与插图为内置示例解析结果。「导出 PDF」会打开打印视图，在打印对话框选择「另存为 PDF」即可保存为 ' + total + ' 页 A4。</div>'
    + '</aside>'
    + '<section class="note-viewer">'
    + '<div class="note-vhead"><div class="note-tabs"><button class="note-tab ' + (tab === 'single' ? 'on' : '') + '" type="button" data-v5act="note-tab" data-tab="single">逐页阅读</button><button class="note-tab ' + (tab === 'grid' ? 'on' : '') + '" type="button" data-v5act="note-tab" data-tab="grid">版式总览</button></div>'
    + '<div class="note-vtools"><span class="note-hint">' + (tab === 'single' ? '点击页面可放大' : '点击缩略图查看该页') + '</span>'
    + '<div class="note-pager' + (tab === 'grid' ? ' is-off' : '') + '"><button type="button" data-v5act="note-prev" title="上一页"><svg class="ic"><use href="#i-chevron-right"/></svg></button><span id="notePageNo">' + (idx + 1) + ' / ' + total + '</span><button type="button" data-v5act="note-next" title="下一页"><svg class="ic"><use href="#i-chevron-right"/></svg></button></div></div></div>'
    + '<div class="note-stage' + (tab === 'grid' ? ' is-grid' : '') + '" id="noteStage"></div>'
    + '</section>'
    + '</div>';
  v5NoteRenderStage();
}

function v5NoteRenderStage() {
  const stage = $('#noteStage'); const note = V5.note; if (!stage || !note) return;
  const total = note.pages.length;
  const tab = V5.noteTab === 'grid' ? 'grid' : 'single';
  const idx = Math.min(Math.max(0, V5.noteIdx || 0), total - 1);
  if (tab === 'grid') {
    stage.classList.add('is-grid');
    stage.innerHTML = note.pages.map(function (p, i) {
      return '<button class="note-thumb" type="button" data-v5act="note-go" data-i="' + i + '" title="查看第 ' + (i + 1) + ' 页"><span class="np-frame" data-fit="thumb">' + p + '</span><span class="note-thumb-cap"><b>P' + String(i + 1).padStart(2, '0') + '</b>' + esc(note.toc[i] || '') + '</span></button>';
    }).join('');
  } else {
    stage.classList.remove('is-grid');
    stage.innerHTML = '<div class="note-pagewrap"><div class="np-frame" data-fit="single" data-v5act="note-zoom" data-i="' + idx + '" title="点击放大">' + note.pages[idx] + '</div></div>';
  }
  const no = $('#notePageNo'); if (no) no.textContent = (idx + 1) + ' / ' + total;
  stage.scrollTop = 0;
  v5NoteFit();
  requestAnimationFrame(v5NoteFit);
}

function v5NoteFit() {
  const stage = $('#noteStage');
  const frames = document.querySelectorAll('.np-frame');
  for (let i = 0; i < frames.length; i++) {
    const f = frames[i];
    if (f.closest && f.closest('.note-light')) continue;
    if (f.classList && f.classList.contains('note-light-frame')) continue;
    const pg = f.querySelector('.np-page'); if (!pg) continue;
    const fit = f.getAttribute('data-fit') || '';
    let w = 0;
    if (fit === 'single' && stage) {
      const maxW = Math.min((stage.clientWidth || 600) - 12, 640);
      const maxH = Math.max(240, (stage.clientHeight || 600) - 14);
      w = Math.min(maxW, maxH * 794 / 1123);
    } else {
      w = f.clientWidth;
    }
    if (!w || w < 24) continue;
    const k = w / 794;
    f.style.width = w + 'px';
    f.style.height = (1123 * k) + 'px';
    pg.style.transform = 'scale(' + k + ')';
  }
}

function v5NoteZoom(idx) {
  v5EnsureNoteDom();
  const note = V5.note, light = $('#noteLight'), body = $('#noteLightBody'), cap = $('#noteLightCap');
  if (!note || !light || !body) return;
  const total = note.pages.length;
  idx = Math.max(0, Math.min(total - 1, idx == null ? (V5.noteIdx || 0) : idx));
  const vw = Math.max(320, window.innerWidth - 100);
  const vh = Math.max(300, window.innerHeight - 150);
  const w = Math.min(vw, vh * 794 / 1123, 900);
  const k = w / 794;
  body.innerHTML = '<div class="np-frame note-light-frame" style="width:' + w + 'px;height:' + Math.round(1123 * k) + 'px">' + note.pages[idx] + '</div>';
  body.style.width = w + 'px'; body.style.height = Math.round(1123 * k) + 'px';
  const pg = body.querySelector('.np-page'); if (pg) pg.style.transform = 'scale(' + k + ')';
  if (cap) cap.textContent = (idx === 0 ? '封面预览 · ' : '第 ') + (idx + 1) + ' / ' + total + ' 页 · 点击任意处关闭';
  light.hidden = false;
}

function v5NoteAct(act, el) {
  const note = V5.note;
  if (act === 'note-zoom-close') { const l = $('#noteLight'); if (l) l.hidden = true; return; }
  if (act === 'note-home') { setView('home'); return; }
  if (!note) return;
  if (act === 'note-reopen') { v5NoteOpen(note, V5.noteIdx || 0); return; }
  if (act === 'note-pdf') { v5NoteExportPdf(note); return; }
  if (act === 'note-html') { v5NoteDownloadHtml(note); return; }
  if (act === 'note-entry') { v5NoteToEntry(note); return; }
  if (act === 'note-tab') {
    const tab = el && el.dataset && el.dataset.tab === 'grid' ? 'grid' : 'single';
    V5.noteTab = tab; v5NoteRender(); return;
  }
  if (act === 'note-go') {
    V5.noteIdx = parseInt(el.dataset.i, 10) || 0; V5.noteTab = 'single'; v5NoteRender(); return;
  }
  if (act === 'note-zoom') {
    const di = el && el.dataset ? el.dataset.i : null;
    V5.noteZoomFrom = V5.noteIdx || 0;
    v5NoteZoom(di != null && di !== '' ? parseInt(di, 10) : (V5.noteIdx || 0)); return;
  }
  if (act === 'note-prev' || act === 'note-next') {
    const total = note.pages.length;
    V5.noteIdx = ((V5.noteIdx || 0) + (act === 'note-next' ? 1 : -1) + total) % total;
    V5.noteTab = 'single'; v5NoteRenderStage(); return;
  }
}

/* ── 进入笔记视图 ── */
function v5NoteOpen(note, idx) {
  V5.note = note; V5.noteIdx = idx || 0; V5.noteTab = 'single';
  v5EnsureNoteCss(); v5EnsureNoteDom();
  setView('note');
  const hw = $('#homeWrap'); if (hw) hw.scrollTop = 0;
}

/* ═══════════════════════════════════════════════════════════════
   导出：可交互 HTML（Blob 下载）· PDF（打印视图）· 存入知识库（合规）
   ═══════════════════════════════════════════════════════════════ */
function v5NoteFileName(note) {
  const t = String(note.title || '图文知识笔记').replace(/[\\\/:*?"<>|：，。、；\s]+/g, '-').replace(/-+/g, '-').replace(/^-|-$/g, '').slice(0, 26);
  return '归墟-图文知识笔记-' + t + '.html';
}

function v5NoteStandaloneHtml(note, forPrint) {
  const total = note.pages.length;
  const pagesHtml = note.pages.map(function (p) {
    return '<div class="np-frame">' + p + '</div>';
  }).join('\n');
  const exportCss = `
html,body{margin:0}
body.np-export{background:#E7E9F0;font-family:"PingFang SC","Microsoft YaHei","Noto Sans SC",system-ui,sans-serif;color:#121316}
.np-toolbar{position:sticky;top:0;z-index:5;display:flex;align-items:center;gap:10px;padding:12px 22px;background:rgba(255,255,255,.94);backdrop-filter:blur(8px);border-bottom:1px solid #E5E7EE;font-size:13px}
.np-toolbar b{font-size:14px;font-weight:800}
.np-toolbar span{color:#7D8390;font-size:12px}
.np-toolbar button{margin-left:auto;height:34px;padding:0 16px;border-radius:999px;border:none;background:#141518;color:#fff;font-weight:600;font-size:12.5px;cursor:pointer}
.np-doc{padding:26px 16px 60px;display:flex;flex-direction:column;align-items:center;gap:22px}
.np-doc .np-frame{position:relative;overflow:hidden;width:min(794px,94vw);border-radius:8px;box-shadow:0 14px 34px rgba(22,28,52,.16);background:#fff;cursor:zoom-in;flex:none}
.np-doc .np-frame>.np-page{position:absolute;left:0;top:0;transform-origin:top left}
.np-lightbox{position:fixed;inset:0;z-index:50;background:rgba(18,19,24,.8);display:none;flex-direction:column;align-items:center;justify-content:center;gap:12px;padding:20px}
.np-lightbox.on{display:flex}
.np-lightbox-body{position:relative;overflow:hidden;border-radius:8px;box-shadow:0 30px 80px rgba(0,0,0,.45);background:#fff}
.np-lightbox-body>.np-page{position:absolute;left:0;top:0;transform-origin:top left}
.np-lightbox-cap{color:rgba(255,255,255,.82);font-size:12px}
@media print{
  @page{size:A4;margin:0}
  html,body{background:#fff !important}
  .np-toolbar,.np-lightbox{display:none !important}
  .np-doc{display:block;padding:0}
  .np-doc .np-frame{width:794px !important;height:1123px !important;border-radius:0;box-shadow:none;overflow:visible;break-after:page;page-break-after:always;margin:0}
  .np-doc .np-frame:last-child{break-after:auto;page-break-after:auto}
  .np-doc .np-frame>.np-page{transform:none !important;position:static !important}
}`;
  const script = `
(function(){
  function fit(){
    var frames=document.querySelectorAll('.np-frame');
    for(var i=0;i<frames.length;i++){
      var f=frames[i], pg=f.querySelector('.np-page'); if(!pg) continue;
      var w=f.clientWidth; if(!w) continue; var k=w/794;
      pg.style.transform='scale('+k+')'; f.style.height=(1123*k)+'px';
    }
  }
  fit(); window.addEventListener('resize', fit); setTimeout(fit, 120);
  var lb=document.querySelector('.np-lightbox'), lbBody=document.querySelector('.np-lightbox-body'), cap=document.querySelector('.np-lightbox-cap');
  var frames=document.querySelectorAll('.np-doc .np-frame');
  for(var i=0;i<frames.length;i++){
    (function(idx){
      frames[idx].addEventListener('click', function(){
        var pg=frames[idx].querySelector('.np-page'); if(!pg||!lb) return;
        var vw=window.innerWidth-80, vh=window.innerHeight-110;
        var w=Math.min(vw, vh*794/1123, 900), k=w/794;
        lbBody.innerHTML=''; var c=pg.cloneNode(true); c.style.transform='scale('+k+')'; lbBody.appendChild(c);
        lbBody.style.width=w+'px'; lbBody.style.height=(1123*k)+'px';
        cap.textContent='第 '+(idx+1)+' / ${total} 页 · 点击任意处关闭';
        lb.classList.add('on');
      });
    })(i);
  }
  if(lb){ lb.addEventListener('click', function(){ lb.classList.remove('on'); }); }
  document.addEventListener('keydown', function(e){ if(e.key==='Escape'&&lb) lb.classList.remove('on'); });
})();`;
  return '<!DOCTYPE html>\n<html lang="zh-CN">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width,initial-scale=1">\n<title>' + esc(note.title) + ' · 图文知识笔记</title>\n<style>\n' + V5_NOTE_CSS + '\n' + exportCss + '\n</style>\n</head>\n<body class="np-export">\n'
    + '<div class="np-toolbar"><b>图文知识笔记</b><span>' + esc(note.title) + ' · 共 ' + total + ' 页 · ' + esc(note.source.site) + '</span><button type="button" onclick="window.print()">导出 PDF（打印）</button></div>\n'
    + '<div class="np-doc">\n' + pagesHtml + '\n</div>\n'
    + '<div class="np-lightbox"><div class="np-lightbox-body"></div><div class="np-lightbox-cap"></div></div>\n'
    + (forPrint ? '<script>window.addEventListener("load", function(){ setTimeout(function(){ try{ window.focus(); window.print(); }catch(e){} }, 500); });<\/script>\n' : '')
    + '<script>' + script + '<\/script>\n'
    + '</body>\n</html>';
}

function v5NoteDownloadHtml(note) {
  try {
    const html = v5NoteStandaloneHtml(note, false);
    const blob = new Blob([html], { type: 'text/html;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url; a.download = v5NoteFileName(note);
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(function () { try { URL.revokeObjectURL(url); } catch (e) {} }, 5000);
    pushAppLog('note_export_html', '下载可交互 HTML 版：' + note.title + '（' + note.pages.length + ' 页 · 单文件离线可开）', { feature: 'import', page: 'note', silent: true, details: { pages: note.pages.length, chars: html.length } });
    toast('已下载可交互 HTML 版：点击页面可放大，离线也能打开');
  } catch (e) {
    toast('下载失败：' + (e && e.message ? e.message : '浏览器不支持 Blob 下载'));
  }
}

function v5NoteExportPdf(note) {
  const html = v5NoteStandaloneHtml(note, true);
  let w = null;
  try { w = window.open('', '_blank'); } catch (e) { w = null; }
  if (w && w.document) {
    try {
      w.document.open(); w.document.write(html); w.document.close();
      pushAppLog('note_export_pdf', '导出图文知识笔记 PDF（打开打印视图）：' + note.title + ' · ' + note.pages.length + ' 页 A4', { feature: 'import', page: 'note', silent: true, details: { pages: note.pages.length } });
      toast('已打开打印视图：在打印对话框选择「另存为 PDF」即可保存为 ' + note.pages.length + ' 页 PDF');
      return true;
    } catch (e) { /* 降级为下载 */ }
  }
  v5NoteDownloadHtml(note);
  pushAppLog('note_export_pdf', '导出图文知识笔记 PDF（弹窗被拦截，降级下载打印版 HTML）：' + note.title, { feature: 'import', page: 'note', silent: true, result: 'warn' });
  toast('打印窗口被浏览器拦截：已下载打印版 HTML，打开后按 Ctrl+P 另存为 PDF');
  return false;
}

function v5NoteDraft(note) {
  const lines = ['# ' + note.title, '', '> 来源：' + note.source.url + '  ', '> 站点：' + note.source.site + ' · 生成时间：' + note.source.at + '  '];
  if (note.instruction) lines.push('> 你的指令：' + note.instruction + '  ');
  lines.push('', '## 核心分析', '');
  note.core.forEach(function (c, i) { lines.push((i + 1) + '. **' + c.t + '**：' + c.d); });
  lines.push('', '## 笔记页目录（共 ' + note.pages.length + ' 页）', '');
  note.toc.forEach(function (t, i) { lines.push('- P' + String(i + 1).padStart(2, '0') + ' ' + t); });
  lines.push('', '## 说明', '', '本条目是「图文知识笔记」的文字摘要；完整图文版式见交付文件（可交互 HTML / PDF）。原型演示不发起真实网络请求，正文与插图为内置示例解析结果。');
  return {
    type: 'web', kind: 'url', ext: 'html',
    label: String(note.source.host + ' · 图文知识笔记').slice(0, 48),
    title: note.title, body: lines.join('\n'),
    tags: note.tags.slice(), category: '阅读剪藏', summaryOn: true, hasSummary: false
  };
}

function v5NoteToEntry(note) {
  v5HideMyModals();
  openCompliance([v5NoteDraft(note)]);
  const cmpBox = $('#cmpBody'); if (cmpBox) cmpBox.scrollTop = 0;
  toast('已把图文笔记的摘要送入合规检查：确认后可作为知识库条目入库');
}

/* ── 初始化（由 _v5.js 的 v5EnsureChrome / renderAll / initV5 调用） ── */
function v5NoteInit() {
  v5EnsureNoteCss();
  v5EnsureNoteDom();
  let ticking = false;
  window.addEventListener('resize', function () {
    if (state.view !== 'note') return;
    if (ticking) return; ticking = true;
    requestAnimationFrame(function () { ticking = false; v5NoteFit(); });
  });
}
