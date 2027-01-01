/* Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
 * SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0 */
/* 归墟 v0.19.0 · 画板编辑器（board = .drawio 画板：架构图 / 流程图 / 自由布局）
   依赖 office-core.js 的挂载约定：window.OfficeEditors.board = { mount(root, ctx) }；
   撤销 / 脏标记 / 提示通过 ctx.O（OfficeUI）的 snap / undo / redo / afterChange / setTitle 完成。
   原件由后端 office_board.py 写成标准 .drawio（draw.io / diagrams.net 可直接打开继续编辑）。 */
'use strict';
(function () {
  const OE = window.OfficeEditors = window.OfficeEditors || {};
  const SHAPES = [
    { k: 'rect', name: '矩形', tip: '处理 / 服务' },
    { k: 'roundRect', name: '圆角矩形', tip: '模块 / 组件' },
    { k: 'ellipse', name: '椭圆 / 终止', tip: '开始 / 结束' },
    { k: 'diamond', name: '菱形 / 判断', tip: '条件分支' },
    { k: 'parallelogram', name: '平行四边形', tip: '数据 / 输入输出' },
    { k: 'cylinder', name: '圆柱 / 数据库', tip: '数据库 / 存储' },
    { k: 'document', name: '文档', tip: '文档 / 报表' },
    { k: 'hexagon', name: '六边形', tip: '准备 / 中间件' },
    { k: 'note', name: '便签', tip: '自由布局 / 备注' },
    { k: 'text', name: '文本', tip: '标题 / 说明' },
    { k: 'group', name: '容器 / 分组', tip: '架构分层 / 系统边界' }
  ];
  const SHAPE_KEYS = SHAPES.map(function (s) { return s.k; });
  const SHAPE_NAME = {};
  SHAPES.forEach(function (s) { SHAPE_NAME[s.k] = s.name; });
  const MODE_NAME = { arch: '架构图', flow: '流程图', free: '自由布局' };
  const MODE_ORDER = {
    arch: ['group', 'roundRect', 'rect', 'cylinder', 'hexagon', 'document', 'parallelogram', 'ellipse', 'diamond', 'note', 'text'],
    flow: ['ellipse', 'rect', 'roundRect', 'diamond', 'parallelogram', 'document', 'cylinder', 'hexagon', 'note', 'text', 'group'],
    free: ['note', 'text', 'roundRect', 'rect', 'ellipse', 'group', 'diamond', 'parallelogram', 'cylinder', 'document', 'hexagon']
  };
  const PORTS = ['t', 'r', 'b', 'l'];
  const PORT_DIR = { t: [0, -1], r: [1, 0], b: [0, 1], l: [-1, 0] };
  const BASE_STYLE = { fill: '#EEF4F1', stroke: '#2E4642', strokeWidth: 1.5, dash: false, color: '#1F2933', fontSize: 14, bold: false, italic: false, align: 'center' };
  const KIND_STYLE = {
    rect: {},
    roundRect: { fill: '#E8F0EC' },
    ellipse: { fill: '#E3EDF9', stroke: '#3B6FD8' },
    diamond: { fill: '#FDF3DE', stroke: '#B8863B' },
    parallelogram: { fill: '#EAF6E3', stroke: '#2F855A' },
    cylinder: { fill: '#F1EBFB', stroke: '#5B4B8A' },
    document: { fill: '#FDECEC', stroke: '#C0392B' },
    hexagon: { fill: '#E8F2FC', stroke: '#3B6FD8' },
    note: { fill: '#FFF6DC', stroke: '#D9B45B' },
    text: { fill: '', stroke: '', fontSize: 16 },
    group: { fill: '#F7F6F1', stroke: '#B9B4A6', strokeWidth: 1.2, dash: true, color: '#4B5563', bold: true, align: 'left' }
  };
  const KIND_SIZE = {
    rect: [140, 64], roundRect: [140, 60], ellipse: [132, 52], diamond: [150, 88], parallelogram: [150, 60],
    cylinder: [120, 84], document: [130, 70], hexagon: [140, 62], note: [156, 112], text: [180, 40], group: [480, 320]
  };
  const KIND_TEXT = {
    rect: '处理 / 服务', roundRect: '模块', ellipse: '开始 / 结束', diamond: '判断？', parallelogram: '数据',
    cylinder: '数据库', document: '文档', hexagon: '准备', note: '便签', text: '双击输入文字', group: '容器 / 分组'
  };
  const FILL_SWATCH = ['#EEF4F1', '#E8F0EC', '#E3EDF9', '#FDF3DE', '#EAF6E3', '#F1EBFB', '#FDECEC', '#FFF6DC', '#F3F1EA'];
  const LINE_SWATCH = ['#2E4642', '#3B6FD8', '#B8863B', '#C0392B', '#2F855A', '#5B4B8A', '#6B7280', '#1F2933'];
  const TEXT_SWATCH = ['#1F2933', '#3B6FD8', '#2E4642', '#B8863B', '#C0392B', '#2F855A', '#6B7280', '#FFFFFF'];
  const FS_LIST = [10, 12, 14, 16, 18, 20, 24, 28, 32, 40];
  const BW_LIST = [1, 1.5, 2, 3, 4];

  function nid(p) { return (p || 'x') + '_' + Math.random().toString(36).slice(2, 10); }
  function clone(o) { return JSON.parse(JSON.stringify(o)); }
  function isObj(x) { return !!x && typeof x === 'object'; }
  function r1(v) { return Math.round((+v || 0) * 10) / 10; }
  function clamp(v, lo, hi) { v = +v; if (!isFinite(v)) v = lo; return Math.max(lo, Math.min(hi, v)); }
  function num(v, d) { const n = +v; return isFinite(n) ? n : d; }
  function normHex(v, fb) {
    const s = String(v == null ? '' : v).trim();
    if (/^#[0-9a-fA-F]{3}$/.test(s)) return ('#' + s[1] + s[1] + s[2] + s[2] + s[3] + s[3]).toUpperCase();
    return /^#[0-9a-fA-F]{6}$/.test(s) ? s.toUpperCase() : fb;
  }
  function escA(s) { return String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'); }
  function snapV(v, grid) { return grid ? Math.round(v / 20) * 20 : v; }
  function mkStyle(kind, extra) { return Object.assign({}, BASE_STYLE, KIND_STYLE[kind] || {}, extra || {}); }
  function f1(v) { v = r1(v); return String(v); }
  function short(t, n) { t = String(t == null ? '' : t).replace(/\s+/g, ' ').trim(); return t.length > n ? t.slice(0, n) + '…' : t; }

  /* 字符宽度 / 自动换行（与 office-canvas 同一套估算：中日韩全角，拉丁按比例） */
  function charW(ch, fs) {
    const c = ch.charCodeAt(0);
    if (c > 0x2e7f) return fs;
    if (ch === ' ') return fs * 0.3;
    if ('iljtfI'.indexOf(ch) >= 0) return fs * 0.34;
    if ('mwMW'.indexOf(ch) >= 0) return fs * 0.82;
    if (c >= 65 && c <= 90) return fs * 0.68;
    return fs * 0.56;
  }
  function wrapLines(text, fs, maxW) {
    const out = [];
    String(text == null ? '' : text).split('\n').forEach(function (p) {
      if (!p) { out.push(''); return; }
      if (!(maxW > 0)) { out.push(p); return; }
      let cur = '', curW = 0;
      for (let i = 0; i < p.length; i++) {
        const ch = p[i], cw = charW(ch, fs);
        if (cur && curW + cw > maxW) { out.push(cur); cur = ''; curW = 0; }
        cur += ch; curW += cw;
      }
      if (cur) out.push(cur);
    });
    if (!out.length) out.push('');
    return out;
  }

  /* 形状绘制：局部坐标 0..w / 0..h，返回一段 SVG（不含 text） */
  function shapeMarkup(kind, w, h, st) {
    const fill = st.fill ? escA(st.fill) : 'none';
    const stroke = st.stroke ? escA(st.stroke) : 'none';
    const sw = clamp(num(st.strokeWidth, 1.5), 0.5, 12);
    const dash = st.dash ? ' stroke-dasharray="' + (sw * 3.2).toFixed(1) + ' ' + (sw * 2.4).toFixed(1) + '"' : '';
    const a = ' fill="' + fill + '" stroke="' + stroke + '" stroke-width="' + sw + '"' + dash + ' stroke-linejoin="round"';
    const hit = '<rect class="bd-hit" x="0" y="0" width="' + w + '" height="' + h + '" fill="none" stroke="none"/>';
    let body = '';
    if (kind === 'rect') body = '<rect x="0" y="0" width="' + w + '" height="' + h + '" rx="2"' + a + '/>';
    else if (kind === 'roundRect') { const rx = Math.min(14, w / 4, h / 2); body = '<rect x="0" y="0" width="' + w + '" height="' + h + '" rx="' + rx + '"' + a + '/>'; }
    else if (kind === 'ellipse') body = '<ellipse cx="' + w / 2 + '" cy="' + h / 2 + '" rx="' + w / 2 + '" ry="' + h / 2 + '"' + a + '/>';
    else if (kind === 'diamond') body = '<polygon points="' + (w / 2) + ',0 ' + w + ',' + (h / 2) + ' ' + (w / 2) + ',' + h + ' 0,' + (h / 2) + '"' + a + '/>';
    else if (kind === 'parallelogram') {
      const off = clamp(Math.min(w * 0.18, 22), 8, 24);
      body = '<polygon points="' + off + ',0 ' + w + ',0 ' + (w - off) + ',' + h + ' 0,' + h + '"' + a + '/>';
    } else if (kind === 'cylinder') {
      const ry = Math.min(h * 0.16, 14), rx = w / 2;
      body = '<path d="M0,' + ry + ' L0,' + (h - ry) + ' A' + rx + ' ' + ry + ' 0 0 0 ' + w + ' ' + (h - ry) + ' L' + w + ',' + ry + '"' + a + '/>' +
        '<ellipse cx="' + rx + '" cy="' + ry + '" rx="' + rx + '" ry="' + ry + '"' + a + '/>';
    } else if (kind === 'document') {
      const wave = clamp(h * 0.14, 6, 12);
      body = '<path d="M0,0 H' + w + ' V' + (h - wave) + ' C' + (w * 0.76) + ',' + (h + wave * 0.85) + ' ' + (w * 0.34) + ',' + (h - wave * 1.3) + ' 0,' + (h - wave * 0.45) + ' Z"' + a + '/>';
    } else if (kind === 'hexagon') {
      const off = clamp(Math.min(w * 0.2, 20), 8, 24);
      body = '<polygon points="' + off + ',0 ' + (w - off) + ',0 ' + w + ',' + (h / 2) + ' ' + (w - off) + ',' + h + ' ' + off + ',' + h + ' 0,' + (h / 2) + '"' + a + '/>';
    } else if (kind === 'note') {
      const off = Math.min(18, w * 0.24, h * 0.24);
      body = '<path d="M0,0 H' + (w - off) + ' L' + w + ',' + off + ' V' + h + ' H0 Z"' + a + '/>' +
        '<path d="M' + (w - off) + ',0 V' + off + ' H' + w + '" fill="none" stroke="' + stroke + '" stroke-width="' + sw + '" stroke-linejoin="round"/>';
    } else if (kind === 'text') {
      body = '<rect x="0" y="0" width="' + w + '" height="' + h + '" rx="2" fill="none" stroke="' + stroke + '" stroke-width="' + sw + '"' + dash + '/>';
    } else if (kind === 'group') {
      body = '<rect x="0" y="0" width="' + w + '" height="' + h + '" rx="10"' + a + '/>' +
        '<line x1="0" y1="32" x2="' + w + '" y2="32" stroke="' + stroke + '" stroke-width="' + Math.max(0.8, sw * 0.55) + '" stroke-opacity="0.5"/>';
    } else body = '<rect x="0" y="0" width="' + w + '" height="' + h + '" rx="2"' + a + '/>';
    return hit + body;
  }

  function shapePreview(kind) {
    const st = { fill: '#EEF4F1', stroke: '#5B6B66', strokeWidth: 1.4, dash: false };
    return '<svg viewBox="0 0 64 36" aria-hidden="true"><g transform="translate(6 4)">' + shapeMarkup(kind, 52, 28, st) + '</g></svg>';
  }

  /* 文本区域：按形状留出内边距，避免菱形 / 椭圆里的文字压到边上 */
  function textBox(n) {
    const w = n.w, h = n.h, k = n.kind;
    if (k === 'group') return { x: 10, y: 4, w: Math.max(20, w - 20), h: 28 };
    if (k === 'text') return { x: 2, y: 2, w: Math.max(10, w - 4), h: Math.max(10, h - 4) };
    if (k === 'ellipse') return { x: w * 0.14, y: h * 0.12, w: w * 0.72, h: h * 0.76 };
    if (k === 'diamond') return { x: w * 0.22, y: h * 0.2, w: w * 0.56, h: h * 0.6 };
    if (k === 'parallelogram') return { x: w * 0.17, y: 5, w: w * 0.66, h: Math.max(8, h - 10) };
    if (k === 'cylinder') return { x: w * 0.1, y: h * 0.2, w: w * 0.8, h: h * 0.62 };
    if (k === 'hexagon') return { x: w * 0.16, y: 5, w: w * 0.68, h: Math.max(8, h - 10) };
    if (k === 'document') return { x: w * 0.08, y: h * 0.08, w: w * 0.84, h: h * 0.72 };
    if (k === 'note') return { x: w * 0.1, y: h * 0.09, w: w * 0.74, h: h * 0.82 };
    return { x: 8, y: 5, w: Math.max(10, w - 16), h: Math.max(8, h - 10) };
  }

  function nodeTextMarkup(n) {
    const st = n.style || BASE_STYLE;
    const txt = String(n.text == null ? '' : n.text);
    if (!txt) return '';
    const tb = textBox(n);
    const fs = clamp(num(st.fontSize, 14), 8, 48);
    const lines = wrapLines(txt, fs, tb.w);
    const lh = fs * 1.32;
    const total = lines.length * lh;
    const top = tb.y + Math.max(0, (tb.h - total) / 2);
    const align = n.kind === 'group' ? 'left' : (st.align === 'left' ? 'left' : (st.align === 'right' ? 'right' : 'center'));
    const anchor = align === 'left' ? 'start' : (align === 'right' ? 'end' : 'middle');
    const tx = align === 'left' ? tb.x : (align === 'right' ? tb.x + tb.w : tb.x + tb.w / 2);
    let s = '<text x="' + f1(tx) + '" y="' + f1(top + lh / 2) + '" font-size="' + fs + '" fill="' + escA(st.color || '#1F2933') + '" text-anchor="' + anchor + '" dominant-baseline="central"' +
      (st.bold ? ' font-weight="700"' : '') + (st.italic ? ' font-style="italic"' : '') + '>';
    lines.forEach(function (ln, i) {
      s += '<tspan x="' + f1(tx) + '" y="' + f1(top + lh * i + lh / 2) + '">' + (escA(ln) || ' ') + '</tspan>';
    });
    return s + '</text>';
  }

  function portLocal(n, port) {
    if (port === 't') return [n.w / 2, 0];
    if (port === 'r') return [n.w, n.h / 2];
    if (port === 'b') return [n.w / 2, n.h];
    return [0, n.h / 2];
  }
  function nodeCenter(n) { return [n.x + n.w / 2, n.y + n.h / 2]; }
  function autoPort(a, b) {
    const dx = b[0] - a[0], dy = b[1] - a[1];
    if (Math.abs(dx) >= Math.abs(dy)) return dx >= 0 ? 'r' : 'l';
    return dy >= 0 ? 'b' : 't';
  }
  function freeDir(p, other) {
    const dx = other[0] - p[0], dy = other[1] - p[1];
    if (Math.abs(dx) >= Math.abs(dy)) return [dx >= 0 ? 1 : -1, 0];
    return [0, dy >= 0 ? 1 : -1];
  }
  /* 连线端点：节点（自动 / 指定端口）或画布上的自由点 → { p: [x,y], dir: 出射方向, port } */
  function epInfo(ep, map, other) {
    if (ep && ep.node && map[ep.node]) {
      const n = map[ep.node];
      const otherC = (other && other.node && map[other.node]) ? nodeCenter(map[other.node])
        : (other && isFinite(num(other.x, NaN)) ? [num(other.x, 0), num(other.y, 0)] : nodeCenter(n));
      let port = PORTS.indexOf(ep.port) >= 0 ? ep.port : '';
      if (!port) port = autoPort(nodeCenter(n), otherC);
      const lp = portLocal(n, port);
      return { p: [n.x + lp[0], n.y + lp[1]], dir: PORT_DIR[port], port: port, box: [n.x, n.y, n.w, n.h] };
    }
    if (ep && isFinite(num(ep.x, NaN)) && isFinite(num(ep.y, NaN))) {
      const p = [num(ep.x, 0), num(ep.y, 0)];
      const otherC = (other && other.node && map[other.node]) ? nodeCenter(map[other.node])
        : (other && isFinite(num(other.x, NaN)) ? [num(other.x, 0), num(other.y, 0)] : [p[0] + 100, p[1]]);
      return { p: p, dir: freeDir(p, otherC), port: '', box: null };
    }
    return null;
  }

  function dedupe(pts) {
    const out = [];
    pts.forEach(function (p) {
      if (!p) return;
      const q = out[out.length - 1];
      if (!q || Math.abs(q[0] - p[0]) > 0.3 || Math.abs(q[1] - p[1]) > 0.3) out.push([p[0], p[1]]);
    });
    if (out.length > 1 && Math.abs(out[0][0] - out[out.length - 1][0]) < 0.3 && Math.abs(out[0][1] - out[out.length - 1][1]) < 0.3) out.pop();
    return out;
  }

  function orthoJoin(raw) {
    const out = [raw[0]];
    let horiz = true;
    for (let i = 1; i < raw.length; i++) {
      const p = out[out.length - 1], q = raw[i];
      const dx = Math.abs(p[0] - q[0]), dy = Math.abs(p[1] - q[1]);
      if (dx < 0.3 || dy < 0.3) {
        if (dx >= 0.3) horiz = true; else if (dy >= 0.3) horiz = false;
        out.push(q); continue;
      }
      out.push(horiz ? [q[0], p[1]] : [p[0], q[1]]);
      out.push(q);
      horiz = !horiz;
    }
    return dedupe(out);
  }

  /* 无折点正交路由：沿出射方向绕开两端节点，避免连线 180° 折返穿过自身或反向重叠 */
  function orthoBounds(a, b, a1, b1) {
    const r = { x0: Infinity, x1: -Infinity, y0: Infinity, y1: -Infinity };
    [a.box, b.box].forEach(function (k) {
      if (!k) return;
      r.x0 = Math.min(r.x0, k[0]); r.y0 = Math.min(r.y0, k[1]);
      r.x1 = Math.max(r.x1, k[0] + k[2]); r.y1 = Math.max(r.y1, k[1] + k[3]);
    });
    [a.p, a1, b1, b.p].forEach(function (p) {
      r.x0 = Math.min(r.x0, p[0]); r.x1 = Math.max(r.x1, p[0]);
      r.y0 = Math.min(r.y0, p[1]); r.y1 = Math.max(r.y1, p[1]);
    });
    return r;
  }
  function outerCoord(lo, hi, dir) { return dir > 0 ? hi + 24 : lo - 24; }
  function orthoRoute(a, b, a1, b1) {
    const z = orthoBounds(a, b, a1, b1);
    const h0 = a.dir[1] === 0, h1 = b.dir[1] === 0;
    const set = function (p, axis, v) { const q = p.slice(); q[axis] = v; return q; };
    if (h0 !== h1) {
      if (h0) {
        const directOk = (b1[1] - a1[1]) * b.dir[1] < -0.5;
        if (directOk) return [a.p, a1, [b1[0], a1[1]], b1, b.p];
        const laneA = outerCoord(z.x0, z.x1, a.dir[0]);
        const laneB = outerCoord(z.y0, z.y1, b.dir[1]);
        return [a.p, a1, [laneA, a1[1]], [laneA, laneB], [b1[0], laneB], b1, b.p];
      }
      const directOk = (b1[0] - a1[0]) * b.dir[0] < -0.5;
      if (directOk) return [a.p, a1, [a1[0], b1[1]], b1, b.p];
      const laneA = outerCoord(z.y0, z.y1, a.dir[1]);
      const laneB = outerCoord(z.x0, z.x1, b.dir[0]);
      return [a.p, a1, [a1[0], laneA], [laneB, laneA], [laneB, b1[1]], b1, b.p];
    }
    const vert = !h0;
    const ai = vert ? 1 : 0, pi = vert ? 0 : 1;
    const lo = vert ? z.y0 : z.x0, hi = vert ? z.y1 : z.x1;
    const phi = vert ? z.x1 : z.y1;
    const da = a.dir[ai], db = b.dir[ai];
    const aligned = Math.abs(a1[pi] - b1[pi]) < 0.5;
    const ahead = (b1[ai] - a1[ai]) * da > 0.5;
    if (da === -db) {
      if (ahead) {
        if (aligned) return [a.p, a1, b1, b.p];
        const mid = (a1[ai] + b1[ai]) / 2;
        return [a.p, a1, set(a1, ai, mid), set(b1, ai, mid), b1, b.p];
      }
      const laneA = outerCoord(lo, hi, da), laneB = outerCoord(lo, hi, db), side = phi + 28;
      const p1 = set(a1, ai, laneA), p2 = p1.slice(); p2[pi] = side;
      const p3 = set(b1, ai, laneB), p4 = p3.slice(); p4[pi] = side;
      return [a.p, a1, p1, p2, p4, p3, b1, b.p];
    }
    const lane = (b1[pi] >= a1[pi] ? phi : (vert ? z.x0 : z.y0)) + (b1[pi] >= a1[pi] ? 28 : -28);
    const p1 = a1.slice(); p1[pi] = lane;
    const p2 = b1.slice(); p2[pi] = lane;
    return [a.p, a1, p1, p2, b1, b.p];
  }

  /* 连线的几何与路径：直线 / 折线（正交 + 折点）/ 曲线；label 为标签中心 */
  function edgeGeom(e, map) {
    const a = epInfo(e.from, map, e.to), b = epInfo(e.to, map, e.from);
    if (!a || !b) return null;
    const wps = Array.isArray(e.waypoints) ? e.waypoints.filter(function (p) {
      return Array.isArray(p) && p.length >= 2 && isFinite(p[0]) && isFinite(p[1]);
    }) : [];
    const curve = e.curve === 'straight' ? 'straight' : (e.curve === 'curved' ? 'curved' : 'orthogonal');
    if (curve === 'straight') {
      return { pts: [a.p, b.p], d: 'M' + f1(a.p[0]) + ',' + f1(a.p[1]) + ' L' + f1(b.p[0]) + ',' + f1(b.p[1]),
        label: [(a.p[0] + b.p[0]) / 2, (a.p[1] + b.p[1]) / 2], sFrom: b.p, eFrom: a.p };
    }
    if (curve === 'curved') {
      const dist = Math.hypot(b.p[0] - a.p[0], b.p[1] - a.p[1]) || 1;
      const off = Math.max(28, Math.min(140, dist * 0.42));
      const c1 = [a.p[0] + a.dir[0] * off, a.p[1] + a.dir[1] * off];
      const c2 = [b.p[0] + b.dir[0] * off, b.p[1] + b.dir[1] * off];
      const d = 'M' + f1(a.p[0]) + ',' + f1(a.p[1]) + ' C' + f1(c1[0]) + ',' + f1(c1[1]) + ' ' + f1(c2[0]) + ',' + f1(c2[1]) + ' ' + f1(b.p[0]) + ',' + f1(b.p[1]);
      return { pts: [a.p, b.p], d: d, label: [(a.p[0] + 3 * c1[0] + 3 * c2[0] + b.p[0]) / 8, (a.p[1] + 3 * c1[1] + 3 * c2[1] + b.p[1]) / 8], sFrom: c1, eFrom: c2 };
    }
    const stub = 18;
    const a1 = [a.p[0] + a.dir[0] * stub, a.p[1] + a.dir[1] * stub];
    const b1 = [b.p[0] + b.dir[0] * stub, b.p[1] + b.dir[1] * stub];
    let pts;
    if (wps.length) {
      pts = dedupe(orthoJoin([a.p, a1].concat(wps, [b1, b.p])));
    } else {
      pts = dedupe(orthoRoute(a, b, a1, b1));
    }
    let total = 0;
    for (let i = 1; i < pts.length; i++) total += Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]);
    let acc = total / 2, lp = pts[0];
    for (let i = 1; i < pts.length; i++) {
      const seg = Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]);
      if (acc <= seg || i === pts.length - 1) {
        const t = seg ? Math.min(1, acc / seg) : 0;
        lp = [pts[i - 1][0] + (pts[i][0] - pts[i - 1][0]) * t, pts[i - 1][1] + (pts[i][1] - pts[i - 1][1]) * t];
        break;
      }
      acc -= seg;
    }
    return { pts: pts, d: 'M' + pts.map(function (p) { return f1(p[0]) + ',' + f1(p[1]); }).join(' L'),
      label: lp, sFrom: pts[1] || b.p, eFrom: pts[pts.length - 2] || a.p };
  }

  function arrowPath(tip, from, color, size) {
    const dx = tip[0] - from[0], dy = tip[1] - from[1];
    const L = Math.hypot(dx, dy);
    if (L < 0.5) return '';
    const ux = dx / L, uy = dy / L, s = size || 11, w = s * 0.42;
    const bx = tip[0] - ux * s, by = tip[1] - uy * s;
    const px = -uy, py = ux;
    return '<path d="M' + f1(tip[0]) + ',' + f1(tip[1]) + ' L' + f1(bx + px * w) + ',' + f1(by + py * w) + ' L' + f1(bx - px * w) + ',' + f1(by - py * w) + ' Z" fill="' + escA(color) + '" stroke="none"/>';
  }

  function edgeSvg(e, map, isSel) {
    const g = edgeGeom(e, map);
    if (!g) return '';
    const st = e.style || {};
    const col = normHex(st.stroke, '#2E4642');
    const sw = clamp(num(st.strokeWidth, 1.5), 0.5, 10);
    const dash = st.dash ? ' stroke-dasharray="' + (sw * 3.2).toFixed(1) + ' ' + (sw * 2.4).toFixed(1) + '"' : '';
    let s = '<g class="bd-egp' + (isSel ? ' sel' : '') + '">';
    if (isSel) s += '<path d="' + g.d + '" fill="none" stroke="#3B6FD8" stroke-opacity="0.26" stroke-width="' + (sw + 6) + '" stroke-linecap="round" stroke-linejoin="round" pointer-events="none"/>';
    s += '<path class="bd-edge-hit" d="' + g.d + '" data-e="' + escA(e.id) + '"/>';
    s += '<path class="bd-edge" d="' + g.d + '" data-e="' + escA(e.id) + '" fill="none" stroke="' + escA(col) + '" stroke-width="' + sw + '"' + dash + ' stroke-linecap="round" stroke-linejoin="round"/>';
    if (st.arrowEnd !== false) s += arrowPath(g.pts[g.pts.length - 1], g.eFrom, col, 11);
    if (st.arrowStart) s += arrowPath(g.pts[0], g.sFrom, col, 11);
    const txt = String(e.text == null ? '' : e.text);
    if (txt) {
      const lines = wrapLines(txt, 12, 170);
      let wmax = 0;
      lines.forEach(function (ln) { let w = 0; for (let i = 0; i < ln.length; i++) w += charW(ln[i], 12); wmax = Math.max(wmax, w); });
      const lw = Math.max(18, wmax + 12), lh = lines.length * 15.8 + 6;
      const lx = g.label[0] - lw / 2, ly = g.label[1] - lh / 2;
      let t = '';
      lines.forEach(function (ln, i) { t += '<tspan x="' + f1(g.label[0]) + '" y="' + f1(ly + 10.9 + i * 15.8) + '">' + (escA(ln) || ' ') + '</tspan>'; });
      s += '<g class="bd-eg' + (isSel ? ' sel' : '') + '" data-e="' + escA(e.id) + '"><rect x="' + f1(lx) + '" y="' + f1(ly) + '" width="' + f1(lw) + '" height="' + f1(lh) + '" rx="4"/>' +
        '<text x="' + f1(g.label[0]) + '" y="' + f1(ly + 10.9) + '" font-size="12" text-anchor="middle" dominant-baseline="central" fill="#1F2933">' + t + '</text></g>';
    }
    return s + '</g>';
  }

  /* ======================================================================
     三套模板：三层架构图 / 审批流程图 / 自由布局便签（坐标均为世界坐标）
     ====================================================================== */
  function tn(id, kind, text, x, y, w, h, st) {
    return { id: id, kind: kind, text: text, x: x, y: y, w: w, h: h, style: mkStyle(kind, st || {}) };
  }
  function te(id, a, ap, b, bp, text, st, curve) {
    return {
      id: id, from: { node: a, port: ap || '' }, to: { node: b, port: bp || '' }, text: text || '',
      curve: curve || 'orthogonal',
      style: Object.assign({ stroke: '#2E4642', strokeWidth: 1.5, dash: false, arrowStart: false, arrowEnd: true }, st || {}),
      waypoints: []
    };
  }
  function templates() {
    const arch = {
      name: '三层架构图', mode: 'arch', desc: '接入层 / 应用层 / 数据层 + 3 个容器 + 调用连线',
      nodes: [
        tn('n_t_ag1', 'group', '接入层', 80, 80, 980, 170, { fill: '#F7F6F1', stroke: '#B9B4A6', dash: true, bold: true, fontSize: 15, align: 'left', color: '#4B5563' }),
        tn('n_t_ag2', 'group', '应用层', 80, 290, 980, 210, { fill: '#F7F6F1', stroke: '#B9B4A6', dash: true, bold: true, fontSize: 15, align: 'left', color: '#4B5563' }),
        tn('n_t_ag3', 'group', '数据层', 80, 540, 980, 170, { fill: '#F7F6F1', stroke: '#B9B4A6', dash: true, bold: true, fontSize: 15, align: 'left', color: '#4B5563' }),
        tn('n_t_cdn', 'roundRect', 'CDN 内容分发', 130, 150, 160, 58, { fill: '#E3EDF9', stroke: '#3B6FD8' }),
        tn('n_t_lb', 'roundRect', '负载均衡 Nginx', 380, 150, 160, 58, { fill: '#E3EDF9', stroke: '#3B6FD8' }),
        tn('n_t_gw', 'roundRect', 'API 网关', 650, 150, 160, 58, { fill: '#E8F0EC', stroke: '#2E4642', bold: true }),
        tn('n_t_us', 'rect', '用户服务', 130, 372, 150, 60, {}),
        tn('n_t_os', 'rect', '订单服务', 380, 372, 150, 60, {}),
        tn('n_t_ps', 'rect', '支付服务', 630, 372, 150, 60, {}),
        tn('n_t_mq', 'hexagon', '消息队列 Kafka', 850, 372, 160, 60, { fill: '#E8F2FC', stroke: '#3B6FD8' }),
        tn('n_t_mysql', 'cylinder', 'MySQL 主库', 170, 596, 130, 80, {}),
        tn('n_t_redis', 'cylinder', 'Redis 缓存', 440, 596, 130, 80, {}),
        tn('n_t_oss', 'cylinder', '对象存储 OSS', 720, 596, 130, 80, {})
      ],
      edges: [
        te('e_t01', 'n_t_cdn', 'r', 'n_t_lb', 'l', ''),
        te('e_t02', 'n_t_lb', 'r', 'n_t_gw', 'l', ''),
        te('e_t03', 'n_t_gw', '', 'n_t_us', ''),
        te('e_t04', 'n_t_gw', '', 'n_t_os', ''),
        te('e_t05', 'n_t_gw', '', 'n_t_ps', ''),
        te('e_t06', 'n_t_us', 'r', 'n_t_os', 'l', ''),
        te('e_t07', 'n_t_os', 'r', 'n_t_ps', 'l', ''),
        te('e_t08', 'n_t_os', 'r', 'n_t_mq', 'l', '', { stroke: '#3B6FD8' }),
        te('e_t09', 'n_t_us', '', 'n_t_mysql', '', '读写'),
        te('e_t10', 'n_t_os', '', 'n_t_mysql', '', '读写'),
        te('e_t11', 'n_t_os', '', 'n_t_redis', '', '缓存', { stroke: '#C0392B' }),
        te('e_t12', 'n_t_ps', '', 'n_t_oss', '', '归档', { stroke: '#2F855A' })
      ]
    };
    const flow = {
      name: '审批流程图', mode: 'flow', desc: '开始 → 提交 → 菱形判断 → 是 / 否分支 → 结束',
      nodes: [
        tn('n_t_start', 'ellipse', '开始', 590, 60, 140, 48, { fill: '#EAF6E3', stroke: '#2F855A', bold: true }),
        tn('n_t_submit', 'rect', '提交报销申请', 575, 160, 170, 56, {}),
        tn('n_t_check', 'diamond', '主管审批通过？', 560, 270, 200, 104, { fontSize: 13 }),
        tn('n_t_pay', 'rect', '财务打款', 890, 294, 150, 56, { fill: '#EAF6E3', stroke: '#2F855A' }),
        tn('n_t_fix', 'rect', '修改申请单', 260, 294, 170, 56, {}),
        tn('n_t_end', 'ellipse', '归档结束', 900, 430, 140, 48, { fill: '#EAF6E3', stroke: '#2F855A', bold: true })
      ],
      edges: [
        te('e_t21', 'n_t_start', 'b', 'n_t_submit', 't', ''),
        te('e_t22', 'n_t_submit', 'b', 'n_t_check', 't', ''),
        te('e_t23', 'n_t_check', 'r', 'n_t_pay', 'l', '是', { stroke: '#2F855A' }),
        te('e_t24', 'n_t_check', 'l', 'n_t_fix', 'r', '否', { stroke: '#C0392B' }),
        te('e_t25', 'n_t_fix', 't', 'n_t_submit', 'l', '重新提交', { stroke: '#C0392B', dash: true }),
        te('e_t26', 'n_t_pay', 'b', 'n_t_end', 't', '')
      ]
    };
    const free = {
      name: '自由布局便签', mode: 'free', desc: '标题 + 3 张便签 + 卡片自由摆放，曲线连线跟着节点走',
      nodes: [
        tn('n_t_title', 'text', '头脑风暴 · 自由布局', 90, 56, 420, 46, { fill: '', stroke: '', color: '#1F2933', fontSize: 26, bold: true, align: 'left' }),
        tn('n_t_sub', 'text', '拖拽任意摆放 · 双击写字 · 从节点边缘圆点拖出连线', 90, 104, 520, 30, { fill: '', stroke: '', color: '#6B7280', fontSize: 13, align: 'left' }),
        tn('n_t_na', 'note', '用户痛点\n• 找资料慢\n• 格式乱', 100, 170, 190, 124, { fill: '#FFF6DC', stroke: '#D9B45B', align: 'left', fontSize: 13 }),
        tn('n_t_nb', 'note', '核心方案\n归墟本地知识库', 380, 200, 190, 124, { fill: '#E3EDF9', stroke: '#3B6FD8', align: 'left', fontSize: 13 }),
        tn('n_t_nc', 'note', '下一步\n• 画板验收\n• 补齐文档', 670, 160, 190, 124, { fill: '#EAF6E3', stroke: '#2F855A', align: 'left', fontSize: 13 }),
        tn('n_t_card', 'roundRect', '技术选型\nFastAPI + SQLite（本地零依赖）', 380, 390, 210, 64, { fill: '#E8F0EC', stroke: '#2E4642', fontSize: 13 })
      ],
      edges: [
        te('e_t31', 'n_t_na', '', 'n_t_nb', '', '', { stroke: '#B8863B' }, 'curved'),
        te('e_t32', 'n_t_nb', '', 'n_t_nc', '', '', { stroke: '#3B6FD8' }, 'curved'),
        te('e_t33', 'n_t_nb', '', 'n_t_card', '', '落地', { stroke: '#2E4642' }, 'curved')
      ]
    };
    return { arch: arch, flow: flow, free: free };
  }

  /* ======================================================================
     模型净化 / 导出工具（与后端 office_board.py 的白名单保持一致）
     ====================================================================== */
  const ALIGNS = ['left', 'center', 'right'];
  const CURVES = ['orthogonal', 'straight', 'curved'];
  const ID_NODE_RE = /^n_[A-Za-z0-9_:-]{1,56}$/;
  const ID_EDGE_RE = /^e_[A-Za-z0-9_:-]{1,56}$/;

  function normColor(v, fb) {
    if (v === undefined || v === null) return fb;
    const s = String(v).trim().toLowerCase();
    if (!s || s === 'none' || s === 'transparent') return '';
    return normHex(s, fb);
  }
  function cleanNodeStyle(kind, raw) {
    const def = Object.assign({}, BASE_STYLE, KIND_STYLE[kind] || {});
    const st = Object.assign({}, def, isObj(raw) ? raw : {});
    return {
      fill: normColor(st.fill, def.fill),
      stroke: normColor(st.stroke, def.stroke),
      strokeWidth: Math.round(clamp(num(st.strokeWidth, def.strokeWidth), 0.5, 12) * 100) / 100,
      dash: !!st.dash,
      color: normHex(st.color, def.color),
      fontSize: Math.round(clamp(num(st.fontSize, def.fontSize), 8, 48)),
      bold: !!st.bold,
      italic: !!st.italic,
      align: ALIGNS.indexOf(st.align) >= 0 ? st.align : def.align
    };
  }
  function cleanEdgeStyle(raw) {
    const d = { stroke: '#2E4642', strokeWidth: 1.5, dash: false, arrowStart: false, arrowEnd: true };
    const st = Object.assign({}, d, isObj(raw) ? raw : {});
    return {
      stroke: normHex(st.stroke, d.stroke),
      strokeWidth: Math.round(clamp(num(st.strokeWidth, 1.5), 0.5, 10) * 100) / 100,
      dash: !!st.dash,
      arrowStart: !!st.arrowStart,
      arrowEnd: st.arrowEnd !== false
    };
  }
  function normNode(raw, used) {
    if (!isObj(raw)) return null;
    const kind = SHAPE_KEYS.indexOf(raw.kind) >= 0 ? raw.kind : 'rect';
    const id = (typeof raw.id === 'string' && ID_NODE_RE.test(raw.id) && !used[raw.id]) ? raw.id : nid('n');
    used[id] = 1;
    const sz = KIND_SIZE[kind] || [140, 60];
    return {
      id: id, kind: kind,
      text: String(raw.text == null ? '' : raw.text).replace(/\r\n?/g, '\n').slice(0, 2000),
      x: r1(clamp(num(raw.x, 0), -4000, 4000)), y: r1(clamp(num(raw.y, 0), -4000, 4000)),
      w: r1(clamp(num(raw.w, sz[0]), 24, 2400)), h: r1(clamp(num(raw.h, sz[1]), 24, 1600)),
      style: cleanNodeStyle(kind, raw.style)
    };
  }
  function normEp(raw, nodes) {
    if (!isObj(raw)) return null;
    if (raw.node && nodes[raw.node]) return { node: raw.node, port: PORTS.indexOf(raw.port) >= 0 ? raw.port : '' };
    if (isFinite(num(raw.x, NaN)) && isFinite(num(raw.y, NaN))) {
      return { x: r1(clamp(num(raw.x, 0), -5000, 5000)), y: r1(clamp(num(raw.y, 0), -5000, 5000)) };
    }
    return null;
  }
  function normEdge(raw, nodes, used) {
    if (!isObj(raw)) return null;
    const from = normEp(raw.from, nodes), to = normEp(raw.to, nodes);
    if (!from || !to) return null;
    const id = (typeof raw.id === 'string' && ID_EDGE_RE.test(raw.id) && !used[raw.id]) ? raw.id : nid('e');
    used[id] = 1;
    const wps = [];
    (Array.isArray(raw.waypoints) ? raw.waypoints : []).forEach(function (p) {
      if (wps.length < 12 && Array.isArray(p) && p.length >= 2 && isFinite(num(p[0], NaN)) && isFinite(num(p[1], NaN))) {
        wps.push([r1(clamp(num(p[0], 0), -5000, 5000)), r1(clamp(num(p[1], 0), -5000, 5000))]);
      }
    });
    return {
      id: id, from: from, to: to,
      text: String(raw.text == null ? '' : raw.text).replace(/\r\n?/g, '\n').slice(0, 200),
      curve: CURVES.indexOf(raw.curve) >= 0 ? raw.curve : 'orthogonal',
      style: cleanEdgeStyle(raw.style), waypoints: wps
    };
  }
  function normModel(m) {
    m = isObj(m) ? m : {};
    const cv = isObj(m.canvas) ? m.canvas : {};
    const canvas = {
      w: r1(clamp(num(cv.w, 1280), 320, 6000)), h: r1(clamp(num(cv.h, 800), 240, 6000)),
      bg: normHex(cv.bg, '#FFFFFF') || '#FFFFFF', grid: cv.grid !== false
    };
    const usedN = {}, usedE = {}, nodes = [], nodesMap = {};
    (Array.isArray(m.nodes) ? m.nodes : []).slice(0, 300).forEach(function (raw) {
      const n = normNode(raw, usedN);
      if (n) { nodes.push(n); nodesMap[n.id] = n; }
    });
    const edges = [];
    (Array.isArray(m.edges) ? m.edges : []).slice(0, 600).forEach(function (raw) {
      const e = normEdge(raw, nodesMap, usedE);
      if (e) edges.push(e);
    });
    return {
      title: String(m.title == null ? '' : m.title).slice(0, 120),
      mode: MODE_NAME[m.mode] ? m.mode : 'free',
      canvas: canvas, nodes: nodes, edges: edges
    };
  }
  function mapOf(m) {
    const out = {};
    (m.nodes || []).forEach(function (n) { out[n.id] = n; });
    return out;
  }
  function boardBounds(m, pad) {
    let x1 = Infinity, y1 = Infinity, x2 = -Infinity, y2 = -Infinity;
    const add = function (x, y) {
      if (!isFinite(x) || !isFinite(y)) return;
      x1 = Math.min(x1, x); y1 = Math.min(y1, y); x2 = Math.max(x2, x); y2 = Math.max(y2, y);
    };
    (m.nodes || []).forEach(function (n) { add(n.x, n.y); add(n.x + n.w, n.y + n.h); });
    (m.edges || []).forEach(function (e) {
      [e.from, e.to].forEach(function (ep) { if (ep && ep.node == null) add(num(ep.x, NaN), num(ep.y, NaN)); });
      (e.waypoints || []).forEach(function (p) { add(num(p[0], NaN), num(p[1], NaN)); });
    });
    if (!isFinite(x1)) { x1 = 0; y1 = 0; x2 = num(m.canvas && m.canvas.w, 1280); y2 = num(m.canvas && m.canvas.h, 800); }
    const p = pad == null ? 40 : pad;
    return { x: r1(x1 - p), y: r1(y1 - p), w: r1((x2 - x1) + p * 2), h: r1((y2 - y1) + p * 2) };
  }
  /* 独立 SVG（导出 / 预览用）：内联少量 CSS（类样式在应用里由 office.css 提供） */
  function boardSvgText(m) {
    m = normModel(m);
    const b = boardBounds(m, 36);
    const map = mapOf(m);
    let inner = '<rect x="' + f1(b.x) + '" y="' + f1(b.y) + '" width="' + f1(b.w) + '" height="' + f1(b.h) + '" fill="' + escA(m.canvas.bg || '#FFFFFF') + '"/>';
    m.edges.forEach(function (e) { inner += edgeSvg(e, map, false); });
    m.nodes.forEach(function (n) {
      inner += '<g transform="translate(' + f1(n.x) + ' ' + f1(n.y) + ')">' + shapeMarkup(n.kind, n.w, n.h, n.style) + nodeTextMarkup(n) + '</g>';
    });
    const fam = 'Microsoft YaHei, PingFang SC, Noto Sans CJK SC, sans-serif';
    const css = '.bd-hit,.bd-edge-hit{display:none}' +
      '.bd-eg rect{fill:#FFFFFF;fill-opacity:.94;stroke:#E4E2DC;stroke-width:1}' +
      'text{font-family:' + fam + '}';
    return '<?xml version="1.0" encoding="UTF-8"?>\n' +
      '<svg xmlns="http://www.w3.org/2000/svg" width="' + f1(b.w) + '" height="' + f1(b.h) + '" viewBox="' + f1(b.x) + ' ' + f1(b.y) + ' ' + f1(b.w) + ' ' + f1(b.h) + '" font-family="' + fam + '">' +
      '<style>' + css + '</style>' + inner + '</svg>\n';
  }
  function boardSafeName(s, fb) {
    const t = String(s == null ? '' : s).replace(/[\\/:*?"<>|\r\n\t]+/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 60);
    return t || fb || '画板';
  }
  function boardDownload(name, blob) {
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url; a.download = name; a.style.display = 'none';
    document.body.appendChild(a); a.click(); document.body.removeChild(a);
    setTimeout(function () { try { URL.revokeObjectURL(url); } catch (e) { /* ignore */ } }, 2500);
  }

  /* ======================================================================
     编辑器挂载：OE.board.mount(root, ctx)
     ====================================================================== */
  OE.board = {
    templates: templates,
    shapes: SHAPES,
    modes: MODE_NAME,
    /* 纯函数（Node 单测 / 其它模块复用；不依赖 DOM） */
    _geom: { templates: templates, normModel: normModel, boardSvgText: boardSvgText, boardBounds: boardBounds,
      edgeGeom: edgeGeom, shapeMarkup: shapeMarkup, shapePreview: shapePreview, nodeTextMarkup: nodeTextMarkup,
      cleanNodeStyle: cleanNodeStyle, cleanEdgeStyle: cleanEdgeStyle },
    mount: function (root, ctx) {
      const ro = !!ctx.readonly, O = ctx.O;
      const TPLS = templates();
      let model = normModel(ctx.model);
      let view = { x: 80, y: 60, k: 1 };
      let selNodes = [], selEdges = [];
      let tool = 'select';
      let drag = null, editing = null, hoverNid = '', destroyed = false;
      const dis = ro ? ' disabled' : '';

      function tm(s) { try { if (typeof toast === 'function') toast(s); } catch (e) { /* ignore */ } }

      const tplOpts = '<option value="">套用模板…</option>' +
        ['arch', 'flow', 'free'].map(function (k) { return '<option value="' + k + '">' + escA(TPLS[k].name) + '</option>'; }).join('') +
        '<option value="blank">清空画布</option>';

      root.innerHTML = '<div class="oe-board' + (ro ? ' is-ro' : '') + '">' +
        '<div class="bd-tb" id="bdTb">' +
          '<span class="bd-lb">模板</span>' +
          '<select class="tb-sel" id="bdTpl" title="套用画板模板（替换当前内容，可撤销）" aria-label="套用画板模板"' + dis + '>' + tplOpts + '</select>' +
          '<span class="tb-sep"></span>' +
          '<span class="bd-lb">形状</span>' +
          '<select class="tb-sel" id="bdShape" title="选择要插入的形状" aria-label="插入形状"' + dis + '></select>' +
          '<button class="tb-btn txt" type="button" id="bdAdd" title="在画布中央插入所选形状"' + dis + '>＋ 插入</button>' +
          '<span class="tb-sep"></span>' +
          '<button class="tb-btn txt bd-tool" type="button" id="bdLink" title="连线工具（L）：从节点拖到另一个节点或空白处"' + dis + '>⟶ 连线</button>' +
          '<button class="tb-btn txt bd-tool" type="button" id="bdPan" title="抓手（H）：按住拖动平移画布"' + dis + '>✋ 抓手</button>' +
          '<span class="tb-sep"></span>' +
          '<button class="tb-btn txt" type="button" data-bcmd="undo" title="撤销（Ctrl+Z）"' + dis + '>↶ 撤销</button>' +
          '<button class="tb-btn txt" type="button" data-bcmd="redo" title="重做（Ctrl+Y）"' + dis + '>↷ 重做</button>' +
          '<button class="tb-btn txt" type="button" data-bcmd="fit" title="让整张画板适应画布">适应画布</button>' +
          '<button class="tb-btn txt" type="button" data-bcmd="zoom-out" title="缩小">−</button>' +
          '<span class="bd-zoom" id="bdZoom" title="当前缩放">100%</span>' +
          '<button class="tb-btn txt" type="button" data-bcmd="zoom-in" title="放大">＋</button>' +
          '<span class="tb-sep"></span>' +
          '<button class="tb-btn txt" type="button" data-bcmd="export-svg" title="把整张画板导出为 SVG 矢量图">导出 SVG</button>' +
          '<button class="tb-btn txt" type="button" data-bcmd="export-png" title="把整张画板导出为 PNG 图片（2 倍清晰度）">导出 PNG</button>' +
          '<span class="bd-tip" id="bdTip"></span>' +
        '</div>' +
        '<div class="bd-body">' +
          '<div class="bd-stage" id="bdStage">' +
            '<svg class="bd-svg" id="bdCanvas" xmlns="http://www.w3.org/2000/svg" aria-label="画板画布">' +
              '<defs><pattern id="bdGrid" patternUnits="userSpaceOnUse" width="20" height="20"><path d="M 20 0 L 0 0 0 20" fill="none" stroke="#E3E1DA" stroke-width="1"/></pattern></defs>' +
              '<rect id="bdBg" x="0" y="0" width="100%" height="100%" fill="#FFFFFF"/>' +
              '<rect id="bdGridRect" x="0" y="0" width="100%" height="100%" fill="url(#bdGrid)"/>' +
              '<g id="bdWorld"><g id="bdNodes"></g><g id="bdEdges"></g><g id="bdOverlay"></g></g>' +
            '</svg>' +
            '<div class="bd-hint" id="bdHint"></div>' +
          '</div>' +
          '<aside class="bd-side" id="bdSide" aria-label="画板属性"></aside>' +
        '</div>' +
      '</div>';

      const tbEl = root.querySelector('#bdTb');
      const stage = root.querySelector('#bdStage');
      const svg = root.querySelector('#bdCanvas');
      const world = root.querySelector('#bdWorld');
      const nodesLayer = root.querySelector('#bdNodes');
      const edgesLayer = root.querySelector('#bdEdges');
      const overlayLayer = root.querySelector('#bdOverlay');
      const bgRect = root.querySelector('#bdBg');
      const gridRect = root.querySelector('#bdGridRect');
      const gridPat = root.querySelector('#bdGrid');
      const sideEl = root.querySelector('#bdSide');
      const hintEl = root.querySelector('#bdHint');
      const q = function (s) { return (tbEl && tbEl.querySelector(s)) || root.querySelector(s); };

      function mod(a, b) { return a - Math.floor(a / b) * b; }
      function ro4(v) { return Math.round(v * 10000) / 10000; }
      function nodeById(id) {
        for (let i = 0; i < model.nodes.length; i++) if (model.nodes[i].id === id) return model.nodes[i];
        return null;
      }
      function edgeById(id) {
        for (let i = 0; i < model.edges.length; i++) if (model.edges[i].id === id) return model.edges[i];
        return null;
      }
      function mapNow() { return mapOf(model); }
      function clearSel() { selNodes = []; selEdges = []; }
      /* 仅切换选中样式与叠加层，不重建节点 / 连线 DOM（避免按下时移除事件目标导致单击 / 双击丢失） */
      function paintSelClasses() {
        if (nodesLayer) {
          Array.prototype.forEach.call(nodesLayer.children, function (g) {
            if (!g.classList) return;
            const id = g.getAttribute ? g.getAttribute('data-nid') : '';
            g.classList.toggle('sel', selNodes.indexOf(id) >= 0);
          });
        }
        if (edgesLayer) {
          Array.prototype.forEach.call(edgesLayer.children, function (g) {
            if (!g.classList || !g.classList.contains('bd-egp')) return;
            const hit = g.querySelector('[data-e]');
            const id = hit ? hit.getAttribute('data-e') : '';
            const on = selEdges.indexOf(id) >= 0;
            g.classList.toggle('sel', on);
            const lbl = g.querySelector('.bd-eg');
            if (lbl) lbl.classList.toggle('sel', on);
          });
        }
        renderOverlay();
      }

      /* ---------- 视图（平移 / 缩放 / 网格背景） ---------- */
      function syncView() {
        const k = view.k || 1;
        world.setAttribute('transform', 'translate(' + f1(view.x) + ' ' + f1(view.y) + ') scale(' + ro4(k) + ')');
        const cell = 20 * k;
        gridPat.setAttribute('width', f1(cell));
        gridPat.setAttribute('height', f1(cell));
        gridPat.setAttribute('x', f1(mod(view.x, cell)));
        gridPat.setAttribute('y', f1(mod(view.y, cell)));
        const gp = gridPat.querySelector('path');
        if (gp) gp.setAttribute('d', 'M ' + f1(cell) + ' 0 L 0 0 0 ' + f1(cell));
        const on = !!model.canvas.grid;
        gridRect.style.display = on ? '' : 'none';
        bgRect.setAttribute('fill', escA(model.canvas.bg || '#FFFFFF'));
        const zl = q('#bdZoom');
        if (zl) zl.textContent = Math.round(k * 100) + '%';
      }

      /* ---------- 叠加层：选择框 / 缩放手柄 / 端口 / 折点 / 连线预览 / 框选 ---------- */
      function renderOverlay(map) {
        map = map || mapNow();
        const k = view.k || 1;
        let o = '';
        const selN = selNodes.map(nodeById).filter(Boolean);
        const selE = selEdges.map(edgeById).filter(Boolean);
        /* 端口绘制在选择框与缩放手柄之下：悬停节点的端口不得盖住选中节点的缩放手柄 */
        if (!ro) {
          const pn = [];
          if (selN.length === 1) pn.push(selN[0]);
          if (hoverNid && (!selN.length || selN[0].id !== hoverNid)) {
            const hn = nodeById(hoverNid);
            if (hn) pn.push(hn);
          }
          pn.forEach(function (n) {
            PORTS.forEach(function (p) {
              const lp = portLocal(n, p);
              o += '<circle class="bd-port" data-port="' + p + '" data-nid="' + escA(n.id) + '" cx="' + f1(n.x + lp[0]) + '" cy="' + f1(n.y + lp[1]) + '" r="' + f1(5.2 / k) + '"/>';
            });
          });
        }
        if (selN.length === 1) {
          const n = selN[0], hs = 8 / k;
          o += '<rect class="bd-selbox" x="' + f1(n.x) + '" y="' + f1(n.y) + '" width="' + f1(n.w) + '" height="' + f1(n.h) + '" rx="2" pointer-events="none"/>';
          if (!ro) {
            /* 仅四角手柄：上下左右中点留给端口圆点，避免手柄与端口重叠；手柄在端口之上，角点优先 */
            const pts = [['nw', n.x, n.y], ['ne', n.x + n.w, n.y], ['se', n.x + n.w, n.y + n.h], ['sw', n.x, n.y + n.h]];
            pts.forEach(function (p) {
              o += '<rect class="bd-oh" data-h="' + p[0] + '" x="' + f1(p[1] - hs / 2) + '" y="' + f1(p[2] - hs / 2) + '" width="' + f1(hs) + '" height="' + f1(hs) + '" rx="' + f1(hs * 0.2) + '"/>';
            });
          }
        } else if (selN.length > 1) {
          let x1 = Infinity, y1 = Infinity, x2 = -Infinity, y2 = -Infinity;
          selN.forEach(function (n) { x1 = Math.min(x1, n.x); y1 = Math.min(y1, n.y); x2 = Math.max(x2, n.x + n.w); y2 = Math.max(y2, n.y + n.h); });
          o += '<rect class="bd-selbox" x="' + f1(x1 - 2) + '" y="' + f1(y1 - 2) + '" width="' + f1(x2 - x1 + 4) + '" height="' + f1(y2 - y1 + 4) + '" rx="2" pointer-events="none"/>';
        }
        selE.forEach(function (e) {
          if (ro) return;
          const g = edgeGeom(e, map);
          if (!g) return;
          const r = 4.6 / k;
          (e.waypoints || []).forEach(function (p, i) {
            o += '<rect class="bd-wph" data-wp="' + i + '" data-e="' + escA(e.id) + '" x="' + f1(p[0] - r) + '" y="' + f1(p[1] - r) + '" width="' + f1(r * 2) + '" height="' + f1(r * 2) + '" rx="' + f1(r * 0.4) + '"/>';
          });
          if (!(e.waypoints && e.waypoints.length) && e.curve === 'orthogonal') {
            o += '<circle class="bd-wph" data-wp="new" data-e="' + escA(e.id) + '" cx="' + f1(g.label[0]) + '" cy="' + f1(g.label[1]) + '" r="' + f1(r) + '"/>';
          }
        });
        if (drag && drag.type === 'link' && drag.prev) {
          const pe = { id: 'e_prev', from: drag.prev.from, to: drag.prev.to, text: '', curve: 'orthogonal',
            style: { stroke: '#3B6FD8', strokeWidth: 1.8, dash: true, arrowStart: false, arrowEnd: true }, waypoints: [] };
          o += edgeSvg(pe, map, true);
          if (drag.prev.tn) {
            const tn = nodeById(drag.prev.tn);
            if (tn) o += '<rect class="bd-target" x="' + f1(tn.x - 3) + '" y="' + f1(tn.y - 3) + '" width="' + f1(tn.w + 6) + '" height="' + f1(tn.h + 6) + '" rx="4" pointer-events="none"/>';
          }
        }
        if (drag && drag.type === 'marquee' && drag.rect) {
          const r = drag.rect;
          o += '<rect class="bd-marquee" x="' + f1(Math.min(r.x1, r.x2)) + '" y="' + f1(Math.min(r.y1, r.y2)) + '" width="' + f1(Math.abs(r.x2 - r.x1)) + '" height="' + f1(Math.abs(r.y2 - r.y1)) + '" pointer-events="none"/>';
        }
        overlayLayer.innerHTML = o;
      }

      /* ---------- 整层重绘（节点 → 连线 → 叠加层，与 draw.io 一样连线在形状之上） ---------- */
      function render() {
        if (destroyed || !svg) return;
        syncView();
        const map = mapNow();
        let nh = '';
        model.nodes.forEach(function (n) {
          nh += '<g class="bd-node k-' + n.kind + (selNodes.indexOf(n.id) >= 0 ? ' sel' : '') + '" data-nid="' + escA(n.id) + '" data-kind="' + n.kind + '" transform="translate(' + f1(n.x) + ' ' + f1(n.y) + ')">' +
            shapeMarkup(n.kind, n.w, n.h, n.style) + nodeTextMarkup(n) + '</g>';
        });
        nodesLayer.innerHTML = nh;
        let eh = '';
        model.edges.forEach(function (e) {
          eh += edgeSvg(e, map, selEdges.indexOf(e.id) >= 0);
        });
        edgesLayer.innerHTML = eh;
        renderOverlay(map);
      }

      /* ---------- 适应画布 / 缩放 ---------- */
      function fit() {
        const r = svg.getBoundingClientRect();
        const vw = r.width || 960, vh = r.height || 600;
        if (!model.nodes.length && !model.edges.length) {
          view = { x: 80, y: 60, k: 1 };
          render();
          return;
        }
        const b = boardBounds(model, 0);
        const w = Math.max(40, b.w), h = Math.max(40, b.h);
        let k = Math.min((vw - 100) / w, (vh - 100) / h, 1.35);
        if (!isFinite(k) || k <= 0) k = 1;
        k = Math.max(0.25, Math.min(2, Math.round(k * 100) / 100));
        view.k = k;
        view.x = Math.round((vw - w * k) / 2 - b.x * k);
        view.y = Math.round((vh - h * k) / 2 - b.y * k);
        render();
      }
      function zoomBy(f) {
        const r = svg.getBoundingClientRect();
        const mx = r.width / 2, my = r.height / 2;
        const wx = (mx - view.x) / view.k, wy = (my - view.y) / view.k;
        view.k = Math.round(Math.max(0.25, Math.min(3, view.k * f)) * 1000) / 1000;
        view.x = mx - wx * view.k;
        view.y = my - wy * view.k;
        render();
      }
      function toWorld(clientX, clientY) {
        const r = svg.getBoundingClientRect();
        return { x: (clientX - r.left - view.x) / view.k, y: (clientY - r.top - view.y) / view.k };
      }
      function toStage(x, y) { return { x: view.x + x * view.k, y: view.y + y * view.k }; }
      function closestAttr(target, attr) {
        let el = target;
        while (el && el !== svg) {
          if (el.getAttribute && el.getAttribute(attr) != null) return el;
          el = el.parentNode;
        }
        return null;
      }
      function nodeAtPoint(x, y) {
        let list = [];
        try { list = document.elementsFromPoint(x, y) || []; } catch (e) { list = []; }
        for (let i = 0; i < list.length; i++) {
          let el = list[i];
          if (overlayLayer && overlayLayer.contains && overlayLayer.contains(el)) continue;
          let cur = el;
          while (cur && cur !== svg) {
            if (cur.getAttribute && cur.getAttribute('data-nid')) {
              const id = cur.getAttribute('data-nid');
              if (nodeById(id)) return id;
            }
            cur = cur.parentNode;
          }
        }
        return '';
      }

      /* ======================================================================
         交互：选择 / 拖动 / 缩放 / 框选 / 端口连线 / 折点 / 平移缩放 / 文字编辑
         ====================================================================== */
      function collectMoveItems() {
        const items = [], seen = {};
        const pushNode = function (n) {
          if (!n || seen[n.id]) return;
          seen[n.id] = 1;
          items.push({ id: n.id, x0: n.x, y0: n.y });
        };
        selNodes.forEach(function (id) { pushNode(nodeById(id)); });
        /* 容器（group）带动中心落在其范围内的子节点 */
        selNodes.forEach(function (id) {
          const g = nodeById(id);
          if (!g || g.kind !== 'group') return;
          model.nodes.forEach(function (n) {
            if (n.id === g.id || seen[n.id]) return;
            const cx = n.x + n.w / 2, cy = n.y + n.h / 2;
            if (cx > g.x && cx < g.x + g.w && cy > g.y && cy < g.y + g.h) pushNode(n);
          });
        });
        return items;
      }

      function startMove(ev, w, clickId, reduceOnClick) {
        drag = { type: 'move', start: w, items: collectMoveItems(), ox: ev.clientX, oy: ev.clientY,
          moved: false, started: false, clickId: clickId || '', reduceOnClick: !!reduceOnClick };
      }
      function startResize(ev, w, n, h) {
        drag = { type: 'resize', id: n.id, h: h, start: w, rect: { x: n.x, y: n.y, w: n.w, h: n.h },
          ox: ev.clientX, oy: ev.clientY, started: false };
      }
      function startMarquee(ev, w) {
        drag = { type: 'marquee', start: w, rect: null, moved: false, ox: ev.clientX, oy: ev.clientY };
      }
      function startPan(ev) {
        drag = { type: 'pan', cx: ev.clientX, cy: ev.clientY, vx: view.x, vy: view.y };
      }
      function startLinkFromNode(nid, port, ev, w) {
        const n = nodeById(nid);
        if (!n) return;
        const auto = !port;
        if (!port) port = autoPort(nodeCenter(n), [w.x, w.y]);
        drag = { type: 'link', from: { node: nid, port: port }, autoFrom: auto, prev: null,
          ox: ev.clientX, oy: ev.clientY, moved: false };
      }
      function nearestPort(n, p) {
        let best = 't', bd = Infinity;
        PORTS.forEach(function (pt) {
          const lp = portLocal(n, pt);
          const d = Math.hypot(n.x + lp[0] - p.x, n.y + lp[1] - p.y);
          if (d < bd) { bd = d; best = pt; }
        });
        return best;
      }
      function dropTarget(ev, fromNodeId, w) {
        const id = nodeAtPoint(ev.clientX, ev.clientY);
        if (id && id !== fromNodeId) {
          const tn = nodeById(id);
          if (tn) return { to: { node: tn.id, port: nearestPort(tn, w) }, tn: tn.id };
        }
        const snap = model.canvas.grid && !ev.altKey;
        return { to: { x: r1(snap ? snapV(w.x, true) : w.x), y: r1(snap ? snapV(w.y, true) : w.y) }, tn: '' };
      }

      function onDown(ev) {
        if (destroyed) return;
        if (ev.button === 1) { startPan(ev); ev.preventDefault(); return; }
        if (ev.button !== 0) return;
        if (editing) finishEdit(true);
        const tgt = ev.target;
        const wpEl = closestAttr(tgt, 'data-wp');
        const hEl = wpEl ? null : closestAttr(tgt, 'data-h');
        const pEl = (wpEl || hEl) ? null : closestAttr(tgt, 'data-port');
        const nEl = (wpEl || hEl || pEl) ? null : closestAttr(tgt, 'data-nid');
        const eEl = (wpEl || hEl || pEl || nEl) ? null : closestAttr(tgt, 'data-e');
        const w = toWorld(ev.clientX, ev.clientY);

        if (pEl && !ro) {
          ev.preventDefault();
          startLinkFromNode(pEl.getAttribute('data-nid'), pEl.getAttribute('data-port'), ev, w);
          return;
        }
        if (hEl && !ro) {
          ev.preventDefault();
          const n = nodeById(selNodes[0]);
          if (n) startResize(ev, w, n, hEl.getAttribute('data-h'));
          return;
        }
        if (wpEl && !ro) {
          ev.preventDefault();
          const e = edgeById(wpEl.getAttribute('data-e'));
          const idx = wpEl.getAttribute('data-wp');
          if (!e) return;
          O.snap();
          if (!Array.isArray(e.waypoints)) e.waypoints = [];
          if (idx === 'new') {
            e.waypoints.push([r1(w.x), r1(w.y)]);
            drag = { type: 'waypoint', eid: e.id, idx: e.waypoints.length - 1, moved: true, ox: ev.clientX, oy: ev.clientY };
          } else {
            drag = { type: 'waypoint', eid: e.id, idx: parseInt(idx, 10), moved: false, ox: ev.clientX, oy: ev.clientY };
          }
          O.afterChange();
          render();
          return;
        }
        if (tool === 'pan') { startPan(ev); return; }
        if (tool === 'link') {
          if (nEl && !ro) { startLinkFromNode(nEl.getAttribute('data-nid'), '', ev, w); return; }
          if (!ro) { startPan(ev); return; }
        }
        if (nEl) {
          const id = nEl.getAttribute('data-nid');
          const had = selNodes.indexOf(id) >= 0;
          if (ev.shiftKey) {
            if (had) selNodes = selNodes.filter(function (x) { return x !== id; });
            else { selNodes.push(id); selEdges = []; }
          } else if (!had) {
            selNodes = [id]; selEdges = [];
          }
          syncSelUi();
          paintSelClasses();
          if (!ro) startMove(ev, w, id, !ev.shiftKey && had && selNodes.length > 1);
          return;
        }
        if (eEl) {
          const id = eEl.getAttribute('data-e');
          const had = selEdges.indexOf(id) >= 0;
          if (ev.shiftKey) {
            if (had) selEdges = selEdges.filter(function (x) { return x !== id; });
            else { selEdges.push(id); selNodes = []; }
          } else if (!had || selEdges.length > 1 || selNodes.length) {
            selEdges = [id]; selNodes = [];
          }
          syncSelUi();
          paintSelClasses();
          return;
        }
        /* 空白 */
        if (!ev.shiftKey) { clearSel(); syncSelUi(); }
        if (!ro) startMarquee(ev, w);
        else render();
      }

      function onMove(ev) {
        if (destroyed) return;
        if (!drag) { hoverCheck(ev); return; }
        const d = drag;
        if (d.type === 'pan') {
          view.x = d.vx + (ev.clientX - d.cx);
          view.y = d.vy + (ev.clientY - d.cy);
          render();
          return;
        }
        const w = toWorld(ev.clientX, ev.clientY);
        if (d.type === 'move') {
          if (!d.moved && Math.hypot(ev.clientX - d.ox, ev.clientY - d.oy) < 3) return;
          if (!d.started) { d.started = true; O.snap(); }
          d.moved = true;
          let dx = w.x - d.start.x, dy = w.y - d.start.y;
          if (model.canvas.grid && !ev.altKey) { dx = Math.round(dx / 20) * 20; dy = Math.round(dy / 20) * 20; }
          d.items.forEach(function (it) {
            const n = nodeById(it.id);
            if (!n) return;
            n.x = r1(clamp(it.x0 + dx, -4000, 4000));
            n.y = r1(clamp(it.y0 + dy, -4000, 4000));
          });
          O.afterChange();
          render();
          return;
        }
        if (d.type === 'resize') {
          if (!d.started) {
            if (Math.hypot(ev.clientX - d.ox, ev.clientY - d.oy) < 2) return;
            d.started = true;
            O.snap();
          }
          const n = nodeById(d.id);
          if (!n) return;
          const r = d.rect, hnd = d.h;
          const snap = function (v) { return (model.canvas.grid && !ev.altKey) ? Math.round(v / 20) * 20 : v; };
          let x1 = r.x, y1 = r.y, x2 = r.x + r.w, y2 = r.y + r.h;
          const dx = w.x - d.start.x, dy = w.y - d.start.y;
          if (hnd.indexOf('w') >= 0) x1 = snap(r.x + dx);
          if (hnd.indexOf('e') >= 0) x2 = snap(r.x + r.w + dx);
          if (hnd.indexOf('n') >= 0) y1 = snap(r.y + dy);
          if (hnd.indexOf('s') >= 0) y2 = snap(r.y + r.h + dy);
          if (x2 - x1 < 24) { if (hnd.indexOf('w') >= 0) x1 = x2 - 24; else x2 = x1 + 24; }
          if (y2 - y1 < 24) { if (hnd.indexOf('n') >= 0) y1 = y2 - 24; else y2 = y1 + 24; }
          n.x = r1(x1); n.y = r1(y1); n.w = r1(x2 - x1); n.h = r1(y2 - y1);
          O.afterChange();
          render();
          return;
        }
        if (d.type === 'marquee') {
          if (!d.moved && Math.hypot(ev.clientX - d.ox, ev.clientY - d.oy) < 4) return;
          d.moved = true;
          d.rect = { x1: d.start.x, y1: d.start.y, x2: w.x, y2: w.y };
          const rx1 = Math.min(d.start.x, w.x), rx2 = Math.max(d.start.x, w.x);
          const ry1 = Math.min(d.start.y, w.y), ry2 = Math.max(d.start.y, w.y);
          const hit = [];
          model.nodes.forEach(function (n) {
            if (n.x + n.w >= rx1 && n.x <= rx2 && n.y + n.h >= ry1 && n.y <= ry2) hit.push(n.id);
          });
          selNodes = hit; selEdges = [];
          syncSide();
          render();
          return;
        }
        if (d.type === 'waypoint') {
          if (!d.moved && Math.hypot(ev.clientX - d.ox, ev.clientY - d.oy) < 2) return;
          d.moved = true;
          const e = edgeById(d.eid);
          if (!e || !Array.isArray(e.waypoints)) return;
          const p = e.waypoints[d.idx];
          if (!p) return;
          const snap = model.canvas.grid && !ev.altKey;
          p[0] = r1(snap ? snapV(w.x, true) : w.x);
          p[1] = r1(snap ? snapV(w.y, true) : w.y);
          O.afterChange();
          render();
          return;
        }
        if (d.type === 'link') {
          if (!d.moved && Math.hypot(ev.clientX - d.ox, ev.clientY - d.oy) < 5) return;
          d.moved = true;
          const fn = nodeById(d.from.node);
          if (!fn) return;
          const dt = dropTarget(ev, d.from.node, w);
          if (d.autoFrom) {
            const tgt = dt.tn ? nodeCenter(nodeById(dt.tn)) : [dt.to.x, dt.to.y];
            d.from.port = autoPort(nodeCenter(fn), tgt);
          }
          d.prev = { from: { node: d.from.node, port: d.from.port || '' }, to: dt.to, tn: dt.tn };
          render();
          return;
        }
      }

      function onUp(ev) {
        const d = drag;
        if (!d) return;
        if (d.type === 'link') {
          drag = null;
          if (d.moved && d.prev) {
            addLink({ node: d.from.node, port: d.prev.from.port || '' }, d.prev.to);
          } else render();
          return;
        }
        drag = null;
        if (d.type === 'move') {
          if (!d.moved) {
            if (d.reduceOnClick && d.clickId) { selNodes = [d.clickId]; selEdges = []; syncSelUi(); }
            paintSelClasses();
            return;
          }
          render();
          return;
        }
        if (d.type === 'resize') { render(); syncSide(); return; }
        if (d.type === 'waypoint') { if (d.moved) O.afterChange(); render(); syncSide(); return; }
        if (d.type === 'marquee') { if (d.moved) syncSelUi(); render(); return; }
        if (d.type === 'pan') return;
        render();
      }

      function onHover(ev) {
        if (destroyed || drag) return;
        hoverCheck(ev);
      }
      function hoverCheck(ev) {
        if (ro) return;
        const id = nodeAtPoint(ev.clientX, ev.clientY);
        if (id !== hoverNid) {
          hoverNid = id;
          renderOverlay();
        }
      }

      function addLink(from, to) {
        if (ro) return;
        O.snap();
        const e = { id: nid('e'), from: from, to: to, text: '', curve: 'orthogonal',
          style: { stroke: '#2E4642', strokeWidth: 1.5, dash: false, arrowStart: false, arrowEnd: true }, waypoints: [] };
        model.edges.push(e);
        selNodes = []; selEdges = [e.id];
        O.afterChange();
        syncSelUi();
        render();
      }

      function onDbl(ev) {
        if (ro || editing) return;
        const tgt = ev.target;
        if (closestAttr(tgt, 'data-port') || closestAttr(tgt, 'data-h') || closestAttr(tgt, 'data-wp')) return;
        const nEl = closestAttr(tgt, 'data-nid');
        if (nEl) {
          const id = nEl.getAttribute('data-nid');
          if (!(selNodes.length === 1 && selNodes[0] === id)) { selNodes = [id]; selEdges = []; syncSelUi(); render(); }
          editNode(id);
          return;
        }
        const eEl = closestAttr(tgt, 'data-e');
        if (eEl) {
          const id = eEl.getAttribute('data-e');
          if (id && edgeById(id)) { selNodes = []; selEdges = [id]; syncSelUi(); render(); editEdgeLabel(id); }
        }
      }

      function onWheel(ev) {
        if (destroyed) return;
        ev.preventDefault();
        if (ev.ctrlKey || ev.metaKey) {
          const r = svg.getBoundingClientRect();
          const mx = ev.clientX - r.left, my = ev.clientY - r.top;
          const wx = (mx - view.x) / view.k, wy = (my - view.y) / view.k;
          const f = Math.exp(-ev.deltaY * 0.0018);
          view.k = Math.round(Math.max(0.25, Math.min(3, view.k * f)) * 1000) / 1000;
          view.x = mx - wx * view.k;
          view.y = my - wy * view.k;
          render();
        } else {
          view.x -= ev.deltaX || 0;
          if (ev.shiftKey) view.x -= ev.deltaY || 0;
          else view.y -= ev.deltaY || 0;
          render();
        }
      }

      /* ---------- 节点文字 / 连线标签 原位编辑 ---------- */
      function finishEdit(commit) {
        const ed = editing;
        if (!ed) return false;
        editing = null;
        const el = ed.el;
        const val = el ? String(el.value == null ? '' : el.value) : ed.old;
        if (el && el.parentNode) el.parentNode.removeChild(el);
        if (!commit) { render(); return true; }
        if (ed.type === 'node') {
          const n = nodeById(ed.id);
          if (n && val !== ed.old) {
            O.snap();
            n.text = val.replace(/\r\n?/g, '\n').slice(0, 2000);
            O.afterChange();
          }
        } else if (ed.type === 'edge') {
          const e = edgeById(ed.id);
          if (e && val !== ed.old) {
            O.snap();
            e.text = val.replace(/\r\n?/g, '\n').slice(0, 200);
            O.afterChange();
          }
        }
        render();
        syncSide();
        return true;
      }

      function editNode(id) {
        if (ro) return false;
        const n = nodeById(id);
        if (!n) return false;
        finishEdit(true);
        const st = n.style, k = view.k;
        const fs = clamp(num(st.fontSize, 14), 8, 48) * k;
        const p = toStage(n.x, n.y);
        const ta = document.createElement('textarea');
        ta.className = 'bd-text-ed';
        ta.spellcheck = false;
        ta.style.cssText = 'left:' + p.x + 'px;top:' + p.y + 'px;width:' + Math.max(36, n.w * k) + 'px;height:' + Math.max(28, n.h * k) + 'px;font-size:' + fs + 'px;color:' + (st.color || '#1F2933') + ';font-weight:' + (st.bold ? '700' : '400') + ';font-style:' + (st.italic ? 'italic' : 'normal') + ';text-align:' + (n.kind === 'group' ? 'left' : st.align) + ';line-height:1.32;';
        ta.value = n.text || '';
        stage.appendChild(ta);
        editing = { type: 'node', id: id, el: ta, old: n.text || '' };
        try { ta.focus(); ta.setSelectionRange(ta.value.length, ta.value.length); } catch (e) { /* ignore */ }
        ta.addEventListener('keydown', function (ev) {
          ev.stopPropagation();
          if (ev.key === 'Escape') { ev.preventDefault(); finishEdit(false); }
          else if (ev.key === 'Enter' && (ev.ctrlKey || ev.metaKey)) { ev.preventDefault(); finishEdit(true); }
          else if (ev.key === 'Tab') { ev.preventDefault(); finishEdit(true); }
        });
        ta.addEventListener('blur', function () { if (editing && editing.el === ta) finishEdit(true); });
        ta.addEventListener('pointerdown', function (ev) { ev.stopPropagation(); });
        ta.addEventListener('dblclick', function (ev) { ev.stopPropagation(); });
        render();
        return true;
      }

      function editEdgeLabel(id) {
        if (ro) return false;
        const e = edgeById(id);
        if (!e) return false;
        finishEdit(true);
        const g = edgeGeom(e, mapNow());
        if (!g) return false;
        const p = toStage(g.label[0], g.label[1]);
        const inp = document.createElement('input');
        inp.type = 'text';
        inp.className = 'bd-label-ed';
        inp.spellcheck = false;
        inp.maxLength = 200;
        inp.style.cssText = 'left:' + (p.x - 85) + 'px;top:' + (p.y - 13) + 'px;width:170px;';
        inp.value = e.text || '';
        stage.appendChild(inp);
        editing = { type: 'edge', id: id, el: inp, old: e.text || '' };
        try { inp.focus(); inp.select(); } catch (err) { /* ignore */ }
        inp.addEventListener('keydown', function (ev) {
          ev.stopPropagation();
          if (ev.key === 'Enter') { ev.preventDefault(); finishEdit(true); }
          else if (ev.key === 'Escape') { ev.preventDefault(); finishEdit(false); }
        });
        inp.addEventListener('blur', function () { if (editing && editing.el === inp) finishEdit(true); });
        inp.addEventListener('pointerdown', function (ev) { ev.stopPropagation(); });
        return true;
      }

      /* ======================================================================
         工具栏 / 模板 / 插入形状 / 导出
         ====================================================================== */
      function fillShapeOptions() {
        const s = q('#bdShape');
        if (!s) return;
        const order = MODE_ORDER[model.mode] || SHAPE_KEYS;
        const cur = s.value;
        s.innerHTML = order.map(function (k) {
          const sh = SHAPES.filter(function (x) { return x.k === k; })[0] || { name: k };
          return '<option value="' + k + '">' + escA(sh.name) + '</option>';
        }).join('');
        if (order.indexOf(cur) >= 0) s.value = cur;
      }
      function syncToolUi() {
        const lb = q('#bdLink'), pb = q('#bdPan');
        if (lb) lb.classList.toggle('on', tool === 'link');
        if (pb) pb.classList.toggle('on', tool === 'pan');
        if (svg) {
          svg.classList.toggle('tool-link', tool === 'link');
          svg.classList.toggle('tool-pan', tool === 'pan');
        }
        if (hintEl) hintEl.textContent = hintText();
      }
      function hintText() {
        if (ro) return '只读：条目已锁定，可查看、缩放与导出；解锁后才能编辑。';
        if (tool === 'link') return '连线：从任意节点拖到另一个节点（吸附最近端口）或空白处（自由端点）；Esc 退出连线工具';
        if (tool === 'pan') return '抓手：按住拖动平移画布；滚轮也可平移，Ctrl+滚轮缩放';
        return '双击节点 / 连线改文字 · 拖节点移动（容器带动内部节点）· 拖选中节点边缘圆点连线 · 空白拖动框选 · Shift 加选 · 滚轮平移 / Ctrl+滚轮缩放';
      }
      function setTool(t) {
        if (['select', 'link', 'pan'].indexOf(t) < 0) t = 'select';
        if (ro && t !== 'select') t = 'select';
        if (t === tool) { syncToolUi(); return; }
        if (editing) finishEdit(true);
        tool = t;
        syncToolUi();
        render();
      }
      function insertShape() {
        if (ro) return;
        const s = q('#bdShape');
        const kind = (s && SHAPE_KEYS.indexOf(s.value) >= 0) ? s.value : 'roundRect';
        finishEdit(true);
        O.snap();
        const sz = KIND_SIZE[kind] || [140, 60];
        const r = svg.getBoundingClientRect();
        const c = toWorld(r.left + r.width / 2, r.top + r.height / 2);
        const off = (model.nodes.length % 7) * 16;
        let x = Math.round((c.x - sz[0] / 2 + off) / 20) * 20;
        let y = Math.round((c.y - sz[1] / 2 + off) / 20) * 20;
        x = clamp(x, -4000, 4000); y = clamp(y, -4000, 4000);
        const n = { id: nid('n'), kind: kind, text: KIND_TEXT[kind] || '', x: x, y: y, w: sz[0], h: sz[1],
          style: cleanNodeStyle(kind, null) };
        model.nodes.push(n);
        selNodes = [n.id]; selEdges = [];
        O.afterChange();
        syncSelUi();
        render();
      }
      function applyTemplate(key) {
        if (ro) return false;
        finishEdit(false);
        if (key === 'blank') {
          if (!model.nodes.length && !model.edges.length) return true;
          O.snap();
          model.nodes = []; model.edges = [];
          clearSel(); hoverNid = '';
          O.afterChange(); syncSelUi(); render(); fit();
          tm('已清空画布（可撤销）');
          return true;
        }
        const t = TPLS[key];
        if (!t) return false;
        O.snap();
        model = normModel({
          title: model.title, mode: t.mode, canvas: model.canvas,
          nodes: clone(t.nodes), edges: clone(t.edges)
        });
        clearSel(); hoverNid = '';
        fillShapeOptions();
        O.afterChange(); syncSelUi(); render(); fit();
        tm('已套用模板：' + t.name + '（' + t.nodes.length + ' 个节点 / ' + t.edges.length + ' 条连线，Ctrl+Z 可撤销）');
        return true;
      }
      function exportSvg() {
        const name = boardSafeName(model.title, '画板');
        try {
          const txt = boardSvgText(model);
          boardDownload(name + '.svg', new Blob([txt], { type: 'image/svg+xml;charset=utf-8' }));
          tm('已导出 SVG：' + name + '.svg');
          return name + '.svg';
        } catch (e) {
          console.error('[board] svg export failed', e);
          tm('导出 SVG 失败：' + (e && e.message || e));
          return '';
        }
      }
      function exportPng() {
        const name = boardSafeName(model.title, '画板');
        const txt = boardSvgText(model);
        const b = boardBounds(model, 36);
        /* 用 data: URL 载入 SVG（页面 CSP 的 img-src 只允许 'self' data:，blob: 会被拦截导致 PNG 导出失败） */
        const url = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(txt);
        return new Promise(function (resolve) {
          const im = new Image();
          im.onerror = function () {
            tm('导出 PNG 失败：SVG 渲染失败');
            resolve('');
          };
          im.onload = function () {
            try {
              const sc = 2;
              const cv = document.createElement('canvas');
              cv.width = Math.max(1, Math.round(b.w * sc));
              cv.height = Math.max(1, Math.round(b.h * sc));
              const cx = cv.getContext('2d');
              cx.scale(sc, sc);
              cx.drawImage(im, 0, 0, b.w, b.h);
              const finish = function (blob) {
                if (!blob) { tm('导出 PNG 失败：PNG 编码失败'); resolve(''); return; }
                boardDownload(name + '.png', blob);
                tm('已导出 PNG：' + name + '.png');
                resolve(name + '.png');
              };
              if (cv.toBlob) cv.toBlob(finish, 'image/png'); else finish(null);
            } catch (e) {
              try { URL.revokeObjectURL(url); } catch (e2) { /* ignore */ }
              console.error('[board] png export failed', e);
              tm('导出 PNG 失败：' + (e && e.message || e));
              resolve('');
            }
          };
          im.src = url;
        });
      }

      /* ======================================================================
         样式操作（快照 → 修改 → 重绘 → 刷新面板）
         ====================================================================== */
      function kindDefault(kind) { return Object.assign({}, BASE_STYLE, KIND_STYLE[kind] || {}); }
      function nodeStyle(patch) {
        if (ro || !selNodes.length) return;
        finishEdit(true);
        O.snap();
        selNodes.forEach(function (id) {
          const n = nodeById(id);
          if (!n) return;
          if (patch.kind) {
            const k = patch.kind;
            if (SHAPE_KEYS.indexOf(k) < 0 || n.kind === k) return;
            n.kind = k;
            if (k === 'text') { n.style.fill = ''; n.style.stroke = ''; n.style.align = 'left'; }
            if (k === 'group') n.style.align = 'left';
            n.style = cleanNodeStyle(k, n.style);
            return;
          }
          n.style = cleanNodeStyle(n.kind, Object.assign({}, n.style, patch));
        });
        O.afterChange();
        render();
        syncSide();
      }
      function toggleNodeNone(prop, none) {
        if (ro || !selNodes.length) return;
        finishEdit(true);
        O.snap();
        selNodes.forEach(function (id) {
          const n = nodeById(id);
          if (!n) return;
          const def = kindDefault(n.kind);
          const next = none ? '' : (def[prop] || '');
          const p = {};
          p[prop] = next;
          n.style = cleanNodeStyle(n.kind, Object.assign({}, n.style, p));
        });
        O.afterChange();
        render();
        syncSide();
      }
      function toggleNodeBool(prop) {
        const n0 = selNodes.length ? nodeById(selNodes[0]) : null;
        if (!n0) return;
        const p = {};
        p[prop] = !n0.style[prop];
        nodeStyle(p);
      }
      function edgeStyle(patch) {
        if (ro || !selEdges.length) return;
        finishEdit(true);
        O.snap();
        selEdges.forEach(function (id) {
          const e = edgeById(id);
          if (!e) return;
          if (patch.curve) {
            if (CURVES.indexOf(patch.curve) >= 0) e.curve = patch.curve;
            return;
          }
          e.style = cleanEdgeStyle(Object.assign({}, e.style, patch));
        });
        O.afterChange();
        render();
        syncSide();
      }
      function edgeLabel(v) {
        if (ro || !selEdges.length) return;
        const t = String(v == null ? '' : v).replace(/\r\n?/g, '\n').slice(0, 200);
        finishEdit(true);
        O.snap();
        selEdges.forEach(function (id) {
          const e = edgeById(id);
          if (e) e.text = t;
        });
        O.afterChange();
        render();
        syncSide();
      }
      function setCanvas(patch) {
        if (ro) return;
        finishEdit(true);
        O.snap();
        if (patch.bg !== undefined) model.canvas.bg = normHex(patch.bg, '#FFFFFF') || '#FFFFFF';
        if (patch.grid !== undefined) model.canvas.grid = !!patch.grid;
        O.afterChange();
        render();
        syncSide();
      }
      function applyMode(mode) {
        if (ro || !MODE_NAME[mode] || model.mode === mode) return;
        finishEdit(true);
        O.snap();
        model.mode = mode;
        fillShapeOptions();
        O.afterChange();
        render();
        syncSide();
      }
      function deleteSelection() {
        if (ro) return;
        if (!selNodes.length && !selEdges.length) return;
        finishEdit(false);
        O.snap();
        const deadN = {}, deadE = {};
        selNodes.forEach(function (id) { deadN[id] = 1; });
        selEdges.forEach(function (id) { deadE[id] = 1; });
        model.nodes = model.nodes.filter(function (n) { return !deadN[n.id]; });
        model.edges = model.edges.filter(function (e) {
          if (deadE[e.id]) return false;
          if (e.from && e.from.node && deadN[e.from.node]) return false;
          if (e.to && e.to.node && deadN[e.to.node]) return false;
          return true;
        });
        clearSel(); hoverNid = '';
        O.afterChange();
        syncSelUi();
        render();
      }
      function reorderSel(dir) {
        if (ro || !selNodes.length) return;
        finishEdit(true);
        O.snap();
        const idxs = [];
        model.nodes.forEach(function (n, i) { if (selNodes.indexOf(n.id) >= 0) idxs.push(i); });
        if (!idxs.length) return;
        if (dir > 0) {
          for (let i = idxs.length - 1; i >= 0; i--) {
            const j = idxs[i];
            if (j >= model.nodes.length - 1) continue;
            const tmp = model.nodes[j + 1]; model.nodes[j + 1] = model.nodes[j]; model.nodes[j] = tmp;
          }
        } else {
          for (let i = 0; i < idxs.length; i++) {
            const j = idxs[i];
            if (j <= 0) continue;
            const tmp = model.nodes[j - 1]; model.nodes[j - 1] = model.nodes[j]; model.nodes[j] = tmp;
          }
        }
        O.afterChange();
        render();
        syncSide();
      }

      /* ======================================================================
         右侧属性面板（画布 / 节点 / 连线）
         ====================================================================== */
      function sideCanvasHtml() {
        const cv = model.canvas;
        return '<div class="bd-pl">' +
          '<div class="bd-pl-h">画布</div>' +
          '<div class="bd-row"><span>模式</span><select id="bdIMode" class="bd-in"' + dis + '>' +
            ['arch', 'flow', 'free'].map(function (k) { return '<option value="' + k + '"' + (model.mode === k ? ' selected' : '') + '>' + MODE_NAME[k] + '</option>'; }).join('') +
          '</select></div>' +
          '<div class="bd-row"><span>背景色</span><input type="color" id="bdIBg" class="bd-col" value="' + escA(cv.bg || '#FFFFFF') + '"' + dis + '></div>' +
          '<div class="bd-row"><span>网格</span><label class="bd-chk"><input type="checkbox" id="bdIGrid"' + (cv.grid ? ' checked' : '') + dis + '> 20 格对齐网格</label></div>' +
          '<div class="bd-stat">' + model.mode + ' 模式 · ' + model.nodes.length + ' 个节点 · ' + model.edges.length + ' 条连线</div>' +
          '<div class="bd-tips">· 模板下拉可一键套用三层架构 / 审批流程 / 自由便签<br>· 选中节点后拖边缘圆点连线；空白处拖动框选；Shift 加选<br>· 双击节点改文字，双击连线加标签<br>· 拖节点进容器成为子节点，移动容器会一起带动<br>· 保存后为标准 .drawio，draw.io / diagrams.net 可直接打开</div>' +
          '<div class="bd-row"><span>操作</span><button class="bd-btn sm" type="button" data-bact="fit">适应画布</button><button class="bd-btn sm danger" type="button" data-bact="clear"' + dis + '>清空画布</button></div>' +
        '</div>';
      }
      function sideNodeHtml(nodes) {
        const n0 = nodes[0], st = n0.style;
        const all = function (fn) {
          for (let i = 1; i < nodes.length; i++) if (!fn(nodes[i])) return false;
          return true;
        };
        const sameKind = all(function (n) { return n.kind === n0.kind; });
        const sameFill = all(function (n) { return (n.style.fill || '') === (st.fill || ''); });
        const sameStroke = all(function (n) { return (n.style.stroke || '') === (st.stroke || ''); });
        const sameColor = all(function (n) { return n.style.color === st.color; });
        const sameFs = all(function (n) { return n.style.fontSize === st.fontSize; });
        const sameBw = all(function (n) { return n.style.strokeWidth === st.strokeWidth; });
        const sameDash = all(function (n) { return !!n.style.dash === !!st.dash; });
        const sameBold = all(function (n) { return !!n.style.bold === !!st.bold; });
        const sameItal = all(function (n) { return !!n.style.italic === !!st.italic; });
        const sameAlign = all(function (n) { return n.style.align === st.align; });
        const optShape = SHAPES.map(function (s) {
          return '<option value="' + s.k + '"' + (sameKind && n0.kind === s.k ? ' selected' : '') + '>' + escA(s.name) + '</option>';
        }).join('');
        const optFs = FS_LIST.map(function (v) { return '<option value="' + v + '"' + (sameFs && st.fontSize === v ? ' selected' : '') + '>' + v + ' px</option>'; }).join('');
        const optBw = BW_LIST.map(function (v) { return '<option value="' + v + '"' + (sameBw && st.strokeWidth === v ? ' selected' : '') + '>' + v + ' px</option>'; }).join('');
        const seg = function (act, label, on) {
          return '<button type="button" class="bd-seg' + (on ? ' on' : '') + '" data-bact="' + act + '"' + dis + '>' + label + '</button>';
        };
        return '<div class="bd-pl">' +
          '<div class="bd-pl-h">' + (nodes.length > 1 ? '选中 ' + nodes.length + ' 个节点' : '节点 · ' + escA(SHAPE_NAME[n0.kind] || n0.kind)) + '</div>' +
          '<div class="bd-row"><span>形状</span><select id="bdIShape" class="bd-in"' + dis + '>' + (sameKind ? '' : '<option value="">（多种）</option>') + optShape + '</select></div>' +
          '<div class="bd-row"><span>填充</span><input type="color" id="bdIFill" class="bd-col" value="' + escA(st.fill || '#EEF4F1') + '"' + dis + '><label class="bd-chk"><input type="checkbox" id="bdIFillNone"' + (!sameFill || !st.fill ? ' checked' : '') + dis + '> 无</label></div>' +
          '<div class="bd-row"><span>描边</span><input type="color" id="bdIStroke" class="bd-col" value="' + escA(st.stroke || '#2E4642') + '"' + dis + '><label class="bd-chk"><input type="checkbox" id="bdIStrokeNone"' + (!sameStroke || !st.stroke ? ' checked' : '') + dis + '> 无</label></div>' +
          '<div class="bd-row"><span>线宽</span><select id="bdIBw" class="bd-in"' + dis + '>' + (sameBw ? '' : '<option value="">（多种）</option>') + optBw + '</select><label class="bd-chk"><input type="checkbox" id="bdIDash"' + (sameDash && st.dash ? ' checked' : '') + dis + '> 虚线</label></div>' +
          '<div class="bd-row"><span>文字</span><input type="color" id="bdITextColor" class="bd-col" value="' + escA(st.color || '#1F2933') + '"' + dis + '><select id="bdIFs" class="bd-in"' + dis + '>' + optFs + '</select></div>' +
          '<div class="bd-row"><span>字形</span>' + seg('bold', '<b>B</b>', sameBold && st.bold) + seg('italic', '<i>I</i>', sameItal && st.italic) +
            '<span class="bd-seg-gap"></span>' + seg('align-left', '左', sameAlign && st.align === 'left') + seg('align-center', '中', sameAlign && st.align === 'center') + seg('align-right', '右', sameAlign && st.align === 'right') + '</div>' +
          '<div class="bd-row"><span>层级</span><button type="button" class="bd-btn sm" data-bact="up"' + dis + '>上移一层</button><button type="button" class="bd-btn sm" data-bact="down"' + dis + '>下移一层</button></div>' +
          '<div class="bd-row"><span>操作</span><button type="button" class="bd-btn sm" data-bact="edit-text"' + dis + '>编辑文字</button><button type="button" class="bd-btn sm danger" data-bact="del"' + dis + '>删除</button></div>' +
        '</div>';
      }
      function sideEdgeHtml(edges) {
        const e0 = edges[0], st = e0.style;
        const all = function (fn) {
          for (let i = 1; i < edges.length; i++) if (!fn(edges[i])) return false;
          return true;
        };
        const sameCurve = all(function (e) { return e.curve === e0.curve; });
        const sameLabel = all(function (e) { return (e.text || '') === (e0.text || ''); });
        const optCurve = [['orthogonal', '折线（直角路由）'], ['straight', '直线'], ['curved', '曲线']].map(function (c) {
          return '<option value="' + c[0] + '"' + (sameCurve && e0.curve === c[0] ? ' selected' : '') + '>' + c[1] + '</option>';
        }).join('');
        const optBw = BW_LIST.map(function (v) { return '<option value="' + v + '"' + (st.strokeWidth === v ? ' selected' : '') + '>' + v + ' px</option>'; }).join('');
        return '<div class="bd-pl">' +
          '<div class="bd-pl-h">' + (edges.length > 1 ? '选中 ' + edges.length + ' 条连线' : '连线') + '</div>' +
          '<div class="bd-row"><span>标签</span><input type="text" id="bdILabel" class="bd-in" maxlength="200" placeholder="双击连线也可直接输入" value="' + escA(sameLabel ? (e0.text || '') : '') + '"' + dis + '></div>' +
          '<div class="bd-row"><span>走向</span><select id="bdICurve" class="bd-in"' + dis + '>' + optCurve + '</select></div>' +
          '<div class="bd-row"><span>线色</span><input type="color" id="bdIStroke2" class="bd-col" value="' + escA(st.stroke || '#2E4642') + '"' + dis + '><select id="bdIBw2" class="bd-in"' + dis + '>' + optBw + '</select></div>' +
          '<div class="bd-row"><span>线型</span><label class="bd-chk"><input type="checkbox" id="bdIDash2"' + (st.dash ? ' checked' : '') + dis + '> 虚线</label></div>' +
          '<div class="bd-row"><span>箭头</span><label class="bd-chk"><input type="checkbox" id="bdIArrowS"' + (st.arrowStart ? ' checked' : '') + dis + '> 起点</label><label class="bd-chk"><input type="checkbox" id="bdIArrowE"' + (st.arrowEnd !== false ? ' checked' : '') + dis + '> 终点</label></div>' +
          '<div class="bd-tips">选中连线后，拖标签处的圆点可增加折点；拖动已有折点可改道（折线走向才生效）。</div>' +
          '<div class="bd-row"><span>操作</span><button type="button" class="bd-btn sm" data-bact="edit-label"' + dis + '>编辑标签</button><button type="button" class="bd-btn sm danger" data-bact="del"' + dis + '>删除</button></div>' +
        '</div>';
      }
      function sideMixHtml() {
        return '<div class="bd-pl">' +
          '<div class="bd-pl-h">已选 ' + selNodes.length + ' 个节点 · ' + selEdges.length + ' 条连线</div>' +
          '<div class="bd-row"><span>操作</span><button type="button" class="bd-btn sm danger" data-bact="del"' + dis + '>删除选中</button></div>' +
        '</div>';
      }
      function pruneSel() {
        const ids = {}, eids = {};
        model.nodes.forEach(function (n) { ids[n.id] = 1; });
        model.edges.forEach(function (e) { eids[e.id] = 1; });
        selNodes = selNodes.filter(function (id) { return ids[id]; });
        selEdges = selEdges.filter(function (id) { return eids[id]; });
      }
      function syncSide() {
        if (!sideEl) return;
        const ns = selNodes.map(nodeById).filter(Boolean);
        const es = selEdges.map(edgeById).filter(Boolean);
        if (ns.length && es.length) sideEl.innerHTML = sideMixHtml();
        else if (es.length) sideEl.innerHTML = sideEdgeHtml(es);
        else if (ns.length) sideEl.innerHTML = sideNodeHtml(ns);
        else sideEl.innerHTML = sideCanvasHtml();
      }
      function syncSelUi() {
        pruneSel();
        syncSide();
      }

      /* ======================================================================
         键盘操作 / 编辑器契约 / 事件绑定与初始化
         ====================================================================== */
      function duplicateSel() {
        if (ro || !selNodes.length) return;
        finishEdit(true);
        O.snap();
        const idmap = {}, made = [];
        selNodes.forEach(function (id) {
          const n = nodeById(id);
          if (!n) return;
          const cp = clone(n);
          cp.id = nid('n');
          cp.x = r1(n.x + 24); cp.y = r1(n.y + 24);
          idmap[id] = cp.id;
          model.nodes.push(cp);
          made.push(cp.id);
        });
        model.edges.forEach(function (e) {
          if (e.from && e.from.node && e.to && e.to.node && idmap[e.from.node] && idmap[e.to.node]) {
            const ce = clone(e);
            ce.id = nid('e');
            ce.from = { node: idmap[e.from.node], port: e.from.port || '' };
            ce.to = { node: idmap[e.to.node], port: e.to.port || '' };
            model.edges.push(ce);
          }
        });
        selNodes = made; selEdges = [];
        O.afterChange();
        syncSelUi();
        render();
      }
      function nudgeSel(dx, dy) {
        if (ro || !selNodes.length) return;
        O.snap();
        collectMoveItems().forEach(function (it) {
          const n = nodeById(it.id);
          if (!n) return;
          n.x = r1(clamp(it.x0 + dx, -4000, 4000));
          n.y = r1(clamp(it.y0 + dy, -4000, 4000));
        });
        O.afterChange();
        render();
        syncSide();
      }
      function onKey(e) {
        if (destroyed) return false;
        const tg = e.target;
        if (tg && /^(INPUT|TEXTAREA|SELECT)$/.test(tg.tagName || '')) return false;
        if (editing) return false;
        const k = (e.key || '').toLowerCase(), mod = e.ctrlKey || e.metaKey;
        if (mod && k === 'z') {
          if (ro) return false;
          finishEdit(true);
          if (e.shiftKey) O.redo(); else O.undo();
          return true;
        }
        if (mod && k === 'y') {
          if (ro) return false;
          finishEdit(true);
          O.redo();
          return true;
        }
        if (ro) return (k === 'delete' || k === 'backspace') ? true : false;
        if (mod && k === 'd') { duplicateSel(); return true; }
        if (mod && k === 'a') {
          selNodes = model.nodes.map(function (n) { return n.id; });
          selEdges = model.edges.map(function (e) { return e.id; });
          syncSelUi();
          render();
          return true;
        }
        if (mod && (k === ']' || k === '[')) { reorderSel(k === ']' ? 1 : -1); return true; }
        if (k === 'delete' || k === 'backspace') { deleteSelection(); return true; }
        if (k === 'enter') {
          if (selNodes.length === 1 && !selEdges.length) { editNode(selNodes[0]); return true; }
          if (selEdges.length === 1 && !selNodes.length) { editEdgeLabel(selEdges[0]); return true; }
          return false;
        }
        if (k.indexOf('arrow') === 0) {
          if (!selNodes.length) return false;
          const step = e.shiftKey ? 10 : 1;
          let dx = 0, dy = 0;
          if (k === 'arrowleft') dx = -step; else if (k === 'arrowright') dx = step;
          else if (k === 'arrowup') dy = -step; else if (k === 'arrowdown') dy = step;
          nudgeSel(dx, dy);
          return true;
        }
        if (mod || e.altKey) return false;
        if (k === 'l') { setTool(tool === 'link' ? 'select' : 'link'); return true; }
        if (k === 'h') { setTool(tool === 'pan' ? 'select' : 'pan'); return true; }
        if (k === 'v') { setTool('select'); return true; }
        return false;
      }
      function onEscape() {
        if (destroyed) return false;
        if (editing) { finishEdit(false); return true; }
        if (drag) { drag = null; render(); return true; }
        if (tool !== 'select') { setTool('select'); return true; }
        if (selNodes.length || selEdges.length) { clearSel(); syncSelUi(); render(); return true; }
        return false;
      }
      function getModel() {
        return {
          title: model.title, mode: model.mode, canvas: clone(model.canvas),
          nodes: model.nodes.map(function (n) {
            return { id: n.id, kind: n.kind, text: n.text, x: n.x, y: n.y, w: n.w, h: n.h, style: clone(n.style) };
          }),
          edges: model.edges.map(function (e) {
            return { id: e.id, from: clone(e.from), to: clone(e.to), text: e.text, curve: e.curve,
              style: clone(e.style), waypoints: (e.waypoints || []).map(function (p) { return [p[0], p[1]]; }) };
          })
        };
      }
      function setModel(m, opts) {
        finishEdit(false);
        drag = null;
        model = normModel(m);
        clearSel(); hoverNid = '';
        fillShapeOptions();
        syncToolUi();
        render();
        syncSide();
      }
      function beforeSave() { finishEdit(true); }
      function beforeOp() { finishEdit(false); }
      function focus() { /* 画布不自动抢焦点，避免误触快捷键 */ }
      function insertAt(kind, x, y, text) {
        if (ro) return '';
        const k = SHAPE_KEYS.indexOf(kind) >= 0 ? kind : 'rect';
        const sz = KIND_SIZE[k] || [140, 60];
        O.snap();
        const n = { id: nid('n'), kind: k, text: text == null ? (KIND_TEXT[k] || '') : String(text),
          x: r1(num(x, 0)), y: r1(num(y, 0)), w: sz[0], h: sz[1], style: cleanNodeStyle(k, null) };
        model.nodes.push(n);
        O.afterChange();
        render();
        syncSide();
        return n.id;
      }

      /* ---------- 事件绑定 ---------- */
      const tplSel = q('#bdTpl');
      if (tplSel) tplSel.addEventListener('change', function () {
        const v = tplSel.value;
        tplSel.value = '';
        if (!v || ro) return;
        applyTemplate(v);
      });
      tbEl.addEventListener('click', function (ev) {
        const b = (ev.target && ev.target.closest) ? ev.target.closest('button') : null;
        if (!b) return;
        const cmd = b.getAttribute('data-bcmd');
        if (cmd === 'fit') { fit(); return; }
        if (cmd === 'zoom-in') { zoomBy(1.25); return; }
        if (cmd === 'zoom-out') { zoomBy(0.8); return; }
        if (cmd === 'export-svg') { exportSvg(); return; }
        if (cmd === 'export-png') { exportPng(); return; }
        if (b.id === 'bdLink') { setTool(tool === 'link' ? 'select' : 'link'); return; }
        if (b.id === 'bdPan') { setTool(tool === 'pan' ? 'select' : 'pan'); return; }
        if (b.id === 'bdAdd') { insertShape(); return; }
        if (cmd === 'undo') { if (!ro) { finishEdit(true); O.undo(); } return; }
        if (cmd === 'redo') { if (!ro) { finishEdit(true); O.redo(); } return; }
      });

      sideEl.addEventListener('change', function (ev) {
        const t = ev.target;
        if (!t || !t.id || ro) return;
        const id = t.id, v = t.value;
        if (id === 'bdIMode') { applyMode(v); return; }
        if (id === 'bdIBg') { setCanvas({ bg: normHex(v, '#FFFFFF') }); return; }
        if (id === 'bdIGrid') { setCanvas({ grid: !!t.checked }); return; }
        if (id === 'bdIShape') { if (v) nodeStyle({ kind: v }); return; }
        if (id === 'bdIFill') { nodeStyle({ fill: normHex(v, '#EEF4F1') }); return; }
        if (id === 'bdIFillNone') { toggleNodeNone('fill', !!t.checked); return; }
        if (id === 'bdIStroke') { nodeStyle({ stroke: normHex(v, '#2E4642') }); return; }
        if (id === 'bdIStrokeNone') { toggleNodeNone('stroke', !!t.checked); return; }
        if (id === 'bdIBw') { if (v) nodeStyle({ strokeWidth: num(v, 1.5) }); return; }
        if (id === 'bdIDash') { nodeStyle({ dash: !!t.checked }); return; }
        if (id === 'bdITextColor') { nodeStyle({ color: normHex(v, '#1F2933') }); return; }
        if (id === 'bdIFs') { nodeStyle({ fontSize: Math.round(num(v, 14)) }); return; }
        if (id === 'bdILabel') { edgeLabel(v); return; }
        if (id === 'bdICurve') { edgeStyle({ curve: v }); return; }
        if (id === 'bdIStroke2') { edgeStyle({ stroke: normHex(v, '#2E4642') }); return; }
        if (id === 'bdIBw2') { edgeStyle({ strokeWidth: num(v, 1.5) }); return; }
        if (id === 'bdIDash2') { edgeStyle({ dash: !!t.checked }); return; }
        if (id === 'bdIArrowS') { edgeStyle({ arrowStart: !!t.checked }); return; }
        if (id === 'bdIArrowE') { edgeStyle({ arrowEnd: !!t.checked }); return; }
      });

      sideEl.addEventListener('click', function (ev) {
        const b = (ev.target && ev.target.closest) ? ev.target.closest('[data-bact]') : null;
        if (!b) return;
        const act = b.getAttribute('data-bact');
        if (act === 'fit') { fit(); return; }
        if (ro) return;
        if (act === 'clear') { applyTemplate('blank'); return; }
        if (act === 'del') { deleteSelection(); return; }
        if (act === 'bold') { toggleNodeBool('bold'); return; }
        if (act === 'italic') { toggleNodeBool('italic'); return; }
        if (act.indexOf('align-') === 0) { nodeStyle({ align: act.slice(6) }); return; }
        if (act === 'up') { reorderSel(1); return; }
        if (act === 'down') { reorderSel(-1); return; }
        if (act === 'edit-text') { if (selNodes.length === 1) editNode(selNodes[0]); return; }
        if (act === 'edit-label') { if (selEdges.length === 1) editEdgeLabel(selEdges[0]); return; }
      });

      svg.addEventListener('pointerdown', onDown);
      svg.addEventListener('dblclick', onDbl);
      svg.addEventListener('wheel', onWheel, { passive: false });
      svg.addEventListener('contextmenu', function (ev) { ev.preventDefault(); });
      window.addEventListener('pointermove', onMove);
      window.addEventListener('pointerup', onUp);
      window.addEventListener('pointercancel', onUp);

      function destroy() {
        destroyed = true;
        finishEdit(false);
        drag = null;
        window.removeEventListener('pointermove', onMove);
        window.removeEventListener('pointerup', onUp);
        window.removeEventListener('pointercancel', onUp);
      }

      fillShapeOptions();
      syncToolUi();
      if (model.nodes.length) fit(); else render();
      syncSide();

      return {
        getModel: getModel,
        setModel: setModel,
        focus: focus,
        beforeSave: beforeSave,
        beforeOp: beforeOp,
        onKey: onKey,
        onEscape: onEscape,
        destroy: destroy,
        board: {
          templates: TPLS,
          shapes: SHAPES,
          modes: MODE_NAME,
          applyTemplate: applyTemplate,
          insertAt: insertAt,
          exportSvg: exportSvg,
          exportPng: exportPng,
          fit: fit,
          zoomBy: zoomBy,
          getView: function () { return { x: view.x, y: view.y, k: view.k }; },
          setView: function (v) {
            if (!isObj(v)) return;
            view.x = num(v.x, view.x); view.y = num(v.y, view.y);
            view.k = clamp(num(v.k, view.k), 0.25, 3);
            render();
          },
          selection: function () { return { nodes: selNodes.slice(), edges: selEdges.slice() }; },
          select: function (nodes, edges) {
            selNodes = Array.isArray(nodes) ? nodes.slice() : [];
            selEdges = Array.isArray(edges) ? edges.slice() : [];
            pruneSel();
            syncSide();
            render();
          },
          getTool: function () { return tool; },
          setTool: setTool,
          isEditing: function () { return !!editing; }
        }
      };
    }
  };
})();
