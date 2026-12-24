/* ═══════════════════════════════════════════════════════════════
   归墟 · 原型 v5.0 · 白名单 = 受软件保护（并入自布局调整草图 v4，2026-12-24）
   · 加入白名单 = 受软件保护：禁止导出、不接受外部 AI 引用/分析
   · 移出白名单 = 解除保护：弹窗选择新密级（默认内部）；公开/内部 → 转出敏感库；
     私密 → 仍留敏感库；保密级别模块抖动警示 5 秒
   · 机密级自动加入白名单（编辑改密级 + 录入入库 + 启动补标：已有机密但未受保护的条目）
   · 批量移出白名单：需选密级的条目逐个弹窗选择（默认内部）；取消 = 跳过该篇
   · 禁止导出：白名单（受保护）条目 + 敏感库内条目
   · AI 出站反转：只有「不在受保护白名单」且不在敏感库的条目可被发送
   · 文案同步（白名单行 / 首页 / 顶栏 / AI 引导页 / 设置）
   ═══════════════════════════════════════════════════════════════ */
(function () {
  function libStd() {
    return (typeof LIBRARIES !== 'undefined' && LIBRARIES.find(function (l) { return l.mode === 'standard'; })) || { id: 'lib_ds', name: '电商视觉知识库' };
  }
  function libSens() {
    return (typeof LIBRARIES !== 'undefined' && LIBRARIES.find(function (l) { return l.mode === 'sensitive'; })) || null;
  }
  function secOf(it) { return (typeof v5SecOf === 'function') ? v5SecOf(it) : ((it && it.secLevel) || 'public'); }
  function secLb(k) { return (typeof v5SecLabel === 'function') ? v5SecLabel(k) : k; }
  function secNorm(k) { return (typeof v5SecNorm === 'function') ? v5SecNorm(k) : k; }
  function secHigh(k) { var v = secNorm(k); return v === 'private' || v === 'confidential'; }

  /* ── 1) 白名单状态：不再因敏感库而 blocked（保护在敏感库同样有效；敏感库内允许加/移白名单） ── */
  window.wlState = function (it) {
    if (!it) return 'none';
    return (it.wl && it.wl.state) || 'none';
  };
  if (typeof WL_META !== 'undefined') {
    WL_META.none = { t: '未受保护', cls: 'none', d: '未加入白名单：不受软件保护，可导出，也可被外部 AI（智能分析 / 总结页外部引擎）引用与分析。' };
    WL_META.active = { t: '白名单 · 受软件保护', cls: 'active', d: '已加入白名单、受软件保护：禁止导出，不接受外部 AI 引用与分析。' };
    WL_META.stale = { t: '白名单 · 已失效', cls: 'stale', d: '正文在标记后被修改，保护已失效（可导出、可被 AI 引用）；需按当前内容重新确认。' };
    WL_META.pending = { t: '白名单 · 待复核', cls: 'pending', d: '标记未经软件写入或事件链不完整，保护不生效；请重新标记。' };
    WL_META.blocked = { t: '白名单 · 受软件保护', cls: 'active', d: '受软件保护：禁止导出，不接受外部 AI 引用与分析。' };
  }
  window.wlScopeText = function () { return '受软件保护'; };
  window.wlInfoLine = function (it) {
    var st = window.wlState(it);
    var meta = (typeof WL_META !== 'undefined' && WL_META[st]) || { d: '' };
    if (st === 'none') return '未加入白名单：不受软件保护，可导出，也可被外部 AI（智能分析 / 总结页外部引擎）引用与分析。';
    if (st === 'pending') return meta.d;
    if (st === 'stale') return ((it.wl && it.wl.stale_reason) ? it.wl.stale_reason + '，' : '正文在标记后被修改，') + '白名单保护已失效（可导出、可被 AI 引用）；点「按当前内容重新确认」可恢复保护。';
    return '受软件保护：禁止导出，不接受外部 AI 引用与分析 · 标记号 ' + ((it.wl && it.wl.mark_id) || '') + ' · ' + ((it.wl && it.wl.marked_at) || '');
  };

  /* ── 2) 日志动作标签 ── */
  if (typeof ACTIONS !== 'undefined') {
    Object.assign(ACTIONS, {
      whitelist_auto_mark: { label: '机密自动加入白名单', cls: 'modify' },
      whitelist_backfill: { label: '机密自动补标白名单', cls: 'modify' },
      export_blocked: { label: '导出被拦截', cls: 'delete' }
    });
  }

  /* ── 3) 加入白名单 = 受软件保护 ── */
  window.wlApply = function (it, scopes, note, action) {
    it.wl = {
      state: 'active', mark_id: 'wm_' + randCode(8), scopes: ['protect'], note: note || '',
      marked_at: fmtNow(), bound_hash: wlHash(it), bound_version: (it.versions && it.versions.length) || 1
    };
    logItem(it, 'modify', '加入白名单（受软件保护）：禁止导出、不接受外部 AI 引用与分析（仅元数据；不升版本、不写版本快照）', {
      method: 'ui_click',
      details: { whitelist_mark_id: it.wl.mark_id, whitelist_protect: true, bound_content_hash: it.wl.bound_hash, note: it.wl.note }
    });
    var pre = action === 'whitelist_reconfirm' ? '重新确认白名单（受软件保护）：'
      : action === 'whitelist_auto_mark' ? '机密级自动加入白名单（受软件保护）：'
        : action === 'whitelist_backfill' ? '机密级自动补标白名单（受软件保护）：'
          : '加入白名单（受软件保护）：';
    pushAppLog(action || 'whitelist_mark', pre + it.id + '「' + it.title + '」（标记 ' + it.wl.mark_id + '）', {
      feature: 'whitelist', silent: true,
      details: { item_id: it.id, whitelist_mark_id: it.wl.mark_id, whitelist_protect: true, bound_content_hash: it.wl.bound_hash }
    });
  };

  window.openWlDlg = function (it, relabel) {
    var st = window.wlState(it);
    var re = !!relabel || st === 'stale' || st === 'pending';
    confirmDlg({
      title: re ? '重新确认白名单（受软件保护）' : '加入白名单（受软件保护）',
      desc: '「' + it.title + '」 · ' + it.id,
      okLabel: re ? '按当前内容重新确认' : '加入白名单',
      html: '<p class="code-note" style="margin-top:0">加入白名单后该条目<b>受软件保护</b>：<b>禁止导出</b>，也<b>不接受外部 AI 引用与分析</b>（智能分析、总结页外部引擎都不会发送它）。</p>'
        + '<ul class="sec-cf-list">'
        + '<li>标记随 <code>正文.md</code> frontmatter 持久保存；<b>不升版本、不写版本快照</b>。</li>'
        + '<li>绑定内容指纹：正文一改，保护自动失效，需要重新确认。</li>'
        + '<li>要导出、或要让外部 AI 引用分析它时，在详情页点「移出白名单」即可解除。</li>'
        + '</ul>',
      onOk: function () {
        var it2 = ITEMS.find(function (x) { return x.id === it.id; }); if (!it2) return;
        var re2 = re || window.wlState(it2) === 'pending';
        window.wlApply(it2, ['protect'], '', re2 ? 'whitelist_reconfirm' : 'whitelist_mark');
        renderAll();
        toast(re2 ? '已按当前内容重新确认白名单 · 受软件保护' : '已加入白名单 · 受软件保护（禁止导出、不参与外部 AI 引用与分析）');
      }
    });
  };
  window.wlReconfirm = function (it) {
    window.wlApply(it, ['protect'], (it.wl && it.wl.note) || '', 'whitelist_reconfirm');
    renderAll();
    toast('已按当前内容重新确认白名单（' + it.wl.mark_id + '）· 继续受软件保护');
  };

  /* ── 4) 移出白名单：选新密级 / 转出敏感库 / 抖动 5 秒 ── */
  function shake5s() {
    var row = document.getElementById('v5SecRow'); if (!row) return;
    row.classList.remove('sec-alert');
    void row.offsetWidth;
    row.classList.add('sec-alert');
    clearTimeout(shake5s._t);
    shake5s._t = setTimeout(function () { row.classList.remove('sec-alert'); }, 5000);
  }
  window.v5SecShake = shake5s;

  /* 移出白名单的数据变更（不含界面切换与提示），返回本次变更信息 */
  function applyRemove(it, pick) {
    var sens = libSens(), std = libStd();
    var lvBefore = secOf(it);
    var fromLib = it.lib || 'lib_ds';
    var inSens = !!sens && fromLib === sens.id;
    var to = pick ? secNorm(pick) : lvBefore;
    var high = secHigh(to);

    /* 清标记（base wlClear 负责写「移出白名单」日志） */
    if (typeof window.wlClear === 'function') window.wlClear(it); else it.wl = null;

    if (pick && to !== lvBefore) {
      it.secLevel = to;
      logItem(it, 'modify', '移出白名单后调整保密级别：' + secLb(lvBefore) + ' → ' + secLb(to) + '（提醒：核对密级模块）', {
        method: 'ui_click', details: { security_level: to, security_level_before: lvBefore }
      });
      pushAppLog('security_level_change', '移出白名单时调整保密级别：' + it.id + '「' + it.title + '」' + secLb(lvBefore) + ' → ' + secLb(to), {
        feature: 'security', silent: true, details: { item_id: it.id, from: lvBefore, to: to }
      });
    }

    var movedOut = false, movedIn = false;
    if (high && sens && (it.lib || 'lib_ds') !== sens.id) {
      it.lib = sens.id; movedIn = true;
      pushAppLog('security_sensitive_move', '移入敏感库：' + it.id + '「' + it.title + '」（保密级别 ' + secLb(to) + '）→「' + sens.name + '」', {
        feature: 'security', silent: true, details: { item_id: it.id, security_level: to, library_id: sens.id, from_library: fromLib, reason: 'whitelist_removed' }
      });
      logItem(it, 'move', '按所选保密级别【' + secLb(to) + '】自动移入敏感库「' + sens.name + '」', {
        method: 'ui_click', details: { library_id: sens.id, security_level: to }
      });
    } else if (!high && inSens) {
      it.lib = std.id; movedOut = true;
      pushAppLog('security_sensitive_move', '移出敏感库：' + it.id + '「' + it.title + '」（移出白名单，保密级别改为 ' + secLb(to) + '）→「' + std.name + '」', {
        feature: 'security', silent: true, details: { item_id: it.id, library_id: std.id, from_library: fromLib, reason: 'whitelist_removed', security_level: to }
      });
      logItem(it, 'move', '移出白名单并转出敏感库「' + sens.name + '」→「' + std.name + '」：保密级别调整为【' + secLb(to) + '】', {
        method: 'ui_click', details: { library_id: std.id, from_library: fromLib, security_level: to }
      });
    }
    return { id: it.id, lvBefore: lvBefore, to: to, high: high, pick: !!pick, inSens: inSens, movedOut: movedOut, movedIn: movedIn };
  }

  function tailOf(info) {
    if (info.movedOut) return '；保密级别已改为【' + secLb(info.to) + '】，并已转出敏感库';
    if (info.movedIn) return '；保密级别【' + secLb(info.to) + '】已自动移入敏感库（仍禁止导出）';
    if (info.high) return '；保密级别【' + secLb(info.to) + '】仍留在敏感库，仍禁止导出';
    if (info.pick) return '；保密级别已改为【' + secLb(info.to) + '】';
    return '';
  }

  function doRemove(it, pick) {
    var info = applyRemove(it, pick);

    /* 条目换库后保持选中；必要时切到条目所在库 */
    var target = it.lib || 'lib_ds';
    if (state.library !== target) {
      state.library = target; state.category = null; state.tag = null; state.view = 'all';
      state.onlyWl = false; state.sel = new Set();
      if (typeof clearSearchUI === 'function') clearSearchUI();
    }
    state._v5Empty = false;
    state.selectedId = it.id;
    if (typeof renderAll === 'function') renderAll();
    setTimeout(shake5s, 60);
    toast('已移出白名单：不再受软件保护，可导出、可被外部 AI 引用' + tailOf(info));
    return info;
  }

  function levelOpt(val, name, note, checked) {
    return '<label class="wlrm-opt"><input type="radio" name="v5WlrmLv" value="' + val + '"' + (checked ? ' checked' : '') + '>'
      + '<span class="wlrm-dot"></span><span class="wlrm-tx"><b>' + name + '</b><small>' + note + '</small></span></label>';
  }
  function levelOptsHtml(std) {
    return '<div class="wlrm-opts">'
      + levelOpt('internal', '内部（默认）', '移出敏感库 → 回到「' + std.name + '」· 仅提示不拦截', true)
      + levelOpt('public', '公开', '移出敏感库 → 回到「' + std.name + '」· 可导出、可被 AI 引用', false)
      + levelOpt('private', '私密', '仍留在敏感库 · 仍禁止导出与出网', false)
      + '</div>';
  }

  window.wlRemove = function (it) {
    var sens = libSens();
    var lv = secOf(it);
    var inSens = !!sens && (it.lib || 'lib_ds') === sens.id;
    var high = secHigh(lv);

    if (!inSens && !high) {
      confirmDlg({
        title: '移出白名单（解除受保护）', desc: '「' + it.title + '」', okLabel: '确认移出白名单', danger: true,
        html: '<p class="code-note" style="margin-top:0">移出白名单后该条目<b>不再受软件保护</b>：<b>文件可以导出</b>，也会被外部 AI（智能分析 / 总结页外部引擎）引用与分析。</p>'
          + '<p class="code-note">只清标记，<b>不动正文、不升版本</b>；事件写入操作日志（哈希链）。</p>',
        onOk: function () { doRemove(it, null); }
      });
      return;
    }

    var std = libStd();
    confirmDlg({
      title: '移出白名单 · 选择新的保密级别',
      desc: '「' + it.title + '」 · 当前【' + secLb(lv) + '】' + (inSens ? ' · 位于敏感库「' + sens.name + '」' : ''),
      okLabel: '确认移出白名单',
      danger: true,
      html: '<p class="code-note" style="margin-top:0">移出白名单后该条目<b>不再受软件保护</b>：可以导出，也会被外部 AI 引用与分析。但「私密 / 机密」必须留在敏感库，请先选择新的保密级别：</p>'
        + levelOptsHtml(std)
        + '<p class="code-note" style="margin-bottom:0">确认后：公开 / 内部 → 转出敏感库；私密 → 留在敏感库。保密级别模块会抖动警示 5 秒，提醒你核对密级。</p>',
      onOk: function () {
        var sel = document.querySelector('input[name="v5WlrmLv"]:checked');
        doRemove(it, sel ? sel.value : 'internal');
      }
    });
  };

  /* 取消（× / 取消 / 背景 / Esc）时通知批量流程跳过当前篇 */
  if (typeof window.closeModal === 'function') {
    var __baseCloseModal = window.closeModal;
    window.closeModal = function () {
      var pending = null;
      if (typeof DLG !== 'undefined' && DLG && DLG._v5Cancel && state.modal === 'confirm') {
        if (DLG.cb) pending = DLG._v5Cancel; /* 未点确认 → 视为取消 */
        DLG._v5Cancel = null;
      }
      var r = __baseCloseModal.apply(this, arguments);
      if (pending) { try { pending(); } catch (e) {} }
      return r;
    };
  }

  /* 批量移出：需要选密级的条目逐个弹窗（默认内部）；取消 = 跳过该篇并继续 */
  function askBatchLevel(it, lv, inSens, no, total, done) {
    var sens = libSens(), std = libStd();
    var remain = total - no;
    DLG._v5Cancel = function () { done(null); };
    confirmDlg({
      title: '批量移出白名单 · 选择新的保密级别（' + no + ' / ' + total + '）',
      desc: '「' + it.title + '」 · 当前【' + secLb(lv) + '】' + (inSens ? ' · 位于敏感库「' + sens.name + '」' : '') + ' · 剩余 ' + remain + ' 篇待处理',
      okLabel: no === total ? '确认移出白名单' : '确认，处理下一篇',
      danger: true,
      html: '<p class="code-note" style="margin-top:0">移出白名单后该条目<b>不再受软件保护</b>：可以导出，也会被外部 AI 引用与分析。但「私密 / 机密」必须留在敏感库，请先选择新的保密级别：</p>'
        + levelOptsHtml(std)
        + '<p class="code-note" style="margin-bottom:0">确认后：公开 / 内部 → 转出敏感库；私密 → 留在敏感库；保密级别模块会抖动警示 5 秒。点「取消」= 跳过这一篇，继续处理剩余条目。</p>',
      onOk: function () {
        if (typeof DLG !== 'undefined' && DLG) DLG._v5Cancel = null;
        var sel = document.querySelector('input[name="v5WlrmLv"]:checked');
        done(sel ? sel.value : 'internal');
      }
    });
  }

  window.batchWhitelist = function (add) {
    var ids = Array.from(state.sel || []);
    if (add) {
      var ok = 0, skip = 0, fail = 0;
      ids.forEach(function (id) {
        var it = ITEMS.find(function (i) { return i.id === id; });
        if (!it) { fail++; return; }
        if (window.wlState(it) === 'active') { skip++; return; }
        window.wlApply(it, ['protect'], '', 'whitelist_batch_mark'); ok++;
      });
      state.sel = new Set();
      pushAppLog('whitelist_batch_mark', '批量加入白名单（受软件保护）：成功 ' + ok + '、跳过 ' + skip + '、失败 ' + fail, { feature: 'whitelist', silent: true, details: { op: 'add', ok: ok, skip: skip, fail: fail } });
      renderAll();
      toast('批量加入白名单（受软件保护）：成功 ' + ok + '、跳过 ' + skip + '、失败 ' + fail);
      return;
    }

    /* 批量移出 */
    var sens = libSens();
    var targets = [], skip0 = 0;
    ids.forEach(function (id) {
      var it = ITEMS.find(function (i) { return i.id === id; });
      if (!it || !it.wl) { skip0++; return; }
      targets.push(it);
    });
    state.sel = new Set();
    if (!targets.length) {
      pushAppLog('whitelist_batch_mark', '批量移出白名单：所选条目均未加入白名单（跳过 ' + skip0 + '）', { feature: 'whitelist', silent: true, details: { op: 'remove', ok: 0, skip: skip0 } });
      renderAll();
      toast('批量移出白名单：所选条目均未加入白名单，无需移出');
      return;
    }

    var total = targets.length, idx = 0;
    var removed = 0, skipped = skip0, moved = 0, changed = 0, changedIds = [];
    function account(info) {
      removed++;
      if (info.movedOut) moved++;
      if (info.pick && info.to !== info.lvBefore) { changed++; changedIds.push(info.id); }
    }
    function finish() {
      pushAppLog('whitelist_batch_mark', '批量移出白名单：成功 ' + removed + '、跳过 ' + skipped
        + (changed ? '、其中 ' + changed + ' 篇按所选调整了保密级别' : '')
        + (moved ? '、' + moved + ' 篇转出敏感库' : ''), {
        feature: 'whitelist', silent: true,
        details: { op: 'remove', ok: removed, skip: skipped, changed_level: changed, moved_out: moved }
      });
      state._v5Empty = false;
      if (typeof renderAll === 'function') renderAll();
      if (changedIds.indexOf(state.selectedId) >= 0) setTimeout(shake5s, 60);
      toast('批量移出白名单：已移出 ' + removed + ' 篇' + (skipped ? '、跳过 ' + skipped + ' 篇' : '')
        + (changed ? '；' + changed + ' 篇已按所选调整密级' : '') + '。移出后不再受软件保护，可导出、可被 AI 引用');
    }
    function next() {
      if (idx >= total) { finish(); return; }
      var it = targets[idx], no = ++idx;
      var lv = secOf(it), inSens = !!sens && (it.lib || 'lib_ds') === sens.id, high = secHigh(lv);
      if (!inSens && !high) {
        account(applyRemove(it, null));
        setTimeout(next, 0);
        return;
      }
      askBatchLevel(it, lv, inSens, no, total, function (val) {
        if (val === null) { skipped++; setTimeout(next, 0); return; }
        account(applyRemove(it, val));
        setTimeout(next, 0);
      });
    }
    next();
  };

  /* ── 5) 机密级 → 自动加入白名单（编辑改密级 + 录入入库 + 启动补标） ── */
  if (typeof window.v5SecApplyChange === 'function') {
    var __baseSecApply = window.v5SecApplyChange;
    window.v5SecApplyChange = function (item, level) {
      var r = __baseSecApply.apply(this, arguments);
      try {
        var to = secNorm(level);
        if (r && item && to === 'confidential' && window.wlState(item) !== 'active') {
          window.wlApply(item, ['protect'], '', 'whitelist_auto_mark');
          renderAll();
          toast('已设为【机密】：自动移入敏感库并加入白名单（受软件保护，禁止导出、不参与外部 AI 引用）');
        }
      } catch (e) {}
      return r;
    };
  }
  if (typeof window.commitCompliance === 'function') {
    var __baseCommit = window.commitCompliance;
    window.commitCompliance = function () {
      var before = ITEMS.map(function (i) { return i.id; });
      var r = __baseCommit.apply(this, arguments);
      try {
        var created = ITEMS.filter(function (i) { return before.indexOf(i.id) < 0; });
        var marked = 0;
        created.forEach(function (it) {
          if (secOf(it) === 'confidential' && window.wlState(it) !== 'active') {
            window.wlApply(it, ['protect'], '', 'whitelist_auto_mark'); marked++;
          }
        });
        if (marked) {
          renderAll();
          toast('已导入 ' + created.length + ' 篇 · ' + marked + ' 篇【机密】级已自动加入白名单（受软件保护，禁止导出、不参与外部 AI 引用）');
        }
      } catch (e) {}
      return r;
    };
  }

  /* 启动补标：已有【机密】但尚未受白名单保护的条目（含已失效/待复核）→ 自动补标并归入敏感库 */
  function backfillConfidential(quiet) {
    var sens = libSens();
    var now = fmtNow();
    var hit = [];
    var list = (typeof ITEMS !== 'undefined' && ITEMS) ? ITEMS : [];
    list.forEach(function (it) {
      if (!it || it.deletedAt) return;
      if (secOf(it) !== 'confidential') return;
      if (window.wlState(it) === 'active') return;
      var prev = window.wlState(it);
      it.wl = {
        state: 'active', mark_id: 'wm_' + randCode(8), scopes: ['protect'], note: '',
        marked_at: now, bound_hash: wlHash(it), bound_version: (it.versions && it.versions.length) || 1
      };
      logItem(it, 'modify', '启动检查：机密级条目自动补标白名单（受软件保护）：禁止导出、不接受外部 AI 引用与分析（仅元数据；不升版本、不写版本快照）', {
        method: 'system',
        details: { whitelist_mark_id: it.wl.mark_id, whitelist_protect: true, bound_content_hash: it.wl.bound_hash, backfill: true, prev_wl_state: prev }
      });
      if (sens && (it.lib || 'lib_ds') !== sens.id) {
        var fromLib = it.lib || 'lib_ds';
        it.lib = sens.id;
        logItem(it, 'move', '机密级条目补标白名单时自动移入敏感库「' + sens.name + '」', {
          method: 'system', details: { library_id: sens.id, from_library: fromLib, reason: 'confidential_backfill' }
        });
        pushAppLog('security_sensitive_move', '机密级自动移入敏感库（启动补标）：' + it.id + '「' + it.title + '」→「' + sens.name + '」', {
          feature: 'security', silent: true, details: { item_id: it.id, library_id: sens.id, from_library: fromLib, reason: 'confidential_backfill' }
        });
      }
      hit.push(it);
    });
    if (hit.length) {
      pushAppLog('whitelist_backfill', '启动检查：' + hit.length + ' 篇【机密】级条目自动补标白名单（受软件保护）：'
        + hit.map(function (x) { return x.id + '「' + x.title + '」（标记 ' + x.wl.mark_id + '）'; }).join('、'), {
        feature: 'whitelist', silent: true,
        details: { backfill: true, count: hit.length, item_ids: hit.map(function (x) { return x.id; }) }
      });
    }
    if (hit.length && !quiet) {
      try { renderAll(); } catch (e) {}
      toast('启动检查：已为 ' + hit.length + ' 篇【机密】级条目自动补标白名单（受软件保护）');
    }
    return hit.length;
  }
  window.v5WlBackfill = backfillConfidential;

  /* ── 6) 禁止导出：白名单（受保护）+ 敏感库 ── */
  if (typeof window.exportMd === 'function') {
    var __baseExport = window.exportMd;
    window.exportMd = function () {
      var it = ITEMS.find(function (i) { return i.id === state.selectedId; });
      if (!it) return;
      var sens = libSens();
      var lv = secOf(it);
      var inSens = !!sens && (it.lib || 'lib_ds') === sens.id;
      var prot = window.wlState(it) === 'active';
      if (prot || inSens) {
        var why = prot ? '该条目在白名单中（受软件保护）' : '该条目在敏感库「' + sens.name + '」中';
        var hint = prot ? '请先在详情页点「移出白名单」解除保护后再导出' : '敏感库内资料一律禁止导出' + (secHigh(lv) ? '（当前密级：' + secLb(lv) + '）' : '');
        pushAppLog('export_blocked', '拦截导出：' + it.id + '「' + it.title + '」· ' + why, {
          silent: true, details: { item_id: it.id, reason: prot ? 'whitelist_protected' : 'sensitive_library', security_level: lv }
        });
        toast('无法导出：' + why + '；' + hint);
        return;
      }
      return __baseExport.apply(this, arguments);
    };
  }

  /* ── 7) AI 出站：候选 = 未受白名单保护（敏感库禁用不变） ── */
  window.aiGate = function () {
    var all = activeItems();
    if (typeof isSensitive === 'function' && isSensitive()) return { ok: [], chunks: 0, tokens: 0, mask: 3, excluded: all.length };
    var ids = AI._tabGate, pool = [];
    if (ids && ids.length) {
      AI._tabGate = null;
      ids.forEach(function (id) {
        var it = ITEMS.find(function (i) { return i.id === id; });
        if (it && !it.deletedAt && (it.lib || 'lib_ds') === state.library && window.wlState(it) !== 'active' && pool.indexOf(it) < 0) pool.push(it);
      });
    } else {
      pool = all.filter(function (it) { return window.wlState(it) !== 'active'; });
    }
    var q = AI.query || '';
    var words = q.replace(/[，。？：、,.:?!！\s]+/g, ' ').split(' ').filter(function (w) { return w.length >= 2; });
    var scored = pool.map(function (it) {
      var hay = (it.title + ' ' + it.tags.join(' ') + ' ' + it.body).toLowerCase();
      var sc = 0;
      words.forEach(function (w) { if (hay.indexOf(w.toLowerCase()) >= 0) sc++; });
      if (it.tags.some(function (t) { return q.indexOf(t) >= 0; })) sc += 2;
      return { it: it, sc: sc };
    }).sort(function (a, b) { return b.sc - a.sc || String(b.it.updatedAt).localeCompare(String(a.it.updatedAt)); });
    var ok = scored.slice(0, 8).map(function (x) { return x.it; });
    var chunks = 0; ok.forEach(function (it) { chunks += buildChunks(it).length; });
    var tokens = Math.min(9000, Math.round(ok.reduce(function (n, it) { return n + estTokens(it.body || ''); }, 0) + ok.length * 120));
    return { ok: ok, chunks: Math.min(24, chunks), tokens: tokens, mask: 3 + ok.length, excluded: all.length - ok.length };
  };

  /* ── 8) 文案同步 ── */
  var __baseConfirm = window.confirmDlg;
  window.confirmDlg = function (o) {
    if (o && typeof o.html === 'string') o.html = o.html.replace(/白名单在此库不生效/g, '库内资料一律禁止导出与出网（白名单保护仍有效）');
    return __baseConfirm.apply(this, arguments);
  };

  var __baseAiConfirm = window.aiConfirmHtml;
  window.aiConfirmHtml = function () {
    var h = String(__baseAiConfirm.apply(this, arguments) || '');
    return h.replace('篇白名单资料', '篇可出站资料')
      .replace('（未标白名单 / 已失效 / 待复核）', '（受白名单保护 / 已失效 / 待复核）')
      .replace('（没有白名单生效的条目）', '（没有可出站的条目）');
  };
  window.aiNoWlHtml = function () {
    var all = activeItems();
    var prot = all.filter(function (i) { return window.wlState(i) === 'active'; }).length;
    return aiTopHtml('智能分析 · 没有可出站的资料', esc(clamp(AI.query, 40)))
      + '<div class="ai-empty"><div class="em-ic"><svg class="ic"><use href="#i-shield"/></svg></div>'
      + '<h3>没有可出站的资料</h3>'
      + '<p>本次本地检索覆盖 ' + all.length + ' 篇：其中 <b>' + prot + '</b> 篇在受保护白名单中（禁止导出、不接受外部 AI 引用/分析），其余 ' + (all.length - prot) + ' 篇未命中与问题相关的内容。没有合格资料时不会调用 DeepSeek，以免编造结论。</p>'
      + '<p class="code-note">要分析受保护的条目：打开它 → 在详情页点「移出白名单」解除保护后再试。</p>'
      + '<div class="acts"><button class="btn btn-ghost" data-action="ai-exit">返回列表</button></div></div>';
  };
  var __baseAiOffline = window.aiOfflineHtml;
  window.aiOfflineHtml = function () {
    return String(__baseAiOffline.apply(this, arguments) || '').replace('且只发送白名单生效的条目', '且只发送未受白名单保护的条目');
  };
  var __baseAiSensitive = window.aiSensitiveHtml;
  window.aiSensitiveHtml = function () {
    return String(__baseAiSensitive.apply(this, arguments) || '').replace('没有“仍然发送”的入口，白名单在此库也不生效。', '没有“仍然发送”的入口；库内资料一律禁止导出与出网。');
  };
  var __baseAiIdle = window.aiIdleHtml;
  window.aiIdleHtml = function () {
    return String(__baseAiIdle.apply(this, arguments) || '')
      .replace('先在本地检索白名单资料', '先在本地检索可出站资料')
      .replace('自动检索白名单资料', '自动检索可出站资料');
  };
  var __baseAiProgress = window.aiProgressHtml;
  window.aiProgressHtml = function () {
    return String(__baseAiProgress.apply(this, arguments) || '').replace('正在本地检索白名单资料', '正在本地检索可出站资料');
  };

  var __baseSyncTop = window.syncTop;
  window.syncTop = function () {
    var r = __baseSyncTop.apply(this, arguments);
    var sub = document.getElementById('v5Sub');
    if (sub && state.view === 'ai') sub.textContent = sub.textContent.replace('仅白名单内的资料可出网', '仅未受保护（非白名单）的资料可出网');
    return r;
  };
  var __baseRenderHome = window.renderHome;
  window.renderHome = function () {
    var r = __baseRenderHome.apply(this, arguments);
    var hw = document.querySelector('#homeWrap');
    if (hw) {
      Array.prototype.forEach.call(hw.querySelectorAll('.hm-k'), function (el) {
        if (el.textContent.trim() === '白名单条目') el.textContent = '受保护条目';
      });
      Array.prototype.forEach.call(hw.querySelectorAll('.hm-ai-note'), function (el) {
        el.textContent = el.textContent.replace('仅白名单可出网', '仅未受保护条目可出网');
      });
    }
    return r;
  };
  var __baseAiSettings = window.v5AiSettingsHtml;
  window.v5AiSettingsHtml = function () {
    return String(__baseAiSettings.apply(this, arguments) || '').replace('开启后，<b>白名单生效</b>的资料会在确认后发送至下方接口', '开启后，<b>未受白名单保护</b>的资料会在确认后发送至下方接口');
  };

  /* 启动补标（已有【机密】但未受保护 → 自动加入白名单；无命中时静默） */
  try { backfillConfidential(false); } catch (e) {}

  /* 立即重绘（新语义生效） */
  try { renderAll(); } catch (e) {}
})();
