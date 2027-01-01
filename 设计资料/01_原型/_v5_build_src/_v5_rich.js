/* ═══════════════════════════════════════════════════════════════
   v5 · 正文素材呈现与总结页图文拆解（加载顺序最后，覆盖渲染后增强）
   1) Markdown 图片语法 → 真实图片卡片（图在上、图内文字/元素在下方）
   2) 正文底部「素材补充池」：图片 / 视频 / 附件 三组占位格，一行 6 格，
      占满最后一格时自动生成下一行（再满再长，依此类推）
   3) 总结页「图文素材拆解」：配图 + 图内文字、视频附件与内容汇总、
      检测到的 PDF / Word / Excel / PPT 文档 → 附件占位池
   4) 详情标头固定：面包屑操作行 + 标签栏固定在顶部，仅下方数据区滚动
   说明：原型不读取真实图片文件，配图与缩略图使用内置 SVG 示意。
   ═══════════════════════════════════════════════════════════════ */
V5.pool = V5.pool || {};

const V5R_COLS = 6;
const V5R_KINDS = {
  image:  { name: '图片', ph: '图片占位框', icon: 'i-img',   add: '添加图片素材' },
  video:  { name: '视频', ph: '视频占位框', icon: 'i-video', add: '添加视频素材' },
  attach: { name: '附件', ph: '附件占位框', icon: 'i-doc',   add: '添加附件素材' }
};

/* ── SVG 演示配图（不联网，data URI 内联） ───────────────────── */
function v5RHash(str) {
  let h = 2166136261;
  for (let i = 0; i < str.length; i++) { h ^= str.charCodeAt(i); h = Math.imul(h, 16777619) >>> 0; }
  return h >>> 0;
}
function v5RImageSvg(h, seed) {
  const pal = [
    ['#F4E6CF', '#D8B486', '#B87C3D', '#4A3622'],
    ['#E9ECE2', '#C5CDB8', '#76866A', '#2F3A2C'],
    ['#ECE6F1', '#C9BEDA', '#8775A3', '#372F45'],
    ['#F4E2DC', '#DDB7A8', '#B36B52', '#4A2D23'],
    ['#E1E8F0', '#B0C2D4', '#5C7892', '#253544'],
    ['#F1EAD7', '#D7C394', '#AE8844', '#43361E']
  ];
  const p = pal[h % pal.length];
  const n = (Math.abs(seed || 0) % 7) + 1;
  const num = ('0' + n).slice(-2);
  const kind = h % 3;
  let prod = '';
  if (kind === 0) {
    prod = '<rect x="350" y="154" width="100" height="228" rx="26" fill="' + p[3] + '" opacity=".86"/>'
      + '<rect x="378" y="112" width="44" height="52" rx="10" fill="' + p[2] + '"/>'
      + '<rect x="367" y="238" width="66" height="38" rx="8" fill="' + p[0] + '" opacity=".9"/>'
      + '<circle cx="400" cy="206" r="16" fill="' + p[0] + '" opacity=".7"/>';
  } else if (kind === 1) {
    prod = '<rect x="286" y="118" width="228" height="252" rx="34" fill="' + p[3] + '" opacity=".86"/>'
      + '<rect x="318" y="150" width="164" height="188" rx="18" fill="' + p[0] + '" opacity=".92"/>'
      + '<circle cx="400" cy="218" r="42" fill="' + p[2] + '" opacity=".85"/>'
      + '<rect x="346" y="286" width="108" height="12" rx="6" fill="' + p[3] + '" opacity=".5"/>'
      + '<rect x="346" y="306" width="64" height="8" rx="4" fill="' + p[3] + '" opacity=".32"/>';
  } else {
    prod = '<rect x="262" y="132" width="132" height="212" rx="20" fill="' + p[3] + '" opacity=".8" transform="rotate(-7 328 238)"/>'
      + '<rect x="402" y="144" width="142" height="212" rx="20" fill="' + p[2] + '" opacity=".88" transform="rotate(6 473 250)"/>'
      + '<circle cx="330" cy="214" r="34" fill="' + p[0] + '" opacity=".85"/>'
      + '<rect x="432" y="186" width="84" height="74" rx="12" fill="' + p[0] + '" opacity=".9"/>'
      + '<rect x="432" y="276" width="84" height="12" rx="6" fill="' + p[0] + '" opacity=".65"/>';
  }
  return '<svg xmlns="http://www.w3.org/2000/svg" width="800" height="500" viewBox="0 0 800 500">'
    + '<defs>'
    + '<linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="' + p[0] + '"/><stop offset="1" stop-color="' + p[1] + '"/></linearGradient>'
    + '<radialGradient id="gl" cx=".24" cy=".18" r=".75"><stop offset="0" stop-color="#fff" stop-opacity=".6"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></radialGradient>'
    + '</defs>'
    + '<rect width="800" height="500" fill="url(#bg)"/>'
    + '<rect width="800" height="500" fill="url(#gl)"/>'
    + '<circle cx="676" cy="86" r="150" fill="' + p[2] + '" opacity=".22"/>'
    + '<circle cx="96" cy="432" r="120" fill="' + p[3] + '" opacity=".10"/>'
    + '<rect x="38" y="36" width="112" height="28" rx="14" fill="#fff" opacity=".6"/>'
    + '<text x="94" y="55" text-anchor="middle" font-family="PingFang SC,Microsoft YaHei,sans-serif" font-size="13" font-weight="700" fill="' + p[3] + '" letter-spacing="1.5">配图示意</text>'
    + '<text x="50" y="466" font-family="Georgia,Times New Roman,serif" font-size="112" font-weight="700" fill="#fff" opacity=".5">' + num + '</text>'
    + prod
    + '<text x="752" y="462" text-anchor="end" font-family="PingFang SC,Microsoft YaHei,sans-serif" font-size="13" fill="' + p[3] + '" opacity=".55" letter-spacing="2">VISUAL NOTE ' + num + '</text>'
    + '</svg>';
}
function v5RVideoSvg(h) {
  return '<svg xmlns="http://www.w3.org/2000/svg" width="800" height="450" viewBox="0 0 800 450">'
    + '<defs><linearGradient id="vbg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#1C2128"/><stop offset=".55" stop-color="#2C333D"/><stop offset="1" stop-color="#454E5B"/></linearGradient>'
    + '<radialGradient id="vgl" cx=".7" cy=".2" r=".8"><stop offset="0" stop-color="#DDB358" stop-opacity=".22"/><stop offset="1" stop-color="#DDB358" stop-opacity="0"/></radialGradient></defs>'
    + '<rect width="800" height="450" fill="url(#vbg)"/><rect width="800" height="450" fill="url(#vgl)"/>'
    + '<rect x="300" y="104" width="200" height="196" rx="18" fill="#fff" opacity=".06"/>'
    + '<circle cx="400" cy="200" r="54" fill="#fff" opacity=".92"/>'
    + '<path d="M386 176 L428 200 L386 224 Z" fill="#1C2128"/>'
    + '<rect x="92" y="58" width="140" height="28" rx="14" fill="#fff" opacity=".12"/>'
    + '<text x="162" y="77" text-anchor="middle" font-family="PingFang SC,Microsoft YaHei,sans-serif" font-size="13" font-weight="700" fill="#E9C989" letter-spacing="1.2">视频关键帧</text>'
    + '<rect x="92" y="374" width="616" height="4" rx="2" fill="#fff" opacity=".18"/>'
    + '<rect x="92" y="374" width="228" height="4" rx="2" fill="#DDB358"/>'
    + '<circle cx="320" cy="376" r="7" fill="#fff"/>'
    + '<text x="92" y="410" font-family="PingFang SC,Microsoft YaHei,sans-serif" font-size="13" fill="#fff" opacity=".62">01 / 演示视频帧</text>'
    + '</svg>';
}
function v5MockImageSrc(src, alt, seed) {
  const key = String((src || '') + '|' + (alt || '') + '|' + (seed || 0));
  const h = v5RHash(key);
  const isVideo = /vframe_|video_|视频|\.mp4/i.test(key);
  const svg = isVideo ? v5RVideoSvg(h) : v5RImageSvg(h, seed == null ? h : seed);
  return 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg);
}

/* ── Markdown 图片 → 图片卡片（图在上，图注与图内文字在下） ───── */
const V5R_IMG_LINE_RE = /^!\[([^\]]*)\]\(([^)\s]+)(?:\s+["'][^"']*["'])?\)$/;
const V5R_FIG_DESC_RE = /^(图内文字|图内元素|图注)[：:]\s*/;

function v5RParseFigures(body) {
  const lines = String(body || '').replace(/\r/g, '').split('\n');
  const figs = [];
  for (let i = 0; i < lines.length; i++) {
    const m = lines[i].trim().match(V5R_IMG_LINE_RE);
    if (!m) continue;
    const desc = [];
    let j = i + 1;
    while (j < lines.length) {
      const t = lines[j].trim();
      if (!t) { j++; continue; }
      if (V5R_FIG_DESC_RE.test(t)) { desc.push(t.replace(V5R_FIG_DESC_RE, '')); j++; continue; }
      break;
    }
    figs.push({ alt: m[1], src: m[2], desc: desc.join('；') });
    i = j - 1;
  }
  return figs;
}
function v5RFigureHtml(alt, src, desc, idx) {
  const isVid = /vframe_|video_|视频|\.mp4/i.test(String(alt || '') + ' ' + String(src || ''));
  const img = v5MockImageSrc(src, alt, idx || 0);
  return '<figure class="md-fig' + (isVid ? ' is-video' : '') + '">'
    + '<div class="md-fig-frame"><img src="' + img + '" alt="' + esc(alt || '配图') + '">'
    + (isVid ? '<span class="md-fig-badge"><svg class="ic"><use href="#i-video"/></svg>视频关键帧</span>' : '')
    + '</div>'
    + '<figcaption><b>' + esc(alt || ('图 ' + ((idx || 0) + 1))) + '</b>'
    + (desc ? '<span>' + esc(desc) + '</span>' : '')
    + '</figcaption></figure>';
}

/* 覆盖 mdToHtml：先抽出图片块与紧随其后的图内文字，再交给原 v4 Markdown 渲染器 */
const V5R_baseMdToHtml = mdToHtml;
mdToHtml = function (src) {
  const lines = String(src == null ? '' : src).replace(/\r/g, '').split('\n');
  const figs = [];
  const out = [];
  for (let i = 0; i < lines.length; i++) {
    const m = lines[i].trim().match(V5R_IMG_LINE_RE);
    if (!m) { out.push(lines[i]); continue; }
    const desc = [];
    let j = i + 1;
    while (j < lines.length) {
      const t = lines[j].trim();
      if (!t) { j++; continue; }
      if (V5R_FIG_DESC_RE.test(t)) { desc.push(t.replace(V5R_FIG_DESC_RE, '')); j++; continue; }
      break;
    }
    const idx = figs.length;
    figs.push({ alt: m[1], src: m[2], desc: desc.join('；'), idx: idx });
    out.push('', 'V5RFIGTOKEN' + idx + 'X', '');
    i = j - 1;
  }
  let html = V5R_baseMdToHtml(out.join('\n'));
  figs.forEach(function (f) {
    const tok = 'V5RFIGTOKEN' + f.idx + 'X';
    const fig = v5RFigureHtml(f.alt, f.src, f.desc, f.idx);
    html = html.replace('<p>' + tok + '</p>', fig).replace(tok, fig);
  });
  return html;
};

/* ── 素材补充池：图片 / 视频 / 附件，每行 6 格；占满最后一格自动长出新一行 ── */
function v5PoolState(item) {
  if (!V5.pool[item.id]) V5.pool[item.id] = { image: 0, video: 0, attach: 0 };
  return V5.pool[item.id];
}
function v5PoolFilledSlot(kind, i) {
  const km = V5R_KINDS[kind];
  const no = ('0' + (i + 1)).slice(-2);
  let thumb;
  if (kind === 'image') {
    thumb = '<img src="' + v5MockImageSrc('附件/补充图片_' + no + '.jpg', '补充图片 ' + no, i) + '" alt="补充图片 ' + no + '">';
  } else if (kind === 'video') {
    thumb = '<img src="' + v5MockImageSrc('附件/补充视频_' + no + '.mp4', '补充视频 ' + no, i) + '" alt="补充视频 ' + no + '">';
  } else {
    thumb = '<span class="mp-doc-ic"><svg class="ic"><use href="#i-doc"/></svg></span>';
  }
  return '<div class="mp-slot is-full is-' + kind + '">'
    + '<div class="mp-thumb">' + thumb + '</div>'
    + '<span class="mp-name">' + km.name + ' ' + no + '</span>'
    + '<button type="button" class="mp-rm" data-v5pool-rm="' + kind + ':' + i + '" title="移除这个占位素材" aria-label="移除' + km.name + ' ' + no + '"><svg class="ic"><use href="#i-close"/></svg></button>'
    + '</div>';
}
function v5PoolGroupHtml(item, kind) {
  const st = v5PoolState(item);
  const n = st[kind] || 0;
  const rows = Math.floor(n / V5R_COLS) + 1;
  const total = rows * V5R_COLS;
  const km = V5R_KINDS[kind];
  let slots = '';
  for (let i = 0; i < total; i++) {
    if (i < n) {
      slots += v5PoolFilledSlot(kind, i);
    } else {
      slots += '<button type="button" class="mp-slot is-empty is-' + kind + '" data-v5pool-add="' + kind + '" title="' + km.add + '（演示：点击填入一个占位素材）">'
        + '<svg class="ic"><use href="#' + km.icon + '"/></svg>'
        + '<span>' + km.ph + '</span>'
        + '</button>';
    }
  }
  return '<div class="mp-group is-' + kind + '" data-mp-kind="' + kind + '">'
    + '<div class="mp-label"><b>' + km.name + '</b><span>' + rows + ' 行 · ' + total + ' 格 · 已用 ' + n + '</span></div>'
    + '<div class="mp-grid" style="--mp-cols:' + V5R_COLS + '">' + slots + '</div>'
    + '</div>';
}
function v5PoolHtml(item, onlyKind, title) {
  const kinds = onlyKind ? [onlyKind] : ['image', 'video', 'attach'];
  const st = v5PoolState(item);
  let count = '';
  if (onlyKind) {
    count = V5R_KINDS[onlyKind].name + ' ' + (st[onlyKind] || 0) + ' 格';
  } else {
    count = '图片 ' + (st.image || 0) + ' · 视频 ' + (st.video || 0) + ' · 附件 ' + (st.attach || 0);
  }
  return '<section class="md-pool' + (onlyKind ? ' is-mini' : '') + '" id="' + (onlyKind ? 'v5SumPool' : 'v5Pool') + '" data-v5pool-item="' + esc(item.id) + '" data-v5pool-kinds="' + kinds.join(',') + '"' + (onlyKind ? ' data-v5pool-title="' + esc(title || '附件占位池') + '"' : '') + '>'
    + '<div class="mp-head"><div><h3>' + esc(onlyKind ? (title || '附件占位池') : '素材补充池') + '</h3>'
    + '<p>点击空占位框补充素材 · 一行 ' + V5R_COLS + ' 格，占满最后一格会自动生成下一行</p></div>'
    + '<span class="mp-count">' + count + '</span></div>'
    + kinds.map(function (k) { return v5PoolGroupHtml(item, k); }).join('')
    + '</section>';
}
function v5RefreshPools() {
  const item = ITEMS.find(function (i) { return i.id === state.selectedId; });
  if (!item) return;
  Array.prototype.forEach.call(document.querySelectorAll('.md-pool[data-v5pool-item]'), function (el) {
    const kinds = String(el.dataset.v5poolKinds || '').split(',').filter(Boolean);
    const only = kinds.length === 1 ? kinds[0] : null;
    const tmp = document.createElement('div');
    tmp.innerHTML = v5PoolHtml(item, only, el.dataset.v5poolTitle || '附件占位池');
    const fresh = tmp.firstElementChild;
    if (fresh && el.parentNode) el.parentNode.replaceChild(fresh, el);
  });
  v5RichSyncTabs();
}

/* ── 总结页图文素材拆解：配图 + 图内文字 / 视频汇总 / 文档附件占位池 ── */
function v5RParseDocs(item) {
  const docs = [];
  const seen = {};
  String(item.body || '').split('\n').forEach(function (ln) {
    const m = ln.trim().match(/^\|\s*(PDF|Word|Excel|PPT)\s*\|\s*([^|]+?)\s*\|\s*([^|]*?)\s*\|\s*([^|]*?)\s*\|$/);
    if (!m) return;
    const k = m[1] + '|' + m[2];
    if (seen[k]) return; seen[k] = 1;
    docs.push({ type: m[1], name: m[2], spec: m[3] });
  });
  return docs;
}
function v5RVideoInfo(item) {
  let file = '', line = '';
  const summary = [], subs = [];
  String(item.body || '').replace(/\r/g, '').split('\n').forEach(function (ln) {
    const t = ln.trim();
    if (!file && /附件\/video_[A-Za-z0-9_\-]+\.mp4/.test(t)) {
      file = (t.match(/附件\/video_[A-Za-z0-9_\-]+\.mp4/) || [''])[0];
      line = t.replace(/^[-*]\s*/, '');
    }
    if (/^[-*]?\s*视频内容汇总[：:]/.test(t)) summary.push(t.replace(/^[-*]\s*/, ''));
    if (/^[-*]?\s*字幕摘录[：:]/.test(t)) subs.push(t.replace(/^[-*]\s*/, ''));
  });
  if (!file && !summary.length) return null;
  return { file: file, line: line, summary: summary, subs: subs };
}
function v5SumRichHtml(item) {
  const figs = v5RParseFigures(item.body);
  const vid = v5RVideoInfo(item);
  const docs = v5RParseDocs(item);
  if (!figs.length && !vid && !docs.length) return '';
  let h = '<section class="sum-sec v5sum-rich" id="v5SumRich">'
    + '<h3>图文素材拆解</h3>'
    + '<p class="v5sum-lead">从正文素材中拆出图片、视频与文档：图片在上、对应文字在下；视频已下载为附件并汇总内容；检测到的 PDF / Word / Excel / PPT 在下方生成附件占位池。</p>';
  if (figs.length) {
    h += '<div class="v5sum-figs">' + figs.map(function (f, i) { return v5RFigureHtml(f.alt, f.src, f.desc, i); }).join('') + '</div>';
  }
  if (vid) {
    h += '<div class="v5sum-vid"><div class="vv-head"><span class="vv-ic"><svg class="ic"><use href="#i-video"/></svg></span>'
      + '<div><b>视频内容汇总</b><span>' + esc(vid.line || '视频已下载为附件') + '</span></div></div>';
    if (vid.summary.length) h += '<p>' + esc(vid.summary[0].replace(/^视频内容汇总[：:]\s*/, '')) + '</p>';
    if (vid.subs.length) h += '<p class="vv-sub">' + esc(vid.subs[0].replace(/^字幕摘录[：:]\s*/, '')) + '</p>';
    h += '</div>';
  }
  if (docs.length) {
    h += '<div class="v5sum-docs"><b>检测到的文档附件（' + docs.length + '）</b>'
      + '<div class="v5sum-doc-list">' + docs.map(function (d) { return '<span class="vsd"><em>' + esc(d.type) + '</em>' + esc(d.name) + '</span>'; }).join('') + '</div>'
      + '<div class="v5sum-pool-note">已为这些 PDF / Word / Excel / PPT 在下方添加对应的「附件占位池」：</div>'
      + v5PoolHtml(item, 'attach', '附件占位池')
      + '</div>';
  }
  h += '</section>';
  return h;
}

/* ── 详情标头固定：标签栏吸在面包屑行下方，仅下方数据滚动 ─────── */
function v5RichSyncTabs() {
  const pane = $('#detailPane'); if (!pane) return;
  const tabs = pane.querySelector('.detail-tabs'); if (!tabs) return;
  const top = pane.querySelector('.detail-top');
  const h = top ? top.offsetHeight : 53;
  tabs.style.top = h + 'px';
  const pTop = pane.getBoundingClientRect().top;
  const tTop = tabs.getBoundingClientRect().top;
  tabs.classList.toggle('is-stuck', pane.scrollTop > 0 && (tTop - pTop) <= h + 2);
}
function v5RichDetailTab(item) {
  let tab = state.detailTab;
  if (['summary', 'body', 'json', 'ver', 'log'].indexOf(tab) < 0) tab = item.sum ? 'summary' : 'body';
  return tab;
}
function v5RichDecorateDetail() {
  const item = ITEMS.find(function (i) { return i.id === state.selectedId; });
  if (!item) return;
  const pane = $('#detailPane'); if (!pane) return;
  const tab = v5RichDetailTab(item);
  if (tab === 'body') {
    const body = pane.querySelector('.tab-body');
    const art = body && body.querySelector('.md');
    if (body && art && !body.querySelector('#v5Pool')) {
      const wrap = document.createElement('div');
      wrap.innerHTML = v5PoolHtml(item, null);
      const pool = wrap.firstElementChild;
      if (pool) body.appendChild(pool);
    }
  } else if (tab === 'summary') {
    const sumMain = pane.querySelector('.sum-wrap .sum-main');
    if (sumMain && !sumMain.querySelector('#v5SumRich')) {
      const rich = v5SumRichHtml(item);
      if (rich) {
        const anchor = sumMain.querySelector('#sum-b') || sumMain.querySelector('#sum-g');
        const wrap = document.createElement('div');
        wrap.innerHTML = rich;
        const sec = wrap.firstElementChild;
        if (sec) { if (anchor) sumMain.insertBefore(sec, anchor); else sumMain.appendChild(sec); }
      }
    }
  }
  v5RichSyncTabs();
}

/* 覆盖 renderDetail：原 v4 渲染后追加素材补充池 / 总结拆解 / 标头同步 */
const V5R_baseRenderDetail = renderDetail;
renderDetail = function () {
  const r = V5R_baseRenderDetail.apply(this, arguments);
  try { v5RichDecorateDetail(); } catch (e) { if (window.console) console.error('[v5 rich]', e); }
  return r;
};

/* ── 交互：点击空占位框添加素材 / 移除已填素材 ────────────────── */
document.addEventListener('click', function (e) {
  const t = e.target;
  const add = t && t.closest ? t.closest('[data-v5pool-add]') : null;
  if (add) {
    e.preventDefault(); e.stopPropagation(); e.stopImmediatePropagation();
    const item = ITEMS.find(function (i) { return i.id === state.selectedId; }); if (!item) return;
    const kind = add.dataset.v5poolAdd; if (!V5R_KINDS[kind]) return;
    const st = v5PoolState(item); st[kind] = (st[kind] || 0) + 1;
    v5RefreshPools();
    return;
  }
  const rm = t && t.closest ? t.closest('[data-v5pool-rm]') : null;
  if (rm) {
    e.preventDefault(); e.stopPropagation(); e.stopImmediatePropagation();
    const item = ITEMS.find(function (i) { return i.id === state.selectedId; }); if (!item) return;
    const kind = String(rm.dataset.v5poolRm || '').split(':')[0]; if (!V5R_KINDS[kind]) return;
    const st = v5PoolState(item); st[kind] = Math.max(0, (st[kind] || 0) - 1);
    v5RefreshPools();
  }
}, true);

/* 滚动 / 尺寸变化时同步吸顶阴影 */
(function () {
  const pane = $('#detailPane');
  if (pane) pane.addEventListener('scroll', function () { v5RichSyncTabs(); }, { passive: true });
  window.addEventListener('resize', function () { setTimeout(v5RichSyncTabs, 60); });
})();
