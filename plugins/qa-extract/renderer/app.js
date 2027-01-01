/* Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
 * SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0 */
// 「提取问答」主窗口渲染层：锁定窗口 → 检索/筛选 → 勾选 → 收集进归墟 → 结果与重试
(function () {
  'use strict';

  var qa = window.qa || {};
  var $ = function (id) { return document.getElementById(id); };

  // ------------------------------------------------------------------ 状态
  var S = {
    info: null,
    connected: null,               // null 未知 / true 已连接 / false 未连接
    libraries: [], libId: '',
    baseCategory: '问答归档', baseTopic: '问答归档',
    defaults: { category: '问答归档', topic: '问答归档' },
    prefs: { catTouched: false, topicTouched: false },
    view: 'empty',                 // empty | locked
    win: null,
    loading: false, refreshing: false, capturing: false,
    loadError: null,
    pairs: [], method: 'none', blocks: 0, elapsed: 0, extractedAt: '',
    files: { ok: true, stats: {}, unmatched: [], missing: [], notes: [], roots: [] },   // v0.33.0：生成文件检测结果
    search: '', cat: '全部', tags: {}, status: 'all',
    selected: {}, expanded: {},
    checking: false, checkErr: '', snapSeq: 0,
    collecting: false,
    tray: null,
    capTimer: null, _libSig: '',
  };
  var tagSet = new Set();
  Object.defineProperty(S, 'tags', { get: function () { return tagSet; }, set: function (v) { tagSet = v; } });
  var selSet = new Set();
  Object.defineProperty(S, 'selected', { get: function () { return selSet; }, set: function (v) { selSet = v; } });

  // ------------------------------------------------------------------ 小工具
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c];
    });
  }
  function escRe(s) { return String(s).replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); }
  function fmtInt(n) { return String(n == null ? 0 : n).replace(/\B(?=(\d{3})+(?!\d))/g, ','); }
  function chunk(arr, size) { var out = []; for (var i = 0; i < arr.length; i += size) out.push(arr.slice(i, i + size)); return out; }
  function libName(id) { var l = S.libraries.find(function (x) { return x.library_id === id; }); return l ? (l.name || id) : (id || '知识库'); }
  function call(name) {
    var args = Array.prototype.slice.call(arguments, 1);
    try {
      if (!qa || typeof qa[name] !== 'function') return Promise.resolve({ ok: false, error: 'no_bridge', message: '预加载桥接不可用，请重启插件' });
      return Promise.resolve(qa[name].apply(qa, args)).catch(function (e) { return { ok: false, error: 'ipc_error', message: String(e && e.message || e) }; });
    } catch (e) { return Promise.resolve({ ok: false, error: 'ipc_error', message: String(e && e.message || e) }); }
  }
  function appLetter(s) {
    var t = String(s || '').trim();
    if (!t) return '窗';
    var m = t.match(/[A-Za-z0-9\u4e00-\u9fa5]/);
    return m ? m[0].toUpperCase() : '窗';
  }
  function colorCls(s) {
    var t = String(s || ''); var h = 0;
    for (var i = 0; i < t.length; i++) h = (h * 31 + t.charCodeAt(i)) % 997;
    var n = h % 7; return n === 0 ? '' : 'c' + n;
  }
  function shortExe(p) { return String(p || '').split(/[\\/]/).pop() || ''; }

  function highlight(text, terms) {
    var raw = String(text == null ? '' : text);
    if (!terms || !terms.length) return esc(raw);
    var re = new RegExp('(' + terms.slice().sort(function (a, b) { return b.length - a.length; }).map(escRe).join('|') + ')', 'gi');
    return raw.split(re).map(function (part, i) { return i % 2 ? '<mark>' + esc(part) + '</mark>' : esc(part); }).join('');
  }

  // ------------------------------------------------------------------ 提示（toast）
  function toast(msg, kind, ms) {
    kind = kind || 'ok'; ms = ms || 2800;
    var wrap = $('toasts');
    var el = document.createElement('div');
    el.className = 'toast ' + kind;
    var sym = kind === 'ok' ? '✓' : kind === 'warn' ? '!' : kind === 'error' ? '✕' : '·';
    el.innerHTML = '<span class="ti">' + sym + '</span><span>' + esc(msg) + '</span>';
    wrap.appendChild(el);
    while (wrap.children.length > 3) wrap.removeChild(wrap.firstChild);
    setTimeout(function () {
      el.classList.add('out');
      setTimeout(function () { if (el.parentNode) el.parentNode.removeChild(el); }, 240);
    }, ms);
  }
  function showBusy(on, text) {
    $('busy').hidden = !on;
    if (text) $('busyText').textContent = text;
  }

  // ------------------------------------------------------------------ 偏好记忆
  function loadPrefs() {
    try {
      var raw = localStorage.getItem('guixu_qa_prefs_v1');
      if (!raw) return;
      var p = JSON.parse(raw) || {};
      if (p.libId) S.libId = String(p.libId);
      if (p.cat) { S.baseCategory = String(p.cat); S.prefs.catTouched = true; }
      if (p.topic) { S.baseTopic = String(p.topic); S.prefs.topicTouched = true; }
    } catch (e) { /* ignore */ }
  }
  function savePrefs() {
    try {
      localStorage.setItem('guixu_qa_prefs_v1', JSON.stringify({
        libId: S.libId, cat: S.prefs.catTouched ? S.baseCategory : '', topic: S.prefs.topicTouched ? S.baseTopic : '',
      }));
    } catch (e) { /* ignore */ }
  }

  // ------------------------------------------------------------------ 顶部连接状态
  var connBusy = false;
  function renderConn() {
    var el = $('connPill'), t = $('connText');
    el.classList.remove('ok', 'bad', 'busy');
    if (connBusy || S.connected === null) { el.classList.add('busy'); t.textContent = '正在连接归墟…'; }
    else if (S.connected) { el.classList.add('ok'); t.textContent = '归墟已连接'; }
    else { el.classList.add('bad'); t.textContent = '归墟未连接 · 点击重试'; }
    el.title = '归墟地址：' + ((S.info && S.info.base) || 'http://127.0.0.1:8765') + '（点击重新检测）';
    var notice = $('connNotice');
    var show = S.view === 'locked' && S.connected === false;
    notice.hidden = !show;
    if (show) {
      $('connNoticeText').textContent = '连不上归墟服务（' + ((S.info && S.info.base) || 'http://127.0.0.1:8765') + '）：检索和挑选不受影响，但收集入库前请先启动归墟，再点「重新检测」。';
    }
  }

  function refreshTargets(silent) {
    return call('targets').then(function (r) {
      if (r && r.ok && r.data && r.data.ok) {
        S.connected = true;
        S.libraries = r.data.libraries || [];
        var ids = S.libraries.map(function (l) { return l.library_id; });
        if (!S.libId || ids.indexOf(S.libId) === -1) {
          S.libId = (r.data.default_library_id && ids.indexOf(r.data.default_library_id) !== -1) ? r.data.default_library_id : (ids[0] || '');
        }
        S.defaults.category = r.data.default_category || '问答归档';
        S.defaults.topic = r.data.default_topic || S.defaults.category;
        if (!S.prefs.catTouched) S.baseCategory = S.defaults.category;
        if (!S.prefs.topicTouched) S.baseTopic = S.defaults.topic;
        S._libSig = '';
        renderAll();
        return true;
      }
      S.connected = false;
      renderAll();
      if (!silent) toast((r && r.message) || '连不上归墟服务，请先启动归墟（端口 8765）', 'warn', 5200);
      return false;
    });
  }

  function reconnect() {
    if (connBusy) return;
    connBusy = true; renderConn();
    refreshTargets(false).then(function (ok) {
      connBusy = false; renderConn();
      if (ok) {
        if (S.view === 'locked' && S.pairs.length) runCheck();
      }
    });
  }

  // ------------------------------------------------------------------ 视图切换
  function renderAll() {
    var locked = S.view === 'locked';
    $('viewEmpty').hidden = locked;
    $('viewLocked').hidden = !locked;
    renderConn();
    if (locked) {
      renderWinBar();
      renderLockedState();
      renderTray();
      renderCollectBar();
    } else {
      $('resultTray').hidden = true;
      $('collectBar').hidden = true;
    }
    renderCaptureButtons();
  }

  function renderCaptureButtons() {
    var b = $('btnCapture');
    b.disabled = !!S.capturing;
    $('btnCaptureText').textContent = S.capturing ? '等待拖到窗口…' : '开始捕捉';
  }

  // ------------------------------------------------------------------ 锁定态：窗口条
  function methodLabel(m) {
    if (m === 'markers') return '按问答标记读取';
    if (m === 'chat') return '按对话气泡识别';
    return '未识别到问答';
  }
  function filesTooltip() {
    var f = S.files || {}, st = f.stats || {};
    var lines = [];
    if (st.pairs) {
      lines.push('生成文件检测：扫描 ' + (f.roots || []).length + ' 个目录线索，共索引 ' + (st.scanned || 0) + ' 个候选文件（MD / HTML / PDF / TXT / JSON / BAT 等），耗时 ' + ((f.elapsed_ms || 0) / 1000).toFixed(1) + ' 秒');
      if (st.matched) lines.push('已归属 ' + st.matched + ' 个文件到 ' + st.matched_pairs + ' 条问答（每个文件只归属一轮问答）');
      if (st.missing) lines.push('问答里提到但本机没找到：' + (f.missing || []).map(function (m) { return m.name; }).join('、'));
      (f.notes || []).forEach(function (n) { lines.push('· ' + n); });
      if ((f.roots || []).length) lines.push('扫描目录：' + f.roots.map(function (r) { return r.path; }).join('；'));
    }
    return lines.join('\n');
  }
  function renderWinBar() {
    var w = S.win || {};
    var av = $('winAvatar');
    av.textContent = appLetter(w.app || w.title);
    av.className = 'win-avatar ' + colorCls(w.app || w.title);
    $('winTitle').textContent = w.title || (S.loading ? '正在锁定窗口…' : '未命名窗口');
    $('winTitle').title = w.title || '';
    $('winApp').textContent = w.app || '未知应用';
    var st;
    if (S.loading) st = '正在读取窗口里的问答与生成文件…（长会话首次读取会慢一些，请稍候）';
    else if (S.loadError) st = '读取失败';
    else if (S.refreshing) st = '正在重新读取…';
    else if (S.pairs.length) {
      var f = S.files || {}, fs = f.stats || {};
      st = '<span class="hl">已读出 ' + S.pairs.length + ' 组问答</span>';
      if (fs.matched > 0) st += ' · <span class="hl">生成文件 ' + fs.matched + ' 个</span>（归属 ' + (fs.matched_pairs || 0) + ' 条问答）';
      else if (f.ok === false) st += ' · <span class="hl warn">生成文件检测失败</span>';
      if (fs.missing > 0) st += ' · <span class="hl warn">' + fs.missing + ' 个提及文件未找到</span>';
      st += ' · ' + esc(methodLabel(S.method)) + ' · 约 ' + (Math.max(0.1, (S.elapsed || 0) / 1000)).toFixed(1) + ' 秒';
    } else st = '未识别到问答';
    $('winStats').innerHTML = st;
    $('winStats').title = S.pairs.length ? filesTooltip() : '';
    $('btnRefresh').disabled = !!(S.loading || S.refreshing || !w.hwnd);
    $('btnActivate').disabled = !w.hwnd;
    $('btnRecapture').disabled = !!S.capturing;
    $('btnRefresh').querySelector('span').textContent = S.refreshing ? '读取中…' : '重新读取';
  }

  function errTitle(code) {
    if (code === 'window_gone') return '这个窗口已经关闭或隐藏了';
    if (code === 'extract_timeout' || code === 'helper_timeout') return '读取窗口超时了';
    if (code === 'helper_down') return '窗口读取助手还没准备好';
    if (code === 'uia_failed' || code === 'worker_failed' || code === 'extract_failed') return '没能读出这个窗口的内容';
    return '读取失败';
  }

  function renderLockedState() {
    $('loadingBox').hidden = !S.loading;
    $('errorBox').hidden = S.loading || !S.loadError;
    $('contentBox').hidden = S.loading || !!S.loadError;
    if (S.loadError) {
      $('errTitle').textContent = errTitle(S.loadError.error);
      $('errMsg').textContent = S.loadError.message || '请点「重新读取」再试一次。';
    }
    if (!S.loading && !S.loadError) renderContent();
  }

  // ------------------------------------------------------------------ 计算
  function terms() { return S.search.trim().toLowerCase().split(/\s+/).filter(Boolean); }
  function attHay(p) {
    return (p.attachments || []).map(function (a) { return (a.name || '') + ' ' + (a.format || '') + ' ' + (a.evidence || ''); }).join(' ');
  }
  function pairHay(p) { return (p.question + '\n' + p.answer + '\n' + (p.category || '') + '\n' + (p.tags || []).join(' ') + '\n' + attHay(p)).toLowerCase(); }
  function selAtts(p) { return (p.attachments || []).filter(function (a) { return a.selected !== false; }); }
  function matchSearch(p, ts) { if (!ts.length) return true; var h = pairHay(p); return ts.every(function (t) { return h.indexOf(t) !== -1; }); }
  function matchCat(p) { return S.cat === '全部' || p.category === S.cat; }
  function matchTags(p) {
    if (!S.tags.size) return true;
    var ok = true;
    S.tags.forEach(function (t) { if ((p.tags || []).indexOf(t) === -1) ok = false; });
    return ok;
  }
  function matchStatus(p) {
    if (S.status === 'all') return true;
    if (S.status === 'new') return p.status !== 'archived';
    return p.status === 'archived';
  }
  function computeView() {
    var ts = terms();
    var base = S.pairs.filter(function (p) { return matchSearch(p, ts) && matchTags(p); });
    var baseForTags = S.pairs.filter(function (p) { return matchSearch(p, ts) && matchCat(p); });
    var withCat = base.filter(matchCat);
    var visible = withCat.filter(matchStatus);
    var archived = withCat.filter(function (p) { return p.status === 'archived'; }).length;
    var statusCounts = { all: withCat.length, 'new': withCat.length - archived, archived: archived };
    var catCounts = {};
    base.forEach(function (p) { var c = p.category || '其他'; catCounts[c] = (catCounts[c] || 0) + 1; });
    var tagCounts = {};
    baseForTags.forEach(function (p) { (p.tags || []).forEach(function (t) { tagCounts[t] = (tagCounts[t] || 0) + 1; }); });
    return {
      ts: ts, visible: visible, statusCounts: statusCounts, catCounts: catCounts, tagCounts: tagCounts,
      baseN: base.length,
      filtered: !!(ts.length || S.cat !== '全部' || S.tags.size || S.status !== 'all'),
    };
  }
  function selectedPairs() { return S.pairs.filter(function (p) { return S.selected.has(p.qid) && p.status !== 'archived'; }); }

  // ------------------------------------------------------------------ 渲染：内容区
  function renderContent() {
    var cv = computeView();
    var wrap = $('listWrap'), empty = $('listEmpty'), list = $('list'), head = $('listHead');

    if (!S.pairs.length) {
      wrap.hidden = true; empty.hidden = false;
      $('emptyTitle').textContent = '没有在这个窗口里识别到问答';
      $('emptyMsg').textContent = '这里需要能看见成段的对话（问题 + 回复）。\n可以把对话滚到当前屏幕可见的位置，再点「重新读取」；或者切到聊天页签后再试一次。\n如果这个窗口是用「Q：… A：…」写下的笔记，也可以直接读取。';
      $('emptyActions').innerHTML = '<button class="btn-primary" data-act="refresh" type="button">重新读取</button><button class="btn-ghost" data-act="recapture" type="button">换一个窗口</button>';
      return;
    }
    wrap.hidden = false;
    paintSeg(cv); paintFilters(cv); paintList(cv);

    if (!cv.visible.length) {
      list.hidden = true; head.hidden = true; wrap.style.flex = 'none';
      empty.hidden = false;
      $('emptyTitle').textContent = '没有匹配的问答';
      $('emptyMsg').textContent = '换个更短的关键词，或清除筛选条件看看全部 ' + S.pairs.length + ' 条问答。';
      $('emptyActions').innerHTML = '<button class="btn-ghost" data-act="clearfilters" type="button">清除全部筛选</button>';
    } else {
      empty.hidden = true; list.hidden = false; head.hidden = false; wrap.style.flex = '1';
    }
  }

  function paintSeg(cv) {
    Array.prototype.forEach.call(document.querySelectorAll('#statusSeg button'), function (b) {
      var k = b.getAttribute('data-status');
      b.classList.toggle('on', S.status === k);
      b.querySelector('b').textContent = String(cv.statusCounts[k] || 0);
    });
  }

  function paintFilters(cv) {
    var cats = Object.keys(cv.catCounts).map(function (k) { return [k, cv.catCounts[k]]; });
    cats.sort(function (a, b) { return b[1] - a[1] || a[0].localeCompare(b[0], 'zh'); });
    if (S.cat !== '全部' && !cv.catCounts[S.cat]) cats.push([S.cat, 0]);
    var h = '<button type="button" class="chip' + (S.cat === '全部' ? ' on' : '') + '" data-cat="全部">全部 <b>' + cv.baseN + '</b></button>';
    cats.forEach(function (it) {
      h += '<button type="button" class="chip' + (S.cat === it[0] ? ' on' : '') + '" data-cat="' + esc(it[0]) + '">' + esc(it[0]) + ' <b>' + it[1] + '</b></button>';
    });
    $('catChips').innerHTML = h;

    var tagKeys = Object.keys(cv.tagCounts);
    $('tagRow').hidden = tagKeys.length === 0 && S.tags.size === 0;
    if (!$('tagRow').hidden) {
      var tags = tagKeys.map(function (k) { return [k, cv.tagCounts[k]]; });
      tags.sort(function (a, b) { return b[1] - a[1] || a[0].localeCompare(b[0], 'zh'); });
      tags = tags.slice(0, 14);
      S.tags.forEach(function (t) { if (!cv.tagCounts[t]) tags.push([t, 0]); });
      $('tagChips').innerHTML = tags.map(function (it) {
        return '<button type="button" class="chip tag' + (S.tags.has(it[0]) ? ' on' : '') + '" data-tag="' + esc(it[0]) + '">' + esc(it[0]) + ' <b>' + it[1] + '</b></button>';
      }).join('');
      $('btnClearTags').hidden = S.tags.size === 0;
    }
  }

  var ATT_LABEL = { path: '路径命中', filename: '答案提及', stem: '主题提及', title: '标题提及', content: '内容吻合', name: '名称相似', time: '时间吻合', sibling: '同目录归组' };
  function attLabel(a) { return ATT_LABEL[a.matched_by] || '自动匹配'; }
  function fmtBytes(n) {
    n = Number(n || 0);
    if (n < 1024) return n + ' B';
    if (n < 1048576) return (n / 1024).toFixed(1) + ' KB';
    return (n / 1048576).toFixed(2) + ' MB';
  }
  function fileBoxHtml(p, archived) {
    var atts = p.attachments || [];
    if (!atts.length) return '';
    var sel = selAtts(p).length;
    var saved = p.archivedAttachments || [];
    var hint;
    if (archived) {
      if (p.archivedVia === 'existing') hint = '已收录，本次不会重复保存附件';
      else hint = saved.length >= atts.length
        ? '已随条目保存在知识库「附件」里（' + saved.length + ' 个）'
        : '已保存 ' + saved.length + ' 个附件，未勾选的 ' + (atts.length - saved.length) + ' 个没有保存';
    } else hint = '随这条问答一起收集' + (sel < atts.length ? '（已选 ' + sel + ' / ' + atts.length + '）' : '');
    var items = atts.map(function (a, i) {
      var on = a.selected !== false;
      var box, dimRow = !on;
      if (archived) {
        if (p.archivedVia === 'existing') {
          var has = saved.indexOf(a.name) >= 0;
          box = '<span class="flock' + (has ? '' : ' dim') + '" title="' + (has ? '原条目已有这个附件（本次未重复保存）' : '原条目已在知识库，本次不会重复保存这个附件') + '">' + (has ? '✓' : '·') + '</span>';
          dimRow = !has;
        } else if (saved.indexOf(a.name) >= 0) {
          box = '<span class="flock" title="已保存到条目的附件目录">✓</span>';
          dimRow = false;
        } else {
          box = '<span class="flock miss" title="收集时未勾选，没有随条目保存">–</span>';
          dimRow = true;
        }
      } else box = '<label class="fcheck" title="' + (on ? '勾选：随问答一起写入知识库（点此取消）' : '未勾选：本次不写入这个附件（点此勾选）') + '"><input type="checkbox" data-att="' + p.qid + ':' + esc(a.aid) + '"' + (on ? ' checked' : '') + '><span class="fbox"><svg viewBox="0 0 24 24"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg></span></label>';
      var full = '归属依据：' + (a.evidence || attLabel(a)) + '\n原文件：' + (a.path || '') + (a.size ? '\n大小：' + fmtBytes(a.size) : '') + (a.score ? '\n置信分：' + a.score : '');
      return '<li class="fitem' + (dimRow ? ' off' : '') + (archived ? ' locked' : '') + '" title="' + esc(full) + '">' + box +
        '<span class="ftag ' + esc(String(a.ext || a.format || '').toLowerCase()) + '">' + esc(a.format || String(a.ext || '').toUpperCase()) + '</span>' +
        '<span class="fname">' + esc(a.name || '') + '</span>' +
        '<span class="fsize">' + esc(fmtBytes(a.size)) + '</span>' +
        '<span class="fwhy">' + esc(attLabel(a)) + '</span></li>';
    }).join('');
    return '<div class="filebox' + (archived ? ' archived' : '') + '">' +
      '<div class="filebox-head"><span class="fclip" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M20 11.5l-8.2 8.2a4.5 4.5 0 0 1-6.4-6.4l8.5-8.5a3 3 0 0 1 4.3 4.3l-8.5 8.5a1.5 1.5 0 0 1-2.2-2.2l7.8-7.8"/></svg></span>' +
        '生成文件 <b>' + atts.length + '</b><span class="fhead-hint">' + esc(hint) + '</span></div>' +
      '<ul class="flist">' + items + '</ul></div>';
  }

  function cardHtml(p, ts) {
    var archived = p.status === 'archived', failed = p.status === 'failed';
    var checked = S.selected.has(p.qid) && !archived;
    var expanded = !!S.expanded[p.qid];
    var q = p.question || '', a = p.answer || '';
    var qLen = q.length, aLen = a.length;
    var longCard = qLen > 70 || aLen > 200;
    var aShow = expanded ? a : (aLen > 230 ? a.slice(0, 230) + '…' : a);
    var atts = p.attachments || [];

    var pills = ['<span class="pill cat">' + esc(p.category || '其他') + '</span>'];
    (p.tags || []).slice(0, 4).forEach(function (t) { pills.push('<span class="pill tag">' + esc(t) + '</span>'); });
    if (archived) pills.push(p.archivedVia === 'existing' ? '<span class="pill dup">知识库已有</span>' : '<span class="pill ok">已收录</span>');
    if (failed) pills.push('<span class="pill bad">保存失败</span>');

    var foot = [];
    if (longCard) foot.push('<button type="button" class="link-btn toggle" data-toggle="' + p.qid + '">' + (expanded ? '收起' : '展开全部') + '</button>');
    if (expanded) foot.push('<span class="charhint">问 ' + qLen + ' 字 · 答 ' + aLen + ' 字</span>');
    if (archived && p.note) foot.push('<span class="archmsg" title="' + esc(p.note) + '">' + esc(p.note) + '</span>');
    if (failed) {
      foot.push('<span class="failmsg">' + esc(p.note || '写入失败') + '</span>');
      if (p.retryable !== false) foot.push('<button type="button" class="link-btn retry-one" data-retry="' + p.qid + '">重试这一条</button>');
    }

    return '<article class="card' + (checked ? ' selected' : '') + (archived ? ' archived' : '') + (failed ? ' failed' : '') + '" data-qid="' + p.qid + '" role="listitem" tabindex="' + (archived ? '-1' : '0') + '">' +
      '<label class="check" title="' + (archived ? '已在知识库中，无需重复收集' : '选中 / 取消') + '">' +
        '<input type="checkbox" data-qid="' + p.qid + '" ' + (checked ? 'checked ' : '') + (archived ? 'disabled ' : '') + 'aria-label="选择这条问答">' +
        '<span class="box"><svg viewBox="0 0 24 24"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg></span>' +
      '</label>' +
      '<div class="card-body">' +
        '<div class="card-top">' + pills.join('') + '<span class="card-meta">问 ' + qLen + ' 字 · 答 ' + aLen + ' 字' + (atts.length ? ' · 附件 ' + atts.length + ' 个' : '') + '</span></div>' +
        '<div class="q"><span class="qmark">问</span><div class="qtext' + (expanded ? '' : ' clamp2') + '">' + highlight(q, ts) + '</div></div>' +
        '<div class="a"><span class="amark">答</span><div class="atext' + (expanded ? '' : ' clamp3') + '">' + highlight(aShow, ts) + '</div></div>' +
        fileBoxHtml(p, archived) +
        (foot.length ? '<div class="card-foot">' + foot.join('') + '</div>' : '') +
      '</div>' +
    '</article>';
  }

  function paintList(cv) {
    var list = $('list');
    var scrollTop = list.scrollTop;
    var selVisible = cv.visible.filter(function (p) { return S.selected.has(p.qid) && p.status !== 'archived'; }).length;
    $('listSummary').innerHTML = '显示 <b>' + cv.visible.length + '</b> 条' +
      (cv.filtered ? '（共 ' + S.pairs.length + ' 条）' : '') +
      (selVisible ? ' · 其中已选 <b>' + selVisible + '</b> 条' : '');
    var elig = cv.visible.filter(function (p) { return p.status !== 'archived'; });
    var allOn = elig.length > 0 && elig.every(function (p) { return S.selected.has(p.qid); });
    var bv = $('btnSelVisible');
    bv.textContent = allOn ? '取消选中当前（' + elig.length + '）' : ('全选当前结果' + (elig.length ? '（' + elig.length + '）' : ''));
    bv.disabled = elig.length === 0;
    $('btnClearSel').hidden = S.selected.size === 0;
    $('checkState').hidden = !S.checking;
    list.innerHTML = cv.visible.map(function (p) { return cardHtml(p, cv.ts); }).join('');
    list.scrollTop = scrollTop;
  }

  // ------------------------------------------------------------------ 选择 / 展开
  function toggleSelect(qid) {
    var p = S.pairs.find(function (x) { return x.qid === qid; });
    if (!p || p.status === 'archived') return;
    if (S.selected.has(qid)) S.selected.delete(qid); else S.selected.add(qid);
    renderContent(); renderCollectBar();
  }
  function setSelected(qid, on) {
    var p = S.pairs.find(function (x) { return x.qid === qid; });
    if (!p || p.status === 'archived') { renderContent(); return; }
    if (on) S.selected.add(qid); else S.selected.delete(qid);
    renderContent(); renderCollectBar();
  }
  function toggleExpand(qid) {
    if (S.expanded[qid]) delete S.expanded[qid]; else S.expanded[qid] = true;
    renderContent();
  }
  // 附件勾选（默认全选；取消勾选则该附件不随这条问答写入知识库）
  function setAttachmentSelected(key, on) {
    var parts = String(key || '').split(':');
    var p = S.pairs.find(function (x) { return x.qid === parts[0]; });
    if (!p) return;
    var a = (p.attachments || []).find(function (x) { return x.aid === parts[1]; });
    if (a) a.selected = !!on;
    renderContent(); renderCollectBar();
  }
  function onSelVisible() {
    var cv = computeView();
    var elig = cv.visible.filter(function (p) { return p.status !== 'archived'; });
    if (!elig.length) return;
    var allOn = elig.every(function (p) { return S.selected.has(p.qid); });
    elig.forEach(function (p) { if (allOn) S.selected.delete(p.qid); else S.selected.add(p.qid); });
    renderContent(); renderCollectBar();
  }

  // ------------------------------------------------------------------ 底部收集栏
  function renderCollectBar() {
    var show = S.view === 'locked';
    $('collectBar').hidden = !show;
    if (!show) return;
    var sel = selectedPairs();
    var chars = sel.reduce(function (n, p) { return n + (p.question || '').length + (p.answer || '').length; }, 0);
    var attN = sel.reduce(function (n, p) { return n + selAtts(p).length; }, 0);
    $('selNum').textContent = String(sel.length);
    if (!S.libId) $('selSub').textContent = '没有可归档的知识库：请先在归墟里建一个普通知识库';
    else if (sel.length) $('selSub').textContent = '共 ' + fmtInt(chars) + ' 字' + (attN ? ' · 附件 ' + attN + ' 个' : '') + ' · 将写入「' + libName(S.libId) + ' › ' + S.baseCategory + '」';
    else $('selSub').textContent = S.pairs.length ? '在列表里勾选要收集的问答（附件默认随问答一起收集）' : '读出问答后，在列表里勾选要收集的条目';

    var sig = S.libraries.map(function (l) { return l.library_id + ':' + l.name + ':' + l.item_count; }).join('|') + '#' + S.libId;
    if (sig !== S._libSig) {
      S._libSig = sig;
      $('libSelect').innerHTML = S.libraries.length
        ? S.libraries.map(function (l) {
            return '<option value="' + esc(l.library_id) + '"' + (l.library_id === S.libId ? ' selected' : '') + '>' + esc(l.name || l.library_id) + '（' + (l.item_count || 0) + '）</option>';
          }).join('')
        : '<option value="">（暂无可用知识库）</option>';
    }
    $('libSelect').disabled = S.collecting || !S.libraries.length;
    $('catText').textContent = S.baseCategory;
    $('btnCatEdit').title = '归档分类：' + S.baseCategory + ' · 主题：' + S.baseTopic + '（点击修改）';
    var btn = $('btnCollect');
    btn.disabled = S.collecting || sel.length === 0 || !S.libId;
    $('collectText').textContent = S.collecting ? '正在收集…' : (sel.length ? '收集所选 ' + sel.length + ' 条' : '收集所选');
    $('collectSpinner').hidden = !S.collecting;
  }

  // ------------------------------------------------------------------ 收集结果托盘
  function trayTitle(t) {
    var c = t.counts;
    if (c.fail > 0 && c.saved > 0) return '部分完成：已保存 ' + c.saved + ' 条，' + c.fail + ' 条失败';
    if (c.fail > 0 && c.saved === 0 && c.dup === 0) return '收集失败：' + c.fail + ' 条未能写入';
    if (c.fail > 0) return '已保存 ' + c.saved + ' 条，跳过重复 ' + c.dup + ' 条，' + c.fail + ' 条失败';
    if (c.saved > 0 && c.dup > 0) return '已收集 ' + c.saved + ' 条，跳过重复 ' + c.dup + ' 条';
    if (c.saved > 0) return '已收集 ' + c.saved + ' 条，已写入知识库';
    if (c.dup > 0) return '所选问答都已在知识库（跳过 ' + c.dup + ' 条重复）';
    return '没有可收集的条目';
  }

  function renderTray() {
    var el = $('resultTray'), t = S.tray;
    if (!t || !t.open) { el.hidden = true; return; }
    el.hidden = false;
    var c = t.counts;
    var ic = '✓', cls = 'ok';
    if (c.fail > 0) { ic = '!'; cls = c.saved > 0 || c.dup > 0 ? 'warn' : 'bad'; }
    else if (c.saved === 0 && c.dup > 0) { ic = '≡'; cls = 'warn'; }
    $('trayIc').textContent = ic; $('trayIc').className = 'tray-ic ' + cls;
    $('trayTitle').textContent = trayTitle(t);
    var sub = t.topError ? t.topError.message : ('写入位置：' + t.library + ' › ' + t.category + (t.topic && t.topic !== t.category ? ' · 主题 ' + t.topic : ''));
    $('traySub').textContent = sub;
    $('traySub').title = sub;

    var chips = '';
    if (c.saved) chips += '<span class="tchip ok">已保存 ' + c.saved + ' 条</span>';
    if (c.dup) chips += '<span class="tchip dup">重复跳过 ' + c.dup + ' 条</span>';
    if (c.fail) chips += '<span class="tchip bad">失败 ' + c.fail + ' 条</span>';
    if (!chips) chips = '<span class="tchip mut">没有变化</span>';
    $('trayChips').innerHTML = chips;

    $('trayList').innerHTML = (t.rows || []).map(function (r) {
      var kind = r.kind === 'saved' ? 'ok' : r.kind === 'dup' ? 'dup' : 'bad';
      var sym = r.kind === 'saved' ? '✓' : r.kind === 'dup' ? '≡' : '✕';
      var title = String(r.title || r.question || '').replace(/\s+/g, ' ').slice(0, 90);
      var canRetry = r.kind === 'fail' && r.retryable !== false && !S.collecting;
      return '<div class="tray-row' + (r.kind === 'fail' ? ' bad' : '') + '">' +
        '<span class="row-ic ' + kind + '">' + sym + '</span>' +
        '<div class="row-main"><div class="row-title">' + esc(title) + '</div><div class="row-msg">' + esc(r.message || '') + '</div></div>' +
        (canRetry ? '<div class="row-actions"><button type="button" class="link-btn retry-row" data-qid="' + esc(r.qid) + '">重试</button></div>' : '') +
      '</div>';
    }).join('');

    var retryN = (t.rows || []).filter(function (r) { return r.kind === 'fail' && r.retryable !== false; }).length;
    var btn = $('btnRetryFailed');
    btn.hidden = retryN === 0;
    btn.disabled = S.collecting;
    btn.textContent = '重试失败项（' + retryN + '）';
  }

  // ------------------------------------------------------------------ 读取窗口
  function applySnapshot(r) {
    S.snapSeq++;
    S.method = r.method || 'none';
    S.blocks = r.blocks || 0;
    S.elapsed = r.elapsed_ms || 0;
    S.extractedAt = r.extracted_at || '';
    S.files = Object.assign({ ok: true, stats: {}, unmatched: [], missing: [], notes: [], roots: [] }, r.files || {});
    S.pairs = (r.pairs || []).map(function (p) {
      var atts = (p.attachments || []).map(function (a) { return Object.assign({}, a, { selected: a.selected !== false }); });
      return Object.assign({}, p, { status: 'new', note: '', archivedVia: '', archivedItemId: '', archivedTitle: '', retryable: true, attachments: atts, archivedAttachments: [] });
    });
    if (!S.pairs.length) {
      var m = (S.files.missing || []).map(function (x) { return x.name; }).join('、');
      if (m) S.files.notes = (S.files.notes || []).concat(['问答里提到但本机没找到：' + m]);
    }
    S.selected = new Set();
    S.expanded = {};
    if (S.cat !== '全部' && !S.pairs.some(function (p) { return p.category === S.cat; })) S.cat = '全部';
    Array.from(S.tags).forEach(function (t) {
      if (!S.pairs.some(function (p) { return (p.tags || []).indexOf(t) !== -1; })) S.tags.delete(t);
    });
    S.status = 'all';
    S.checkErr = '';
  }

  function lockWindow(hwnd, hint) {
    if (!hwnd) return;
    S.view = 'locked';
    S.win = Object.assign({ hwnd: hwnd, title: '', app: '', exe: '' }, hint || {});
    S.loading = true; S.refreshing = false; S.loadError = null;
    S.pairs = []; S.selected = new Set(); S.expanded = {};
    S.search = ''; S.cat = '全部'; S.tags = new Set(); S.status = 'all';
    S.tray = null; S.method = ''; S.blocks = 0; S.elapsed = 0; S.checking = false;
    S.files = { ok: true, stats: {}, unmatched: [], missing: [], notes: [], roots: [] };
    syncSearchInput();
    renderAll();
    return call('lock', hwnd).then(function (r) {
      S.loading = false;
      if (!r || !r.ok) {
        S.loadError = { error: (r && r.error) || 'lock_failed', message: (r && r.message) || '读取窗口失败，请点「重新读取」再试一次。' };
        if (r && r.window) S.win = Object.assign({}, S.win, r.window);
        renderAll();
        return;
      }
      S.win = Object.assign({}, r.window);
      applySnapshot(r);
      renderAll();
      try { if (S.pairs.length) $('searchInput').focus(); } catch (e) { /* ignore */ }   // 锁定后直接可打字检索
      return runCheck();
    });
  }

  function refreshLocked() {
    if (S.loading || S.refreshing || !S.win || !S.win.hwnd) return;
    S.refreshing = true; S.loadError = null;
    renderWinBar();
    return call('refresh', S.win.hwnd).then(function (r) {
      S.refreshing = false;
      if (!r || !r.ok) {
        if (r && r.window) S.win = Object.assign({}, S.win, r.window);
        renderWinBar();
        toast((r && r.message) || '重新读取失败，请稍后再试', 'error', 5000);
        return;
      }
      S.win = Object.assign({}, S.win, r.window);
      S.tray = null;
      applySnapshot(r);
      renderAll();
      return runCheck();   // 窗口条统计会刷新成新的「已读出 N 组问答 · 方式 · 耗时」
    });
  }

  // 重复预检（只读）：把知识库已有的问答标成「知识库已有」，避免重复收集
  function runCheck() {
    if (S.loading || S.loadError || !S.pairs.length) { S.checking = false; renderIfLocked(); return Promise.resolve(); }
    if (!S.connected || !S.libId) { S.checking = false; renderIfLocked(); return Promise.resolve(); }
    S.checking = true; renderIfLocked();
    var seq = S.snapSeq, lib = S.libId;
    var items = S.pairs.map(function (p) { return { question: p.question, answer: p.answer, tags: p.tags }; });
    return call('check', { library_id: lib, items: items }).then(function (r) {
      S.checking = false;
      if (seq !== S.snapSeq || lib !== S.libId) { renderIfLocked(); return; }
      if (!r || !r.ok) {
        S.checkErr = (r && r.message) || '核对知识库失败';
        if (r && (r.error === 'unreachable' || r.error === 'bad_base')) { S.connected = false; }
        renderAll();
        return;
      }
      S.checkErr = '';
      var results = (r.data && r.data.results) || [];
      results.forEach(function (it) {
        var p = S.pairs[it.index];
        if (!p) return;
        if (it.duplicate) {
          if (p.status === 'archived' && p.archivedVia === 'saved') return;
          p.status = 'archived'; p.archivedVia = 'existing'; p.archivedItemId = it.existing_item_id || '';
          var exN = it.existing_attachment_count || 0;
          p.archivedAttachments = [];
          p.note = it.existing_title
            ? '知识库已有「' + it.existing_title + '」' + (exN ? '（原条目含 ' + exN + ' 个附件）' : '') + '，收集时会自动跳过'
            : (it.message || '知识库已收录，收集时会自动跳过');
          S.selected.delete(p.qid);
        } else if (p.archivedVia === 'existing') {
          p.status = 'new'; p.archivedVia = ''; p.archivedItemId = ''; p.note = '';
        }
      });
      renderAll();
    });
  }
  function renderIfLocked() { if (S.view === 'locked') { renderWinBar(); renderLockedState(); renderTray(); renderCollectBar(); } }

  // ------------------------------------------------------------------ 归档
  function subCategoryFor(p) {
    var base = String(S.baseCategory || '问答归档').trim();
    var cat = String(p.category || '').trim();
    if (!cat) return base;
    var segs = base.split('/').filter(Boolean);
    if (segs.length >= 4) return base;
    var combined = base + '/' + cat;
    if (combined.length > 80) return base;
    if (/[\\:*?"<>|]/.test(cat) || cat.length > 20) return base;
    return combined;
  }

  function toArchiveItem(p) {
    var atts = selAtts(p).map(function (a) {
      return { path: a.path || '', name: a.name || '', matched_by: a.matched_by || '', evidence: a.evidence || '', score: a.score || 0 };
    });
    return {
      question: p.question, answer: p.answer,
      category: subCategoryFor(p),
      tags: (p.tags || []).slice(0, 8),
      source: { window_title: (S.win && S.win.title) || '', app: (S.win && S.win.app) || '', hwnd: (S.win && S.win.hwnd) || 0 },
      attachments: atts,
    };
  }

  function applyArchiveResult(ch, data, rows) {
    (data.saved || []).forEach(function (s) {
      var p = ch[s.index]; if (!p) return;
      p.status = 'archived'; p.archivedVia = 'saved'; p.archivedItemId = s.item_id || ''; p.archivedTitle = s.title || '';
      var sAtts = s.attachments || [];
      p.archivedAttachments = sAtts.map(function (a) { return a.name; });
      p.note = '已写入「' + libName(S.libId) + '」› ' + (s.category || S.baseCategory) + (sAtts.length ? ' · 含 ' + sAtts.length + ' 个附件' : '');
      S.selected.delete(p.qid);
      rows.push({
        kind: 'saved', qid: p.qid, title: s.title || '', question: p.question,
        message: p.note + (s.chars ? ' · 问 ' + s.chars.question + ' 字 / 答 ' + s.chars.answer + ' 字' : '') +
          (sAtts.length ? ' · 附件：' + sAtts.map(function (a) { return a.name; }).join('、') : ''),
      });
    });
    (data.duplicates || []).forEach(function (d) {
      var p = ch[d.index]; if (!p) return;
      p.status = 'archived'; p.archivedVia = 'existing'; p.archivedItemId = d.existing_item_id || '';
      p.archivedAttachments = d.existing_attachments || [];
      p.note = d.message || (d.existing_title ? '知识库已有「' + d.existing_title + '」，已跳过（不重复写入）' : '知识库已有相同的问答，已跳过（不重复写入）');
      S.selected.delete(p.qid);
      rows.push({ kind: 'dup', qid: p.qid, title: d.existing_title || p.question, question: p.question, message: p.note });
    });
    (data.failed || []).forEach(function (f) {
      var p = ch[f.index]; if (!p) return;
      p.status = 'failed'; p.retryable = f.retryable !== false; p.note = f.message || '写入失败';
      if (p.retryable) { if (!S.selected.has(p.qid)) S.selected.add(p.qid); } else S.selected.delete(p.qid);
      rows.push({ kind: 'fail', qid: p.qid, title: p.question, question: p.question, message: p.note, retryable: p.retryable });
    });
  }

  function collect(items) {
    items = (items || []).filter(function (p) { return p && p.status !== 'archived'; });
    if (S.collecting || !items.length) return Promise.resolve();
    if (!S.libId) { toast('没有可归档的知识库，请先在归墟里启用一个普通知识库', 'warn', 4200); return Promise.resolve(); }
    S.collecting = true;
    var oldTray = S.tray; S.tray = null;
    renderWinBar(); renderCollectBar(); renderTray();
    showBusy(true, '正在写入知识库 · ' + items.length + ' 条…');

    var rows = [], topError = null;
    var queue = chunk(items, 100);
    var chain = Promise.resolve();

    queue.forEach(function (ch, ci) {
      chain = chain.then(function () {
        if (topError) return;
        var payload = {
          library_id: S.libId, category: S.baseCategory, topic: S.baseTopic,
          items: ch.map(toArchiveItem),
        };
        return call('archive', payload).then(function (r) {
          if (!r || !r.ok) {
            topError = { error: (r && r.error) || 'archive_failed', message: (r && r.message) || '写入失败，请稍后重试。' };
            for (var k = ci; k < queue.length; k++) {
              queue[k].forEach(function (p) {
                p.status = 'failed'; p.retryable = true; p.note = topError.message;
                if (!S.selected.has(p.qid)) S.selected.add(p.qid);
                rows.push({ kind: 'fail', qid: p.qid, title: p.question, question: p.question, message: topError.message, retryable: true });
              });
            }
            if (topError.error === 'library_not_found') { refreshTargets(true); }
            if (topError.error === 'unreachable' || topError.error === 'bad_base') { S.connected = false; }
            return;
          }
          if (S.connected !== true) S.connected = true;   // 写入成功说明归墟已在线，顺手恢复连接标记
          applyArchiveResult(ch, r.data || {}, rows);
          if (queue.length > 1) showBusy(true, '正在写入知识库 · 已处理 ' + Math.min(items.length, (ci + 1) * 100) + ' / ' + items.length + ' 条…');
        });
      });
    });

    return chain.then(function () {
      showBusy(false);
      S.collecting = false;
      var counts = { saved: 0, dup: 0, fail: 0 };
      rows.forEach(function (r) { if (r.kind === 'saved') counts.saved++; else if (r.kind === 'dup') counts.dup++; else counts.fail++; });
      S.tray = {
        open: true, rows: rows, topError: topError, counts: counts,
        library: libName(S.libId), category: S.baseCategory, topic: S.baseTopic,
      };
      if (!oldTray) { /* 首次收集无需特殊处理 */ }
      renderAll();   // 结果托盘本身就是最醒目的反馈：成功 / 重复跳过 / 失败与重试都在托盘里逐条列清楚
      return S.tray;
    }).catch(function (e) {
      showBusy(false);
      S.collecting = false;
      toast('收集过程出错：' + String(e && e.message || e), 'error', 5000);
      renderAll();
    });
  }

  function retryByQids(qids) {
    if (S.collecting) return;
    var items = [];
    qids.forEach(function (q) {
      var p = S.pairs.find(function (x) { return x.qid === q; });
      if (p && p.status === 'failed') items.push(p);
    });
    if (!items.length) { toast('这些条目已经不在失败状态了', 'calm', 2000); return; }
    items.forEach(function (p) { p.status = 'new'; p.retryable = true; p.note = ''; });
    collect(items);
  }
  function retryFailed() {
    if (!S.tray || S.collecting) return;
    retryByQids(S.tray.rows.filter(function (r) { return r.kind === 'fail' && r.retryable !== false; }).map(function (r) { return r.qid; }));
  }

  // ------------------------------------------------------------------ 归档位置（分类 / 主题）
  function validateCat(raw) {
    var s = String(raw || '').trim();
    if (!s) return { ok: false, msg: '分类不能为空' };
    var parts = s.replace(/\\/g, '/').split('/').map(function (x) { return x.trim(); }).filter(function (x) { return !!x; });
    if (!parts.length) return { ok: false, msg: '分类不能为空' };
    if (parts.length > 4) return { ok: false, msg: '分类最多 4 层（用 / 分隔）' };
    for (var i = 0; i < parts.length; i++) {
      var seg = parts[i];
      if (seg.length > 20) return { ok: false, msg: '每一层分类名最多 20 个字：「' + seg.slice(0, 12) + '…」太长了' };
      if (seg === '未分类' || seg === '.' || seg === '..') return { ok: false, msg: '分类名不能是「' + seg + '」' };
      if (/[\\:*?"<>|]/.test(seg) || /[\u0000-\u001f]/.test(seg)) return { ok: false, msg: '分类名不能包含 / \\ : * ? " < > | 等特殊符号' };
      if (seg !== seg.replace(/^[\s.]+|[\s.]+$/g, '')) return { ok: false, msg: '分类名不能以空格或点开头 / 结尾' };
    }
    var joined = parts.join('/');
    if (joined.length > 80) return { ok: false, msg: '分类路径太长（最多 80 字）' };
    return { ok: true, path: joined };
  }
  function openCatPop() {
    $('inpCat').value = S.baseCategory;
    $('inpTopic').value = S.baseTopic;
    $('catPop').hidden = false;
    $('inpCat').focus();
    $('inpCat').select();
  }
  function closeCatPop() { $('catPop').hidden = true; }
  function applyCatPop() {
    var catRaw = $('inpCat').value.trim() || S.defaults.category || '问答归档';
    var v = validateCat(catRaw);
    if (!v.ok) { toast(v.msg, 'warn', 3800); $('inpCat').focus(); return; }
    S.baseCategory = v.path;
    S.baseTopic = ($('inpTopic').value.trim() || v.path).slice(0, 40);
    S.prefs.catTouched = true; S.prefs.topicTouched = true;
    savePrefs(); closeCatPop(); renderCollectBar();
    toast('归档位置已改为「' + libName(S.libId) + ' › ' + S.baseCategory + '」', 'ok', 2800);
  }

  // ------------------------------------------------------------------ 捕捉窗口
  function startCapture() {
    if (S.capturing) return;
    if (!qa || typeof qa.beginCapture !== 'function') { toast('当前环境不支持窗口捕捉（预加载桥接不可用）', 'error', 4000); return; }
    S.capturing = true; renderCaptureButtons();
    call('beginCapture').then(function (r) {
      if (!r || !r.ok) {
        S.capturing = false; renderCaptureButtons();
        toast((r && r.message) || '无法开始捕捉，请稍后重试', 'error', 4800);
        return;
      }
      clearTimeout(S.capTimer);
      S.capTimer = setTimeout(function () {
        if (S.capturing) {
          S.capturing = false; renderCaptureButtons();
          toast('捕捉没有收到结果，已复位，请再试一次', 'warn', 4000);
        }
      }, 100000);
    });
  }

  function handleCaptureResult(res) {
    clearTimeout(S.capTimer);
    S.capturing = false;
    if (!res || !res.ok) {
      var err = (res && res.error) || '';
      if (err === 'cancel') { toast('已取消捕捉', 'calm', 1700); renderCaptureButtons(); return; }
      toast((res && res.message) || '捕捉失败，请再试一次', err === 'short_drag' ? 'warn' : 'error', 5200);
      renderCaptureButtons();
      return;
    }
    if (res.window && res.window.hwnd) lockWindow(res.window.hwnd, res.window);
    else renderCaptureButtons();
  }

  // ------------------------------------------------------------------ 窗口列表
  function openWinPicker() {
    $('winModal').hidden = false;
    $('winList').innerHTML = '<div class="win-empty"><span class="spinner xs"></span>　正在获取窗口列表…</div>';
    call('listWindows').then(function (r) {
      if ($('winModal').hidden) return;
      if (!r || !r.ok) { $('winList').innerHTML = '<div class="win-empty">' + esc((r && r.message) || '获取窗口列表失败，请稍后重试') + '</div>'; return; }
      var wins = r.windows || [];
      if (!wins.length) { $('winList').innerHTML = '<div class="win-empty">没有找到可以锁定的窗口。请先打开目标聊天窗口，再回来点这里。</div>'; return; }
      $('winList').innerHTML = wins.map(function (w) {
        var name = w.app || w.title || '';
        return '<button class="win-row" type="button" data-hwnd="' + w.hwnd + '" data-title="' + esc(w.title || '') + '" data-app="' + esc(w.app || '') + '" data-exe="' + esc(w.exe || '') + '">' +
          '<span class="win-avatar ' + colorCls(name) + '">' + esc(appLetter(name)) + '</span>' +
          '<span class="wr-main"><span class="wr-title">' + esc(w.title || '未命名窗口') + '</span>' +
          '<span class="wr-sub">' + esc(w.app || '未知应用') + ' · ' + (w.w || 0) + '×' + (w.h || 0) + (w.exe ? ' · ' + esc(shortExe(w.exe)) : '') + '</span></span>' +
          '<span class="wr-go">锁定 →</span>' +
        '</button>';
      }).join('');
    });
  }
  function closeWinPicker() { $('winModal').hidden = true; }

  // ------------------------------------------------------------------ 搜索框同步
  function syncSearchInput() {
    $('searchInput').value = S.search;
    $('btnClearSearch').hidden = !S.search;
  }

  // ------------------------------------------------------------------ 事件
  function bindEvents() {
    $('btnCapture').addEventListener('click', startCapture);
    $('btnPickWin').addEventListener('click', openWinPicker);
    $('connPill').addEventListener('click', reconnect);
    $('btnReconnect').addEventListener('click', reconnect);

    $('btnRefresh').addEventListener('click', refreshLocked);
    $('btnRecapture').addEventListener('click', startCapture);
    $('btnActivate').addEventListener('click', function () {
      if (!S.win || !S.win.hwnd) return;
      call('activate', S.win.hwnd).then(function (r) {
        if (!r || !r.ok) toast('没能切到目标窗口（可能已经关闭了）', 'warn', 3200);
      });
    });
    $('btnErrRetry').addEventListener('click', function () {
      if (S.win && S.win.hwnd) lockWindow(S.win.hwnd, S.win); else startCapture();
    });
    $('btnErrRecapture').addEventListener('click', startCapture);

    $('searchInput').addEventListener('input', function (e) {
      S.search = e.target.value || '';
      $('btnClearSearch').hidden = !S.search;
      renderContent();
    });
    $('btnClearSearch').addEventListener('click', function () {
      S.search = ''; syncSearchInput(); renderContent(); $('searchInput').focus();
    });

    $('statusSeg').addEventListener('click', function (e) {
      var b = e.target.closest('button[data-status]'); if (!b) return;
      S.status = b.getAttribute('data-status'); renderContent();
    });
    $('catChips').addEventListener('click', function (e) {
      var c = e.target.closest('[data-cat]'); if (!c) return;
      S.cat = c.getAttribute('data-cat'); renderContent();
    });
    $('tagChips').addEventListener('click', function (e) {
      var c = e.target.closest('[data-tag]'); if (!c) return;
      var t = c.getAttribute('data-tag');
      if (S.tags.has(t)) S.tags.delete(t); else S.tags.add(t);
      renderContent();
    });
    $('btnClearTags').addEventListener('click', function () { S.tags = new Set(); renderContent(); });

    $('btnSelVisible').addEventListener('click', onSelVisible);
    $('btnClearSel').addEventListener('click', function () {
      S.selected = new Set(); renderContent(); renderCollectBar();
    });

    $('list').addEventListener('change', function (e) {
      var att = e.target.closest('input[type="checkbox"][data-att]');
      if (att) { setAttachmentSelected(att.getAttribute('data-att'), att.checked); return; }
      var inp = e.target.closest('input[type="checkbox"][data-qid]'); if (!inp) return;
      setSelected(inp.getAttribute('data-qid'), inp.checked);
    });
    $('list').addEventListener('click', function (e) {
      var t = e.target;
      var tg = t.closest('.toggle');
      if (tg) { toggleExpand(tg.getAttribute('data-toggle')); return; }
      var rt = t.closest('.retry-one');
      if (rt) { retryByQids([rt.getAttribute('data-retry')]); return; }
      if (t.closest('.check') || t.closest('.fcheck') || t.closest('.fitem')) return;
      var selTxt = window.getSelection ? String(window.getSelection()) : '';
      if (selTxt) return;
      var card = t.closest('.card');
      if (card) toggleSelect(card.getAttribute('data-qid'));
    });
    $('list').addEventListener('keydown', function (e) {
      if ((e.key === 'Enter' || e.key === ' ') && e.target.classList && e.target.classList.contains('card')) {
        e.preventDefault(); toggleSelect(e.target.getAttribute('data-qid'));
      }
    });

    $('emptyActions').addEventListener('click', function (e) {
      var b = e.target.closest('button[data-act]'); if (!b) return;
      var act = b.getAttribute('data-act');
      if (act === 'refresh') refreshLocked();
      else if (act === 'recapture') startCapture();
      else if (act === 'clearfilters') {
        S.search = ''; S.cat = '全部'; S.tags = new Set(); S.status = 'all';
        syncSearchInput(); renderAll();
      }
    });

    $('btnCollect').addEventListener('click', function () { collect(selectedPairs()); });
    $('libSelect').addEventListener('change', function (e) {
      S.libId = e.target.value; savePrefs(); renderCollectBar(); runCheck();
    });
    $('btnCatEdit').addEventListener('click', function () {
      if ($('catPop').hidden) openCatPop(); else closeCatPop();
    });
    $('btnCatApply').addEventListener('click', applyCatPop);
    $('btnCatCancel').addEventListener('click', closeCatPop);
    $('btnCatReset').addEventListener('click', function () {
      $('inpCat').value = S.defaults.category || '问答归档';
      $('inpTopic').value = S.defaults.topic || S.defaults.category || '问答归档';
    });
    $('catPop').addEventListener('keydown', function (e) {
      if (e.key === 'Enter') { e.preventDefault(); applyCatPop(); }
      else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); closeCatPop(); }
    });
    document.addEventListener('pointerdown', function (e) {
      if ($('catPop').hidden) return;
      if ($('catPop').contains(e.target) || $('btnCatEdit').contains(e.target)) return;
      closeCatPop();
    }, true);

    $('btnRetryFailed').addEventListener('click', retryFailed);
    $('btnTrayClose').addEventListener('click', function () { if (S.tray) S.tray.open = false; renderTray(); });
    $('trayList').addEventListener('click', function (e) {
      var b = e.target.closest('.retry-row'); if (!b) return;
      retryByQids([b.getAttribute('data-qid')]);
    });

    $('btnModalClose').addEventListener('click', closeWinPicker);
    $('winModal').addEventListener('pointerdown', function (e) { if (e.target === $('winModal')) closeWinPicker(); });
    $('winList').addEventListener('click', function (e) {
      var row = e.target.closest('.win-row'); if (!row) return;
      var hwnd = Number(row.getAttribute('data-hwnd'));
      if (!hwnd) return;
      closeWinPicker();
      lockWindow(hwnd, { hwnd: hwnd, title: row.getAttribute('data-title') || '', app: row.getAttribute('data-app') || '', exe: row.getAttribute('data-exe') || '' });
    });

    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape') {
        if (!$('winModal').hidden) { closeWinPicker(); return; }
        if (!$('catPop').hidden) { closeCatPop(); return; }
      }
      if (e.ctrlKey && e.shiftKey && (e.code === 'KeyC' || e.key === 'C' || e.key === 'c')) {
        e.preventDefault();
        if ($('winModal').hidden) startCapture();
      }
    });
  }

  // ------------------------------------------------------------------ 启动
  function boot() {
    loadPrefs();
    bindEvents();
    if (qa.onCaptureResult) qa.onCaptureResult(handleCaptureResult);
    renderAll();
    connBusy = true; renderConn();
    call('appInfo').then(function (info) {
      S.info = info && info.ok ? info : null;
      connBusy = false;
      return refreshTargets(true);
    }).then(function (ok) {
      connBusy = false; renderAll();
      if (!ok) toast('归墟服务还没启动或连不上，收集前请先启动归墟（127.0.0.1:8765）', 'warn', 5200);
    });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
