/* Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
 * SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0 */
/* 归墟 v0.26 技能中心（B04）：归墟能力卡（启停 / 依赖 / 试跑一次）+ 学习技能草稿（试跑通过后登记）+ 只读列出 WorkBuddy 自建技能
   依赖 app.js 全局：api / state / esc / toast / modal / closeModal / openSettingsModal / fmtTime */
'use strict';
(function () {
  let data = null;
  let wbQ = '';

  function $(s, r) { return (r || document).querySelector(s); }
  function clip(s, n) { s = String(s || ''); return s.length > n ? s.slice(0, n - 1) + '…' : s; }

  function cardHtml(s) {
    const tr = s.trial;
    const st = s.status === 'ready' ? '就绪' : s.status === 'needs_config' ? '缺配置' : '已停用';
    return `<article class="sk-card st-${esc(s.status)}" data-sk-card="${esc(s.id)}">
      <div class="sk-card-head"><span class="sk-ico"><svg class="ic"><use href="#${esc(s.icon || 'i-layers')}"></use></svg></span>
        <div class="sk-name"><b>${esc(s.name)}</b><small>${esc(s.group || '')} · ${esc(s.ver || '')}</small></div>
        <span class="sk-st ${esc(s.status)}">${st}</span></div>
      <p class="sk-what">${esc(s.what)}</p>
      <div class="sk-io"><div><span>输入</span>${esc(s.input)}</div><div><span>输出</span>${esc(s.output)}</div></div>
      <div class="sk-deps ${s.deps_ok ? 'ok' : 'warn'}"><b>依赖配置</b>：${esc(s.deps_detail)}</div>
      ${tr ? `<div class="sk-trial ${tr.ok ? 'ok' : 'fail'}">上次试跑：${esc(tr.message)} <span class="sk-tm">${esc(tr.elapsed_ms)} ms · ${esc(fmtTime(tr.at))}</span></div>` : ''}
      <div class="sk-acts">
        ${s.launchable ? `<button class="btn-black sm" type="button" data-sk-launch="${esc(s.id)}"${s.enabled ? '' : ' disabled title="已停用：先启用再打开"'}>打开插件</button>` : ''}
        <button class="btn-soft sm" type="button" data-sk-trial="${esc(s.id)}"${s.enabled ? '' : ' disabled title="已停用：先启用再试跑"'}>试跑一次</button>
        <button class="btn-line sm" type="button" data-sk-toggle="${esc(s.id)}" data-to="${s.enabled ? '0' : '1'}">${s.enabled ? '停用' : '启用'}</button>
        ${s.status === 'needs_config' ? '<button class="btn-line sm" type="button" data-sk-cfg="1">去设置</button>' : ''}
      </div>
    </article>`;
  }

  function draftHtml(d) {
    const ok = !!d.trial_ok;
    return `<article class="sk-draft" data-sk-draft="${esc(d.id)}">
      <div class="sk-draft-head"><b>${esc(d.name)}</b><span class="sk-tag">${d.source_kind === 'url' ? '网页链接' : '本地目录'}</span><span class="sk-st ${ok ? 'ready' : 'needs_config'}">${ok ? '已试跑通过' : '草稿 · 未试跑'}</span></div>
      <div class="sk-draft-src">来源：${esc(d.source)}</div>
      ${d.trial ? `<div class="sk-trial ${d.trial.ok ? 'ok' : 'fail'}">试跑结果：${esc(d.trial.message)}</div>` : ''}
      <details class="sk-mdd"><summary>查看 SKILL.md 草稿（${(d.content || '').length} 字）</summary><pre>${esc(d.content || '')}</pre></details>
      <div class="sk-acts">
        <button class="btn-soft sm" type="button" data-sk-dtrial="${esc(d.id)}">试跑一次</button>
        <button class="btn-black sm" type="button" data-sk-dapprove="${esc(d.id)}"${ok ? '' : ' disabled title="先试跑通过才能登记"'}>登记为正式技能</button>
        <button class="btn-line sm" type="button" data-sk-ddel="${esc(d.id)}">删除</button>
      </div>
    </article>`;
  }

  function wbHtml(w) {
    const items = (w.skills || []).filter(s => !wbQ || (s.name + ' ' + s.title + ' ' + s.description).toLowerCase().includes(wbQ));
    const shown = items.slice(0, 48);
    return `<div class="sk-wb-bar"><input id="skWbQ" type="search" placeholder="筛选 WorkBuddy 技能（名称 / 说明）…" value="${esc(wbQ)}"><span class="muted">${w.exists ? `${w.dir} · 共 ${w.count} 个` : '没有找到 .workbuddy/skills 目录'}</span></div>
      <div class="sk-wb-grid">${shown.map(s => `<div class="sk-wb"><div class="sk-wb-head"><b>${esc(s.title || s.name)}</b>${s.version ? `<span class="sk-wb-ver">v${esc(s.version)}</span>` : ''}</div><div class="sk-wb-name">${esc(s.name)}</div><p>${esc(clip(s.description, 130))}</p><div class="sk-wb-badges">${s.has_notes ? '<span>NOTES</span>' : ''}${s.has_references ? '<span>references</span>' : ''}${s.has_scripts ? '<span>scripts</span>' : ''}</div></div>`).join('') || '<div class="cr-empty">没有匹配的技能</div>'}</div>
      ${items.length > 48 ? `<div class="sk-more">还有 ${items.length - 48} 个未显示，输入关键词筛选。</div>` : ''}`;
  }

  function render() {
    const box = document.getElementById('skillsWrap');
    if (!box || !data) return;
    const cards = data.builtin || [];
    const ready = cards.filter(c => c.status === 'ready').length;
    const need = cards.filter(c => c.status === 'needs_config').length;
    const off = cards.filter(c => c.status === 'disabled').length;
    const drafts = data.drafts || [];
    const regs = data.registered || [];
    box.innerHTML = `<div class="sk-page">
      <div class="sk-head">
        <div><h2>技能中心</h2><p>归墟自带的能力都做成卡片：看得见<b>做什么 / 输入 / 输出 / 缺什么配置</b>，可启停、可试跑一次。停用后对应入口会提示「技能已停用」。</p></div>
        <button class="btn-line" id="skRefresh" type="button">刷新</button>
      </div>
      <section class="sk-sec"><div class="sk-sec-h"><h3>归墟能力</h3><span class="muted">${cards.length} 个 · 就绪 ${ready} · 缺配置 ${need}${off ? ' · 已停用 ' + off : ''}</span></div>
        <div class="sk-grid">${cards.map(cardHtml).join('')}</div></section>
      <section class="sk-sec"><div class="sk-sec-h"><h3>学习技能</h3><span class="muted">给一个本地目录或网页链接 → 生成 SKILL 草稿 → 试跑通过后登记（草稿只写归墟库内 技能/ 目录，不改全局 ~/.workbuddy/skills/）</span></div>
        <div class="sk-learn">
          <input id="skLearnSrc" type="text" placeholder="本地目录路径（如 D:\\资料\\海报方法）或 https:// 链接" autocomplete="off">
          <input id="skLearnName" type="text" placeholder="技能名（可选）" maxlength="40" autocomplete="off">
          <button class="btn-black" id="skLearnBtn" type="button">生成草稿</button>
        </div>
        ${drafts.length ? `<div class="sk-drafts">${drafts.map(draftHtml).join('')}</div>` : '<div class="cr-empty">还没有技能草稿。</div>'}
        ${regs.length ? `<div class="sk-regs"><b>已登记的学习技能</b>${regs.map(r => `<span class="sk-reg-item">${esc(r.name)} <small>${esc(fmtTime(r.registered_at))}</small></span>`).join('')}</div>` : ''}
      </section>
      <section class="sk-sec"><div class="sk-sec-h"><h3>WorkBuddy 自建技能（只读）</h3><span class="muted">只读取 SKILL.md 元信息，不修改、不复制、不执行</span></div>
        ${wbHtml(data.workbuddy || {})}</section>
      <div class="sk-tip">试跑是只读 / 低风险自检：模型类技能测连通性与配置；OCR 用一张现场生成的测试图识别；备份类技能校验最近一个备份版本；任务 / 定时类技能只读统计；「提取问答」检查插件文件与 Electron 运行时、可归档知识库（「打开插件」会另起一个插件窗口）。</div>
    </div>`;
    bind();
    const qi = $('#skWbQ', box);
    if (qi) {
      let tmr = null;
      qi.oninput = () => { wbQ = qi.value.trim().toLowerCase(); clearTimeout(tmr); tmr = setTimeout(() => { const sec = box.querySelectorAll('.sk-sec')[2]; if (sec) sec.innerHTML = `<div class="sk-sec-h"><h3>WorkBuddy 自建技能（只读）</h3><span class="muted">只读取 SKILL.md 元信息，不修改、不复制、不执行</span></div>` + wbHtml(data.workbuddy || {}); bind(); const q2 = $('#skWbQ', box); if (q2) { q2.focus(); q2.setSelectionRange(q2.value.length, q2.value.length); } }, 180); };
    }
  }

  function bind() {
    const box = document.getElementById('skillsWrap'); if (!box) return;
    const rb = $('#skRefresh', box); if (rb) rb.onclick = () => open();
    const lb = $('#skLearnBtn', box);
    if (lb) lb.onclick = () => once(lb, async () => {
      const src = ($('#skLearnSrc').value || '').trim();
      const name = ($('#skLearnName').value || '').trim();
      if (!src) { toast('请填写本地目录路径或网页链接'); return; }
      try {
        const r = await api('/skills/learn', { method: 'POST', body: JSON.stringify({ source: src, name: name || undefined }), timeout: 30000 });
        toast(`已生成技能草稿「${r.draft.name}」：请点「试跑一次」，通过后再登记`);
        await open();
      } catch (e) { toast(e.message); }
    });
    box.querySelectorAll('[data-sk-trial]').forEach(b => b.onclick = () => once(b, async () => {
      const old = b.textContent; b.textContent = '试跑中…';
      try {
        const r = await api('/skills/' + encodeURIComponent(b.dataset.skTrial) + '/trial', { method: 'POST', body: '{}', timeout: 60000 });
        toast((r.trial.ok ? '试跑通过：' : '试跑未通过：') + r.trial.message);
        await open();
      } catch (e) { toast(e.message); b.textContent = old; b.disabled = false; }
    }));
    box.querySelectorAll('[data-sk-toggle]').forEach(b => b.onclick = () => once(b, async () => {
      const to = b.dataset.to === '1';
      try { await api('/skills/' + encodeURIComponent(b.dataset.skToggle), { method: 'PATCH', body: JSON.stringify({ enabled: to }) }); toast(to ? '已启用' : '已停用'); await open(); }
      catch (e) { toast(e.message); b.disabled = false; }
    }));
    box.querySelectorAll('[data-sk-launch]').forEach(b => b.onclick = () => once(b, async () => {
      try {
        const r = await api('/skills/' + encodeURIComponent(b.dataset.skLaunch) + '/launch', { method: 'POST', body: '{}', timeout: 20000 });
        toast(r.message || '已打开插件窗口');
      } catch (e) { toast('打开插件失败：' + e.message); }
    }));
    box.querySelectorAll('[data-sk-cfg]').forEach(b => b.onclick = () => openSettingsModal());
    box.querySelectorAll('[data-sk-dtrial]').forEach(b => b.onclick = () => once(b, async () => {
      b.textContent = '试跑中…';
      try {
        const r = await api('/skills/drafts/' + encodeURIComponent(b.dataset.skDtrial) + '/trial', { method: 'POST', body: '{}' });
        toast((r.draft.trial_ok ? '草稿试跑通过：' : '草稿试跑未通过：') + (r.draft.trial.message || ''));
        await open();
      } catch (e) { toast(e.message); b.disabled = false; b.textContent = '试跑一次'; }
    }));
    box.querySelectorAll('[data-sk-dapprove]').forEach(b => b.onclick = () => once(b, async () => {
      try {
        const r = await api('/skills/drafts/' + encodeURIComponent(b.dataset.skDapprove) + '/approve', { method: 'POST', body: '{}' });
        toast(`已登记为正式技能「${r.registered.name}」`);
        await open();
      } catch (e) { toast(e.message); b.disabled = false; }
    }));
    box.querySelectorAll('[data-sk-ddel]').forEach(b => b.onclick = () => confirmBox('删除技能草稿', '确认删除这份学习技能草稿？只删除库内的草稿文件，不影响来源目录或网页。', '确认删除', async () => {
      try { await api('/skills/drafts/' + encodeURIComponent(b.dataset.skDdel), { method: 'DELETE' }); toast('草稿已删除'); await open(); }
      catch (e) { toast(e.message); }
    }));
  }

  async function open() {
    const box = document.getElementById('skillsWrap');
    if (box && !data) box.innerHTML = '<div class="sk-empty">正在读取技能中心…</div>';
    try {
      data = await api('/skills');
      render();
    } catch (e) {
      if (box) box.innerHTML = `<div class="sk-empty">读取技能中心失败：${esc(e.message)}</div>`;
    }
  }

  window.GxSkills = { open };
})();
