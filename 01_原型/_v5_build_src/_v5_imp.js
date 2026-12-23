/* ═══════════════════════════════════════════════════════════════
   导入资料 · 网页链接：点「抓取素材」→ 自动检测页面内容（图 / 文 /
   视频 / 代码 / PDF / Word / Excel / PPT）→ 抽取并自动排版为知识库
   文件（Markdown + YAML 元信息）→ 统一送入 16 项合规检查 → 确认入库
   说明：原型不发起真实网络请求，检测与抽取结果由链接规则确定性生成。
   ═══════════════════════════════════════════════════════════════ */
V5.imp = V5.imp || { urlKey: '', info: null, status: 'idle', token: 0, model: null, docs: [], run: null, opts: {} };

const V5_IMP_TYPES = [
  { key: 'image', name: '图',   full: '图片',      icon: 'i-img' },
  { key: 'text',  name: '文',   full: '正文',      icon: 'i-note' },
  { key: 'video', name: '视频', full: '视频',      icon: 'i-video' },
  { key: 'code',  name: '代码', full: '代码',      icon: 'i-code' },
  { key: 'pdf',   name: 'PDF',  full: 'PDF 文档',  icon: 'i-doc' },
  { key: 'word',  name: 'Word', full: 'Word 文档', icon: 'i-doc' },
  { key: 'excel', name: 'Excel', full: 'Excel 表格', icon: 'i-table' },
  { key: 'ppt',   name: 'PPT',  full: 'PPT 演示',  icon: 'i-slides' }
];
const V5_IMP_DOC_META = {
  pdf:   { typePrefix: 'PDF 摘录',   typeLabel: 'PDF',   short: 'PDF',  type: 'pdf', ext: 'pdf',  icon: 'i-doc',    unit: '页' },
  word:  { typePrefix: 'Word 摘录',  typeLabel: 'Word',  short: 'DOCX', type: 'md',  ext: 'docx', icon: 'i-doc',    unit: '页' },
  excel: { typePrefix: 'Excel 表格', typeLabel: 'Excel', short: 'XLSX', type: 'md',  ext: 'xlsx', icon: 'i-table',  unit: '个工作表' },
  ppt:   { typePrefix: 'PPT 演示',   typeLabel: 'PPT',   short: 'PPTX', type: 'md',  ext: 'pptx', icon: 'i-slides', unit: '页幻灯片' }
};
const V5_IMP_TAG = { video: '视频', code: '代码', pdf: 'PDF', word: 'Word', excel: 'Excel', ppt: 'PPT' };
const V5_IMP_DEMOS = [
  { label: '图文', url: 'https://example.com/article/knowledge-base-guide' },
  { label: '视频', url: 'https://www.bilibili.com/video/BV1xx411c7mD' },
  { label: '代码', url: 'https://github.com/openai/openai-python' },
  { label: 'PDF', url: 'https://example.com/files/annual-report-2026.pdf' },
  { label: 'Word', url: 'https://example.com/files/project-proposal.docx' },
  { label: 'Excel', url: 'https://example.com/files/budget-2026.xlsx' },
  { label: 'PPT', url: 'https://example.com/files/product-deck.pptx' },
  { label: '综合页', url: 'https://example.com/article/video-code-pdf-word-excel-ppt-demo' }
];
const V5_IMP_CN = ['零', '一', '二', '三', '四', '五', '六', '七', '八', '九', '十'];
const V5_IMP_V_MARKS = [
  [0, '开场：为什么要建本地知识库'],
  [0.14, '收集：把散落的资料统一收进来'],
  [0.34, '整理：标签、关键词与关系图谱'],
  [0.62, '使用：智能分析引用库内原文'],
  [0.86, '收尾：每周整理与备份节奏']
];
const V5_IMP_FIG_TEXT = [
  { t: '「从参考到首稿」· 6 张产品海报拆解', e: '主标题、6 张海报缩略图、暖砂渐变底、右下角署名' },
  { t: '「一张海报的 4 个层级」· 标题 / 主图 / 卖点 / 落款', e: '信息层级标注线、引导箭头、浅色栅格参考线' },
  { t: '「先看到什么，再读什么」· 视线路径 1→2→3', e: '数字序号圆标、阅读路径虚线、重点色块、图例' },
  { t: '「A/B 两版主图」· 点击率 3.2% → 5.8%', e: '左右分栏对比、数据角标、差异高亮框、分隔线' },
  { t: '「留白与对齐」· 边距 24px / 8pt 栅格', e: '产品细节特写、放大镜圆框、尺寸标尺、对齐参考线' },
  { t: '「从参考 → 拆解 → 首稿」三步流程', e: '三栏步骤卡、箭头连线、每步小图标、底部说明' },
  { t: '「配色：暖砂 + 墨绿 + 砖红」· #D9B98A / #2F4038 / #B56D55', e: '三色色卡、色值文字、材质示意、留白呼吸区' }
];

function v5ImpEnsureDom() {
  const pane = $('#impPane-url'); if (!pane) return;
  const bf0 = $('#btnFetch'); if (bf0) bf0.textContent = '抓取素材';
  const sprite = document.querySelector('svg[aria-hidden="true"]');
  if (sprite) {
    const syms = [
      ['i-img', '<rect x="3.6" y="5" width="16.8" height="14" rx="2.4"/><circle cx="8.4" cy="9.6" r="1.5"/><path d="M4.4 16.8l4.6-4.2 3.2 2.8 2.8-2.4 4.4 3.8"/>'],
      ['i-video', '<rect x="3.2" y="5.4" width="17.6" height="13.2" rx="3"/><path d="M10.2 9.4l4.8 2.6-4.8 2.6z"/>'],
      ['i-table', '<rect x="3.6" y="4.6" width="16.8" height="14.8" rx="2.4"/><path d="M3.6 9.4h16.8M3.6 14.4h16.8M9.4 4.6v14.8"/>'],
      ['i-slides', '<rect x="3.6" y="4.8" width="16.8" height="11.4" rx="2.2"/><path d="M12 16.2v3.2M8.4 19.4h7.2M7.6 9h8.8M7.6 12h5.4"/>']
    ];
    syms.forEach(function (p) {
      if (document.getElementById(p[0])) return;
      const sy = document.createElementNS('http://www.w3.org/2000/svg', 'symbol');
      sy.setAttribute('id', p[0]); sy.setAttribute('viewBox', '0 0 24 24');
      sy.innerHTML = p[1];
      sprite.appendChild(sy);
    });
  }
  const field = pane.querySelector('.field');
  if (field && !$('#v5ImpBox')) {
    const box = document.createElement('div');
    box.id = 'v5ImpBox'; box.className = 'v5imp-box'; box.hidden = true;
    field.parentNode.insertBefore(box, field.nextSibling);
  }
  const callout = pane.querySelector('.spec-callout');
  if (callout && !callout.dataset.v5imp) {
    callout.dataset.v5imp = '1';
    callout.innerHTML = '<svg class="ic"><use href="#i-info"/></svg>'
      + '<span>点击「抓取素材」自动检测页面内容：<b>图、文、视频、代码、PDF、Word、Excel、PPT</b>；抽取正文、配图、视频字幕、代码块与文档附件，并自动排版成知识库文件（Markdown + YAML 元信息）导入。提交后仍先做 16 项合规检查、确认无误才入库。<br><span class="v5imp-callout-2">原型不联网：以上为演示用示例解析；正式版由本地解析器抓取页面、下载附件到 附件/ 并重写相对路径。</span></span>';
  }
  if (callout && !$('#v5ImpDemos')) {
    const row = document.createElement('div');
    row.id = 'v5ImpDemos'; row.className = 'v5imp-demos';
    row.innerHTML = '<span>试抓示例：</span>' + V5_IMP_DEMOS.map(function (d) {
      return '<button type="button" class="v5imp-demo" data-v5imp="demo" data-url="' + esc(d.url) + '">' + esc(d.label) + '</button>';
    }).join('');
    callout.parentNode.insertBefore(row, callout.nextSibling);
  }
}

function v5ImpCn(n) { return V5_IMP_CN[n] || String(n); }
function v5ImpMMSS(sec) {
  sec = Math.max(0, Math.floor(sec));
  return String(Math.floor(sec / 60)).padStart(2, '0') + ':' + String(sec % 60).padStart(2, '0');
}
function v5ImpFmtSize(kb) { return kb >= 1024 ? (kb / 1024).toFixed(1) + ' MB' : kb + ' KB'; }
function v5ImpTagPick(list, max) {
  const out = [];
  (list || []).forEach(function (t) {
    const v = String(t == null ? '' : t).trim().replace(/^#+/, '');
    if (v && out.indexOf(v) < 0) out.push(v);
  });
  return out.slice(0, max || 8);
}
function v5ImpUserTags() {
  return (($('#impTags') && $('#impTags').value) || '').split(/[,，、]+/).map(function (s) { return s.trim().replace(/^#+/, ''); }).filter(Boolean);
}
function v5ImpCurInfo() {
  const el = $('#impUrl');
  return v5UrlInfo(el ? el.value : '');
}
function v5ImpReset() {
  V5.imp.token = (V5.imp.token || 0) + 1;
  V5.imp.urlKey = ''; V5.imp.info = null; V5.imp.status = 'idle';
  V5.imp.model = null; V5.imp.docs = []; V5.imp.run = null; V5.imp.opts = {};
}

/* ── 检测页面内容（8 类）：规则 + URL 哈希确定性生成 ───────────── */
function v5ImpAnalyze(info) {
  const meta = v5LinkMeta(info);
  const h = demoHash(info.url || '');
  const rnd = function (off, mod) { return parseInt(h.slice(off, off + 2) || '0', 16) % mod; };
  const segs = String(info.path || '/').split('/').filter(Boolean);
  let lastRaw = segs.length ? segs[segs.length - 1] : '';
  try { lastRaw = decodeURIComponent(lastRaw); } catch (e) { /* 保留原样 */ }
  const ext = (lastRaw.match(/\.([a-z0-9]{2,5})$/i) || ['', ''])[1].toLowerCase();
  const hit = V5_SITES.find(function (x) { return x.re.test(info.fullHost); }) || null;
  const slug = (info.host.split('.')[0] || 'web').replace(/[^a-z0-9]+/gi, '_').toLowerCase() || 'web';
  const low = (info.host + info.path + (info.url.indexOf('?') >= 0 ? info.url.slice(info.url.indexOf('?')) : '')).toLowerCase();
  const has = function (w) { return new RegExp('(^|[^a-z])(' + w + ')([^a-z]|$)').test(low); };
  const counts = { image: 0, text: 0, video: 0, code: 0, pdf: 0, word: 0, excel: 0, ppt: 0 };
  const atts = [];
  const addAtt = function (key, origName) {
    const dm = V5_IMP_DOC_META[key]; if (!dm) return;
    const idx = atts.filter(function (a) { return a.key === key; }).length + 1;
    let fname = '';
    if (origName) {
      const base = origName.replace(/\.[^.]+$/, '').replace(/[^A-Za-z0-9_-]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 28) || (key + '_file');
      fname = base + '.' + dm.ext;
    } else {
      fname = key + '_' + slug + '_' + String(idx).padStart(2, '0') + '.' + dm.ext;
    }
    const units = key === 'excel' ? (2 + rnd(2 + idx * 2, 3)) : key === 'ppt' ? (8 + rnd(4 + idx * 2, 10)) : (4 + rnd(6 + idx * 2, 14));
    const sizeKb = key === 'excel' ? (60 + rnd(9 + idx, 260)) : key === 'ppt' ? (900 + rnd(9 + idx, 9000)) : key === 'pdf' ? (240 + rnd(9 + idx, 3200)) : (80 + rnd(9 + idx, 420));
    atts.push({ key: key, idx: idx, filename: fname, units: units, sizeKb: sizeKb, meta: dm });
    counts[key] += 1;
  };
  let direct = '';
  const isDocExt = ['pdf', 'doc', 'docx', 'xls', 'xlsx', 'ppt', 'pptx'].indexOf(ext) >= 0;
  if (isDocExt) {
    direct = ext === 'pdf' ? 'pdf' : ext.indexOf('doc') === 0 ? 'word' : ext.indexOf('xls') === 0 ? 'excel' : 'ppt';
    addAtt(direct, lastRaw);
    counts.text = 1;
  } else if (hit && hit.id === 'video') {
    counts.text = 1; counts.video = 1; counts.image = 3;
  } else if (hit && hit.id === 'code') {
    counts.text = 1; counts.code = 2 + rnd(4, 2); counts.image = 1 + rnd(6, 2);
  } else {
    counts.text = 1;
    counts.image = 3 + rnd(0, 5);
    if (has('video|vlog|watch|live')) counts.video = 1;
    if (has('code|snippet|gist|api|developer|dev')) counts.code = 1 + rnd(8, 2);
    if (has('pdf|report|whitepaper|manual')) addAtt('pdf');
    if (has('word|docx|proposal')) addAtt('word');
    if (has('excel|xlsx|budget|sheet')) addAtt('excel');
    if (has('ppt|pptx|slide|deck')) addAtt('ppt');
  }
  let video = null, code = null;
  if (counts.video) {
    const durSec = 200 + rnd(10, 520);
    video = {
      title: meta.core,
      platform: (hit && hit.id === 'video') ? hit.site : meta.site,
      durSec: durSec,
      duration: v5ImpMMSS(durSec),
      frames: 3,
      subs: 520 + rnd(12, 640),
      mb: (4.2 + (parseInt(h.slice(12, 15), 16) % 70) / 10).toFixed(1),
      file: 'video_' + slug + '_01.mp4'
    };
  }
  if (counts.code) code = { blocks: counts.code, lines: 18 + rnd(14, 46) };
  return {
    info: info, meta: meta, hash: h, slug: slug, ext: ext, hit: hit, direct: direct,
    counts: counts, atts: atts, video: video, code: code,
    kb: (42 + (parseInt(h.slice(0, 3), 16) % 90) + (parseInt(h.slice(3, 5), 16) % 10) / 10).toFixed(1),
    ms: 280 + (parseInt(h.slice(5, 9), 16) % 460)
  };
}

/* ── 文档标题 / 规格 ─────────────────────────────────────────── */
function v5ImpMainTitle(meta) { return meta.title; }
function v5ImpVideoTitle(meta) { return clamp('视频笔记 · ' + String(meta.core || '').replace(/^视频笔记[：:·\s]*/, ''), 44); }
function v5ImpCodeTitle(meta) { return clamp('代码片段 · ' + String(meta.core || ''), 44); }
function v5ImpAttTitle(meta, att) {
  const base = String(meta.core || '').replace(/^文档[：:]\s*/, '');
  return clamp(att.meta.typePrefix + ' · ' + base + (att.idx > 1 ? '（' + att.idx + '）' : ''), 44);
}
function v5ImpAttSpec(att) {
  return att.units + ' ' + att.meta.unit + ' · ' + v5ImpFmtSize(att.sizeKb);
}

/* ── 自动排版：Markdown 正文（二级标题作为分块锚点） ───────────── */
function v5ImpCleanBody(s) {
  return String(s || '').replace(/\r\n?/g, '\n').split('\n').map(function (l) { return l.replace(/[ \t]+$/g, ''); })
    .join('\n').replace(/\n{3,}/g, '\n\n').replace(/^\n+|\n+$/g, '');
}

function v5ImpMainBody(info, model, now) {
  const meta = model.meta, c = model.counts;
  const L = [];
  L.push('> 来源：' + info.url + '  ');
  L.push('> 站点：' + meta.site + '（' + info.host + '）· 抓取时间：' + now + '  ');
  L.push('> 自动检测：图 ' + c.image + ' / 文 ' + c.text + ' / 视频 ' + c.video + ' / 代码 ' + c.code + ' / PDF ' + c.pdf + ' / Word ' + c.word + ' / Excel ' + c.excel + ' / PPT ' + c.ppt + '  ');
  L.push('');
  L.push('## 一、正文');
  L.push('');
  L.push('本文来自' + meta.site + '，主题是「' + meta.core + '」。页面正文已由归墟抽取并转为 Markdown：保留原有小节与要点，去掉导航、登录提示、分享按钮和页脚版权等页面噪声，便于检索与引用。');
  L.push('');
  L.push('原文的核心思路，是把散落的资料先统一收进来，再按主题整理成可复用的条目：来源链接、抓取时间和原始附件一并保留，结论与出处可以互相对照。页面里出现的图片、视频、代码块与文档附件，会按内容类型分别抽取，并自动排版为对应的知识库文件。');
  L.push('');
  L.push('阅读时可以先看本节的正文要点，再按需展开下方的配图、视频时间轴、代码或附件清单；每个二级小节都会成为一个可检索的分块，AI 引用时能直接回到对应段落。');
  L.push('');
  let sec = 2;
  if (c.image > 0) {
    L.push('## ' + v5ImpCn(sec++) + '、页面配图（' + c.image + ' 张）');
    L.push('');
    const alts = ['首图 / 封面', '正文示意图', '要点图解', '对比示例', '细节特写', '流程示意', '补充配图'];
    for (let i = 1; i <= c.image; i++) {
      const ft = V5_IMP_FIG_TEXT[(i - 1) % V5_IMP_FIG_TEXT.length];
      L.push('![图 ' + i + ' · ' + alts[(i - 1) % alts.length] + '](附件/fig_' + model.slug + '_' + String(i).padStart(2, '0') + '.jpg)');
      L.push('');
      L.push('图内文字：' + ft.t + '  ');
      L.push('图内元素：' + ft.e + '  ');
      L.push('');
    }
    L.push('图片已按页面顺序保存到条目 `附件/` 目录，正文使用相对路径引用，不依赖外网即可离线阅读。');
    L.push('');
  }
  if (c.video > 0 && model.video) {
    const v = model.video;
    L.push('## ' + v5ImpCn(sec++) + '、视频（' + c.video + ' 段）');
    L.push('');
    L.push('- 视频：' + v.title + ' · ' + v.platform + ' · 时长 ' + v.duration);
    L.push('- 已下载为附件：`附件/' + v.file + '`（约 ' + v.mb + ' MB，随条目保存，离线可播放）；关键帧 ' + v.frames + ' 张已存 `附件/`。');
    L.push('- 视频内容汇总：' + V5_IMP_V_MARKS.map(function (m) { return v5ImpMMSS(Math.floor(v.durSec * m[0])) + ' ' + m[1]; }).join('；') + '。');
    L.push('- 字幕摘录：「大家好，这一期想聊一个很实际的问题：收藏夹里存了几百条资料，真正要用的时候却一条都想不起来。原因通常不是资料不够，而是缺少一套稳定的流程。」（本地转写约 ' + v.subs + ' 字）');
    L.push('- 完整时间轴与字幕见知识库文件《' + v5ImpVideoTitle(meta) + '》。');
    L.push('');
    L.push('![视频关键帧 1](附件/vframe_' + model.slug + '_01.jpg)');
    L.push('');
    L.push('图内文字：「第一步：把资料统一收进本地库」  ');
    L.push('图内元素：讲师半身、PPT 标题页、右下角时间轴、底部字幕条  ');
    L.push('');
  }
  if (c.code > 0) {
    L.push('## ' + v5ImpCn(sec++) + '、代码块（' + c.code + ' 段）');
    L.push('');
    L.push('- 检测到 ' + c.code + ' 段可执行代码示例，已保留语言标记与缩进，单独排版为知识库文件《' + v5ImpCodeTitle(meta) + '》。');
    L.push('- 代码按二级小节拆分，被引用时可精确到片段；涉密凭据与密钥在合规阶段自动脱敏。');
    L.push('');
  }
  if (model.atts.length) {
    L.push('## ' + v5ImpCn(sec++) + '、页面附件（' + model.atts.length + ' 个）');
    L.push('');
    L.push('| 类型 | 文件名 | 规格 | 已排版知识库文件 |');
    L.push('| --- | --- | --- | --- |');
    model.atts.forEach(function (a) {
      L.push('| ' + a.meta.typeLabel + ' | ' + a.filename + ' | ' + v5ImpAttSpec(a) + ' | ' + v5ImpAttTitle(meta, a) + ' |');
    });
    L.push('');
    L.push('附件原件随对应知识文件存入 `附件/` 目录，正文与表格内容已抽取为 Markdown；演示文稿按页整理为大纲，表格按工作表转成 Markdown 表格。');
    L.push('');
    L.push('检测到的 PDF / Word / Excel / PPT 文档已在正文底部「素材补充池 · 附件」生成对应占位格，可继续补充同类原件。');
    L.push('');
  }
  L.push('## ' + v5ImpCn(sec++) + '、提炼要点');
  L.push('');
  L.push('- 来源 URL、站点与抓取时间已写入 frontmatter，可随时回到原文核对。');
  L.push('- 正文、配图、视频、代码与附件按类型分别抽取，统一以二级标题作为分块锚点。');
  L.push('- 图片与附件使用 `附件/` 相对路径，离线可读；网页噪声在排版阶段已去除。');
  return v5ImpCleanBody(L.join('\n'));
}

function v5ImpVideoBody(info, model, now) {
  const meta = model.meta, v = model.video;
  const L = [];
  L.push('> 来源：' + info.url + '  ');
  L.push('> 提取方式：页面内嵌视频 → 本地转写字幕 → 按时间轴整理  ');
  L.push('> 抓取时间：' + now + '  ');
  L.push('');
  L.push('## 一、视频信息');
  L.push('');
  L.push('- 标题：' + v.title);
  L.push('- 平台：' + v.platform);
  L.push('- 时长：' + v.duration);
  L.push('- 字幕：约 ' + v.subs + ' 字（本地转写）');
  L.push('- 关键帧：' + v.frames + ' 张');
  L.push('- 原件：已下载为附件 `附件/' + v.file + '`（约 ' + v.mb + ' MB，离线可播放）');
  L.push('');
  L.push('![视频封面与首帧](附件/vframe_' + model.slug + '_01.jpg)');
  L.push('');
  L.push('图内文字：「知识管理 · 从收藏到复用」  ');
  L.push('图内元素：讲师半身、标题页、底部进度条  ');
  L.push('');
  L.push('## 二、内容汇总');
  L.push('');
  L.push('视频围绕「收集 → 整理 → 使用 → 复盘」四步展开：先把散落在网页、文档和随手记里的资料统一收进本地知识库并保留来源；再用标签、关键词与关系图谱建立联系；需要写方案或复盘时让 AI 引用库内原文；最后建议每周固定花二十分钟整理与备份。');
  L.push('');
  L.push('## 三、时间轴脉络');
  L.push('');
  V5_IMP_V_MARKS.forEach(function (m) { L.push('- ' + v5ImpMMSS(Math.floor(v.durSec * m[0])) + ' ' + m[1]); });
  L.push('');
  L.push('## 四、字幕摘录');
  L.push('');
  L.push('> 大家好，这一期想聊一个很实际的问题：收藏夹里存了几百条资料，真正要用的时候却一条都想不起来。原因通常不是资料不够，而是缺少一套稳定的流程。');
  L.push('');
  L.push('> 第一步是收进来：不管来自网页、文档还是随手记，先统一进入本地知识库，保留来源和时间。第二步是理清楚：用标签和关键词把相关的条目连起来，这里的关键词图谱很直观。第三步是用得上：需要写方案或做复盘时，直接让 AI 引用库里的原文。');
  L.push('');
  L.push('> 最后提醒一句：工具只是帮你减少摩擦，真正让资料变成知识的，是每周固定花二十分钟整理一次。');
  L.push('');
  L.push('## 五、要点');
  L.push('');
  L.push('- 视频内容已转为可检索的文字笔记，支持全文检索与 AI 引用。');
  L.push('- 时间轴便于按主题跳读；字幕摘录保留了口语表达，便于二次整理成正式条目。');
  L.push('- 关键帧图片保存到 `附件/`，与字幕一起还原视频里的重点画面。');
  return v5ImpCleanBody(L.join('\n'));
}

function v5ImpCodeBody(info, model, now) {
  const meta = model.meta, cd = model.code;
  const L = [];
  L.push('> 来源：' + info.url + '  ');
  L.push('> 抓取时间：' + now + '  ');
  L.push('> 代码块：' + cd.blocks + ' 段 · 保留语言标记与缩进  ');
  L.push('');
  L.push('## 一、代码块 1 · JavaScript');
  L.push('');
  L.push('```js');
  L.push('async function importKnowledge(item) {');
  L.push('  const res = await fetch("/api/import", {');
  L.push('    method: "POST",');
  L.push('    headers: { "Content-Type": "application/json" },');
  L.push('    body: JSON.stringify(item)');
  L.push('  });');
  L.push('  return res.json();');
  L.push('}');
  L.push('```');
  L.push('');
  if (cd.blocks > 1) {
    L.push('## 二、代码块 2 · Python');
    L.push('');
    L.push('```python');
    L.push('def build_chunks(text, size=480):');
    L.push('    blocks = [p.strip() for p in text.split("\\n\\n") if p.strip()]');
    L.push('    return [{"index": i + 1, "text": b} for i, b in enumerate(blocks)]');
    L.push('```');
    L.push('');
  }
  L.push('## ' + v5ImpCn(cd.blocks > 1 ? 3 : 2) + '、说明');
  L.push('');
  L.push('- 代码块保留语言标记与缩进，按二级小节切成独立分块，被 AI 引用时可精确到片段。');
  L.push('- 示例代码仅作方法说明；如页面代码含密钥或凭据，合规阶段会自动脱敏为 [已脱敏:凭据]。');
  L.push('- 仓库里的 README、快速上手与目录结构已一并整理进本条目，便于复现与二次开发。');
  return v5ImpCleanBody(L.join('\n'));
}

function v5ImpAttBody(att, model, info, now) {
  const meta = model.meta;
  const base = String(meta.core || '文档').replace(/^文档[：:]\s*/, '');
  const L = [];
  L.push('> 来源：' + info.url + '  ');
  L.push('> 原件：附件/' + att.filename + '（' + v5ImpAttSpec(att) + '，已随条目存入 附件/）  ');
  if (att.key === 'pdf') {
    L.push('> 解析：本地 PDF 解析器提取文本与标题层级，自动排版为 Markdown  ');
    L.push('');
    L.push('## 一、文档信息');
    L.push('');
    L.push('- 标题：' + base);
    L.push('- 页数：' + att.units + ' 页');
    L.push('- 来源：' + meta.site + ' · ' + info.host);
    L.push('- 抓取时间：' + now);
    L.push('');
    L.push('## 二、内容摘录');
    L.push('');
    L.push('文档围绕「' + base + '」展开，分为背景与现状、关键数据与结论、落地建议三部分。开头两页是封面与摘要，直接给出核心结论；随后按章节展开论证，并配有必要图表与注释。');
    L.push('');
    L.push('原文在方法部分给出了可操作的检查清单：先确认适用范围与版本，再逐项核对关键数据，最后把行动项落到负责人和截止时间。涉及口径差异的段落保留了页码线索，方便回到原件复核。');
    L.push('');
    L.push('## 三、要点');
    L.push('');
    L.push('- 引用数据前先核对文档版本与适用范围，避免旧口径混用。');
    L.push('- 关键数字保留页码线索，便于回到 PDF 原件逐条确认。');
    L.push('- 行动项按负责人与截止时间拆分后，可直接在总结页中勾选跟踪。');
  } else if (att.key === 'word') {
    L.push('> 解析：本地 Word 解析器提取标题、段落与列表，自动排版为 Markdown  ');
    L.push('');
    L.push('## 一、文档信息');
    L.push('');
    L.push('- 标题：' + base);
    L.push('- 页数：' + att.units + ' 页');
    L.push('- 来源：' + meta.site + ' · ' + info.host);
    L.push('- 抓取时间：' + now);
    L.push('');
    L.push('## 二、正文摘录');
    L.push('');
    L.push('文档按「目标 — 范围 — 方案 — 排期」四段组织，开头说明要解决的问题与预期结果，接着列出适用边界和需要协同的角色，再给出分阶段实施步骤与验收方式。');
    L.push('');
    L.push('正文中的列表已转为 Markdown 无序列表，表格转为 Markdown 表格；标题层级按原文档的大纲级别保留为二级与三级标题，便于后续分块和引用。');
    L.push('');
    L.push('## 三、要点');
    L.push('');
    L.push('- 关键结论集中在「方案」一节，引用时建议连同适用边界一起摘录。');
    L.push('- 排期与负责人信息已保留在对应段落，可直接拆成总结页行动项。');
    L.push('- 需要盖章或原件的场景，请到条目 附件/ 目录查看 Word 原件。');
  } else if (att.key === 'excel') {
    L.push('> 解析：按工作表读取单元格，自动转换为 Markdown 表格（保留表头与行列顺序）  ');
    L.push('');
    L.push('## 一、工作表 1 · 总览');
    L.push('');
    L.push('| 项目 | Q1 | Q2 | Q3 | Q4 |');
    L.push('| --- | --- | --- | --- | --- |');
    L.push('| 线索数 | 128 | 164 | 201 | 236 |');
    L.push('| 转化率 | 12.5% | 13.8% | 14.6% | 15.2% |');
    L.push('| 交付周期（天） | 18 | 17 | 16 | 15 |');
    L.push('');
    L.push('## 二、工作表 2 · 明细');
    L.push('');
    L.push('| 编号 | 类目 | 金额（元） | 状态 |');
    L.push('| --- | --- | --- | --- |');
    L.push('| A-001 | 内容制作 | 12,800 | 已结算 |');
    L.push('| A-002 | 投放测试 | 8,600 | 进行中 |');
    L.push('| A-003 | 工具订阅 | 3,200 | 已结算 |');
    L.push('');
    L.push('## 三、说明');
    L.push('');
    L.push('- 原件 `附件/' + att.filename + '` 共 ' + att.units + ' 个工作表（' + v5ImpFmtSize(att.sizeKb) + '），其余工作表按同样方式整理为二级小节。');
    L.push('- 表格保留表头与行列顺序，数值以公式计算结果写入，方便检索与复制。');
    L.push('- 每个工作表独立成块，引用时可精确到工作表名称。');
  } else {
    L.push('> 解析：逐页提取标题与要点，自动排版为 Markdown 大纲  ');
    L.push('');
    L.push('## 一、幻灯片 1 · 封面');
    L.push('');
    L.push('- 标题：' + base);
    L.push('- 副标题：项目进展与下一步计划');
    L.push('');
    L.push('## 二、幻灯片 2 · 目录');
    L.push('');
    L.push('- 背景与目标');
    L.push('- 当前进展与关键数据');
    L.push('- 风险与应对');
    L.push('- 下一步计划与分工');
    L.push('');
    L.push('## 三、幻灯片 3 · 关键数据');
    L.push('');
    L.push('- 核心指标按季度持续增长，转化率与交付周期同步改善。');
    L.push('- 重点渠道贡献主要增量，长尾渠道保持稳定。');
    L.push('- 下一阶段聚焦高价值场景，控制投入产出比。');
    L.push('');
    L.push('## 四、幻灯片 4 · 下一步计划');
    L.push('');
    L.push('- 明确目标、里程碑与负责人，按双周复盘进度。');
    L.push('- 需要协调的资源与依赖项已在备注页列出。');
    L.push('');
    L.push('## 五、说明');
    L.push('');
    L.push('- 原件 `附件/' + att.filename + '` 共 ' + att.units + '（' + v5ImpFmtSize(att.sizeKb) + '），其余幻灯片按同样方式整理为大纲。');
    L.push('- 每页要点转换为一个列表小节，备注页中的补充说明已合并到对应页。');
  }
  return v5ImpCleanBody(L.join('\n'));
}

/* ── 由检测结果生成知识库文件草案（供预览 / 合规检查 / 入库） ─────── */
function v5ImpBuildDocs(info, model) {
  const meta = model.meta;
  const now = fmtNow();
  const category = ($('#impCategory') && $('#impCategory').value) || '未分类';
  const summaryOn = !!($('#swSummary') && $('#swSummary').classList.contains('on'));
  const userTags = v5ImpUserTags();
  const siteTag = (meta.tags && meta.tags[1]) || '网页';
  const baseTags = ['外链剪藏', siteTag];
  const c = model.counts;
  const typeTags = V5_IMP_TYPES.filter(function (t) { return c[t.key] > 0 && V5_IMP_TAG[t.key]; }).map(function (t) { return V5_IMP_TAG[t.key]; });
  const docs = [];
  const labelBase = (info.host + info.path).slice(0, 46);

  if (!model.direct) {
    const tags = v5ImpTagPick(baseTags.concat(['图文'], userTags, typeTags), 8);
    docs.push({
      type: 'web', kind: 'url', ext: 'html', label: labelBase,
      title: v5ImpMainTitle(meta), body: v5ImpMainBody(info, model, now),
      tags: tags, category: category, summaryOn: summaryOn, hasSummary: false,
      _imp: { role: 'main', label: '图文主文件', icon: 'i-globe', short: 'WEB', attFile: '' }
    });
  }
  if (c.video > 0 && model.video) {
    docs.push({
      type: 'md', kind: 'url', ext: 'md', label: labelBase.slice(0, 36) + ' · 视频',
      title: v5ImpVideoTitle(meta), body: v5ImpVideoBody(info, model, now),
      tags: v5ImpTagPick(['外链剪藏', siteTag, '视频'].concat(userTags), 8),
      category: category, summaryOn: summaryOn, hasSummary: false,
      _imp: { role: 'video', label: '视频笔记', icon: 'i-video', short: 'MD', attFile: '' }
    });
  }
  if (c.code > 0 && model.code) {
    docs.push({
      type: 'md', kind: 'url', ext: 'md', label: labelBase.slice(0, 36) + ' · 代码',
      title: v5ImpCodeTitle(meta), body: v5ImpCodeBody(info, model, now),
      tags: v5ImpTagPick(['外链剪藏', siteTag, '代码'].concat(userTags), 8),
      category: category, summaryOn: summaryOn, hasSummary: false,
      _imp: { role: 'code', label: '代码片段', icon: 'i-code', short: 'MD', attFile: '' }
    });
  }
  model.atts.forEach(function (att) {
    const dm = att.meta;
    docs.push({
      type: dm.type, kind: 'url', ext: dm.ext,
      label: labelBase.slice(0, 32) + ' · 附件/' + att.filename,
      title: v5ImpAttTitle(meta, att), body: v5ImpAttBody(att, model, info, now),
      tags: v5ImpTagPick(['外链剪藏', siteTag, dm.typeLabel].concat(userTags), 8),
      category: category, summaryOn: summaryOn, hasSummary: false,
      _imp: { role: 'att', label: dm.typeLabel + ' 文档', icon: dm.icon, short: dm.short, attFile: att.filename }
    });
  });
  return docs;
}

/* ── 导入弹窗里的预览（多个知识库文件 manifest） ───────────────── */
function v5ImpPreviewText(docs) {
  const date = fmtNow(), ymd = date.slice(0, 10).replace(/-/g, ''), total = docs.length;
  const L = ['# 自动排版结果：将写入 ' + total + ' 个知识库文件（提交后先做 16 项合规检查）'];
  docs.forEach(function (d, i) {
    const chunks = buildChunks({ id: 'draft', body: d.body }).length;
    const topic = d.tags[0] || (d.category === '未分类' ? '待整理' : '通用');
    L.push('');
    L.push('── 文件 ' + (i + 1) + '/' + total + ' · ' + (d._imp ? d._imp.label : '知识文件') + ' ──');
    L.push('---');
    L.push('id: kb_' + ymd + '_（入库时生成 8 位随机码）');
    L.push('schema_version: "3.0"');
    L.push('title: ' + d.title);
    L.push('type: ' + d.type);
    L.push('category: ' + d.category);
    L.push('topic: ' + topic);
    L.push('tags: [' + d.tags.join(', ') + ']');
    L.push('source: { kind: ' + d.kind + ', label: ' + d.label + ' }');
    L.push('stats: { chars: ' + plainChars(d.body) + ', chunks: ' + chunks + ' }');
    L.push('---');
    L.push('存放位置：data/知识库/' + LIB_NAME + '/' + (CAT_DIR[d.category] || '00_收件箱') + '/' + topic + '/' + ymd + '_' + cleanFolderTitle(d.title) + '__kb_…/');
  });
  return L.join('\n');
}

/* ── 结果卡片渲染 ────────────────────────────────────────────── */
function v5ImpDoneHtml(model, docs) {
  const c = model.counts;
  const chips = V5_IMP_TYPES.map(function (t) {
    const n = c[t.key] || 0;
    return '<span class="v5imp-t' + (n > 0 ? ' on' : '') + '" title="' + esc(t.full + (n > 0 ? '：检测到 ' + n + ' 处' : '：未检出')) + '">'
      + '<svg class="ic"><use href="#' + t.icon + '"/></svg>' + esc(t.name) + '<i>' + n + '</i></span>';
  }).join('');
  const rows = docs.map(function (d) {
    const im = d._imp || {};
    const chars = plainChars(d.body);
    const chunks = buildChunks({ id: 'draft', body: d.body }).length;
    const sub = esc(im.label || '知识文件') + ' · 约 ' + chars + ' 字 · ' + chunks + ' 个分块' + (im.attFile ? ' · 原件已存 附件/' + esc(im.attFile) : '');
    return '<div class="v5imp-doc">'
      + '<span class="v5imp-dic"><svg class="ic"><use href="#' + (im.icon || 'i-doc') + '"/></svg></span>'
      + '<div class="v5imp-dtx"><b>' + esc(d.title) + '</b><span>' + sub + '</span></div>'
      + '<em class="v5imp-dtype">' + esc(im.short || String(d.type || '').toUpperCase()) + '</em>'
      + '</div>';
  }).join('');
  return '<div class="v5imp-card">'
    + '<div class="v5imp-top">'
    +   '<div class="v5imp-tl"><span class="v5imp-ok"><svg class="ic"><use href="#i-check"/></svg></span>'
    +     '<div class="v5imp-tx"><b>检测完成 · 已自动排版 ' + docs.length + ' 个知识库文件</b>'
    +       '<span>' + esc(model.meta.site) + ' · ' + esc(model.info.host) + ' · 200 OK · 静态 · ' + model.kb + ' KB · ' + model.ms + ' ms · 已识别 ' + V5_IMP_TYPES.filter(function (t) { return c[t.key] > 0; }).length + '/8 类内容</span></div>'
    +   '</div>'
    +   '<button type="button" class="v5imp-redo" data-v5imp="refetch" title="重新检测并排版"><svg class="ic"><use href="#i-refresh"/></svg>重新检测</button>'
    + '</div>'
    + '<div class="v5imp-types">' + chips + '</div>'
    + '<div class="v5imp-docs-h"><b>自动排版结果</b><span>正文转 Markdown · 图片与附件存 附件/ · 视频转字幕 · 代码保留语言；下一步「检查并导入」统一送 16 项合规检查</span></div>'
    + '<div class="v5imp-docs">' + rows + '</div>'
    + '</div>';
}

function v5ImpPaint(run) {
  const list = $('#v5ImpSteps'); if (!list) return;
  list.querySelectorAll('.lk-step').forEach(function (li, j) {
    li.className = 'lk-step' + (j < run.i ? ' done' : j === run.i ? ' active' : '');
    const st = li.querySelector('.lk-st'); if (!st) return;
    if (j < run.i) st.innerHTML = '<svg class="ic"><use href="#i-check"/></svg>完成';
    else if (j === run.i) st.innerHTML = '<i class="lk-spin"></i>' + (run.words[j] || '处理中');
    else st.textContent = '等待';
  });
  const total = run.total || 4;
  const bar = $('#v5ImpBar'); if (bar) bar.style.width = Math.round(4 + run.i * (96 / total)) + '%';
}

function v5ImpRenderBox() {
  const box = $('#v5ImpBox'); if (!box) return;
  if (state.importTab !== 'url') { box.hidden = true; return; }
  const st = V5.imp && V5.imp.status;
  if (st === 'fetching' && V5.imp.run) {
    const run = V5.imp.run;
    box.hidden = false;
    box.innerHTML = '<div class="v5imp-prog">'
      + '<div class="v5imp-phead"><div><b>正在检测页面内容并自动排版</b><span>' + esc(run.info.host) + ' · 单页抓取 · 不递归 · 不登录</span></div><span class="v5imp-pmeta">检测 8 类内容</span></div>'
      + '<div class="lk-prog"><i id="v5ImpBar" style="width:4%"></i></div>'
      + '<ol class="lk-steps" id="v5ImpSteps">' + run.steps.map(function (s, i) {
          return '<li class="lk-step"><span class="lk-no">' + (i + 1) + '</span><div class="lk-stx"><b>' + esc(s.t) + '</b><span>' + esc(s.d) + '</span></div><em class="lk-st">等待</em></li>';
        }).join('') + '</ol>'
      + '<div class="lk-note">检测结果会自动排版为 Markdown + YAML 元信息的知识库文件；完成后可核对文件清单，再点「检查并导入」。</div>'
      + '</div>';
    v5ImpPaint(run);
    return;
  }
  if (st === 'done' && V5.imp.info && V5.imp.model && V5.imp.docs && V5.imp.docs.length) {
    box.hidden = false;
    box.innerHTML = v5ImpDoneHtml(V5.imp.model, V5.imp.docs);
    return;
  }
  box.hidden = true; box.innerHTML = '';
}

function v5ImpSyncCtas() {
  const urlTab = state.importTab === 'url';
  const st = V5.imp && V5.imp.status;
  const btn = $('#btnFetch'), di = $('#btnDoImport');
  if (btn) {
    if (urlTab && st === 'fetching') { btn.disabled = true; btn.textContent = '检测中…'; btn.classList.add('is-busy'); }
    else { btn.disabled = false; btn.textContent = '抓取素材'; btn.classList.remove('is-busy'); }
  }
  if (di) {
    const busy = urlTab && st === 'fetching';
    di.disabled = busy;
    if (urlTab && st === 'done' && V5.imp.docs && V5.imp.docs.length) {
      di.innerHTML = '<svg class="ic"><use href="#i-check"/></svg>检查并导入（' + V5.imp.docs.length + ' 个文件）';
    } else {
      di.innerHTML = '<svg class="ic"><use href="#i-check"/></svg>检查并导入';
    }
  }
}

/* ── 预览刷新：URL 页签下替换为「自动排版结果」清单 ─────────────── */
function v5ImpRefresh() {
  if (state.importTab !== 'url') return;
  v5ImpEnsureDom();
  const info = v5ImpCurInfo();
  const cur = info ? info.url : '';
  if (V5.imp && (V5.imp.status === 'done' || V5.imp.status === 'fetching') && V5.imp.urlKey && cur !== V5.imp.urlKey) v5ImpReset();
  const pv = $('#impPreview'), lb = $('.imp-preview-label');
  if (V5.imp && V5.imp.status === 'done' && info && V5.imp.urlKey === cur && V5.imp.model) {
    V5.imp.info = info;
    V5.imp.docs = v5ImpBuildDocs(info, V5.imp.model);
    if (pv) pv.textContent = v5ImpPreviewText(V5.imp.docs);
    if (lb) lb.textContent = '将写入的数据（' + V5.imp.docs.length + ' 个知识库文件 · frontmatter 预览）';
  } else if (V5.imp && V5.imp.status === 'fetching') {
    if (pv) pv.textContent = '正在检测页面内容并自动排版…';
    if (lb) lb.textContent = '将写入的数据（frontmatter 预览）';
  } else {
    __v5OrigRenderImpPreview();
    if (lb) lb.textContent = '将写入的数据（frontmatter 预览）';
  }
  v5ImpRenderBox();
  v5ImpSyncCtas();
}

/* ── 抓取 / 检测 / 自动排版主流程 ─────────────────────────────── */
function v5ImpRun(info, opts) {
  v5ImpEnsureDom();
  const token = (V5.imp.token || 0) + 1;
  const model = v5ImpAnalyze(info);
  V5.imp = { urlKey: info.url, info: info, status: 'fetching', token: token, model: model, docs: [], run: null, opts: opts || {} };
  const run = {
    token: token, info: info, model: model, opts: opts || {}, i: 0, total: 4,
    words: ['检查中', '检测中', '抽取中', '排版中'], alive: true, timers: [],
    steps: [
      { t: '链接与出站策略检查', d: '协议 ' + (info.url.indexOf('https:') === 0 ? 'https' : 'http') + ' · robots 允许 · 非内网 · 单页抓取' },
      { t: '检测页面内容（8 类）', d: '扫描 图 / 文 / 视频 / 代码 / PDF / Word / Excel / PPT' },
      { t: '抽取并本地化', d: '正文转 Markdown · 配图与附件存 附件/ · 视频转字幕 · 代码保留语言' },
      { t: '自动排版知识库文件', d: '生成 frontmatter / 二级标题分块 / 标签与摘要，准备送入 16 项合规检查' }
    ]
  };
  V5.imp.run = run;
  renderImpPreview();
  pushAppLog('web_fetch_start', '抓取网页内容：' + info.host + '（单页 · 静态优先 · 不递归）', { feature: 'import', page: 'modal-import', silent: true, details: { url_host: info.host, url: info.url, mode: 'single', purpose: 'auto_typeset_import' } });
  const durations = [340, 520, 540, 480];
  const tick = function (step) {
    run.timers.push(setTimeout(function () {
      if (V5.imp.token !== token || state.modal !== 'import' || state.importTab !== 'url') {
        if (V5.imp.token === token) {
          v5ImpReset();
          const box = $('#v5ImpBox'); if (box) { box.hidden = true; box.innerHTML = ''; }
          const pv = $('#impPreview'); if (pv && state.modal === 'import') renderImpPreview();
        }
        return;
      }
      run.i = step + 1;
      v5ImpPaint(run);
      if (run.i < run.steps.length) { tick(step + 1); return; }
      pushAppLog('web_fetch_done', '抓取完成：' + info.host + ' · 200 OK · 静态 · ' + model.kb + ' KB · ' + model.ms + ' ms', { feature: 'import', page: 'modal-import', silent: true, details: { url_host: info.host, page_type: model.meta.kind, bytes: Math.round(model.kb * 1024), render_mode: 'static', elapsed_ms: model.ms } });
      V5.imp.status = 'done';
      V5.imp.model = model;
      V5.imp.docs = v5ImpBuildDocs(info, model);
      V5.imp.run = null;
      const c = model.counts;
      pushAppLog('imp_url_detect', '检测页面内容（8 类）：图 ' + c.image + ' / 文 ' + c.text + ' / 视频 ' + c.video + ' / 代码 ' + c.code + ' / PDF ' + c.pdf + ' / Word ' + c.word + ' / Excel ' + c.excel + ' / PPT ' + c.ppt, { feature: 'import', page: 'modal-import', silent: true, details: { url_host: info.host, counts: c } });
      pushAppLog('imp_url_typeset', '自动排版为 ' + V5.imp.docs.length + ' 个知识库文件：' + V5.imp.docs.map(function (d) { return '「' + d.title + '」(' + d.type + ')'; }).join('、'), { feature: 'import', page: 'modal-import', silent: true, details: { url_host: info.host, files: V5.imp.docs.map(function (d) { return { title: d.title, type: d.type, chars: plainChars(d.body) }; }) } });
      if (run.opts && run.opts.autoImport) {
        const docs = V5.imp.docs;
        toast('已检测并自动排版 ' + docs.length + ' 个知识库文件，进入合规检查');
        openCompliance(docs);
        const cb = $('#cmpBody'); if (cb) cb.scrollTop = 0;
        const cm = $('#modal-compliance'); if (cm) { const b = cm.querySelector('.modal-body'); if (b) b.scrollTop = 0; }
      } else {
        renderImpPreview();
        toast('已检测并自动排版为 ' + V5.imp.docs.length + ' 个知识库文件：点「检查并导入」送合规检查');
      }
    }, durations[step]));
  };
  tick(0);
}

function v5ImpRequest(info, opts) {
  if (isSensitive()) {
    toast('敏感库已禁用外部采集入口（网页抓取）；本地文件与粘贴文本不受影响');
    pushAppLog('egress_blocked', '拒绝出站抓取：敏感库「' + curLib().name + '」· 目标主机 ' + info.host + '（未访问）', { feature: 'import', page: 'modal-import', silent: true, details: { purpose: 'web_fetch', code: 'library_sensitive', host: info.host } });
    return;
  }
  if (info.isPrivate) {
    toast('出于安全与合规，内网 / 本机地址不抓取：' + info.host);
    pushAppLog('egress_blocked', '拒绝出站抓取：内网 / 本机地址 ' + info.host + '（未访问）', { feature: 'import', page: 'modal-import', silent: true, details: { purpose: 'web_fetch', code: 'private_host', host: info.host } });
    return;
  }
  if (!AI.on) {
    info.mode = 'import'; info._impOpts = opts || {};
    V5.pendingLink = info;
    v5ShowLinkGate(info);
    return;
  }
  v5ImpRun(info, opts || {});
}

function v5ImpGateContinue(info, opts) {
  v5HideMyModals();
  state.importTab = 'url';
  const iu = $('#impUrl'); if (iu) iu.value = info.raw || info.url;
  openModal('import');
  try { setImpTab('url'); } catch (e) { /* ignore */ }
  v5ImpEnsureDom();
  v5ImpRun(info, opts || {});
}

function v5ImpFetchClick() {
  if (V5.imp && V5.imp.status === 'fetching') return;
  const raw = ($('#impUrl') && $('#impUrl').value || '').trim();
  if (!raw) {
    toast('请先填写以 http:// 或 https:// 开头的网页链接');
    const iu = $('#impUrl'); if (iu) iu.focus();
    return;
  }
  const info = v5UrlInfo(raw);
  if (!info) { toast('请填写以 http:// 或 https:// 开头的网页链接'); return; }
  v5ImpRequest(info, { autoImport: false });
}

function v5ImpDoImport() {
  if (V5.imp && V5.imp.status === 'fetching') { toast('正在检测并自动排版，请稍候…'); return; }
  const raw = ($('#impUrl') && $('#impUrl').value || '').trim();
  if (!raw) { toast('请先填写网页链接，或点「抓取素材」自动检测'); return; }
  const info = v5UrlInfo(raw);
  if (!info) { toast('请填写以 http:// 或 https:// 开头的网页链接'); return; }
  if (V5.imp && V5.imp.status === 'done' && V5.imp.urlKey === info.url && V5.imp.model) {
    V5.imp.info = info;
    V5.imp.docs = v5ImpBuildDocs(info, V5.imp.model);
    if (!V5.imp.docs.length) { toast('没有可导入的内容，请重新抓取'); return; }
    openCompliance(V5.imp.docs);
    const cb = $('#cmpBody'); if (cb) cb.scrollTop = 0;
    const cm = $('#modal-compliance'); if (cm) { const b = cm.querySelector('.modal-body'); if (b) b.scrollTop = 0; }
    return;
  }
  v5ImpRequest(info, { autoImport: true });
}

function v5ImpAct(act, el) {
  if (V5.imp && V5.imp.status === 'fetching') return;
  if (act === 'demo') {
    const iu = $('#impUrl'); if (!iu) return;
    iu.value = (el && el.dataset && el.dataset.url) || '';
    v5ImpReset();
    renderImpPreview();
    v5ImpFetchClick();
    return;
  }
  if (act === 'refetch') {
    v5ImpReset();
    renderImpPreview();
    v5ImpFetchClick();
    return;
  }
}

/* ── 覆盖：导入预览（URL 页签走自动排版清单；其它页签保持原逻辑） ── */
const __v5OrigRenderImpPreview = renderImpPreview;
renderImpPreview = function () {
  if (state.importTab === 'url') { v5ImpRefresh(); return; }
  __v5OrigRenderImpPreview();
  v5ImpSyncCtas();
  const box = $('#v5ImpBox'); if (box) { box.hidden = true; box.innerHTML = ''; }
};

/* ── 日志动作标签 ─────────────────────────────────────────────── */
if (typeof ACTIONS !== 'undefined') {
  Object.assign(ACTIONS, {
    web_fetch_start: { label: '开始抓取网页', cls: 'read' },
    web_fetch_done: { label: '抓取网页完成', cls: 'read' },
    imp_url_detect: { label: '检测页面内容', cls: 'read' },
    imp_url_typeset: { label: '自动排版入库文件', cls: 'create' }
  });
}
