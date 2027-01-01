/* Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
 * SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0 */
/* 归墟 v0.12.0 · 图表编辑器（.xlsx 原生 Excel 图表）
   · 左侧 SVG 实时预览（柱状图 / 条形图 / 折线图 / 面积图 / 饼图 / 环形图），右侧像填表格一样改类别与数值。
   · 保存时由后端 openpyxl（MIT）重建 .xlsx：可见工作表「图表」放数据表 + Excel 原生图表对象（Bar/Line/Area/Pie/Doughnut），
     隐藏工作表「归墟图表配置」记录类型 / 标题 / 图例开关；WPS 表格 / Microsoft Excel 打开即可看到图表并继续编辑。
   · 归墟模型：{ title, type, showLegend, categories: [...], series: [{ name, values: [...] }] } */
'use strict';
(function () {
  const OE = window.OfficeEditors = window.OfficeEditors || {};
  const TYPES = [['bar', '柱状图'], ['barH', '条形图'], ['line', '折线图'], ['area', '面积图'], ['pie', '饼图'], ['doughnut', '环形图']];
  const PIE = ['pie', 'doughnut'];
  const COLORS = ['#2E4642', '#B8863B', '#3B6FD8', '#C0392B', '#2F855A', '#7C5CBF', '#4F7CAC', '#A14B38'];
  const TYPE_HINT = {
    bar: '比较各类别数值大小', barH: '横向条形，类别多时更易读', line: '看数值随时间的变化趋势',
    area: '折线 + 面积，强调趋势与体量', pie: '看各部分占整体的比例（只用第 1 个系列）', doughnut: '环形占比图（只用第 1 个系列）'
  };
  const MAX_CATS = 60, MAX_SERIES = 8;
  const W = 640, H = 400;

  function num(v) { const n = Number(v); return isFinite(n) ? n : 0; }
  function esc0(s) { return esc(String(s == null ? '' : s)); }
  function short(s, n) { s = String(s == null ? '' : s); return s.length > n ? s.slice(0, n) + '…' : s; }
  function fmtTick(v) {
    const a = Math.abs(v);
    if (a >= 10000) return (v / 10000).toFixed(a >= 100000 ? 0 : 1).replace(/\.0$/, '') + '万';
    if (a >= 1) return String(Math.round(v * 100) / 100);
    return String(Math.round(v * 1000) / 1000);
  }
  function isPieType(t) { return PIE.indexOf(t) >= 0; }

  /* ---------------- SVG 实时预览 ---------------- */
  function niceStep(raw) {
    if (!(raw > 0)) return 1;
    const e = Math.pow(10, Math.floor(Math.log10(raw)));
    const f = raw / e;
    return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10) * e;
  }
  function arcPath(cx, cy, r0, r1, a0, a1) {
    const pt = (r, a) => (cx + r * Math.cos(a)).toFixed(1) + ' ' + (cy + r * Math.sin(a)).toFixed(1);
    const large = (a1 - a0) > Math.PI ? 1 : 0;
    if (r0 <= 0) return 'M' + cx + ' ' + cy + 'L' + pt(r1, a0) + 'A' + r1 + ' ' + r1 + ' 0 ' + large + ' 1 ' + pt(r1, a1) + 'Z';
    return 'M' + pt(r1, a0) + 'A' + r1 + ' ' + r1 + ' 0 ' + large + ' 1 ' + pt(r1, a1) + 'L' + pt(r0, a1) +
      'A' + r0 + ' ' + r0 + ' 0 ' + large + ' 0 ' + pt(r0, a0) + 'Z';
  }
  function legendSvg(items, y) {
    const items2 = items.slice(0, 12);
    const widths = items2.map(it => 16 + Math.min(9, String(it.name || '').length) * 6.6 + 14);
    let total = widths.reduce((a, b) => a + b, 0);
    if (total > W - 20) total = W - 20;
    let x = Math.max(10, (W - total) / 2);
    let out = '';
    items2.forEach((it, i) => {
      const w = widths[i] * (total / widths.reduce((a, b) => a + b, 0));
      out += `<rect x="${x.toFixed(1)}" y="${(y - 9).toFixed(1)}" width="10" height="10" rx="2.5" fill="${it.color}"></rect>` +
        `<text x="${(x + 14).toFixed(1)}" y="${(y - 0.5).toFixed(1)}" font-size="11.5" fill="#4B5563">${esc0(short(it.name, 9))}</text>`;
      x += Math.max(34, w + 6);
    });
    return out;
  }
  function chartSvg(m) {
    const type = TYPES.some(t => t[0] === m.type) ? m.type : 'bar';
    const cats = (m.categories || []).length ? m.categories : ['类别 1'];
    const allSeries = (m.series || []).length ? m.series : [{ name: '系列 1', values: [] }];
    const isPie = isPieType(type);
    const ss = isPie ? allSeries.slice(0, 1) : allSeries;
    const title = String(m.title || '').trim();
    const showLegend = m.showLegend !== false;
    const p = [];
    p.push(`<rect x="0" y="0" width="${W}" height="${H}" rx="10" fill="#FFFFFF"></rect>`);
    if (title) p.push(`<text x="${W / 2}" y="24" text-anchor="middle" font-size="15" font-weight="700" fill="#1F2933">${esc0(short(title, 34))}</text>`);
    const yT = title ? 40 : 18;
    const legH = showLegend ? 28 : 8;
    const yB = H - 28 - legH;
    const xL = 54, xR = W - 20;
    const plotW = xR - xL, plotH = yB - yT;

    if (isPie) {
      const vals = cats.map((_, i) => Math.max(0, num(ss[0].values[i])));
      const total = vals.reduce((a, b) => a + b, 0);
      const cx = (xL + xR) / 2, cy = (yT + yB) / 2 + 2;
      const r1 = Math.max(40, Math.min(plotW, plotH) / 2 - 14);
      const r0 = type === 'doughnut' ? r1 * 0.56 : 0;
      if (total <= 0) {
        p.push(`<circle cx="${cx}" cy="${cy}" r="${(r0 || 40)}" fill="none" stroke="#E5E7EB" stroke-width="18"></circle>`);
        p.push(`<text x="${cx}" y="${cy + 4}" text-anchor="middle" font-size="13" fill="#8A8981">暂无数据：请在右侧填写大于 0 的数值</text>`);
      } else {
        let a = -Math.PI / 2;
        vals.forEach((v, i) => {
          if (v <= 0) return;
          const frac = v / total;
          const a1 = a + frac * Math.PI * 2;
          const color = COLORS[i % COLORS.length];
          if (vals.filter(x => x > 0).length === 1) {
            p.push(r0 > 0 ? `<path d="${arcPath(cx, cy, r0, r1, 0, Math.PI * 2)}" fill="${color}" fill-rule="evenodd"></path>` : `<circle cx="${cx}" cy="${cy}" r="${r1}" fill="${color}"></circle>`);
          } else {
            p.push(`<path d="${arcPath(cx, cy, r0, r1, a, a1)}" fill="${color}" stroke="#FFFFFF" stroke-width="1.5"></path>`);
          }
          if (frac >= 0.055) {
            const am = (a + a1) / 2, rr = r0 > 0 ? (r0 + r1) / 2 : r1 * 0.64;
            p.push(`<text x="${(cx + rr * Math.cos(am)).toFixed(1)}" y="${(cy + rr * Math.sin(am) + 4).toFixed(1)}" text-anchor="middle" font-size="11" font-weight="700" fill="#FFFFFF">${Math.round(frac * 100)}%</text>`);
          }
          a = a1;
        });
      }
      if (showLegend) p.push(legendSvg(cats.map((c, i) => ({ name: c || ('类别 ' + (i + 1)), color: COLORS[i % COLORS.length] })), H - 14));
      return `<svg viewBox="0 0 ${W} ${H}" width="100%" height="100%" preserveAspectRatio="xMidYMid meet" role="img" aria-label="图表预览" xmlns="http://www.w3.org/2000/svg">${p.join('')}</svg>`;
    }

    /* 直角坐标类：bar / barH / line / area */
    const nC = cats.length, nS = ss.length;
    const grid = '#E7E9EC', axisC = '#C9CDD4', lab = '#6B7280';
    const rawVals = [];
    ss.forEach(s => cats.forEach((_, i) => rawVals.push(num(s.values[i]))));
    let vMax = Math.max(0, ...rawVals), vMin = Math.min(0, ...rawVals);
    if (vMax === vMin) vMax = vMin + 1;
    const step = niceStep((vMax - vMin) / 4);
    const axMin = Math.floor(vMin / step) * step, axMax = Math.ceil(vMax / step) * step;
    const span = (axMax - axMin) || 1;
    const ticks = [];
    for (let v = axMin; v <= axMax + step * 0.001; v += step) ticks.push(Math.round(v / step) * step);
    if (ticks.length < 2) ticks.push(axMax);
    const catSkip = Math.max(1, Math.ceil(nC / 14));
    const zeroIn = v => Math.max(0, Math.min(1, (v - axMin) / span));

    if (type === 'barH') {
      const vx = v => xL + zeroIn(v) * plotW;
      ticks.forEach(t => {
        const x = vx(t);
        p.push(`<line x1="${x.toFixed(1)}" y1="${yT}" x2="${x.toFixed(1)}" y2="${yB}" stroke="${t === 0 ? axisC : grid}" stroke-width="1"></line>`);
        p.push(`<text x="${x.toFixed(1)}" y="${yB + 16}" text-anchor="middle" font-size="11" fill="${lab}">${esc0(fmtTick(t))}</text>`);
      });
      const band = plotH / nC, inner = Math.min(band * 0.72, 26 * nS + 4), bh = Math.max(2, inner / nS);
      cats.forEach((c, i) => {
        const gy = yT + i * band + (band - inner) / 2;
        if (i % catSkip === 0) p.push(`<text x="${xL - 8}" y="${(yT + i * band + band / 2 + 4).toFixed(1)}" text-anchor="end" font-size="11.5" fill="#4B5563">${esc0(short(c, 8))}</text>`);
        ss.forEach((s, si) => {
          const v = num(s.values[i]); const x0 = vx(0), x1 = vx(v);
          p.push(`<rect x="${Math.min(x0, x1).toFixed(1)}" y="${(gy + si * bh).toFixed(1)}" width="${Math.max(0.6, Math.abs(x1 - x0)).toFixed(1)}" height="${(bh - 1.5).toFixed(1)}" rx="1.5" fill="${COLORS[si % COLORS.length]}"></rect>`);
        });
      });
    } else {
      const vy = v => yB - zeroIn(v) * plotH;
      ticks.forEach(t => {
        const y = vy(t);
        p.push(`<line x1="${xL}" y1="${y.toFixed(1)}" x2="${xR}" y2="${y.toFixed(1)}" stroke="${t === 0 ? axisC : grid}" stroke-width="1"></line>`);
        p.push(`<text x="${xL - 8}" y="${(y + 3.5).toFixed(1)}" text-anchor="end" font-size="11" fill="${lab}">${esc0(fmtTick(t))}</text>`);
      });
      const band = plotW / nC, cx = i => xL + (i + 0.5) * band;
      cats.forEach((c, i) => {
        if (i % catSkip === 0 || i === nC - 1) p.push(`<text x="${cx(i).toFixed(1)}" y="${yB + 17}" text-anchor="middle" font-size="11.5" fill="#4B5563">${esc0(short(c, 7))}</text>`);
      });
      if (type === 'bar') {
        const inner = Math.max(1, Math.min(band * 0.72, 42 * 1 + 30 * (nS - 1) + 4));
        const bw = Math.max(1.5, inner / nS);
        ss.forEach((s, si) => {
          cats.forEach((_, i) => {
            const v = num(s.values[i]); const y0 = vy(0), y1 = vy(v);
            const x = cx(i) - inner / 2 + si * bw;
            p.push(`<rect x="${x.toFixed(1)}" y="${Math.min(y0, y1).toFixed(1)}" width="${Math.max(0.8, bw - 1.5).toFixed(1)}" height="${Math.max(0.6, Math.abs(y0 - y1)).toFixed(1)}" rx="1.5" fill="${COLORS[si % COLORS.length]}"></rect>`);
          });
        });
      } else if (type === 'line') {
        ss.forEach((s, si) => {
          const color = COLORS[si % COLORS.length];
          const pts = cats.map((_, i) => cx(i).toFixed(1) + ',' + vy(num(s.values[i])).toFixed(1));
          p.push(`<polyline points="${pts.join(' ')}" fill="none" stroke="${color}" stroke-width="2.4" stroke-linejoin="round" stroke-linecap="round"></polyline>`);
          cats.forEach((_, i) => p.push(`<circle cx="${cx(i).toFixed(1)}" cy="${vy(num(s.values[i])).toFixed(1)}" r="3" fill="#FFFFFF" stroke="${color}" stroke-width="2"></circle>`));
        });
      } else if (type === 'area') {
        ss.forEach((s, si) => {
          const color = COLORS[si % COLORS.length];
          const base = vy(0);
          const top = cats.map((_, i) => cx(i).toFixed(1) + ',' + vy(num(s.values[i])).toFixed(1));
          p.push(`<polygon points="${cx(0).toFixed(1)},${base.toFixed(1)} ${top.join(' ')} ${cx(nC - 1).toFixed(1)},${base.toFixed(1)}" fill="${color}" fill-opacity="0.2" stroke="none"></polygon>`);
          p.push(`<polyline points="${top.join(' ')}" fill="none" stroke="${color}" stroke-width="2.2" stroke-linejoin="round"></polyline>`);
        });
      }
    }
    if (showLegend) p.push(legendSvg(ss.map((s, i) => ({ name: s.name || ('系列 ' + (i + 1)), color: COLORS[i % COLORS.length] })), H - 14));
    return `<svg viewBox="0 0 ${W} ${H}" width="100%" height="100%" preserveAspectRatio="xMidYMid meet" role="img" aria-label="图表预览" xmlns="http://www.w3.org/2000/svg">${p.join('')}</svg>`;
  }

  /* ---------------- 模型规范化 ---------------- */
  function normModel(m) {
    const s = m && typeof m === 'object' ? m : {};
    const type = TYPES.some(t => t[0] === s.type) ? s.type : 'bar';
    let cats = Array.isArray(s.categories) && s.categories.length ? s.categories.map(c => String(c == null ? '' : c)) : ['1月', '2月', '3月'];
    cats = cats.slice(0, MAX_CATS);
    let rawSeries = Array.isArray(s.series) ? s.series.filter(x => x && typeof x === 'object') : [];
    rawSeries = rawSeries.slice(0, MAX_SERIES).map((x, i) => ({
      name: String(x.name == null ? ('系列 ' + (i + 1)) : x.name),
      values: cats.map((_, j) => (Array.isArray(x.values) && x.values[j] != null ? x.values[j] : 0))
    }));
    if (!rawSeries.length) rawSeries = [{ name: '系列 1', values: cats.map(() => 0) }];
    return { title: String(s.title == null ? '' : s.title), type, showLegend: s.showLegend !== false, categories: cats, series: rawSeries };
  }

  OE.chart = {
    mount: function (root, ctx) {
      const ro = !!ctx.readonly, O = ctx.O;
      let model = normModel(ctx.model);
      root.innerHTML = `<div class="oe-chart${ro ? ' is-ro' : ''}">
        <div class="ch-tb" id="chTb">
          <span class="mm-lb">图表类型</span>
          <div class="ch-types" role="tablist" aria-label="图表类型">${TYPES.map(t => `<button type="button" class="ch-type" data-ct="${t[0]}" title="${esc0(TYPE_HINT[t[0]])}"${ro ? ' disabled' : ''}>${esc0(t[1])}</button>`).join('')}</div>
          <span class="tb-sep"></span>
          <label class="ch-fld">图表标题<input id="chTitle" type="text" maxlength="60" placeholder="如：2026 年 1 月销售趋势"${ro ? ' readonly' : ''} autocomplete="off"></label>
          <label class="ch-fld ch-lg"><input type="checkbox" id="chLegend"> 显示图例</label>
        </div>
        <div class="ch-body">
          <div class="ch-prev" id="chPrev"><div class="ch-svg" id="chSvg"></div><div class="ch-prev-tip" id="chPrevTip"></div></div>
          <div class="ch-data" id="chData">
            <div class="ch-data-head"><b>图表数据</b><span class="ch-data-sub">表头改系列名、第一列改类别、格子填数字 —— 左侧实时预览</span></div>
            <div class="ch-grid-wrap" id="chGridWrap"></div>
            <div class="ch-data-acts" id="chActs">
              <button class="btn btn-soft sm" type="button" data-ch="addCat"${ro ? ' disabled' : ''}>＋ 类别</button>
              <button class="btn btn-soft sm" type="button" data-ch="addSeries"${ro ? ' disabled' : ''}>＋ 系列</button>
              <span class="ch-data-tip" id="chActTip"></span>
            </div>
          </div>
        </div>
      </div>`;
      const titleInput = root.querySelector('#chTitle'), legendInput = root.querySelector('#chLegend');
      const gridWrap = root.querySelector('#chGridWrap');
      /* v0.13.0：嵌入正文工作台时 #chTb 会被搬进蓝工具栏（#bodyBar），类型按钮要从 chTb 里找 */
      const chTb = root.querySelector('#chTb');

      function visIdx() { return isPieType(model.type) ? [0] : model.series.map((_, i) => i); }
      function syncTop() {
        titleInput.value = model.title;
        legendInput.checked = !!model.showLegend;
        (chTb || root).querySelectorAll('[data-ct]').forEach(x => x.classList.toggle('on', x.dataset.ct === model.type));
      }
      function renderGrid() {
        const vis = visIdx(), pie = isPieType(model.type);
        let h = '<table class="ch-grid"><thead><tr><th class="ch-th-cat">类别</th>';
        vis.forEach(si => {
          h += `<th><div class="ch-shead"><input type="text" data-k="sname" data-c="${si}" value="${esc0(model.series[si].name)}" maxlength="40" placeholder="系列名"${ro ? ' readonly' : ''} aria-label="系列名称">` +
            ((!ro && !pie && model.series.length > 1) ? `<button type="button" class="ch-del" data-ch="delSeries" data-c="${si}" title="删除这个系列" aria-label="删除这个系列">×</button>` : '') + '</div></th>';
        });
        h += '</tr></thead><tbody>';
        model.categories.forEach((cat, ri) => {
          h += `<tr><td class="ch-td-cat"><div class="ch-cat"><input type="text" data-k="cat" data-r="${ri}" value="${esc0(cat)}" maxlength="40" placeholder="类别"${ro ? ' readonly' : ''} aria-label="类别">` +
            `<button type="button" class="ch-del" data-ch="delCat" data-r="${ri}" title="删除这一行" aria-label="删除这一行"${(ro || model.categories.length <= 1) ? ' disabled' : ''}>×</button></div></td>`;
          vis.forEach(si => {
            const v = model.series[si].values[ri];
            h += `<td><input type="text" inputmode="decimal" data-k="val" data-r="${ri}" data-c="${si}" value="${esc0(v == null ? '' : String(v))}"${ro ? ' readonly' : ''} aria-label="数值"></td>`;
          });
          h += '</tr>';
        });
        h += '</tbody></table>';
        gridWrap.innerHTML = h;
        const tip = root.querySelector('#chActTip');
        if (tip) tip.textContent = ro ? '只读：解锁后可修改数据' : (pie ? '饼图 / 环形图只用第 1 个系列；其余系列仍保留，切回柱状图 / 折线图会重新显示。' : `最多 ${MAX_SERIES} 个系列、${MAX_CATS} 个类别；保存时写入 Excel 表格并生成原生图表。`);
        const addS = root.querySelector('[data-ch="addSeries"]'); if (addS) addS.disabled = ro || pie || model.series.length >= MAX_SERIES;
        const addC = root.querySelector('[data-ch="addCat"]'); if (addC) addC.disabled = ro || model.categories.length >= MAX_CATS;
      }
      function renderPreview() {
        const box = root.querySelector('#chSvg'); if (box) box.innerHTML = chartSvg(model);
        const tip = root.querySelector('#chPrevTip');
        if (tip) tip.textContent = (TYPE_HINT[model.type] || '') + ' · ' + model.categories.length + ' 个类别 · ' + (isPieType(model.type) ? 1 : model.series.length) + ' 个系列';
      }

      titleInput.addEventListener('input', () => { if (ro) return; model.title = titleInput.value; renderPreview(); O.afterChange(); });
      legendInput.addEventListener('change', () => { if (ro) return; model.showLegend = !!legendInput.checked; renderPreview(); O.afterChange(); });
      root.querySelector('#chTb').addEventListener('click', e => {
        const b = e.target.closest('[data-ct]'); if (!b || ro || b.disabled) return;
        const t = b.dataset.ct; if (!TYPES.some(x => x[0] === t)) return;
        model.type = t; syncTop(); renderGrid(); renderPreview(); O.afterChange();
      });
      gridWrap.addEventListener('input', e => {
        if (ro) return;
        const t = e.target, k = t.dataset.k; if (!k) return;
        if (k === 'cat') { const r = Number(t.dataset.r); if (model.categories[r] != null) model.categories[r] = t.value; }
        else if (k === 'sname') { const c = Number(t.dataset.c); if (model.series[c]) model.series[c].name = t.value; }
        else if (k === 'val') { const r = Number(t.dataset.r), c = Number(t.dataset.c); if (model.series[c] && r < model.categories.length) model.series[c].values[r] = t.value; }
        renderPreview(); O.afterChange();
      });
      gridWrap.addEventListener('click', e => {
        const b = e.target.closest('[data-ch]'); if (!b || ro || b.disabled) return;
        if (b.dataset.ch === 'delSeries') {
          if (model.series.length <= 1) { toast('至少保留 1 个系列'); return; }
          model.series.splice(Number(b.dataset.c), 1); renderGrid(); renderPreview(); O.afterChange();
        } else if (b.dataset.ch === 'delCat') {
          if (model.categories.length <= 1) { toast('至少保留 1 个类别'); return; }
          const r = Number(b.dataset.r); model.categories.splice(r, 1); model.series.forEach(s => s.values.splice(r, 1));
          renderGrid(); renderPreview(); O.afterChange();
        }
      });
      root.querySelector('#chActs').addEventListener('click', e => {
        const b = e.target.closest('[data-ch]'); if (!b || ro || b.disabled) return;
        if (b.dataset.ch === 'addCat') {
          if (model.categories.length >= MAX_CATS) { toast('最多 ' + MAX_CATS + ' 个类别'); return; }
          model.categories.push('类别 ' + (model.categories.length + 1)); model.series.forEach(s => s.values.push(0));
        } else if (b.dataset.ch === 'addSeries') {
          if (isPieType(model.type)) { toast('饼图 / 环形图只使用第 1 个系列'); return; }
          if (model.series.length >= MAX_SERIES) { toast('最多 ' + MAX_SERIES + ' 个系列'); return; }
          model.series.push({ name: '系列 ' + (model.series.length + 1), values: model.categories.map(() => 0) });
        } else return;
        renderGrid(); renderPreview(); O.afterChange();
      });

      /* ---- 编辑器契约 ---- */
      function valOf(s, i) { const raw = s.values[i]; const v = (raw === '' || raw == null) ? 0 : Number(raw); return isFinite(v) ? v : 0; }
      function getModel() {
        const pie = isPieType(model.type);
        const ss = pie ? model.series.slice(0, 1) : model.series;
        return { title: String(model.title || '').trim() || '图表标题', type: model.type, showLegend: !!model.showLegend,
          categories: model.categories.map((c, i) => String(c == null ? '' : c).trim() || ('类别 ' + (i + 1))),
          series: ss.map((s, i) => ({ name: String(s.name == null ? '' : s.name).trim() || ('系列 ' + (i + 1)), values: model.categories.map((_, j) => valOf(s, j)) })) };
      }
      function setModel(m) { model = normModel(m); syncTop(); renderGrid(); renderPreview(); }
      function onEscape() {
        const a = document.activeElement;
        if (a && root.contains(a) && a.tagName === 'INPUT') { try { a.blur(); } catch (e) { /* ignore */ } return true; }
        return false;
      }
      syncTop(); renderGrid(); renderPreview();
      return { getModel, setModel, focus: function () { }, beforeSave: function () { }, onEscape, onKey: function () { return false; }, destroy: function () { } };
    }
  };
})();
