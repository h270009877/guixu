/* Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
 * SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0 */
/* 归墟 v0.27 阅读室（B05）：上传原书 → 三层阅读进度 → 审阅台（预览 / 编辑全文 / 逐段重生成 / 引用回原文 / 转任务）→ 确认入库「阅读心得」
   + 主题书架 + 跨书对照 + 读者画像
   依赖 app.js 全局：api / state / esc / toast / modal / closeModal / confirmBox / switchView / fmtTime */
'use strict';
(function () {
  const R = {
    st: null, books: [], counts: {}, shelf: [], shelfQ: '', shelfOpen: {}, cur: null, poll: 0, mode: 'home', edit: false,
    file: null, actionTexts: [], busy: false, cmp: null, models: null,
  };
  function $(s, r) { return (r || document).querySelector(s); }
  function clip(s, n) { s = String(s || ''); return s.length > n ? s.slice(0, n - 1) + '…' : s; }
  function stopPoll() { if (R.poll) { clearTimeout(R.poll); R.poll = 0; } }
  function errMsg(e) { return (e && e.message) ? e.message : String(e || '操作失败'); }

  const ST_CLS = { queued: 'wait', reading: 'run', draft: 'rv', confirmed: 'ok', failed: 'bad', discarded: 'off' };

  /* ---------------- 轻量 Markdown（预览用） ---------------- */
  function mdInline(s, opts) {
    opts = opts || {};
    s = esc(s);
    s = s.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>').replace(/`([^`]+)`/g, '<code>$1</code>');
    s = s.replace(/\[第(\d+)章\]/g, function (m, n) { return '<button class="rd-cite" type="button" data-rd-ch="' + n + '">第' + n + '章</button>'; });
    return s;
  }
  function mdBody(md, opts) {
    opts = opts || {};
    const lines = String(md || '').replace(/\r\n/g, '\n').split('\n');
    const out = [];
    let i = 0, n = lines.length;
    while (i < n) {
      const raw = lines[i], s = raw.trim();
      if (!s) { i++; continue; }
      if (/^#{2,4}\s/.test(s)) { out.push('<h4>' + mdInline(s.replace(/^#+\s*/, '')) + '</h4>'); i++; continue; }
      if (/^>\s?/.test(s)) {
        const buf = [];
        while (i < n && /^>\s?/.test(lines[i].trim())) { buf.push(mdInline(lines[i].trim().replace(/^>\s?/, ''))); i++; }
        out.push('<blockquote>' + buf.join('<br>') + '</blockquote>');
        continue;
      }
      if (/^[-*•]\s+/.test(s)) {
        const items = [];
        while (i < n && /^[-*•]\s+/.test(lines[i].trim())) { items.push('<li>' + mdInline(lines[i].trim().replace(/^[-*•]\s+/, '')) + '</li>'); i++; }
        out.push('<ul>' + items.join('') + '</ul>');
        continue;
      }
      if (/^\d+[.、)]\s+/.test(s)) {
        const items = [];
        while (i < n && /^\d+[.、)]\s+/.test(lines[i].trim())) {
          const body = lines[i].trim().replace(/^\d+[.、)]\s+/, '');
          let btn = '';
          if (opts.tasks) {
            const idx = R.actionTexts.push(body.replace(/[*`]/g, '')) - 1;
            btn = ' <button class="rd-totask" type="button" data-rd-task="' + idx + '" title="把这条变成任务看板里的任务（来源可回跳）">＋转任务</button>';
          }
          items.push('<li>' + mdInline(body) + btn + '</li>');
          i++;
        }
        out.push('<ol>' + items.join('') + '</ol>');
        continue;
      }
      const buf = [];
      while (i < n && lines[i].trim() && !/^\s*(?:[-*•]\s+|\d+[.、)]\s+|>\s?|#{2,4}\s)/.test(lines[i])) { buf.push(mdInline(lines[i].trim())); i++; }
      out.push('<p>' + buf.join('<br>') + '</p>');
    }
    return out.join('\n');
  }

  /* ---------------- 角标与数据 ---------------- */
  function setBadge(b) {
    const el = document.getElementById('readerCount');
    if (!el) return;
    const n = (b && b.review) || 0;
    el.hidden = !(n > 0);
    el.textContent = String(n);
    el.title = '待审阅 ' + n + ' 本' + ((b && b.reading) ? ' · 阅读中 ' + b.reading + ' 本' : '');
  }
  async function refreshBadge() {
    try { const d = await api('/reader/books'); setBadge(d.badge || d.counts || {}); return d; } catch (e) { return null; }
  }
  async function loadAll() {
    const q = '?library_id=' + encodeURIComponent(state.curLib || '');
    try {
      const pModels = api('/reader/models' + q).catch(function () { return null; });
      const res = await Promise.all([api('/reader/status' + q), api('/reader/books'), api('/reader/shelf'), pModels]);
      R.st = res[0]; R.books = res[1].books || []; R.counts = res[1].counts || {};
      R.shelf = res[2].shelves || [];
      if (res[3]) R.models = res[3];
      setBadge(res[1].badge || R.counts);
    } catch (e) { toast(errMsg(e)); }
  }

  /* ---------------- 首页：草稿 / 书架 ---------------- */
  let modelsPromise = null;
  function ensureModels(force) {
    if (!force && R.models && (R.models.models || []).length) return Promise.resolve(R.models);
    if (!force && modelsPromise) return modelsPromise;
    const q = '?library_id=' + encodeURIComponent(state.curLib || '');
    modelsPromise = api('/reader/models' + q).then(function (d) {
      modelsPromise = null;
      if (d && (d.models || []).length) R.models = d;
      return R.models || { models: [] };
    }).catch(function () { modelsPromise = null; return R.models || { models: [] }; });
    return modelsPromise;
  }
  function pluginOptsHtml(sel) {
    const plugs = (R.models && R.models.plugins) || [];
    if (!plugs.length) return '';
    return '<optgroup label="插件引擎 · 电子书分析智能体">' + plugs.map(function (x) {
      return '<option value="' + esc(x.id) + '"' + (x.id === sel ? ' selected' : '') + '>' + esc(x.label || x.id) + '</option>';
    }).join('') + '</optgroup>';
  }
  function modelOptsHtml(sel) {
    const list = (R.models && R.models.models) || [];
    const base = list.map(function (x) {
      const txt = (x.label || x.id) + (x.note ? ' ' + x.note : '');
      return '<option value="' + esc(x.id) + '"' + (x.id === sel ? ' selected' : '') + '>' + esc(txt) + '</option>';
    }).join('');
    return base + pluginOptsHtml(sel);
  }
  /* 阅读引擎下拉的选项（上传弹窗 / 编辑弹窗共用）：自动 / 只用云端 / 只用本机 + 插件引擎分组 */
  function engineOptsHtml(sel) {
    const st = R.st || {};
    const cur = String(sel || 'auto');
    const base = [['auto', '自动（优先云端）'], ['cloud', '只用云端'], ['local', '只用本机']].map(function (o) {
      return '<option value="' + o[0] + '"' + (cur === o[0] ? ' selected' : '') + '>' + o[1] + '</option>';
    }).join('');
    if (!st.plugin_ready) return base;
    return base + '<optgroup label="插件引擎 · 电子书分析智能体"><option value="plugin:books_kb"' + (cur === 'plugin:books_kb' ? ' selected' : '') +
      '>插件 · 书→可检索知识（Book-Skill 知识化）</option></optgroup>';
  }
  function modelSelectHtml() {
    const m = R.models || {};
    const list = m.models || [];
    if (!list.length) return '';
    const st = R.st || {};
    const sel = String(st.model_selected || m.selected || 'auto');
    return '<label class="rd-chip rd-chip-model" title="阅读模型：可选设置里已连接的云端模型（如 DeepSeek）与本机 Ollama 模型；改选后「继续读 / 重生成 / 跨书对照」都会用所选模型">' +
      '<span class="rd-model-k">阅读模型</span><select id="rdModelSel" aria-label="选择阅读模型">' + modelOptsHtml(sel) + '</select></label>';
  }
  function ctxChips() {
    const st = R.st || {};
    const sel = String(st.model_selected || 'auto');
    const cur = st.default_engine || '';
    const usingCloud = sel.indexOf('cloud:') === 0 || (sel === 'auto' && cur === 'cloud');
    const usingLocal = sel.indexOf('local:') === 0 || (sel === 'auto' && cur === 'local');
    const cl = st.cloud_label || '云端模型';
    const ll = st.local_label || '本机模型';
    const curTag = '<b class="rd-cur">当前使用</b>';
    const cloud = st.cloud_ready
      ? '<span class="rd-chip ok' + (usingCloud ? ' is-cur' : '') + '" title="' + esc(cl) + '">云端就绪：' + esc(cl) + (usingCloud ? curTag : '') + '</span>'
      : '<span class="rd-chip off" title="' + esc(st.cloud_reason || '') + '">云端未就绪' + (st.cloud_reason ? '：' + esc(st.cloud_reason) : '') + '</span>';
    const local = st.local_ready
      ? '<span class="rd-chip ok' + (usingLocal ? ' is-cur' : '') + '" title="' + esc(ll) + '">本机就绪：' + esc(ll) + (usingLocal ? curTag : '') + '</span>'
      : '<span class="rd-chip off" title="' + esc(st.local_reason || '') + '">本机未就绪' + (st.local_reason ? '：' + esc(st.local_reason) : '') + '</span>';
    const pluginSel = sel === 'plugin:books_kb';
    let plug = '';
    if (st.plugin_ready) {
      plug = '<span class="rd-chip plugin' + (pluginSel ? ' is-cur' : '') + '" title="插件引擎 books-kb：逐章拆分 / 断点续跑 / 回查原文 / 引用锚定 + 防剧透（只接管流程，语言生成仍用所选的云端或本机模型）">' +
        esc(st.plugin_chip || ('插件就绪：books-kb v' + (st.plugin_version || '0.1.0'))) + (pluginSel ? curTag : '') + '</span>';
    } else if (st.plugin_note) {
      plug = '<span class="rd-chip off" title="' + esc(st.plugin_note) + '">插件未就绪</span>';
    }
    return modelSelectHtml() + cloud + local + plug;
  }
  async function onModelChange() {
    const ms = $('#rdModelSel');
    if (!ms || ms.disabled) return;
    ms.disabled = true;
    try {
      const d = await api('/reader/model', { method: 'POST', body: JSON.stringify({ model: ms.value, library_id: state.curLib || '' }) });
      if (d && d.models) R.models = { models: d.models, plugins: d.plugins || [], selected: d.selected, selected_label: d.selected_label };
      await loadAll();
      if (R.mode === 'home') renderHome();
      toast('已切换阅读模型：' + ((d && d.selected_label) || '') + '（继续读 / 重生成 / 跨书对照都会用它）');
    } catch (e) {
      toast(errMsg(e));
      await loadAll();
      if (R.mode === 'home') renderHome();
    }
  }
  function draftCard(b) {
    const p = b.progress || {};
    const acts = [];
    if (b.status === 'draft') {
      acts.push('<button class="btn-black rd-mini" type="button" data-rd-open="' + esc(b.id) + '">去审阅</button>');
      acts.push('<button class="btn-line rd-mini" type="button" data-rd-edit="' + esc(b.id) + '">编辑</button>');
      acts.push('<button class="btn-line rd-mini" type="button" data-rd-discard="' + esc(b.id) + '">删除</button>');
    } else if (b.status === 'failed') {
      acts.push('<button class="btn-black rd-mini" type="button" data-rd-retry="' + esc(b.id) + '">继续读</button>');
      acts.push('<button class="btn-line rd-mini" type="button" data-rd-open="' + esc(b.id) + '">详情</button>');
      acts.push('<button class="btn-line rd-mini" type="button" data-rd-edit="' + esc(b.id) + '">编辑</button>');
      acts.push('<button class="btn-line rd-mini" type="button" data-rd-discard="' + esc(b.id) + '">删除</button>');
    } else {
      acts.push('<button class="btn-line rd-mini" type="button" data-rd-open="' + esc(b.id) + '">看进度</button>');
      acts.push('<button class="btn-line rd-mini" type="button" data-rd-stop="' + esc(b.id) + '">强行停止</button>');
      acts.push('<button class="btn-line rd-mini" type="button" data-rd-edit="' + esc(b.id) + '">编辑</button>');
      acts.push('<button class="btn-line rd-mini" type="button" data-rd-discard="' + esc(b.id) + '">删除</button>');
    }
    const bar = (b.status === 'reading' || b.status === 'queued')
      ? '<div class="rd-bar"><i style="width:' + Math.min(100, p.pct || 0) + '%"></i></div><div class="rd-bartx">' + esc(p.label || '排队中') + ' · ' + (p.pct || 0) + '%</div>' : '';
    const err = (b.status === 'failed' && b.error) ? '<div class="rd-err">' + esc(b.error.message || '处理失败') + '</div>' : '';
    const units = (b.status === 'draft' && b.failed_units && b.failed_units.length)
      ? '<div class="rd-warn">有 ' + b.failed_units.length + ' 段没读到（第 ' + esc(String(b.failed_units[0].chapter || '?')) + ' 章等）；点「去审阅」可看原因并补读</div>' : '';
    const meta = [b.format_label, b.chars ? (b.chars + ' 字') : '', b.chapters_total ? (b.chapters_total + ' 章') : '',
      '深度：' + (b.depth_label || '')].filter(Boolean).join(' · ');
    return '<article class="rd-card st-' + esc(b.status) + '" data-book="' + esc(b.id) + '">' +
      '<div class="rd-card-top"><span class="rd-badge ' + (ST_CLS[b.status] || '') + '">' + esc(b.status_label || '') + '</span>' +
      '<span class="rd-card-meta">' + esc(meta) + '</span></div>' +
      '<h3 class="rd-card-title">《' + esc(b.title) + '》' + (b.purpose ? ' <small>' + esc(clip(b.purpose, 28)) + '</small>' : '') + '</h3>' + bar + err + units +
      (b.warnings && b.warnings.length ? '<div class="rd-warn">' + esc(b.warnings[0]) + (b.warnings.length > 1 ? ' 等 ' + b.warnings.length + ' 条提示' : '') + '</div>' : '') +
      '<div class="rd-card-foot">' + acts.join('') + '</div></article>';
  }
  /* ---------------- 主题书架：封面 + 右侧简介/关键词 + 搁板 ---------------- */
  const SHELF_LEAD = 3;    // 每个书架第一排摆 3 本大封面（右侧带一句话介绍与关键词）
  const SHELF_PER_ROW = 5; // 第二排起每排摆 5 本，右侧同样带介绍与关键词
  const SHELF_DEFAULT = SHELF_LEAD + SHELF_PER_ROW; // 默认摆 2 排（3 + 5 = 8 本），更多时可点「全部 N 本」展开
  const COVER_TONES = [
    ['#1E3A36', '#3D6157', '#F5EFE2'],
    ['#5A2B22', '#8B4C38', '#F7EDE0'],
    ['#25354B', '#3E5772', '#F2EFE6'],
    ['#3D3147', '#5F4C6C', '#F4EDE9'],
    ['#6A4A20', '#9A7133', '#FAF3E3'],
    ['#2C444E', '#4C6B73', '#EEF3EE'],
    ['#4A392D', '#76583E', '#F6EFE3'],
    ['#3A403B', '#5D665C', '#F1F0E6'],
  ];
  function coverTone(s) {
    let h = 7;
    s = String(s || '');
    for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) >>> 0;
    return COVER_TONES[h % COVER_TONES.length];
  }
  function shelfCoverHtml(b) {
    const t = coverTone(b.title || b.id || '');
    const nm = String(b.title || '未命名').replace(/^《\s*/, '').replace(/\s*》$/, '');
    const img = b.has_cover
      ? '<img class="rd-bk-img" src="/api/v1/reader/books/' + encodeURIComponent(b.id) + '/cover" alt="" loading="lazy" onerror="this.remove()">' : '';
    return '<span class="rd-bk-cover">' +
      '<span class="rd-bk-ty" style="background:linear-gradient(155deg,' + t[1] + ' 0%,' + t[0] + ' 78%);color:' + t[2] + '">' +
      '<i class="rd-bk-ty-rule"></i><span class="rd-bk-ty-t">' + esc(clip(nm, 32)) + '</span>' +
      '<em class="rd-bk-ty-a">' + esc(clip(b.author || '归墟阅读室', 16)) + '</em><i class="rd-bk-ty-seal">阅</i></span>' +
      img + '<span class="rd-bk-open">' + (b.rating ? '★' + b.rating + ' · ' : '') + '打开读后稿</span></span>';
  }
  function shelfMenuHtml(b) {
    return '<div class="rd-bk-menu" role="menu" aria-label="《' + esc(b.title || '未命名') + '》编辑菜单">' +
      '<button class="rd-bkm" type="button" role="menuitem" data-rd-open="' + esc(b.id) + '">打开</button>' +
      '<button class="rd-bkm" type="button" role="menuitem" data-rd-edit-book="' + esc(b.id) + '" title="改书名 / 书架 / 评分">编辑</button>' +
      (b.item_id ? '<button class="rd-bkm" type="button" role="menuitem" data-rd-item="' + esc(b.item_id) + '" title="打开知识库条目">条目</button>' : '') +
      '</div>';
  }
  function shelfCard(b, lead) {
    const tip = '《' + (b.title || '未命名') + '》' + (b.author ? ' · ' + b.author : '') +
      (b.rating ? ' · ' + b.rating + ' 星' : '') + (b.confirmed_at ? ' · ' + fmtTime(b.confirmed_at).slice(0, 10) : '') + '（点击打开）';
    const one = String(b.one_line || '').trim();
    const kws = (b.themes || []).map(function (x) { return String(x == null ? '' : x).trim(); })
      .filter(Boolean).slice(0, lead ? 4 : 3);
    const meta = [b.author, b.rating ? ('★' + b.rating) : ''].filter(Boolean).join(' · ');
    return '<div class="rd-bk-card' + (lead ? ' is-lead' : '') + '">' +
      '<div class="rd-bk-wrap"><button class="rd-bk" type="button" data-rd-open="' + esc(b.id) + '" title="' + esc(tip) + '">' + shelfCoverHtml(b) + '</button>' + shelfMenuHtml(b) + '</div>' +
      '<div class="rd-bk-info" data-rd-open="' + esc(b.id) + '" title="点击打开读后稿">' +
        '<div class="rd-bk-name">' + esc(b.title || '未命名') + '</div>' +
        (meta ? '<div class="rd-bk-author">' + esc(meta) + '</div>' : '') +
        (one ? '<p class="rd-bk-line">' + esc(clip(one, lead ? 90 : 52)) + '</p>' : '') +
        (kws.length ? '<div class="rd-bk-tags">' + kws.map(function (k) { return '<span class="rd-bk-tag">' + esc(k) + '</span>'; }).join('') + '</div>' : '') +
      '</div></div>';
  }
  // 一排书 = 一行 + 一条搁板；第一排 3 本大封面，第二排起每排 5 本；整组摆出时末排用浅灰空位补齐
  function shelfRowHtml(items, lead, pad, cols) {
    let ghosts = '';
    // 空位占位只补第二排起的小封面行；第一排不足 3 本时留空即可（大空块太抢眼）
    if (pad && !lead && items.length < cols) ghosts = new Array(cols - items.length + 1).join('<span class="rd-bk-ghost" aria-hidden="true"></span>');
    return '<div class="rd-shelf-row ' + (lead ? 'is-lead' : 'is-grid') + '">' + items.map(function (b) { return shelfCard(b, lead); }).join('') +
      ghosts + '</div><div class="rd-shelf-plank"></div>';
  }
  function shelfRowsHtml(shown, pad) {
    let out = '';
    if (shown.length) out += shelfRowHtml(shown.slice(0, SHELF_LEAD), true, pad, SHELF_LEAD);
    for (let i = SHELF_LEAD; i < shown.length; i += SHELF_PER_ROW) {
      out += shelfRowHtml(shown.slice(i, i + SHELF_PER_ROW), false, pad, SHELF_PER_ROW);
    }
    return out;
  }
  function shelfGroupHtml(g) {
    const all = g.books || [];
    const q = String(R.shelfQ || '').trim();
    const open = !!R.shelfOpen[g.name];
    const shown = (q || open || all.length <= SHELF_DEFAULT) ? all : all.slice(0, SHELF_DEFAULT);
    const more = (q || all.length <= SHELF_DEFAULT)
      ? '<span class="rd-shelf-all is-plain">全部 ' + all.length + ' 本</span>'
      : '<button class="rd-shelf-all" type="button" data-rd-shelf-more="' + esc(g.name) + '" aria-expanded="' + (open ? 'true' : 'false') + '">' +
        (open ? '收起' : ('全部 ' + all.length + ' 本')) + ' <i>' + (open ? '‹' : '›') + '</i></button>';
    return '<div class="rd-shelf-group" data-shelf="' + esc(g.name) + '"><div class="rd-shelf-head"><h3>' + esc(g.name) + '</h3>' + more + '</div>' +
      '<div class="rd-shelf-books">' + shelfRowsHtml(shown, shown.length === all.length) + '</div></div>';
  }
  function shelvedGroups() {
    const q = String(R.shelfQ || '').trim().toLowerCase();
    const out = [];
    let total = 0;
    (R.shelf || []).forEach(function (g) {
      let books = g.books || [];
      if (q) {
        const nameHit = String(g.name || '').toLowerCase().indexOf(q) >= 0;
        if (!nameHit) {
          books = books.filter(function (b) {
            return [b.title, b.author, b.one_line].concat(b.themes || []).some(function (v) { return String(v || '').toLowerCase().indexOf(q) >= 0; });
          });
        }
        if (!books.length) return;
      }
      total += books.length;
      out.push({ name: g.name, count: books.length, books: books });
    });
    return { groups: out, total: total };
  }
  function shelfBookById(id) {
    let out = null;
    (R.shelf || []).forEach(function (g) {
      (g.books || []).forEach(function (b) { if (b.id === id) out = b; });
    });
    return out;
  }
  function renderShelfBox() {
    const box = document.getElementById('rdShelfBox');
    if (!box) return;
    const q = String(R.shelfQ || '').trim();
    const res = shelvedGroups();
    const stat = document.getElementById('rdShelfStat');
    if (stat) stat.innerHTML = (q ? '找到 ' : '共 ') + '<b>' + res.groups.length + '</b> 个书架 · <b>' + res.total + '</b> 本书';
    if (!res.groups.length) {
      box.innerHTML = '<div class="rd-empty">没找到匹配的书。换个关键词试试，或清空搜索查看全部书架。</div>';
      return;
    }
    box.innerHTML = res.groups.map(shelfGroupHtml).join('');
    box.querySelectorAll('[data-rd-open]').forEach(function (el) { el.onclick = function () { openBook(el.dataset.rdOpen); }; });
    box.querySelectorAll('[data-rd-edit-book]').forEach(function (el) {
      el.onclick = function () {
        const b = shelfBookById(el.dataset.rdEditBook);
        if (b) openShelfEdit(b); else openEdit(el.dataset.rdEditBook);
      };
    });
    box.querySelectorAll('[data-rd-item]').forEach(function (el) {
      el.onclick = function () {
        const iid = el.dataset.rdItem; if (!iid) return;
        switchView('library'); if (typeof openItem === 'function') openItem(iid);
      };
    });
    box.querySelectorAll('[data-rd-shelf-more]').forEach(function (el) {
      el.onclick = function () { const k = el.dataset.rdShelfMore; R.shelfOpen[k] = !R.shelfOpen[k]; renderShelfBox(); };
    });
  }
  function renderHome() {
    const box = document.getElementById('readerWrap');
    if (!box) return;
    R.mode = 'home'; stopPoll();
    const c = R.counts || {};
    const drafts = R.books.filter(function (b) { return b.status !== 'confirmed'; });
    const shelves = R.shelf || [];
    const shelfInner = shelves.length
      ? '<div class="rd-shelf-board"><div class="rd-shelf-tools"><label class="rd-shelf-search"><svg class="ic"><use href="#i-search"></use></svg>' +
        '<input id="rdShelfQ" type="search" autocomplete="off" maxlength="40" placeholder="搜索书架（书名 / 作者 / 主题）" value="' + esc(R.shelfQ || '') + '">' +
        '<button class="rd-shelf-clear" id="rdShelfClear" type="button" title="清空搜索" hidden>×</button></label>' +
        '<div class="rd-shelf-stat" id="rdShelfStat"></div></div><div id="rdShelfBox"></div></div>'
      : '<div class="rd-empty">还没有入库的读后笔记。读完一本、在审阅台点「确认入库」后，它会带着原书和读书卡住进「' + esc((R.st && R.st.default_category) || '阅读心得') + '」分类，并出现在这里。</div>';
    box.innerHTML = '<div class="rd-page">' +
      '<div class="rd-head"><div><h2>阅读室</h2><p>上传电子书 → 本地解析、三层阅读 → 带原文引用的读后草稿 → 审阅后确认入库「' + esc((R.st && R.st.default_category) || '阅读心得') + '」。草稿确认前不进知识库、不参与搜索。</p><div class="rd-chips">' + ctxChips() + '</div></div>' +
      '<div class="rd-head-acts"><button class="btn-black" id="rdUploadBtn" type="button">＋ 上传原书</button><button class="btn-line" id="rdCompareBtn" type="button">跨书对照</button><button class="btn-line" id="rdRefreshBtn" type="button">刷新</button></div></div>' +
      '<section class="rd-sec-wrap"><div class="rd-sec-title"><b>正在读 · 待审阅</b><span>' + (drafts.length ? '共 ' + drafts.length + ' 本（待审阅 ' + (c.draft || 0) + ' · 阅读中 ' + ((c.reading || 0) + (c.queued || 0)) + ' · 失败 ' + (c.failed || 0) + '）' : '还没有草稿：点右上角「上传原书」开始') + '</span></div>' +
      (drafts.length ? '<div class="rd-cards">' + drafts.map(draftCard).join('') + '</div>' : '') + '</section>' +
      '<section class="rd-sec-wrap"><div class="rd-sec-title"><b>主题书架</b><span>' + ((R.st && R.st.shelf_tip) || '已入库的读后笔记按主题词分组（确认入库时可改主题）；点封面即可打开读后稿') + '</span></div>' +
      shelfInner + '</section>' +
      '<div class="rd-tip">小提示：<b>PDF / EPUB / DOCX / TXT / MD / HTML</b> 可直接传（≤ ' + esc((R.st && R.st.max_upload_mb) || 100) + ' MB）；扫描版 PDF 会自动逐页 OCR（较慢）；<b>MOBI / AZW3</b> 请先用 Calibre 转成 EPUB 再传。读后文档里的 [第N章] 可点回原文；「马上能做的 3 件事」入库后能一键转任务。</div>' +
      '</div>';
    const ub = $('#rdUploadBtn', box); if (ub) ub.onclick = function () { R.file = null; R.mode = 'upload'; renderUpload(); };
    const cb = $('#rdCompareBtn', box); if (cb) cb.onclick = openCompare;
    const rb = $('#rdRefreshBtn', box); if (rb) rb.onclick = function () { loadAll().then(renderHome); };
    const msel = $('#rdModelSel', box); if (msel) msel.onchange = onModelChange;
    box.querySelectorAll('[data-rd-open]').forEach(function (el) { el.onclick = function () { openBook(el.dataset.rdOpen); }; });
    box.querySelectorAll('[data-rd-discard]').forEach(function (el) { el.onclick = function () { discard(el.dataset.rdDiscard); }; });
    box.querySelectorAll('[data-rd-retry]').forEach(function (el) { el.onclick = function () { retry(el.dataset.rdRetry); }; });
    box.querySelectorAll('[data-rd-stop]').forEach(function (el) { el.onclick = function () { stopBook(el.dataset.rdStop); }; });
    box.querySelectorAll('[data-rd-edit]').forEach(function (el) { el.onclick = function () { openEdit(el.dataset.rdEdit); }; });
    if (shelves.length) {
      renderShelfBox();
      const q = $('#rdShelfQ', box), qc = $('#rdShelfClear', box);
      function syncQ() { if (qc) qc.hidden = !String(R.shelfQ || '').trim(); }
      syncQ();
      if (q) {
        q.oninput = function () { R.shelfQ = q.value || ''; syncQ(); renderShelfBox(); };
        q.onkeydown = function (ev) { if (ev.key === 'Escape') { q.value = ''; R.shelfQ = ''; syncQ(); renderShelfBox(); } };
      }
      if (qc) qc.onclick = function () { R.shelfQ = ''; if (q) { q.value = ''; q.focus(); } syncQ(); renderShelfBox(); };
    }
  }

  /* ---------------- 上传 ---------------- */
  function upHint(eng) {
    const st = R.st || {};
    const e = String(eng == null ? '' : eng);
    if (e === 'plugin:books_kb' && st.plugin_ready) {
      return '将用<b>插件引擎 · 书→可检索知识（books-kb v' + esc(st.plugin_version || '0.1.0') + '）</b>阅读：四步走完 —— <b>逐章拆分</b>（按需加载）· <b>断点续跑</b> · <b>每条结论回查原文</b>（核不上标「未核验」）· <b>引用锚定 + 防剧透</b>；读完整理出知识包 SKILL.md / chapters / glossary / patterns / cheatsheet。语言生成仍走顶部「阅读模型」，不额外收费。';
    }
    if (st.default_engine === 'cloud') return '将用<b>云端（' + esc(st.cloud_label || '') + '）</b>阅读：书的内容会分段发送给云端模型（写一条 AI 台账）；不想外发可取消勾选「允许云端」改用本机模型。';
    if (st.default_engine === 'local') return '将用<b>本机模型（' + esc(st.local_label || '') + '）</b>阅读：不出网、免费，但慢一些（全书可能几十分钟），且心得质量弱于云端。';
    return '<b>没有可用的阅读引擎</b>：请先到设置启用 AI 服务（DeepSeek，需密钥与出站总开关）或本机 Ollama 模型。现在上传会被拒绝。';
  }
  function renderUpload() {
    const box = document.getElementById('readerWrap');
    if (!box) return;
    R.mode = 'upload'; stopPoll();
    const st = R.st || {};
    const depths = st.depth_order || ['skim', 'standard', 'deep'];
    box.innerHTML = '<div class="rd-page"><div class="rd-head"><div><h2>上传原书</h2><p>支持 PDF / EPUB / DOCX / TXT / MD / HTML（≤ ' + esc(st.max_upload_mb || 100) + ' MB）；MOBI / AZW3 请先用 Calibre 转 EPUB；扫描版 PDF 会逐页 OCR（慢）。</p></div>' +
      '<div class="rd-head-acts"><button class="btn-line" id="rdUpCancel" type="button">取消</button></div></div>' +
      '<div class="rd-up"><label class="rd-drop" id="rdDrop"><input type="file" id="rdFile" accept=".pdf,.epub,.docx,.txt,.md,.markdown,.html,.htm,.mobi,.azw3"><div class="rd-drop-in"><b>点击选择电子书</b>　或把文件拖到这里</div><div class="rd-file" id="rdFileName">还没有选文件</div></label>' +
      '<div class="rd-up-grid"><label>阅读深度 <select id="rdDepth">' + depths.map(function (k) { return '<option value="' + esc(k) + '"' + (k === 'standard' ? ' selected' : '') + '>' + esc((st.depths || {})[k] || k) + '</option>'; }).join('') + '</select></label>' +
      '<label>阅读引擎 <select id="rdEngine">' + engineOptsHtml('auto') + '</select></label>' +
      '<label>只读哪几章（可留空 = 全书）<input id="rdChapters" type="text" maxlength="120" placeholder="如 1-3,5"></label></div>' +
      '<label class="rd-chk"><input type="checkbox" id="rdAllowCloud" checked> 允许把本书内容发送给云端模型（DeepSeek）—— 不勾选则只能用本机模型；整本书会分段发送，并在 AI 台账留一条记录</label>' +
      '<div class="rd-up-grid one"><label>这次阅读想解决什么问题（可选）<input id="rdPurpose" type="text" maxlength="500" placeholder="例：把详情页转化率做上去 / 搞懂家电出海的内容打法"></label></div>' +
      '<label class="rd-up-ta">读前 3 问（可选，一行一个，最多 3 个）<textarea id="rdQuestions" rows="3" placeholder="例：家电详情页的第一屏该放什么？&#10;白底图怎么审核？"></textarea></label>' +
      '<div class="rd-prof"><span class="rd-prof-k">读者画像</span><span class="rd-prof-v" id="rdProfileText">' + esc(st.profile || '') + '</span><button class="btn-line rd-mini" id="rdProfileEdit" type="button">改画像</button></div>' +
      '<div class="rd-hint" id="rdUpHint">' + upHint() + '</div>' +
      '<div class="rd-up-foot"><span class="hint">读完先给您一份读后草稿（可改、可逐段重生成、可丢弃），确认后才入库「' + esc(st.default_category || '阅读心得') + '」。</span><button class="btn-black" id="rdGo" type="button">开始阅读</button></div></div></div>';
    const fi = $('#rdFile', box); const fn = $('#rdFileName', box); const drop = $('#rdDrop', box);
    function setName(f) { R.file = f || null; if (fn) fn.textContent = f ? ('已选：' + f.name + '（' + (f.size / 1048576).toFixed(2) + ' MB）') : '还没有选文件'; }
    if (fi) fi.onchange = function () { setName(fi.files && fi.files[0]); };
    if (drop) {
      drop.addEventListener('dragover', function (e) { e.preventDefault(); drop.classList.add('over'); });
      drop.addEventListener('dragleave', function () { drop.classList.remove('over'); });
      drop.addEventListener('drop', function (e) {
        e.preventDefault(); drop.classList.remove('over');
        const f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
        if (f) { R.file = f; if (fn) fn.textContent = '已选：' + f.name + '（' + (f.size / 1048576).toFixed(2) + ' MB）'; }
      });
    }
    const cancel = $('#rdUpCancel', box); if (cancel) cancel.onclick = function () { R.file = null; renderHome(); };
    const pe = $('#rdProfileEdit', box); if (pe) pe.onclick = function () {
      openProfileModal(function (p) { const el = $('#rdProfileText'); if (el) el.textContent = p; const h = $('#rdUpHint'); if (h) h.innerHTML = upHint(($('#rdEngine') || {}).value); });
    };
    const engSel = $('#rdEngine', box); if (engSel) engSel.onchange = function () { const h = $('#rdUpHint'); if (h) h.innerHTML = upHint(engSel.value); };
    const go = $('#rdGo', box); if (go) go.onclick = function () { doUpload(false); };
  }
  async function doUpload(force) {
    if (R.busy) return;
    const f = R.file || ($('#rdFile') && $('#rdFile').files && $('#rdFile').files[0]);
    if (!f) { toast('请先选择一本书（PDF / EPUB / DOCX / TXT / MD / HTML）'); return; }
    const meta = {
      depth: ($('#rdDepth') || {}).value || 'standard', engine: ($('#rdEngine') || {}).value || 'auto',
      allow_cloud: !!($('#rdAllowCloud') && $('#rdAllowCloud').checked),
      purpose: (($('#rdPurpose') || {}).value || '').trim(), questions: ($('#rdQuestions') || {}).value || '',
      chapters: (($('#rdChapters') || {}).value || '').trim(), library_id: state.curLib || '', force: !!force,
    };
    const go = $('#rdGo'); R.busy = true; if (go) { go.disabled = true; go.textContent = '上传中…'; }
    const ctl = (typeof AbortController !== 'undefined') ? new AbortController() : null;
    const timer = ctl ? setTimeout(function () { ctl.abort(); }, 90000) : 0;
    try {
      const fd = new FormData(); fd.append('file', f, f.name); fd.append('meta', JSON.stringify(meta));
      const res = await fetch('/api/v1/reader/books', { method: 'POST', body: fd, signal: ctl ? ctl.signal : undefined });
      let data = {}; try { data = await res.json(); } catch (e) { data = {}; }
      if (!res.ok) {
        const er = data.error || {};
        if (res.status === 409 && er.code === 'duplicate_book') {
          R.busy = false; if (go) { go.disabled = false; go.textContent = '开始阅读'; }
          confirmBox('这本书读过了', er.message || '', '仍然重新生成', function () { doUpload(true); });
          return;
        }
        throw new Error(er.message || ('上传失败（' + res.status + '）'));
      }
      toast('已上传，开始阅读…'); R.file = null;
      R.mode = 'review'; R.edit = false; R.cur = data.book; renderReview(); startPoll(data.book.id); loadAll();
    } catch (e) {
      if (e && e.name === 'AbortError') toast('上传等待超时：本地服务一直没有响应。请确认归墟仍在运行（可重新双击「启动归墟（无黑窗）.vbs」），恢复后再点一次上传');
      else if (e instanceof TypeError) toast('无法连接本地服务：请确认归墟仍在运行，恢复后再点一次上传');
      else toast(errMsg(e));
    }
    finally { if (timer) clearTimeout(timer); R.busy = false; const g2 = $('#rdGo'); if (g2) { g2.disabled = false; g2.textContent = '开始阅读'; } }
  }

  /* ---------------- 阅读 / 审阅 ---------------- */
  async function openBook(id) {
    stopPoll();
    R.mode = 'review'; R.edit = false;
    const box = document.getElementById('readerWrap');
    if (box) box.innerHTML = '<div class="rd-page"><div class="rd-loading">正在打开《…》…</div></div>';
    try { const d = await api('/reader/books/' + encodeURIComponent(id)); R.cur = d.book; }
    catch (e) { toast(errMsg(e)); R.mode = 'home'; renderHome(); return; }
    renderReview();
    if (['queued', 'reading'].indexOf(R.cur.status) >= 0) startPoll(R.cur.id);
  }
  function startPoll(id) {
    stopPoll();
    R.poll = setTimeout(async function () {
      R.poll = 0;
      if (state.view !== 'reader' || R.mode !== 'review' || !R.cur || R.cur.id !== id) return;
      let b = null;
      try { b = (await api('/reader/books/' + encodeURIComponent(id))).book; } catch (e) { startPoll(id); return; }
      if (!b) return;
      R.cur = b;
      if (R.edit) { startPoll(id); return; }
      renderReview();
      if (['queued', 'reading'].indexOf(b.status) >= 0) startPoll(id);
      else loadAll();
    }, 1400);
  }
  /* 引擎与回退说明：实际在用哪个模型、从哪切过来的、切了几次（超时 / 报错 / 格式不对都会自动切） */
  function engineLine(b) {
    const eng = b.engine || {};
    if (!eng.label) return '';
    let s = '引擎：' + ((eng.plugin && eng.plugin.label) ? (eng.plugin.label + '（生成模型：' + eng.label + '）') : eng.label);
    if (eng.fallback_from) {
      const from = eng.fallback_from === 'cloud' ? '云端' : '本机';
      const to = eng.kind === 'cloud' ? '云端' : '本机';
      const n = parseInt(eng.fallback_count, 10) || 0;
      s += '（' + from + '调用失败，已自动回退' + to + (n > 1 ? ' · 共切换 ' + n + ' 次' : '') + '）';
    } else if (eng.primary && eng.kind && eng.primary !== eng.kind) {
      s += '（当前用' + (eng.kind === 'cloud' ? '云端' : '本机') + '）';
    }
    if (eng.plugin_fallback) s += '（插件引擎不可用：' + eng.plugin_fallback + '，已回退常规引擎）';
    return s;
  }
  /* 没读到的段落（章节卡失败）：透明列出来，可一键补读（继续读只重跑这些段，已读的命中缓存） */
  function failedUnitsHtml(b, withBtn) {
    const list = b.failed_units || [];
    if (!list.length) return '';
    const items = list.slice(0, 12).map(function (u) {
      const t = '第 ' + (u.chapter || '?') + ' 章' + ((u.parts || 1) > 1 ? ' · 第 ' + (u.part || 1) + '/' + u.parts + ' 节' : '') +
        (u.title ? ' ' + clip(u.title, 18) : '');
      return '<li>' + esc(t) + ' —— ' + esc(clip(u.error || '模型没读出来', 70)) + '</li>';
    }).join('');
    return '<div class="rd-units"><div class="rd-units-h"><b>有 ' + list.length + ' 段没读到</b>' +
      '<span>其他章节不受影响；' + (withBtn ? '点「补读」只会重跑这些段（已读的用缓存）' : '修好模型 / 网络后可补读') + '</span>' +
      (withBtn ? '<button class="btn-black rd-mini" id="rdFixUnits" type="button">补读这 ' + list.length + ' 段</button>' : '') + '</div>' +
      '<ul class="rd-units-list">' + items + '</ul>' +
      (list.length > 12 ? '<div class="rd-units-more">… 还有 ' + (list.length - 12) + ' 段没列出</div>' : '') + '</div>';
  }
  function reviewHead(b) {
    const eng = b.engine || {};
    const sub = [b.author || '作者未知', b.format_label || '', (b.chars || 0) + ' 字', (b.chapters_total || 0) + ' 章',
      engineLine(b)].filter(Boolean).join(' · ');
    return '<div class="rd-rv-head"><button class="btn-line rd-mini" id="rdBack" type="button">← 返回阅读室</button>' +
      '<div class="rd-rv-title"><h2>《' + esc(b.title) + '》' + (b.status === 'draft' ? '<small>读后草稿 · 待审阅</small>' : (b.status === 'confirmed' ? '<small>已入库</small>' : '')) + '</h2>' +
      '<div class="rd-rv-sub">' + esc(sub) + '</div></div>' +
      '<span class="rd-badge ' + (ST_CLS[b.status] || '') + '">' + esc(b.status_label || '') + '</span></div>';
  }
  function progHtml(b) {
    const p = b.progress || {};
    const warn = (b.warnings || []).map(function (w) { return '<li>' + esc(w) + '</li>'; }).join('');
    return '<div class="rd-prog"><div class="rd-prog-t">' + esc(p.label || '正在阅读…') + '</div>' +
      '<div class="rd-bar big"><i style="width:' + Math.min(100, p.pct || 0) + '%"></i></div>' +
      '<div class="rd-bartx">' + (p.pct || 0) + '%' + (p.total ? ' · 已读 ' + (p.done || 0) + '/' + p.total + ' 段' : '') + '</div>' +
      ((b.engine && b.engine.fallback_from) ? '<div class="rd-fb">' + esc(engineLine(b)) + '</div>' : '') +
      ((b.failed_units && b.failed_units.length) ? '<div class="rd-fb">目前有 ' + b.failed_units.length + ' 段读失败，读完会在结果里列出来</div>' : '') +
      '<div class="rd-prog-tip">可以关掉这个页面：后台线程会继续读（速度取决于选的引擎：云端几分钟，本机几十分钟）。读完回来这里就能审阅。若卡住了可以「强行停止」（已解析 / 已读的部分会保留，之后能继续读或删除）或直接删除。</div>' +
      (warn ? '<ul class="rd-warnlist">' + warn + '</ul>' : '') +
      '<div class="rd-prog-acts"><button class="btn-line rd-mini" id="rdStop" type="button">强行停止</button><button class="btn-line rd-mini" id="rdEditMeta" type="button">编辑</button><button class="btn-line rd-mini" id="rdProgDiscard" type="button">删除这本书</button></div></div>';
  }
  function failHtml(b) {
    const er = (b.error || {});
    return '<div class="rd-fail"><b>这次没读成</b><div class="rd-fail-msg">' + esc(er.message || '未知错误') + (er.code ? '（' + esc(er.code) + '）' : '') + '</div>' +
      failedUnitsHtml(b, false) +
      '<div class="rd-fail-tip">已解析的章节和已读完的章节卡都还在；修好原因（比如设置里的 AI 服务 / 本机模型）后点「继续读」，会从断的地方接着读。也可以「编辑」改书名 / 参数，或直接删除。</div>' +
      '<div class="rd-fail-acts"><button class="btn-black" id="rdRetry" type="button">继续读</button><button class="btn-line" id="rdEditMeta2" type="button">编辑</button><button class="btn-line" id="rdDiscard" type="button">删除</button></div></div>';
  }
  function qcHtml(b) {
    const q = b.quote_check || {};
    if (!q.total) return '';
    const bad = q.unverified_count || 0;
    const tips = (q.unverified || []).slice(0, 12).map(function (u) { return '「' + u.quote + '」'; }).join(' ');
    return '<div class="rd-qc ' + (bad ? 'warn' : 'ok') + '">引文核验：共 ' + q.total + ' 处原文引用，<b>' + (q.ok || 0) + ' 处</b>能在原书里逐字核对' +
      (bad ? '；<b>' + bad + ' 处未核验</b>（已在对应位置标「未核验」）' + (tips ? '<span class="rd-qc-tip" title="' + esc(tips) + '">看是哪些</span>' : '') : '') + '</div>';
  }
  /* 插件引擎 books-kb 产出条：知识包文件 / 引文回验 / 断点与防剧透（v0.57） */
  function pluginHtml(b) {
    const p = b.plugin || {};
    if (!p.id) return '';
    if (p.error) return '<div class="rd-plugin is-bad"><div class="rd-plugin-h"><b>插件引擎 · 书→可检索知识（books-kb）</b><span>' + esc(p.error) + '</span></div></div>';
    const f = p.faithful || {};
    const pk = p.pack || {};
    const ck = p.checkpoint || {};
    const files = pk.files || [];
    const unv = f.unverified_count || 0;
    const locked = ck.locked || [];
    const lockTxt = locked.length ? (' · 防剧透已上锁 ' + locked.length + ' 章（第 ' + locked.slice(0, 4).join('、') + (locked.length > 4 ? '…' : '') + ' 章还没读到）') : ' · 防剧透：已读到最后一章';
    return '<div class="rd-plugin"><div class="rd-plugin-h"><b>插件引擎 · 书→可检索知识（books-kb v' + esc(p.version || '0.1.0') + '）</b>' +
      '<span>知识包 ' + files.length + ' 个文件：SKILL.md · chapters/ · glossary.md · patterns.md · cheatsheet.md</span>' +
      (files.length ? '<button class="btn-line rd-mini" id="rdPackBtn" type="button">预览 SKILL.md</button>' : '') + '</div>' +
      '<div class="rd-plugin-l">引文回验：<b>' + (f.ok || 0) + '/' + (f.total || 0) + '</b> 处可在原文逐字核对' +
      (unv ? '；<b>' + unv + ' 处未核验</b>（知识包里已标「未核验」并降级措辞）' : '') +
      ' · 断点：已完成 ' + (ck.units_done || 0) + '/' + (ck.units_total || 0) + ' 段 · 已读至第 ' + (ck.read_until || 0) + ' 章' + lockTxt + '</div></div>';
  }
  async function openPack(id) {
    try {
      const d = await api('/reader/books/' + encodeURIComponent(id) + '/pack');
      const files = (d.files || []).map(function (f) { return f.path; });
      modal('<div class="modal-head"><div><div class="modal-title">知识包 · SKILL.md</div><div class="modal-sub">' +
        '书 → 可检索知识（books-kb v' + esc((d.plugin && d.plugin.version) || '0.1.0') + '）· 共 ' + files.length + ' 个文件：' +
        esc(files.slice(0, 6).join('、')) + (files.length > 6 ? ' 等' : '') + '</div></div>' +
        '<button class="icon-btn" type="button" data-close><svg class="ic"><use href="#i-close"></use></svg></button></div>' +
        '<div class="modal-body"><pre class="rd-pack-pre">' + esc(d.skill_md || '（还没有生成 SKILL.md）') + '</pre></div>');
    } catch (e) { toast(errMsg(e)); }
  }
  function sectionHtml(b, s) {
    const draft = b.status === 'draft';
    if (s.key === 'tldr') {
      return '<section class="rd-sec rd-sec-tldr" data-sec="tldr"><div class="rd-sec-head"><h3>一句话读懂</h3>' +
        (draft ? '<button class="btn-line rd-mini" type="button" data-rd-regen="tldr">重生成</button>' : '') + '</div>' +
        '<div class="rd-tldr">' + mdInline(s.body) + '</div></section>';
    }
    const tasks = (s.key === 'actions' && b.status === 'confirmed' && b.item_id);
    return '<section class="rd-sec" data-sec="' + esc(s.key) + '"><div class="rd-sec-head"><h3>' + esc(s.title) + '</h3>' +
      (draft && s.key !== 'related' ? '<button class="btn-line rd-mini" type="button" data-rd-regen="' + esc(s.key) + '">重生成</button>' : '') +
      (tasks ? '<span class="rd-sec-tip">每条都能一键转任务</span>' : '') + '</div>' +
      '<div class="rd-sec-body">' + mdBody(s.body, { tasks: tasks }) + '</div></section>';
  }
  function confirmBar(b) {
    return '<div class="rd-confirm-bar"><div class="rd-confirm-l"><b>草稿满意了吗？</b><span>确认后会入库到「' + esc((R.st && R.st.default_category) || '阅读心得') + '」分类，并把原书、全文、阅读记录和图文读书卡放进附件；入库后可以继续编辑条目正文。</span></div>' +
      '<div class="rd-confirm-r"><button class="btn-line" id="rdDiscardBtn" type="button">丢弃草稿</button><button class="btn-black" id="rdConfirmBtn" type="button">确认入库…</button></div></div>';
  }
  function renderReview() {
    const b = R.cur, box = document.getElementById('readerWrap');
    if (!box || !b) return;
    hideAnnBar(); closeAnnPop();
    R.mode = 'review'; R.actionTexts = [];
    let inner = '';
    if (b.status === 'queued' || b.status === 'reading') inner = progHtml(b);
    else if (b.status === 'failed') inner = failHtml(b);
    else {
      const draft = b.status === 'draft';
      const toolbar = '<div class="rd-toolbar">' +
        (draft ? '<button class="btn-line rd-mini" id="rdEditBtn" type="button">' + (R.edit ? '放弃编辑' : '编辑全文') + '</button>' : '') +
        (draft ? '<button class="btn-line rd-mini" id="rdMetaBtn" type="button">改书名 / 参数</button>' : '') +
        '<a class="btn-line rd-mini" id="rdCardLink" href="/api/v1/reader/books/' + encodeURIComponent(b.id) + '/card" target="_blank" rel="noopener">预览图文读书卡</a>' +
        (b.item_id ? '<button class="btn-line rd-mini" id="rdOpenItem" type="button">打开知识库条目</button>' : '') +
        ((b.sections && b.sections.length) ? '<span class="rd-ann-hint" title="选中正文里的文字，会弹出「添加批注」；批注显示在正文右侧空白区域（黄底黑字）">选中正文文字可加批注</span>' : '') +
        (b.engine && b.engine.kind ? '<span class="rd-tool-meta">' + (b.purpose ? '阅读目的：' + esc(clip(b.purpose, 30)) + ' · ' : '') + (b.stats && b.stats.calls ? '模型调用 ' + b.stats.calls + ' 次' : '') + '</span>' : '') + '</div>';
      let doc;
      if (R.edit && draft) {
        doc = '<div class="rd-edit"><textarea id="rdEditor" spellcheck="false">' + esc(b.draft_md || '') + '</textarea>' +
          '<div class="rd-edit-foot"><span class="hint">保留 <code>## 标题</code> 段落标题即可（保存时会按标准段落整理）；引文「」会自动回原书核对。</span>' +
          '<button class="btn-line" id="rdCancelEdit" type="button">取消</button><button class="btn-black" id="rdSaveEdit" type="button">保存草稿</button></div></div>';
      } else {
        const secs = b.sections || [];
        doc = '<div class="rd-doc" id="rdDoc">' + (secs.length
          ? '<div class="rd-doc-body">' + secs.map(function (s) { return sectionHtml(b, s); }).join('') + '</div>' +
            '<div class="rd-ann-lines" id="rdAnnLines" aria-hidden="true"></div>' +
            '<aside class="rd-ann-margin" id="rdAnnMargin" aria-label="正文批注"></aside>'
          : '<div class="rd-empty">草稿是空的</div>') + '</div>';
      }
      const chapters = b.chapters_index || [];
      inner = qcHtml(b) + pluginHtml(b) + failedUnitsHtml(b, draft) + toolbar + '<div class="rd-rv-grid"><div class="rd-rv-main">' + doc +
        (draft ? confirmBar(b) : '<div class="rd-done-bar">已入库：<b>《' + esc(b.item_title || b.title) + '》</b> · 要改正文请到知识库条目里编辑（' + (b.item_id || '') + '）' +
          (b.item_id ? '<button class="btn-line rd-mini rd-echo-btn" id="rdEchoBtn" type="button" title="先扫描新入库的阅读心得，再让 AI 把它和已有旧知识放在一起，生成呼应思想卡">' + '让新知识与旧知识对话' + '</button>' : '') + '</div>') + '</div>' +
        '<aside class="rd-rv-src"><div class="rd-src-head"><b>原文对照</b><select id="rdSrcCh">' +
        (chapters.length ? chapters.map(function (c) { return '<option value="' + c.index + '">第 ' + c.index + ' 章 ' + esc(clip(c.title, 22)) + '</option>'; }).join('') : '<option value="1">第 1 章</option>') +
        '</select></div><div class="rd-src-chapter" id="rdSrcChapter">选一章，或点正文里的 [第N章]</div><pre class="rd-src-text" id="rdSrcText">点正文里的蓝色「第N章」或上方选章，这里显示清洗后的原文（只读）。</pre></aside></div>';
    }
    box.innerHTML = '<div class="rd-page rd-review" data-book="' + esc(b.id) + '">' + reviewHead(b) + inner + '</div>';
    const back = $('#rdBack', box); if (back) back.onclick = function () { R.edit = false; stopPoll(); loadAll().then(renderHome); };
    if (b.status === 'queued' || b.status === 'reading') {
      const st = $('#rdStop', box); if (st) st.onclick = function () { stopBook(b.id); };
      const em = $('#rdEditMeta', box); if (em) em.onclick = function () { openEdit(b.id); };
      const pd = $('#rdProgDiscard', box); if (pd) pd.onclick = function () { discard(b.id); };
      return;
    }
    if (b.status === 'failed') {
      const rt = $('#rdRetry', box); if (rt) rt.onclick = function () { retry(b.id); };
      const dd = $('#rdDiscard', box); if (dd) dd.onclick = function () { discard(b.id); };
      const em2 = $('#rdEditMeta2', box); if (em2) em2.onclick = function () { openEdit(b.id); };
      return;
    }
    // 原文对照
    const sel = $('#rdSrcCh', box);
    if (sel) sel.onchange = function () { loadSource(parseInt(sel.value, 10) || 1, ''); };
    box.querySelectorAll('.rd-cite').forEach(function (el) {
      el.onclick = function () {
        const ch = parseInt(el.dataset.rdCh || '1', 10) || 1;
        const li = el.closest('li') || el.closest('p') || el.parentElement;
        let q = '';
        if (li) { const m = li.textContent.match(/「([^「」]{4,60})」/); if (m) q = m[1]; }
        loadSource(ch, q);
      };
    });
    box.querySelectorAll('[data-rd-regen]').forEach(function (el) { el.onclick = function () { openRegen(el.dataset.rdRegen); }; });
    box.querySelectorAll('[data-rd-task]').forEach(function (el) {
      el.onclick = function () {
        const idx = parseInt(el.dataset.rdTask, 10) || 0;
        const text = R.actionTexts[idx] || '';
        if (!text) { toast('没取到这条行动的文本'); return; }
        if (!window.GxTasks || !GxTasks.quickFrom) { toast('任务看板模块未加载'); return; }
        GxTasks.quickFrom({ text: text, item_id: b.item_id || '', item_title: b.item_title || ('《' + b.title + '》读后笔记'), section: '阅读室 · 五、马上能做的 3 件事' });
      };
    });
    const mb = $('#rdMetaBtn', box); if (mb) mb.onclick = function () { openEdit(b.id); };
    const pkb = $('#rdPackBtn', box); if (pkb) pkb.onclick = function () { openPack(b.id); };
    const fu = $('#rdFixUnits', box); if (fu) fu.onclick = function () { retry(b.id); };
    const eb = $('#rdEditBtn', box); if (eb) eb.onclick = function () {
      if (R.edit) { R.edit = false; renderReview(); return; }
      R.edit = true; renderReview();
      const ta = $('#rdEditor', box); if (ta) { ta.focus(); ta.setSelectionRange(0, 0); ta.scrollTop = 0; }
    };
    const ce = $('#rdCancelEdit', box); if (ce) ce.onclick = function () { R.edit = false; renderReview(); };
    const se = $('#rdSaveEdit', box); if (se) se.onclick = function () { saveDraft(); };
    const cb2 = $('#rdConfirmBtn', box); if (cb2) cb2.onclick = openConfirm;
    const db = $('#rdDiscardBtn', box); if (db) db.onclick = function () { discard(b.id); };
    const oi = $('#rdOpenItem', box); if (oi) oi.onclick = function () { const id = b.item_id; if (!id) return; switchView('library'); if (typeof openItem === 'function') openItem(id); };
    const echoBtn = $('#rdEchoBtn', box); if (echoBtn) echoBtn.onclick = function () { echoDream(b); };
    if ($('#rdDoc', box)) { bindAnnGlobal(); renderAnnotations(); }
  }
  /* v0.30 项8：阅读室 → 活知识。新入库的阅读心得先扫描成原子，再定向生成「这本书和旧知识的呼应」思想卡。 */
  async function echoDream(b) {
    const itemId = (b && b.item_id) || '';
    if (!itemId) { toast('这条读后笔记还没有入库条目'); return; }
    const btn = $('#rdEchoBtn');
    if (btn) { btn.disabled = true; btn.textContent = '正在扫描并对读…'; }
    try {
      await api('/mind/scan', { method: 'POST', body: JSON.stringify({}), timeout: 180000 });
      const res = await api('/mind/thoughts/dream', { method: 'POST', body: JSON.stringify({ focus: 'reader', item_id: itemId, trigger: 'reader' }), timeout: 240000 });
      const created = Number((res && res.created) || 0);
      if (created > 0) {
        toast('生成了 ' + created + ' 张呼应思想卡 · 已打开「活知识 › 思想卡」');
        if (window.GxMind && typeof window.GxMind.openTab === 'function') window.GxMind.openTab('thoughts');
        else toast('可在「活知识 › 思想卡」查看');
      } else {
        toast((res && res.message) || '这次没有生成新的呼应思想卡（可先在活知识里完成 AI 授权与预算）');
      }
    } catch (e) {
      toast('对读没有完成：' + errMsg(e));
    } finally {
      const eb2 = $('#rdEchoBtn');
      if (eb2) { eb2.disabled = false; eb2.textContent = '让新知识与旧知识对话'; }
    }
  }
  function hlRaw(raw, quote) {
    const s = String(raw || '');
    const cands = [];
    if (quote) { cands.push(quote, String(quote).replace(/[。．.！!？?，,；;：:\s]+$/g, '')); if (String(quote).length > 12) cands.push(String(quote).slice(0, 12)); }
    for (let k = 0; k < cands.length; k++) {
      const c = cands[k];
      if (!c || c.length < 4) continue;
      const idx = s.indexOf(c);
      if (idx >= 0) return esc(s.slice(0, idx)) + '<mark>' + esc(c) + '</mark>' + esc(s.slice(idx + c.length));
    }
    return esc(s);
  }
  async function loadSource(idx, quote) {
    const pre = $('#rdSrcText'); const cap = $('#rdSrcChapter'); const sel = $('#rdSrcCh');
    if (!pre || !R.cur) return;
    pre.textContent = '正在读取原文…';
    try {
      const d = await api('/reader/books/' + encodeURIComponent(R.cur.id) + '/text?chapter=' + idx);
      if (sel) sel.value = String(idx);
      if (cap) cap.textContent = '第 ' + d.chapter.index + ' 章 · ' + d.chapter.title + '（' + d.chapter.chars + ' 字' + (d.chapter.clipped ? '，已截断显示前 12 万字' : '') + '）';
      pre.innerHTML = hlRaw(d.chapter.text, quote || '');
      const mk = pre.querySelector('mark'); if (mk) mk.scrollIntoView({ block: 'center' });
    } catch (e) { pre.textContent = '读取原文失败：' + errMsg(e); }
  }
  async function saveDraft() {
    const ta = $('#rdEditor'); if (!ta || !R.cur) return;
    const btn = $('#rdSaveEdit'); if (btn) { btn.disabled = true; btn.textContent = '保存中…'; }
    try {
      const d = await api('/reader/books/' + encodeURIComponent(R.cur.id) + '/draft', { method: 'PUT', body: JSON.stringify({ markdown: ta.value }), timeout: 30000 });
      R.cur = d.book; R.edit = false; toast('草稿已保存'); renderReview(); loadAll();
    } catch (e) { toast(errMsg(e)); }
    finally { const b2 = $('#rdSaveEdit'); if (b2) { b2.disabled = false; b2.textContent = '保存草稿'; } }
  }
  function openRegen(key) {
    const b = R.cur;
    const sec = ((b && b.sections) || []).filter(function (s) { return s.key === key; })[0];
    if (!sec) return;
    const engTxt = (b.engine && b.engine.label) || '—';
    modal('<div class="modal-head"><div><div class="modal-title">重生成「' + esc(sec.title) + '」</div><div class="modal-sub">只重写这一段，其他段落不动；会再调用一次模型（云端或本机）。</div></div><button class="icon-btn" type="button" data-close><svg class="ic"><use href="#i-close"></use></svg></button></div>' +
      '<div class="modal-body rd-modal"><label>想怎么改（可留空）<textarea id="rdrInstr" rows="3" maxlength="300" placeholder="例：更简洁 / 侧重家电出海 / 多给两个例子 / 语气更口语"></textarea></label></div>' +
      '<div class="modal-foot rd-regen-foot"><div class="rd-regen-left"><label class="rd-chip rd-chip-model rd-regen-model" title="选本次重生成用哪个模型：选完立即生效，也会成为之后继续读 / 跨书对照的阅读模型（与阅读室顶部「阅读模型」是同一个设置）"><span class="rd-model-k">本次模型</span><select id="rdrModel" aria-label="选择本次重生成的模型" disabled><option value="">加载模型列表…</option></select></label>' +
      '<span class="hint" id="rdrEng">上次引擎：' + esc(engTxt) + '</span></div><div class="acts"><button class="btn" type="button" data-close>取消</button><button class="btn primary" id="rdrGo" type="button">重生成这一段</button></div></div>');
    const ms = $('#rdrModel');
    function fillModels() {
      if (!ms) return;
      const cur = String((R.st && R.st.model_selected) || (R.models && R.models.selected) || 'auto');
      const opts = modelOptsHtml(cur);
      if (!opts) { ms.innerHTML = '<option value="">没有可选模型（请先到设置连接云端或本机模型）</option>'; ms.disabled = true; return; }
      ms.innerHTML = opts; ms.disabled = false;
    }
    fillModels();
    if (!ms || ms.disabled) ensureModels().then(fillModels);
    if (ms) ms.onchange = async function () {
      const sel = this; const want = sel.value; sel.disabled = true;
      const hint = $('#rdrEng');
      try {
        const d = await api('/reader/model', { method: 'POST', body: JSON.stringify({ model: want, library_id: state.curLib || '' }) });
        if (d && d.models) R.models = { models: d.models, plugins: d.plugins || [], selected: d.selected, selected_label: d.selected_label };
        R.st = R.st || {};
        if (d) { R.st.model_selected = d.selected; R.st.model_label = d.selected_label; }
        fillModels();
        if (hint) hint.textContent = '已选模型：' + ((d && d.selected_label) || want) + '（点「重生成这一段」生效）';
        toast('已切换模型：' + ((d && d.selected_label) || '') + '（本次重生成与之后的阅读都会用它）');
      } catch (e) {
        toast(errMsg(e));
        fillModels();
        if (hint) hint.textContent = '上次引擎：' + engTxt;
      } finally { sel.disabled = false; }
    };
    $('#rdrGo').onclick = async function () {
      const btn = this; if (btn.disabled) return; btn.disabled = true; btn.textContent = '生成中…';
      try {
        const d = await api('/reader/books/' + encodeURIComponent(R.cur.id) + '/regenerate',
          { method: 'POST', body: JSON.stringify({ section: key, instruction: ($('#rdrInstr') || {}).value || '' }), timeout: 180000 });
        R.cur = d.book; closeModal(); toast('已重写「' + sec.title + '」'); renderReview(); loadAll();
      } catch (e) { toast(errMsg(e)); btn.disabled = false; btn.textContent = '重生成这一段'; }
    };
  }
  function openConfirm() {
    const b = R.cur; if (!b) return;
    const tags = ['读书笔记', b.title].concat(b.author ? [b.author] : []).concat((b.themes || []).slice(0, 3)).join('、');
    const themes = b.themes || [];
    modal('<div class="modal-head"><div><div class="modal-title">确认入库：' + esc(b.title_suggestion || ('《' + b.title + '》读后笔记')) + '</div><div class="modal-sub">入库位置：知识库 › 分类文件夹 › 主题 › 条目（正文 = 这份读后文档；附件附原书、全文、阅读记录、图文读书卡）。</div></div><button class="icon-btn" type="button" data-close><svg class="ic"><use href="#i-close"></use></svg></button></div>' +
      '<div class="modal-body rd-modal">' +
      '<label>条目标题 <input id="rdcTitle" type="text" maxlength="120" value="' + esc(b.title_suggestion || ('《' + b.title + '》读后笔记')) + '"></label>' +
      '<div class="rdc-row"><label>分类文件夹 <input id="rdcCategory" type="text" maxlength="60" value="' + esc((R.st && R.st.default_category) || '阅读心得') + '"></label>' +
      '<label>主题 <input id="rdcTopic" type="text" maxlength="40" value="' + esc((R.st && R.st.default_topic) || '阅读') + '"></label>' +
      '<label>所属书架（主题词） <input id="rdcShelf" type="text" maxlength="24" list="rdcShelfList" value="' + esc(themes[0] || '') + '"><datalist id="rdcShelfList">' + themes.map(function (t) { return '<option value="' + esc(t) + '">'; }).join('') + '</datalist></label></div>' +
      '<label>标签（用顿号 / 逗号分隔） <input id="rdcTags" type="text" value="' + esc(tags) + '"></label>' +
      '<label class="rd-chk"><input type="checkbox" id="rdcCard" checked> 附图文读书卡（附件/阅读卡.html，可离线打开、可打印）</label>' +
      '<label class="rd-chk"><input type="checkbox" id="rdcPdf" checked> 顺便用本机浏览器把读书卡打印成 PDF（约几秒；找不到浏览器会跳过并说明）</label>' +
      '</div>' +
      '<div class="modal-foot"><span class="hint">入库后可在知识库编辑正文；也可以在阅读室「看读后稿」里点「打开知识库条目」。</span><div class="acts"><button class="btn" type="button" data-close>再看看</button><button class="btn primary" id="rdcGo" type="button">确认入库</button></div></div>');
    const ck = $('#rdcCard'); const pk = $('#rdcPdf');
    if (ck && pk) ck.onchange = function () { pk.disabled = !ck.checked; if (!ck.checked) pk.checked = false; };
    $('#rdcGo').onclick = async function () {
      const btn = this; if (btn.disabled) return; btn.disabled = true; btn.textContent = '入库中…';
      try {
        const body = {
          title: ($('#rdcTitle') || {}).value || '', category: ($('#rdcCategory') || {}).value || '阅读心得',
          topic: ($('#rdcTopic') || {}).value || '阅读', shelf: ($('#rdcShelf') || {}).value || '',
          tags: ($('#rdcTags') || {}).value || '', make_card: !!($('#rdcCard') && $('#rdcCard').checked),
          pdf: !!($('#rdcPdf') && $('#rdcPdf').checked && !$('#rdcPdf').disabled), library_id: state.curLib || '',
        };
        const d = await api('/reader/books/' + encodeURIComponent(b.id) + '/confirm', { method: 'POST', body: JSON.stringify(body), timeout: 300000 });
        if (d.book) R.cur = d.book;
        closeModal();
        toast('已入库「' + (d.item_title || '') + '」' + (d.card_pdf_note ? '（' + d.card_pdf_note + '）' : ''));
        renderReview(); loadAll();
      } catch (e) { toast(errMsg(e)); btn.disabled = false; btn.textContent = '确认入库'; }
    };
  }
  function discard(id) {
    confirmBox('删除这本书', '删除后，这本书的解析结果、章节卡和读后草稿会一起删掉（正在后台读的会先强行停止；原书文件也会从阅读室删除，但不会动你电脑里原来的电子书）。确定删除吗？', '删除', async function () {
      try {
        await api('/reader/books/' + encodeURIComponent(id), { method: 'DELETE' });
        toast('已删除');
        if (R.cur && R.cur.id === id) R.cur = null;
        R.edit = false; stopPoll();
        await loadAll(); renderHome();
      } catch (e) { toast(errMsg(e)); }
    });
  }
  function stopBook(id) {
    confirmBox('强行停止阅读', '停止后后台线程会尽快退出（正在识别的一页 OCR 或一次模型调用可能需要几秒才收尾）；已解析的章节和已读的章节卡都会保留，之后可以「继续读」，也可以直接删除。确定停止吗？', '强行停止', async function () {
      try {
        const d = await api('/reader/books/' + encodeURIComponent(id) + '/stop', { method: 'POST', body: JSON.stringify({}) });
        toast(d.stopped ? '已停止，可继续读或删除' : '这本书当前没有在后台运行');
        stopPoll();
        await loadAll();
        if (R.mode === 'review' && R.cur && R.cur.id === id) { R.cur = (d && d.book) || R.cur; renderReview(); }
        else renderHome();
      } catch (e) { toast(errMsg(e)); }
    });
  }
  /* 已入库（书架）书的编辑：只可改书名 / 所属书架 / 评分；正文与删除走知识库条目 */
  function openShelfEdit(b) {
    if (!b) return;
    if (b.status !== 'confirmed') { openEdit(b.id); return; }
    const names = (R.shelf || []).map(function (g) { return g.name; }).filter(Boolean);
    const rating = Math.max(0, Math.min(5, parseInt(b.rating || 0, 10) || 0));
    const opts = [0, 1, 2, 3, 4, 5].map(function (n) {
      return '<option value="' + n + '"' + (n === rating ? ' selected' : '') + '>' +
        (n ? new Array(n + 1).join('★') + '（' + n + ' 星）' : '未评分') + '</option>';
    }).join('');
    modal('<div class="modal-head"><div><div class="modal-title">编辑《' + esc(b.title || '未命名') + '》</div><div class="modal-sub">已入库的书可以改书名、所属书架和评分；改书架后这本书会移到对应书架。正文请到知识库条目里改。</div></div><button class="icon-btn" type="button" data-close><svg class="ic"><use href="#i-close"></use></svg></button></div>' +
      '<div class="modal-body rd-modal">' +
      '<label>书名（显示名） <input id="rdSeTitle" type="text" maxlength="100" value="' + esc(b.title || '') + '"></label>' +
      '<div class="rd-up-grid"><label>所属书架（主题词） <input id="rdSeShelf" type="text" maxlength="24" list="rdSeShelfList" value="' + esc(b.shelf || '') + '" placeholder="留空则回到默认主题"><datalist id="rdSeShelfList">' + names.map(function (n) { return '<option value="' + esc(n) + '">'; }).join('') + '</datalist></label>' +
      '<label>评分 <select id="rdSeRating">' + opts + '</select></label></div>' +
      '</div>' +
      '<div class="modal-foot"><span class="hint">' + (b.item_id ? '如需删除整本书，请到知识库删对应条目（会进回收站）。' : '') + '</span><div class="acts"><button class="btn" type="button" data-close>取消</button><button class="btn primary" id="rdSeSave" type="button">保存</button></div></div>');
    $('#rdSeSave').onclick = async function () {
      const btn = this; if (btn.disabled) return; btn.disabled = true; btn.textContent = '保存中…';
      try {
        const body = {
          title: (($('#rdSeTitle') || {}).value || '').trim(),
          shelf: (($('#rdSeShelf') || {}).value || '').trim(),
          rating: parseInt(($('#rdSeRating') || {}).value || '0', 10) || 0,
        };
        const d = await api('/reader/books/' + encodeURIComponent(b.id), { method: 'PATCH', body: JSON.stringify(body) });
        closeModal(); toast('已保存');
        await loadAll();
        if (R.cur && R.cur.id === b.id) R.cur = (d && d.book) || R.cur;
        if (R.mode === 'review' && R.cur && R.cur.id === b.id) renderReview(); else renderHome();
      } catch (e) { toast(errMsg(e)); btn.disabled = false; btn.textContent = '保存'; }
    };
  }
  async function openEdit(id) {
    let b = (R.cur && R.cur.id === id) ? R.cur : (R.books || []).filter(function (x) { return x.id === id; })[0];
    if (!b) {
      try { b = (await api('/reader/books/' + encodeURIComponent(id))).book; } catch (e) { toast(errMsg(e)); return; }
    }
    if (b.status === 'confirmed') { openShelfEdit(b); return; }
    const st = R.st || {};
    const depths = st.depth_order || ['skim', 'standard', 'deep'];
    const dnames = st.depths || { skim: '速览', standard: '标准', deep: '深读' };
    const curEngine = b.engine_requested || 'auto';
    modal('<div class="modal-head"><div><div class="modal-title">编辑《' + esc(b.title) + '》</div><div class="modal-sub">改书名与阅读参数；参数对下一次「继续读 / 重读」生效，已解析的原文与已读章节卡会尽量复用。</div></div><button class="icon-btn" type="button" data-close><svg class="ic"><use href="#i-close"></use></svg></button></div>' +
      '<div class="modal-body rd-modal">' +
      '<label>书名（显示名） <input id="rdEtitle" type="text" maxlength="100" value="' + esc(b.title || '') + '"></label>' +
      '<div class="rd-up-grid"><label>阅读深度 <select id="rdEdepth">' + depths.map(function (k) { return '<option value="' + esc(k) + '"' + (k === (b.depth || 'standard') ? ' selected' : '') + '>' + esc(dnames[k] || k) + '</option>'; }).join('') + '</select></label>' +
      '<label>阅读引擎 <select id="rdEengine">' + engineOptsHtml(curEngine) + '</select></label>' +
      '<label>只读哪几章（留空 = 全书） <input id="rdEchapters" type="text" maxlength="120" value="' + esc(b.chapters_focus || '') + '" placeholder="如 1-3,5"></label></div>' +
      '<label class="rd-chk"><input type="checkbox" id="rdEcloud"' + (b.allow_cloud === false ? '' : ' checked') + '> 允许把本书内容发送给云端模型</label>' +
      '<label>这次阅读想解决什么问题（可留空） <input id="rdEpurpose" type="text" maxlength="500" value="' + esc(b.purpose || '') + '"></label>' +
      '<label>读前 3 问（一行一个，最多 3 个） <textarea id="rdEquestion" rows="3">' + esc((b.questions || []).join('\n')) + '</textarea></label>' +
      '</div>' +
      '<div class="modal-foot"><span class="hint">书名与参数随时可改；正在后台读的书改完会在下次「继续读」生效</span><div class="acts"><button class="btn" type="button" data-close>取消</button><button class="btn primary" id="rdEditSave" type="button">保存</button></div></div>');
    $('#rdEditSave').onclick = async function () {
      const btn = this; if (btn.disabled) return; btn.disabled = true; btn.textContent = '保存中…';
      try {
        const body = {
          title: (($('#rdEtitle') || {}).value || '').trim(), depth: ($('#rdEdepth') || {}).value || 'standard',
          engine: ($('#rdEengine') || {}).value || 'auto', allow_cloud: !!($('#rdEcloud') && $('#rdEcloud').checked),
          chapters: (($('#rdEchapters') || {}).value || '').trim(), purpose: (($('#rdEpurpose') || {}).value || '').trim(),
          questions: ($('#rdEquestion') || {}).value || '',
        };
        const d = await api('/reader/books/' + encodeURIComponent(id), { method: 'PATCH', body: JSON.stringify(body) });
        if (R.cur && R.cur.id === id) R.cur = (d && d.book) || Object.assign({}, R.cur, body);
        closeModal(); toast('已保存');
        await loadAll();
        if (R.mode === 'review' && R.cur && R.cur.id === id) renderReview(); else renderHome();
      } catch (e) { toast(errMsg(e)); btn.disabled = false; btn.textContent = '保存'; }
    };
  }
  async function retry(id) {
    try {
      await api('/reader/books/' + encodeURIComponent(id) + '/run', { method: 'POST', body: JSON.stringify({ fresh: false }) });
      toast('继续读…');
      await openBook(id);
    } catch (e) { toast(errMsg(e)); }
  }

  /* ---------------- 跨书对照 ---------------- */
  function openCompare() {
    const list = R.books.filter(function (b) { return b.status === 'confirmed' && b.item_id; });
    if (list.length < 2) { toast('至少要有 2 本已入库的读后笔记，才能做跨书对照'); return; }
    modal('<div class="modal-head"><div><div class="modal-title">跨书对照</div><div class="modal-sub">选 2–4 本已入库的读后笔记 → 模型对照出：共识 / 分歧与张力 / 互补与组合 / 给我的建议（按你的读者画像）。结果不会自动入库。</div></div><button class="icon-btn" type="button" data-close><svg class="ic"><use href="#i-close"></use></svg></button></div>' +
      '<div class="modal-body rd-modal"><div class="rd-cmp-pick">' + list.map(function (b, i) {
        return '<label class="rd-cmp-item"><input type="checkbox" name="rdcB" value="' + esc(b.item_id) + '"' + (i < 2 ? ' checked' : '') + '> 《' + esc(b.title) + '》' + (b.one_line ? '<small>' + esc(clip(b.one_line, 40)) + '</small>' : '') + '</label>';
      }).join('') + '</div>' +
      '<label>想重点对照什么（可留空）<input id="rdCmpQ" type="text" maxlength="300" placeholder="例：哪本书讲的白底图方法更适合家电类目？"></label></div>' +
      '<div class="modal-foot"><span class="hint">每本书只读正文前 6000 字左右的读后文档</span><div class="acts"><button class="btn" type="button" data-close>取消</button><button class="btn primary" id="rdCmpGo" type="button">开始对照</button></div></div>');
    $('#rdCmpGo').onclick = async function () {
      const ids = Array.prototype.slice.call(document.querySelectorAll('input[name=rdcB]:checked')).map(function (x) { return x.value; });
      if (ids.length < 2 || ids.length > 4) { toast('请选 2–4 本'); return; }
      const btn = this; if (btn.disabled) return; btn.disabled = true; btn.textContent = '对照中…';
      try {
        const d = await api('/reader/compare', { method: 'POST', body: JSON.stringify({ item_ids: ids, question: ($('#rdCmpQ') || {}).value || '' }), timeout: 240000 });
        R.cmp = d; showCompareResult(d);
      } catch (e) { toast(errMsg(e)); btn.disabled = false; btn.textContent = '开始对照'; }
    };
  }
  function showCompareResult(d) {
    const names = (d.books || []).map(function (b) { return '《' + b.title + '》'; }).join(' × ');
    modal('<div class="modal-head"><div><div class="modal-title">跨书对照：' + esc(names) + '</div><div class="modal-sub">' + esc(d.notice || '') + ' · ' + (d.engine && d.engine.label ? esc(d.engine.label) : '') + '</div></div><button class="icon-btn" type="button" data-close><svg class="ic"><use href="#i-close"></use></svg></button></div>' +
      '<div class="modal-body rd-modal"><div class="rd-cmp-out">' + mdBody(d.markdown || '', {}) + '</div></div>' +
      '<div class="modal-foot"><span class="hint">对照结果只给你看；想留存就存为新条目</span><div class="acts"><button class="btn" type="button" data-close>关闭</button><button class="btn primary" id="rdCmpSave" type="button">存为新条目</button></div></div>');
    $('#rdCmpSave').onclick = async function () {
      const btn = this; if (btn.disabled) return; btn.disabled = true; btn.textContent = '保存中…';
      try {
        await api('/capture/note', { method: 'POST', body: JSON.stringify({
          text: d.markdown || '', title: clip('跨书对照：' + names, 80), category: (R.st && R.st.default_category) || '阅读心得',
          topic: '阅读', tags: ['读书笔记', '跨书对照'], source_kind: 'ai', source_label: '阅读室 · 跨书对照',
          library_id: state.curLib || '',
        }) });
        toast('已存为新条目（分类：' + ((R.st && R.st.default_category) || '阅读心得') + '）'); closeModal(); loadAll();
      } catch (e) { toast(errMsg(e)); btn.disabled = false; btn.textContent = '存为新条目'; }
    };
  }

  /* ---------------- 读者画像 ---------------- */
  function openProfileModal(ok) {
    const st = R.st || {};
    modal('<div class="modal-head"><div><div class="modal-title">读者画像</div><div class="modal-sub">读后文档的「这本书对我的帮助」「马上能做的 3 件事」会按这份画像来写；只存在本机，不上传。</div></div><button class="icon-btn" type="button" data-close><svg class="ic"><use href="#i-close"></use></svg></button></div>' +
      '<div class="modal-body rd-modal"><label>我是谁 / 我在做什么 / 想往哪走<textarea id="rdProfIn" rows="4" maxlength="800">' + esc(st.profile || '') + '</textarea></label><div class="hint">留空保存 = 恢复默认画像（电商视觉设计师 · 佛山顺德家电产业带 · AIGC 作图 · 从执行走向产品化 / 出海 B 端）。</div></div>' +
      '<div class="modal-foot"><span class="hint">全局默认，对之后上传的书生效</span><div class="acts"><button class="btn" type="button" id="rdProfReset">恢复默认</button><button class="btn primary" id="rdProfSave" type="button">保存</button></div></div>');
    function apply(d) {
      R.st = R.st || {}; R.st.profile = d.profile; R.st.profile_custom = d.custom;
      const el = $('#rdProfileText'); if (el) el.textContent = d.profile;
      closeModal(); if (ok) ok(d.profile);
    }
    $('#rdProfSave').onclick = async function () {
      try { const d = await api('/reader/profile', { method: 'PATCH', body: JSON.stringify({ profile: ($('#rdProfIn') || {}).value || '' }) }); toast('读者画像已保存'); apply(d); }
      catch (e) { toast(errMsg(e)); }
    };
    $('#rdProfReset').onclick = async function () {
      try { const d = await api('/reader/profile', { method: 'PATCH', body: JSON.stringify({ profile: '' }) }); toast('已恢复默认画像'); apply(d); }
      catch (e) { toast(errMsg(e)); }
    };
  }

  /* ---------------- 正文批注：划词添加 → 右侧空白区旁批卡片 + 黄底黑字 ---------------- */
  const ANN_MAX_QUOTE = 500, ANN_MAX_NOTE = 2000, ANN_STACK_W = 980;
  let annBar = null, annPop = null, annSel = null, annBound = false, annRzTimer = 0;

  function annEscAttr(v) { return (window.CSS && window.CSS.escape) ? window.CSS.escape(String(v)) : String(v).replace(/["\\]/g, '\\$&'); }
  function annById(id) {
    const list = (R.cur && R.cur.annotations) || [];
    for (let i = 0; i < list.length; i++) { if (list[i] && list[i].id === id) return list[i]; }
    return null;
  }
  function hideAnnBar() { if (annBar) annBar.hidden = true; }
  function closeAnnPop() { if (annPop) annPop.hidden = true; annSel = null; }
  function ensureAnnUI() {
    if (!annBar) {
      annBar = document.createElement('div');
      annBar.id = 'rdAnnBar'; annBar.className = 'rd-ann-bar'; annBar.hidden = true;
      annBar.innerHTML = '<button type="button" class="rd-ann-add" id="rdAnnAdd"><span>✎</span>添加批注</button>';
      annBar.addEventListener('mousedown', function (ev) { ev.preventDefault(); }); // 保住正文选区
      annBar.querySelector('#rdAnnAdd').addEventListener('click', function (ev) { ev.preventDefault(); ev.stopPropagation(); openAnnEditor(); });
      document.body.appendChild(annBar);
    }
    if (!annPop) {
      annPop = document.createElement('div');
      annPop.id = 'rdAnnPop'; annPop.className = 'rd-ann-pop'; annPop.hidden = true;
      annPop.innerHTML = '<div class="rd-ann-pop-h"><b>添加批注</b><span class="rd-ann-pop-x" id="rdAnnPopX" role="button" title="关闭">×</span></div>' +
        '<div class="rd-ann-pop-q" id="rdAnnPopQ"></div>' +
        '<textarea id="rdAnnText" maxlength="' + ANN_MAX_NOTE + '" rows="3" placeholder="写下你的批注（保存后以黄底黑字显示在正文右侧）…"></textarea>' +
        '<div class="rd-ann-pop-f"><span class="rd-ann-pop-tip">Ctrl + Enter 保存</span>' +
        '<button type="button" class="btn-line rd-mini" id="rdAnnCancel">取消</button>' +
        '<button type="button" class="btn-black rd-mini" id="rdAnnSave">保存批注</button></div>';
      annPop.querySelector('#rdAnnPopX').onclick = closeAnnPop;
      annPop.querySelector('#rdAnnCancel').onclick = closeAnnPop;
      annPop.querySelector('#rdAnnSave').onclick = saveAnnFromPop;
      annPop.querySelector('#rdAnnText').addEventListener('keydown', function (ev) {
        if ((ev.ctrlKey || ev.metaKey) && ev.key === 'Enter') { ev.preventDefault(); saveAnnFromPop(); }
        else if (ev.key === 'Escape') { ev.preventDefault(); closeAnnPop(); }
      });
      document.body.appendChild(annPop);
    }
  }
  function bindAnnGlobal() {
    if (annBound) return;
    annBound = true;
    document.addEventListener('mouseup', function (ev) {
      if (annPop && !annPop.hidden) return;
      const t = ev.target;
      if (t && t.closest && (t.closest('#rdAnnBar') || t.closest('#rdAnnPop'))) return;
      if (!t || !t.closest || !t.closest('#rdDoc')) { hideAnnBar(); return; }
      setTimeout(function () { checkAnnSelection(); }, 0);
    });
    document.addEventListener('mousedown', function (ev) {
      const t = ev.target;
      if (t && t.closest && (t.closest('#rdAnnBar') || t.closest('#rdAnnPop'))) return;
      hideAnnBar();
      if (t && t.closest && t.closest('.rd-ann-card')) return;
      if (annPop && !annPop.hidden) closeAnnPop();
      else annSel = null;
    });
    document.addEventListener('keydown', function (ev) { if (ev.key === 'Escape') hideAnnBar(); });
    window.addEventListener('scroll', function () { if (annBar && !annBar.hidden) hideAnnBar(); }, true);
    window.addEventListener('resize', function () {
      clearTimeout(annRzTimer);
      annRzTimer = setTimeout(function () {
        if (R.mode === 'review' && document.getElementById('rdDoc')) layoutAnnotations();
      }, 120);
    });
  }
  function annBlockOf(node) {
    const el = node && node.nodeType === 1 ? node : (node && node.parentElement);
    return el && el.closest ? el.closest('p,li,blockquote,h4,.rd-tldr') : null;
  }
  function checkAnnSelection() {
    hideAnnBar();
    const doc = document.getElementById('rdDoc');
    if (!doc || !R.cur || R.edit || !doc.querySelector('.rd-sec')) return;
    const sel = window.getSelection();
    if (!sel || !sel.rangeCount || sel.isCollapsed) { annSel = null; return; }
    const range = sel.getRangeAt(0);
    if (!doc.contains(range.commonAncestorContainer)) { annSel = null; return; }
    const raw = range.toString();
    const quote = raw.replace(/^\s+|\s+$/g, '');
    if (!quote) { annSel = null; return; }
    if (quote.length > ANN_MAX_QUOTE) { toast('一次最多批注 ' + ANN_MAX_QUOTE + ' 字，请缩短选中的文字'); annSel = null; return; }
    const b1 = annBlockOf(range.startContainer), b2 = annBlockOf(range.endContainer);
    if (!b1 || !b2 || b1 !== b2) { toast('请在同一个段落内选中文字后再添加批注'); annSel = null; return; }
    if ((range.startContainer.parentElement && range.startContainer.parentElement.closest('.rd-ann-hl')) ||
        (range.endContainer.parentElement && range.endContainer.parentElement.closest('.rd-ann-hl'))) {
      toast('这段文字已经加过批注了，可在右侧卡片里编辑'); annSel = null; return;
    }
    const secEl = b1.closest('.rd-sec');
    if (!secEl) { annSel = null; return; }
    const container = secEl.querySelector('.rd-tldr') || secEl.querySelector('.rd-sec-body') || secEl;
    if (!container.contains(range.startContainer) || !container.contains(range.endContainer)) { annSel = null; return; }
    const pre = document.createRange();
    pre.selectNodeContents(container);
    pre.setEnd(range.startContainer, range.startOffset);
    const lead = raw.length - raw.replace(/^\s+/, '').length;
    const startOff = pre.toString().length + lead;
    const ctext = container.textContent || '';
    let occ = 0, from = 0, k;
    while ((k = ctext.indexOf(quote, from)) >= 0) {
      if (k < startOff) { occ++; from = k + quote.length; } else break;
    }
    annSel = { quote: quote, section: secEl.getAttribute('data-sec') || '', occurrence: occ, rect: range.getBoundingClientRect() };
    ensureAnnUI(); bindAnnGlobal();
    const rect = annSel.rect;
    annBar.hidden = false;
    const bw = annBar.offsetWidth || 96, bh = annBar.offsetHeight || 34;
    let left = rect.right + 8;
    if (left + bw > window.innerWidth - 10) left = Math.max(8, Math.min(window.innerWidth - bw - 10, rect.left));
    let top = rect.top - bh - 8;
    if (top < 8) top = rect.bottom + 8;
    annBar.style.left = Math.round(left) + 'px';
    annBar.style.top = Math.round(Math.min(window.innerHeight - bh - 8, top)) + 'px';
  }
  function openAnnEditor() {
    if (!annSel) return;
    ensureAnnUI();
    hideAnnBar();
    annPop.querySelector('#rdAnnPopQ').textContent = '「' + clip(annSel.quote, 80) + '」';
    const ta = annPop.querySelector('#rdAnnText');
    ta.value = '';
    annPop.hidden = false;
    const rect = annSel.rect || { left: 120, top: 120, right: 240, bottom: 140 };
    const pw = annPop.offsetWidth || 304, ph = annPop.offsetHeight || 200;
    let left = Math.min(window.innerWidth - pw - 12, Math.max(10, rect.left));
    let top = rect.bottom + 10;
    if (top + ph > window.innerHeight - 10) top = Math.max(10, rect.top - ph - 10);
    annPop.style.left = Math.round(left) + 'px';
    annPop.style.top = Math.round(top) + 'px';
    setTimeout(function () { try { ta.focus(); } catch (e) { /* 忽略 */ } }, 0);
  }
  async function saveAnnFromPop() {
    if (!annSel || !R.cur) return;
    const ta = annPop && annPop.querySelector('#rdAnnText');
    const note = String((ta && ta.value) || '').trim();
    if (!note) { toast('请先写下批注内容'); if (ta) ta.focus(); return; }
    const btn = annPop.querySelector('#rdAnnSave');
    if (btn.disabled) return;
    btn.disabled = true; btn.textContent = '保存中…';
    const payload = { quote: annSel.quote, note: note, section: annSel.section || '', occurrence: annSel.occurrence || 0 };
    try {
      const res = await api('/reader/books/' + encodeURIComponent(R.cur.id) + '/annotations', {
        method: 'POST', body: JSON.stringify(payload), timeout: 20000,
      });
      R.cur.annotations = (res && res.annotations) || [];
      closeAnnPop();
      const sel = window.getSelection(); if (sel && sel.removeAllRanges) sel.removeAllRanges();
      renderAnnotations();
      toast('批注已添加');
    } catch (e) {
      toast(errMsg(e));
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = '保存批注'; }
    }
  }
  function openAnnEdit(ann) {
    if (!ann || !R.cur) return;
    modal('<div class="modal-head"><div><div class="modal-title">编辑批注</div><div class="modal-sub">选中文字：「' + esc(clip(ann.quote, 60)) + '」</div></div><button class="icon-btn" type="button" data-close><svg class="ic"><use href="#i-close"></use></svg></button></div>' +
      '<div class="modal-body rd-modal"><label>批注内容（黄底黑字显示在正文右侧）<textarea id="rdAnnEditText" rows="4" maxlength="' + ANN_MAX_NOTE + '">' + esc(ann.note || '') + '</textarea></label></div>' +
      '<div class="modal-foot"><span class="hint">只修改批注文字，不会改动正文原文</span><div class="acts"><button class="btn" type="button" data-close>取消</button><button class="btn primary" id="rdAnnEditSave" type="button">保存修改</button></div></div>');
    const btn = $('#rdAnnEditSave');
    const save = async function () {
      const ta = $('#rdAnnEditText');
      const note = String((ta && ta.value) || '').trim();
      if (!note) { toast('批注内容不能为空'); if (ta) ta.focus(); return; }
      if (!btn || btn.disabled) return;
      btn.disabled = true; btn.textContent = '保存中…';
      try {
        const res = await api('/reader/books/' + encodeURIComponent(R.cur.id) + '/annotations/' + encodeURIComponent(ann.id),
          { method: 'PATCH', body: JSON.stringify({ note: note }), timeout: 20000 });
        R.cur.annotations = (res && res.annotations) || [];
        closeModal(); renderAnnotations(); toast('批注已更新');
      } catch (e) { toast(errMsg(e)); if (btn) { btn.disabled = false; btn.textContent = '保存修改'; } }
    };
    if (btn) btn.onclick = save;
    const ta = $('#rdAnnEditText');
    if (ta) {
      ta.addEventListener('keydown', function (ev) {
        if ((ev.ctrlKey || ev.metaKey) && ev.key === 'Enter') { ev.preventDefault(); save(); }
      });
      setTimeout(function () { try { ta.focus(); } catch (e) { /* 忽略 */ } }, 0);
    }
  }
  function deleteAnn(ann) {
    if (!ann || !R.cur) return;
    confirmBox('删除批注', '删除这条批注后，正文里选中文字的黄底高亮也会一起取消。确定删除吗？', '删除', async function () {
      try {
        const res = await api('/reader/books/' + encodeURIComponent(R.cur.id) + '/annotations/' + encodeURIComponent(ann.id),
          { method: 'DELETE', timeout: 20000 });
        R.cur.annotations = (res && res.annotations) || [];
        renderAnnotations(); toast('批注已删除');
      } catch (e) { toast(errMsg(e)); }
    });
  }
  function clearAnnHighlights(doc) {
    const marks = doc.querySelectorAll('.rd-ann-hl');
    for (let i = 0; i < marks.length; i++) {
      const mk = marks[i], p = mk.parentNode;
      while (mk.firstChild) p.insertBefore(mk.firstChild, mk);
      p.removeChild(mk);
      try { p.normalize(); } catch (e) { /* 忽略 */ }
    }
  }
  function locateAnnPos(nodes, off, isEnd) {
    // 起点落在边界时归后一个节点（取 [start, end)）；终点落在边界时归前一个节点（取 (start, end]），
    // 避免选区跨到前一个列表项 / 标签外，把 <li> 之类的结构包进 <mark>。
    for (let i = 0; i < nodes.length; i++) {
      const x = nodes[i];
      if (!isEnd && off >= x.start && off < x.end) return { node: x.node, off: off - x.start };
      if (isEnd && off > x.start && off <= x.end) return { node: x.node, off: off - x.start };
    }
    for (let i = 0; i < nodes.length; i++) {
      const x = nodes[i];
      if (off >= x.start && off <= x.end) {
        return { node: x.node, off: Math.min(off - x.start, (x.node.nodeValue || '').length) };
      }
    }
    return null;
  }
  function findQuoteRange(container, quote, occ) {
    if (!container || !quote) return null;
    const walker = document.createTreeWalker(container, NodeFilter.SHOW_TEXT, null);
    const nodes = [];
    let full = '', n;
    while ((n = walker.nextNode())) {
      const t = n.nodeValue || '';
      if (!t) continue;
      nodes.push({ node: n, start: full.length, end: full.length + t.length });
      full += t;
    }
    if (!nodes.length) return null;
    const pick = function (idx) {
      let from = 0, k, found = 0, fallback = null;
      while ((k = full.indexOf(quote, from)) >= 0) {
        const s = locateAnnPos(nodes, k, false), e = locateAnnPos(nodes, k + quote.length, true);
        if (s && e) {
          const blocked = (s.node.parentElement && s.node.parentElement.closest('.rd-ann-hl')) ||
                          (e.node.parentElement && e.node.parentElement.closest('.rd-ann-hl'));
          if (!blocked) {
            if (idx == null || found === idx) return { startNode: s.node, startOff: s.off, endNode: e.node, endOff: e.off };
            if (fallback == null) fallback = { startNode: s.node, startOff: s.off, endNode: e.node, endOff: e.off };
          }
        }
        found++;
        from = k + quote.length;
      }
      return fallback;
    };
    return pick(occ);
  }
  function wrapAnnRange(r, id) {
    const range = document.createRange();
    range.setStart(r.startNode, r.startOff);
    range.setEnd(r.endNode, r.endOff);
    const mk = document.createElement('mark');
    mk.className = 'rd-ann-hl';
    mk.setAttribute('data-ann-id', id);
    mk.title = '点击查看右侧批注';
    try { range.surroundContents(mk); }
    catch (e) {
      // 跨行内标签（如 <strong>…</strong> 与普通文字）时回退：只提取文本/行内节点包进 mark，不破坏列表结构
      mk.appendChild(range.extractContents());
      range.insertNode(mk);
    }
    return mk;
  }
  function pairFlash(card, mark, on) {
    if (mark) mark.classList.toggle('is-on', !!on);
    if (card) card.classList.toggle('is-on', !!on);
  }
  function renderAnnotations() {
    const doc = document.getElementById('rdDoc');
    if (!doc) return;
    const anns = (R.cur && R.cur.annotations) || [];
    clearAnnHighlights(doc);
    const margin = document.getElementById('rdAnnMargin');
    const lines = document.getElementById('rdAnnLines');
    if (margin) margin.innerHTML = '';
    if (lines) lines.innerHTML = '';
    doc.classList.toggle('has-ann', anns.length > 0);
    doc.style.minHeight = '';
    if (!anns.length) return;
    const marks = {};
    anns.forEach(function (a) {
      if (!a || !a.quote || marks[a.id]) return;
      const sec = a.section ? doc.querySelector('.rd-sec[data-sec="' + annEscAttr(a.section) + '"]') : null;
      const containers = sec
        ? [sec.querySelector('.rd-tldr') || sec.querySelector('.rd-sec-body') || sec]
        : Array.prototype.slice.call(doc.querySelectorAll('.rd-tldr, .rd-sec-body'));
      const occ = parseInt(a.occurrence || 0, 10) || 0;
      for (let i = 0; i < containers.length; i++) {
        const r = findQuoteRange(containers[i], a.quote, occ);
        if (r) { marks[a.id] = wrapAnnRange(r, a.id); break; }
      }
    });
    if (!margin) return;
    const cards = [];
    anns.forEach(function (a, idx) {
      const card = document.createElement('div');
      card.className = 'rd-ann-card' + (marks[a.id] ? '' : ' is-orphan');
      card.setAttribute('data-ann-id', a.id);
      const when = fmtTime(a.updated_at || a.created_at || '').slice(5, 16);
      card.innerHTML = '<div class="rd-ann-head"><span class="rd-ann-no">' + (idx + 1) + '</span><span class="rd-ann-tag">批注</span>' +
        '<span class="rd-ann-time">' + esc(when) + '</span></div>' +
        '<div class="rd-ann-quote" title="' + esc(a.quote) + '">「' + esc(clip(a.quote, 52)) + '」</div>' +
        '<div class="rd-ann-note">' + esc(a.note) + '</div>' +
        '<div class="rd-ann-foot"><button type="button" class="rd-ann-act" data-ann-edit="' + esc(a.id) + '">编辑</button>' +
        '<button type="button" class="rd-ann-act" data-ann-del="' + esc(a.id) + '">删除</button></div>';
      margin.appendChild(card);
      const it = { ann: a, card: card, mark: marks[a.id] || null };
      cards.push(it);
      card.querySelector('[data-ann-edit]').onclick = function (ev) { ev.stopPropagation(); openAnnEdit(annById(a.id) || a); };
      card.querySelector('[data-ann-del]').onclick = function (ev) { ev.stopPropagation(); deleteAnn(annById(a.id) || a); };
      card.onclick = function () {
        pairFlash(card, it.mark, true);
        if (it.mark) { try { it.mark.scrollIntoView({ block: 'center', behavior: 'smooth' }); } catch (e) { it.mark.scrollIntoView(); } }
        setTimeout(function () { pairFlash(card, it.mark, false); }, 1200);
      };
      card.addEventListener('mouseenter', function () { pairFlash(null, it.mark, true); });
      card.addEventListener('mouseleave', function () { pairFlash(null, it.mark, false); });
      if (it.mark) {
        it.mark.onclick = function (ev) {
          ev.stopPropagation();
          pairFlash(card, it.mark, true);
          try { card.scrollIntoView({ block: 'center', behavior: 'smooth' }); } catch (e) { card.scrollIntoView(); }
          setTimeout(function () { pairFlash(card, it.mark, false); }, 1200);
        };
        it.mark.addEventListener('mouseenter', function () { pairFlash(card, null, true); });
        it.mark.addEventListener('mouseleave', function () { pairFlash(card, null, false); });
      }
    });
    layoutAnnotations();
  }
  function layoutAnnotations() {
    const doc = document.getElementById('rdDoc');
    const margin = document.getElementById('rdAnnMargin');
    const lines = document.getElementById('rdAnnLines');
    if (!doc || !margin) return;
    const cards = Array.prototype.slice.call(margin.querySelectorAll('.rd-ann-card'));
    doc.style.minHeight = '';
    if (!cards.length) { if (lines) lines.innerHTML = ''; return; }
    const narrow = (window.innerWidth || 1200) <= ANN_STACK_W || doc.clientWidth < 720;
    doc.classList.toggle('is-ann-stack', narrow);
    if (narrow) {
      if (lines) lines.innerHTML = '';
      cards.forEach(function (c) { c.style.top = ''; c.style.visibility = ''; });
      return;
    }
    const docRect = doc.getBoundingClientRect();
    const items = cards.map(function (card, idx) {
      const id = card.getAttribute('data-ann-id');
      const mark = doc.querySelector('.rd-ann-hl[data-ann-id="' + annEscAttr(id) + '"]');
      let target = null;
      if (mark) {
        const mr = mark.getBoundingClientRect();
        target = mr.top - docRect.top - 6;
      }
      return { card: card, mark: mark, target: target, idx: idx };
    });
    cards.forEach(function (c) { c.style.visibility = 'hidden'; c.style.top = '0px'; });
    const withT = items.filter(function (x) { return x.target != null; }).sort(function (a, b) { return (a.target - b.target) || (a.idx - b.idx); });
    const noT = items.filter(function (x) { return x.target == null; });
    const ordered = withT.concat(noT);
    let prevBottom = 10;
    ordered.forEach(function (it) {
      it.h = it.card.offsetHeight;
      let top = (it.target != null) ? Math.max(10, it.target) : (prevBottom + 12);
      if (top < prevBottom + 12) top = prevBottom + 12;
      it.top = top;
      it.card.style.top = Math.round(top) + 'px';
      it.card.style.visibility = '';
      prevBottom = top + it.h;
    });
    if (prevBottom + 24 > doc.offsetHeight) doc.style.minHeight = Math.round(prevBottom + 24) + 'px';
    if (!lines) return;
    const W = doc.offsetWidth, H = doc.offsetHeight;
    const dr = doc.getBoundingClientRect();
    const mLeft = margin.getBoundingClientRect().left - dr.left;
    let svg = '';
    ordered.forEach(function (it) {
      if (!it.mark) return;
      const mr = it.mark.getBoundingClientRect();
      const sx = mr.right - dr.left + 2, sy = mr.top - dr.top + mr.height / 2;
      const ex = mLeft, ey = it.top + 20;
      const dx = Math.max(24, (ex - sx) * 0.55);
      svg += '<path d="M' + sx.toFixed(1) + ' ' + sy.toFixed(1) + ' C' + (sx + dx).toFixed(1) + ' ' + sy.toFixed(1) + ',' +
        (ex - dx).toFixed(1) + ' ' + ey.toFixed(1) + ',' + ex.toFixed(1) + ' ' + ey.toFixed(1) + '"/>' +
        '<circle cx="' + sx.toFixed(1) + '" cy="' + sy.toFixed(1) + '" r="2.4"/>';
    });
    lines.innerHTML = '<svg width="' + W + '" height="' + H + '" viewBox="0 0 ' + W + ' ' + H + '" aria-hidden="true">' + svg + '</svg>';
  }

  /* ---------------- 对外入口 ---------------- */
  async function open() {
    const box = document.getElementById('readerWrap');
    if (box && !R.books.length) box.innerHTML = '<div class="rd-page"><div class="rd-loading">正在读取阅读室…</div></div>';
    await loadAll();
    if (R.mode === 'review' && R.cur) renderReview(); else renderHome();
  }
  function init() { refreshBadge(); }
  window.GxReader = { open: open, init: init, refreshBadge: refreshBadge };
})();
