/* ═══════════════════════════════════════════════════════════════
   归墟 · 原型 v5.0 · 智能分析：文件占位池 + 分析方向 + 开始分析
   （并入自布局调整草图 v4，2026-12-24）
   · 智能分析空闲页新增「分析项目」文件占位池：默认一行 6 格，
     第 6 格填满后自动出现第二行，第二行最后一个填满后再出现第三行…
   · 页面标签栏「智能分析」→ 把勾选的标签页文件放进占位池（受白名单保护的除外）
   · 支持把外部文件（图片 / 视频 / PDF / 音频 / Word / Excel / PPT / 文本）
     拖入占位池，或点击空占位框选择文件（原型：只记录文件名与大小，不读取内容）
   · 「分析方向」文本框 + 「开始分析」按钮：按占位池范围检索并进入发送前确认
   ═══════════════════════════════════════════════════════════════ */
(function () {
  if (typeof window === 'undefined') return;

  var COLS = 6;
  var V5AI = window.V5AIPool = { pool: [], dir: '', scopeIds: null, excluded: 0 };
  var seq = 0;

  var EXT_KIND = {
    image: ['jpg', 'jpeg', 'png', 'webp', 'gif', 'bmp', 'svg', 'heic', 'tif', 'tiff'],
    video: ['mp4', 'mov', 'webm', 'm4v', 'avi', 'mkv', 'wmv'],
    audio: ['mp3', 'wav', 'm4a', 'aac', 'flac', 'ogg', 'wma'],
    pdf: ['pdf'],
    word: ['doc', 'docx', 'rtf'],
    excel: ['xls', 'xlsx', 'csv'],
    ppt: ['ppt', 'pptx'],
    text: ['txt', 'md', 'markdown', 'json', 'html', 'htm']
  };
  var KIND_LB = { image: '图片', video: '视频', audio: '音频', pdf: 'PDF', word: 'Word', excel: 'Excel', ppt: 'PPT', text: '文本', other: '文件' };
  var KIND_CLS = { image: 'k-img', video: 'k-video', audio: 'k-audio', pdf: 'k-pdf', word: 'k-word', excel: 'k-excel', ppt: 'k-ppt', text: 'k-text' };

  function kindOf(ext) {
    ext = String(ext || '').toLowerCase();
    for (var k in EXT_KIND) { if (EXT_KIND[k].indexOf(ext) >= 0) return k; }
    return null;
  }
  function fmtSize(n) {
    n = Number(n) || 0;
    if (!n) return '';
    if (n < 1024) return n + ' B';
    if (n < 1024 * 1024) return Math.round(n / 1024) + ' KB';
    return (n / 1024 / 1024).toFixed(1) + ' MB';
  }
  function kbExt(it) {
    if (it.type === 'pdf') return 'pdf';
    if (it.type === 'json') return 'json';
    if (it.type === 'web') return 'html';
    return 'md';
  }
  function kbEntry(it) {
    var ext = kbExt(it);
    seq++;
    return {
      id: 'aip_kb_' + it.id, uid: 'aip_' + seq, src: 'kb', itemId: it.id,
      name: it.title + '.' + ext, ext: ext, kind: kindOf(ext) || 'text', size: 0, label: '知识库条目'
    };
  }
  function slotTotal(n) { return (Math.floor(n / COLS) + 1) * COLS; }

  function slotHtml(e) {
    var cls = KIND_CLS[e.kind] || '';
    var meta = (KIND_LB[e.kind] || '文件') + (e.size ? ' · ' + fmtSize(e.size) : '') + ' · ' + (e.label || '本机文件');
    return '<div class="v5aip-slot full" data-aip-id="' + esc(e.uid) + '" title="' + esc(e.name + ' · ' + meta) + '">'
      + '<span class="v5aip-ext ' + cls + '">' + esc(String(e.ext || 'FILE').toUpperCase().slice(0, 4)) + '</span>'
      + '<span class="v5aip-name">' + esc(e.name) + '</span>'
      + '<span class="v5aip-kind">' + esc(meta) + '</span>'
      + '<button type="button" class="v5aip-rm" data-aip-rm="' + esc(e.uid) + '" title="移出占位框" aria-label="移出占位框"><svg class="ic"><use href="#i-close"/></svg></button>'
      + '</div>';
  }
  function poolHtml() {
    var n = V5AI.pool.length;
    var total = slotTotal(n);
    var h = '';
    for (var i = 0; i < total; i++) {
      if (i < n) h += slotHtml(V5AI.pool[i]);
      else h += '<button type="button" class="v5aip-slot empty" data-aip-pick="1" title="点击选择文件，或把文件拖到这里">'
        + '<svg class="ic"><use href="#i-doc"/></svg><span>附件占位框</span></button>';
    }
    return '<div class="v5aip-grid">' + h + '</div>';
  }

  /* ── 智能分析空闲页（覆盖） ── */
  window.aiIdleHtml = function () {
    var n = V5AI.pool.length;
    var total = slotTotal(n);
    var rows = total / COLS;
    var chips = '';
    if (typeof DEMO_MAIN !== 'undefined' && typeof DEMO_SEED !== 'undefined' && typeof DEMO_LETTER !== 'undefined') {
      chips = [DEMO_MAIN.q, DEMO_SEED.q, DEMO_LETTER.q].map(function (q, i) {
        return '<button class="ai-chip" data-action="ai-ask" data-q="' + esc(q) + '"><span class="k">试试 ' + (i + 1) + '</span>' + esc(q) + '</button>';
      }).join('');
    }
    var conn;
    if (AI.on && AI.connected) conn = '已连接 DeepSeek（' + esc(AI.config.model_fast) + '）：点「开始分析」后先本地检索、生成确认卡，你确认后才会发送。';
    else if (AI.connected && !AI.on) conn = '已连接 ' + esc(typeof v5AiProvName === 'function' ? v5AiProvName() : '模型') + '，但设置里的「总开关」还没打开：点「开始分析」或下面的示例问题，会提示你一键开启。';
    else conn = '当前未连接：点击顶部【智能分析】或在设置 → AI 大模型接入里配置并测试连接。';
    var excl = V5AI.excluded
      ? '<span class="v5aip-excl">另有 ' + V5AI.excluded + ' 个标签页受白名单保护，未放入占位池（不可送 AI 分析）</span>'
      : '';
    return (typeof aiTopHtml === 'function' ? aiTopHtml('智能分析', '把问题交给 DeepSeek：先在本地检索可出站资料，再由你确认后发送，结论带引用可回原文核对。') : '')
      + '<div class="v5aip-box">'
      + '<div class="v5aip-hint">'
      + '<h3>在顶部搜索框输入问题，然后点「智能分析」；也可以在下方放入文件、填写「分析方向」后点「开始分析」</h3>'
      + '<p>在文件浏览区有多个文件时，点击页面标签后面的<b>【智能分析】</b>按钮，文件会发送到这里的<b>文件占位框</b>中；也可以把外部的图片、视频、PDF、音频、Word / Excel / PPT 等办公文件<b>拖到占位框</b>里（或点击空占位框选择文件）。</p>'
      + '<p>占位框数量默认 <b>6 个</b>：第 6 个填满后自动出现第二行，第二行最后一个占位框填满时自动出现第三行，以此类推（第四行、第五行…）。占位框作为本次需要分析的文件占位池，供 AI 引用检索。</p>'
      + '<div class="v5aip-chips">' + chips + '</div>'
      + '<p class="v5aip-conn">' + conn + '</p>'
      + '</div>'
      + '<div class="v5aip-sec">'
      + '<div class="v5aip-lb">分析项目'
      + '<span class="sub">已放入 <b>' + n + '</b> 个文件 · 占位池 ' + total + ' 格（' + rows + ' 行，满 ' + COLS + ' 个自动增行）</span>'
      + excl + '</div>'
      + '<div class="v5aip-poolwrap" id="v5AiPoolWrap">' + poolHtml() + '</div>'
      + '<div class="v5aip-tip">支持：图片（JPG / PNG / WebP / GIF）· 视频（MP4 / MOV / WebM）· PDF · 音频（MP3 / WAV / M4A）· Word / Excel / PPT · Markdown / TXT。把文件拖到上方占位池即可加入；外部文件原型仅记录文件名与大小，不读取真实内容。</div>'
      + '<input type="file" id="v5AiFile" hidden multiple accept=".jpg,.jpeg,.png,.webp,.gif,.bmp,.svg,.mp4,.mov,.webm,.m4v,.avi,.mkv,.mp3,.wav,.m4a,.aac,.flac,.ogg,.pdf,.doc,.docx,.rtf,.xls,.xlsx,.csv,.ppt,.pptx,.txt,.md,.markdown,.json,.html,.htm">'
      + '</div>'
      + '<div class="v5aip-sec">'
      + '<div class="v5aip-lb">分析方向</div>'
      + '<textarea id="v5AiDir" class="v5aip-dir" rows="3" spellcheck="false" placeholder="输入需要对文件进行的分析方向，如：对上述文件进行推断 XXX 的数据可能性，如果提高 XX，是否一样达成效果。">' + esc(V5AI.dir || '') + '</textarea>'
      + '</div>'
      + '<div class="v5aip-foot">'
      + '<span class="note">原型演示：不发起任何真实网络请求；分析数据为内置示例。点「开始分析」后先本地检索，再进入发送前确认，只有未受白名单保护的资料才会出站。</span>'
      + '<button type="button" class="v5aip-start" id="v5AiStart"><svg class="ic"><use href="#i-sparkle"/></svg>开始分析</button>'
      + '</div>'
      + '</div>';
  };

  function rerender() { try { if (typeof renderAll === 'function') renderAll(); } catch (e) {} }

  /* ── 由标签栏「智能分析」调用：把勾选的标签页文件放进占位池 ── */
  window.v5AiPoolSetFromTabs = function (ids, blocked) {
    V5AI.pool = [];
    V5AI.scopeIds = null;
    (ids || []).forEach(function (id) {
      var it = ITEMS.find(function (i) { return i.id === id; });
      if (it) V5AI.pool.push(kbEntry(it));
    });
    V5AI.excluded = blocked || 0;
  };

  /* ── 外部文件：拖入 / 选择 ── */
  function addFiles(fileList) {
    var arr = Array.prototype.slice.call(fileList || []);
    if (!arr.length) return 0;
    var added = 0, bad = [];
    arr.forEach(function (f) {
      var nm = String((f && f.name) || '');
      var dot = nm.lastIndexOf('.');
      var ext = dot >= 0 ? nm.slice(dot + 1).toLowerCase() : '';
      var kind = kindOf(ext);
      if (!nm || !kind) { if (nm) bad.push(nm); return; }
      seq++;
      V5AI.pool.push({ id: 'aip_l_' + seq, uid: 'aip_' + seq, src: 'local', name: nm, ext: ext, kind: kind, size: f.size || 0, label: '本机文件' });
      added++;
    });
    if (bad.length) toast('已忽略不支持的文件类型：' + bad.slice(0, 3).map(function (x) { return '「' + x + '」'; }).join('、') + (bad.length > 3 ? ' 等 ' + bad.length + ' 个' : ''));
    if (added) { rerender(); toast('已放入 ' + added + ' 个文件到「分析项目」占位池（共 ' + V5AI.pool.length + ' 个）'); }
    return added;
  }
  window.v5AiPoolAddFiles = addFiles;

  /* ── 开始分析 ── */
  function startAnalysis() {
    var pool = V5AI.pool || [];
    var dir = String(V5AI.dir || '').trim();
    var gs = document.getElementById('gsearch');
    if (!pool.length && !dir) {
      var q0 = gs ? String(gs.value || '').trim() : '';
      if (!q0) {
        toast('请先在「分析项目」放入文件，或填写「分析方向」');
        var ta0 = document.getElementById('v5AiDir'); if (ta0) ta0.focus();
        return;
      }
      V5AI.scopeIds = null; AI._tabGate = null;
      if (typeof enterAiMode === 'function') enterAiMode();
      if (typeof aiBegin === 'function') aiBegin(q0);
      return;
    }
    if (typeof isSensitive === 'function' && isSensitive()) {
      AI.stage = 'sensitive';
      if (typeof enterAiMode === 'function') enterAiMode();
      renderAll(); return;
    }
    var kb = pool.filter(function (e) { return e.src === 'kb' && e.itemId; });
    var q;
    if (pool.length) {
      var names = pool.map(function (e) { return '「' + e.name + '」'; }).join('、');
      if (names.length > 90) names = names.slice(0, 90) + '…';
      if (dir) q = clamp(dir, 120) + ' ｜ 分析项目（' + pool.length + ' 个）：' + names;
      else q = '请对「分析项目」中的 ' + pool.length + ' 个文件做汇总分析：' + names;
    } else {
      q = clamp(dir, 160);
    }
    V5AI.scopeIds = kb.length ? kb.map(function (e) { return e.itemId; }) : null;
    AI._tabGate = V5AI.scopeIds ? V5AI.scopeIds.slice() : null;
    if (gs) gs.value = q;
    AI.query = q;
    if (typeof enterAiMode === 'function') enterAiMode();
    if (typeof aiBegin === 'function') aiBegin(q);
  }
  window.v5AiPoolStart = startAnalysis;

  /* ── 出站范围：分析项目里的知识库条目（重试也保持同一范围） ── */
  var __baseGate = window.aiGate;
  if (typeof __baseGate === 'function') {
    window.aiGate = function () {
      if (V5AI.scopeIds && V5AI.scopeIds.length && !AI._tabGate) AI._tabGate = V5AI.scopeIds.slice();
      return __baseGate.apply(this, arguments);
    };
  }
  var __baseOnAi = window.onAiClick;
  if (typeof __baseOnAi === 'function') {
    window.onAiClick = function () { V5AI.scopeIds = null; return __baseOnAi.apply(this, arguments); };
  }
  var __baseSide = window.aiSidebarOpen;
  if (typeof __baseSide === 'function') {
    window.aiSidebarOpen = function () { V5AI.scopeIds = null; V5AI.excluded = 0; return __baseSide.apply(this, arguments); };
  }

  /* ── 事件：移出文件 / 点击空占位框 / 开始分析 / 记录分析方向 ── */
  document.addEventListener('click', function (e) {
    var t = e.target; if (!t || !t.closest) return;
    var rm = t.closest('[data-aip-rm]');
    if (rm) {
      e.preventDefault(); e.stopPropagation();
      var uid = rm.getAttribute('data-aip-rm');
      V5AI.pool = V5AI.pool.filter(function (x) { return x.uid !== uid; });
      rerender(); return;
    }
    var pick = t.closest('[data-aip-pick]');
    if (pick) {
      e.preventDefault(); e.stopPropagation();
      var fi = document.getElementById('v5AiFile'); if (fi) fi.click();
      return;
    }
    if (t.closest('#v5AiStart')) {
      e.preventDefault(); e.stopPropagation();
      startAnalysis(); return;
    }
    if (t.closest('[data-action="ai-ask"]')) { V5AI.scopeIds = null; }
  }, true);

  document.addEventListener('change', function (e) {
    var t = e.target;
    if (t && t.id === 'v5AiFile') {
      addFiles(t.files);
      try { t.value = ''; } catch (err) {}
    }
  }, true);

  document.addEventListener('input', function (e) {
    if (e.target && e.target.id === 'v5AiDir') V5AI.dir = e.target.value;
  }, true);

  /* ── 拖拽：把外部文件拖进占位池 ── */
  function inPool(t) { return !!(t && t.closest && t.closest('#v5AiPoolWrap')); }
  document.addEventListener('dragover', function (e) {
    if (!inPool(e.target)) return;
    e.preventDefault();
    try { e.dataTransfer.dropEffect = 'copy'; } catch (err) {}
    var w = document.getElementById('v5AiPoolWrap'); if (w) w.classList.add('is-drag');
  }, true);
  document.addEventListener('dragleave', function (e) {
    var w = document.getElementById('v5AiPoolWrap'); if (!w) return;
    if (!e.relatedTarget || !w.contains(e.relatedTarget)) w.classList.remove('is-drag');
  }, true);
  document.addEventListener('drop', function (e) {
    if (!inPool(e.target)) return;
    e.preventDefault(); e.stopPropagation();
    var w = document.getElementById('v5AiPoolWrap'); if (w) w.classList.remove('is-drag');
    var f = e.dataTransfer && e.dataTransfer.files;
    if (f && f.length) addFiles(f);
    else toast('没有检测到文件：请把本机文件拖到占位框中');
  }, true);
})();
