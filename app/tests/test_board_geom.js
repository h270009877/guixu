/* v0.19.0 board geometry / model / export unit test (Node, no browser).
   Loads app/web/office-board.js (top level only touches window.OfficeEditors),
   checks OE.board._geom pure functions used by the board editor. */
'use strict';
const fs = require('fs'), path = require('path'), vm = require('vm');
const src = fs.readFileSync(path.join(__dirname, '..', 'web', 'office-board.js'), 'utf8');
const ctx = { console, window: {} };
vm.createContext(ctx);
vm.runInContext(src, ctx);
const B = ctx.window.OfficeEditors && ctx.window.OfficeEditors.board;
const G = B && B._geom;
let pass = 0, fail = 0;
function check(name, cond, extra) {
  if (cond) pass++; else { fail++; console.log('FAIL', name, extra === undefined ? '' : String(extra).slice(0, 400)); }
}
const noBad = s => typeof s === 'string' && s.length > 0 && !/undefined|NaN/.test(s);

check('OE.board exposed with _geom & templates', !!(G && typeof G.templates === 'function' && typeof G.edgeGeom === 'function' &&
  typeof G.normModel === 'function' && typeof G.boardSvgText === 'function' && typeof G.shapeMarkup === 'function'), typeof G);

if (G) {
  /* ---------- templates ---------- */
  const T = G.templates();
  check('templates: arch / flow / free', !!(T.arch && T.flow && T.free) && T.arch.mode === 'arch' && T.flow.mode === 'flow' && T.free.mode === 'free');
  check('templates: arch 13 nodes / 12 edges', T.arch.nodes.length === 13 && T.arch.edges.length === 12, [T.arch.nodes.length, T.arch.edges.length]);
  check('templates: flow 6 nodes / 6 edges', T.flow.nodes.length === 6 && T.flow.edges.length === 6, [T.flow.nodes.length, T.flow.edges.length]);
  check('templates: free 6 nodes / 3 curved edges', T.free.nodes.length === 6 && T.free.edges.length === 3 &&
    T.free.edges.every(e => e.curve === 'curved'), T.free.edges.map(e => e.curve));
  const tArch = G.normModel({ title: 'A', mode: 'arch', nodes: JSON.parse(JSON.stringify(T.arch.nodes)), edges: JSON.parse(JSON.stringify(T.arch.edges)) });
  check('templates roundtrip normModel keeps all arch nodes/edges/ids', tArch.nodes.length === 13 && tArch.edges.length === 12 &&
    tArch.nodes.every(n => /^n_/.test(n.id)) && tArch.edges.every(e => /^e_/.test(e.id)), [tArch.nodes.length, tArch.edges.length]);
  const ids = new Set(tArch.nodes.map(n => n.id));
  check('templates: every edge endpoint exists in nodes', tArch.edges.every(e => (!e.from.node || ids.has(e.from.node)) && (!e.to.node || ids.has(e.to.node))));
  check('templates: flow has diamond decision & dashed branch', T.flow.nodes.some(n => n.kind === 'diamond') &&
    T.flow.edges.some(e => e.style.dash) && T.flow.edges.some(e => e.text === '是') && T.flow.edges.some(e => e.text === '否'));
  check('templates: arch has 3 group containers & 3 cylinders', T.arch.nodes.filter(n => n.kind === 'group').length === 3 &&
    T.arch.nodes.filter(n => n.kind === 'cylinder').length === 3);

  /* ---------- normModel sanitisation ---------- */
  const dirty = G.normModel({
    title: 'x'.repeat(200), mode: 'weird', canvas: { w: 50, h: 99999, bg: 'red', grid: false },
    nodes: [
      { id: 'bad id!', kind: 'star', text: 'a\r\nb', x: 'NaN', y: 10, w: 5, h: 99999, style: { fill: 'red', stroke: 'none', strokeWidth: 99, fontSize: 4, bold: 1, align: 'justify', color: '#abc' } },
      { id: 'n_ok', kind: 'diamond', text: 'T', x: 100, y: 100, w: 100, h: 80, style: { dash: true, fontSize: 999, fill: 'transparent', strokeWidth: 0 } },
      { id: 'n_ok', kind: 'note', text: 'dup id', x: 0, y: 0, w: 100, h: 80 },
      { kind: 'group', text: 'g', x: 0, y: 0, w: 300, h: 200 }
    ],
    edges: [
      { id: 'e_1', from: { node: 'n_ok', port: 'x' }, to: { node: 'missing' }, text: 'bad', curve: 'wavy' },
      { id: 'e_2', from: { node: 'n_ok', port: 't' }, to: { x: 500, y: 400 }, text: 'L'.repeat(300), curve: 'wavy',
        style: { stroke: 'blue', strokeWidth: 99, dash: 1, arrowStart: 1, arrowEnd: false }, waypoints: [[1, 2], [3, 'x'], [4, 5], [6, 7], [8, 9], [10, 11], [12, 13], [14, 15], [16, 17], [18, 19], [20, 21], [22, 23], [24, 25]] },
      { id: 'e_3', from: { x: 1, y: 2 }, to: { node: 'n_ok', port: 'l' }, curve: 'straight' },
      { id: 'e_4', from: { node: 'n_ok' }, to: { node: 'n_ok' }, waypoints: 'no' }
    ]
  });
  check('normModel: mode fallback free, title ≤120, canvas clamped', dirty.mode === 'free' && dirty.title.length === 120 &&
    dirty.canvas.w === 320 && dirty.canvas.h === 6000 && dirty.canvas.bg === '#FFFFFF' && dirty.canvas.grid === false, dirty.canvas);
  check('normModel: 4 nodes kept, bad id/dup id replaced with unique n_*', dirty.nodes.length === 4 &&
    dirty.nodes.every(n => /^n_[A-Za-z0-9_:-]+$/.test(n.id)) && new Set(dirty.nodes.map(n => n.id)).size === 4);
  const n0 = dirty.nodes[0];
  check('normModel: bad kind→rect, NaN x→0, size clamped 24.., text CRLF→LF', n0.kind === 'rect' && n0.x === 0 && n0.w === 24 && n0.h === 1600 &&
    n0.text === 'a\nb' && typeof n0.style.fill === 'string', n0);
  check('normModel: style clamped (fill red→default #EEF4F1, stroke none→"", sw 99→12, fs 4→8, bold bool, align justify→center, #abc→#AABBCC)',
    n0.style.fill === '#EEF4F1' && n0.style.stroke === '' && n0.style.strokeWidth === 12 && n0.style.fontSize === 8 &&
    n0.style.bold === true && n0.style.align === 'center' && n0.style.color === '#AABBCC', n0.style);
  const n1 = dirty.nodes[1], n3 = dirty.nodes[3];
  check('normModel: fill transparent→"", sw 0→0.5, fs 999→48, dash true', n1.style.fill === '' && n1.style.strokeWidth === 0.5 && n1.style.fontSize === 48 && n1.style.dash === true, n1.style);
  check('normModel: group defaults dash/bold/left; text defaults no fill/stroke', n3.style.dash === true && n3.style.bold === true && n3.style.align === 'left' &&
    G.cleanNodeStyle('text', null).fill === '' && G.cleanNodeStyle('text', null).fontSize === 16);
  check('normModel: edge with missing node dropped (e_1), rest kept', dirty.edges.length === 3 && dirty.edges.every(e => e.id !== 'e_1'), dirty.edges.map(e => e.id));
  const e2 = dirty.edges[0];
  check('normModel: edge valid port t kept, curve wavy→orthogonal, text ≤200, free endpoint coords kept',
    e2.id === 'e_2' && e2.from.port === 't' && e2.curve === 'orthogonal' && e2.text.length === 200 && e2.to.x === 500 && e2.to.y === 400, e2);
  const e2raw = dirty.edges.find(e => e.id !== 'e_2' && e.waypoints && e.waypoints.length) || dirty.edges.find(e => e.waypoints.length > 2);
  check('normModel: edge style clamped (stroke blue→default, sw 99→10, dash/arrowStart bool, arrowEnd false kept), waypoints ≤12 numeric only',
    e2.style.stroke === '#2E4642' && e2.style.strokeWidth === 10 && e2.style.dash === true && e2.style.arrowStart === true && e2.style.arrowEnd === false && e2.waypoints.length === 12 && e2.waypoints[0][0] === 1 && e2.waypoints[1][0] === 4, [e2.style, e2.waypoints]);
  const e3 = dirty.edges.find(e => e.curve === 'straight');
  check('normModel: free→node edge kept, straight curve kept', !!e3 && e3.from.x === 1 && e3.to.node === 'n_ok' && e3.to.port === 'l', e3);
  const e4 = dirty.edges.find(e => e !== e2 && e !== e3);
  check('normModel: self-loop edge kept, bad waypoints string→[]', !!e4 && Array.isArray(e4.waypoints) && e4.waypoints.length === 0, e4);
  const wpModel = G.normModel({ edges: [
    { from: { x: 0, y: 0 }, to: { x: 100, y: 0 }, waypoints: [[1, 2], [3, 'x'], [4, 5], [6, 7], [8, 9], [10, 11], [12, 13], [14, 15], [16, 17], [18, 19], [20, 21], [22, 23], [24, 25], [26, 27]] }
  ] });
  check('normModel: waypoints filtered invalid & capped at 12', wpModel.edges[0].waypoints.length === 12 && wpModel.edges[0].waypoints[1][0] === 4, wpModel.edges[0].waypoints.length);

  /* ---------- shapeMarkup ---------- */
  const kinds = ['rect', 'roundRect', 'ellipse', 'diamond', 'parallelogram', 'cylinder', 'document', 'hexagon', 'note', 'text', 'group'];
  const st = G.cleanNodeStyle('rect', null);
  check('shapeMarkup: all 11 kinds render clean SVG (no undefined/NaN)', kinds.every(k => noBad(G.shapeMarkup(k, 140, 60, G.cleanNodeStyle(k, null))) &&
    noBad(G.shapeMarkup(k, 140, 60, G.cleanNodeStyle(k, null)))), kinds.map(k => G.shapeMarkup(k, 140, 60, G.cleanNodeStyle(k, null))).join('').slice(0, 200));
  check('shapeMarkup: diamond polygon / cylinder ellipse / note path + fold / group divider / text hit only',
    G.shapeMarkup('diamond', 100, 80, st).includes('<polygon') && G.shapeMarkup('cylinder', 100, 80, st).includes('<ellipse') &&
    (G.shapeMarkup('note', 100, 80, st).match(/<path/g) || []).length >= 2 && G.shapeMarkup('group', 200, 120, st).includes('<line') &&
    G.shapeMarkup('text', 100, 40, G.cleanNodeStyle('text', null)).includes('stroke="none"'), '');
  check('shapeMarkup: dash adds stroke-dasharray; empty fill → fill="none"',
    G.shapeMarkup('rect', 100, 50, G.cleanNodeStyle('rect', { dash: true, fill: '', stroke: '' })).includes('stroke-dasharray') &&
    G.shapeMarkup('rect', 100, 50, G.cleanNodeStyle('rect', { fill: '', stroke: '' })).includes('fill="none"'), '');

  /* ---------- nodeTextMarkup ---------- */
  const longCn = '这是一段非常非常长的中文说明文字用来验证自动换行是否会把长文本拆成多行显示在节点内部';
  const mk = G.nodeTextMarkup({ kind: 'roundRect', w: 140, h: 60, text: longCn, style: G.cleanNodeStyle('roundRect', { bold: true, italic: true, align: 'right', fontSize: 14 }) });
  check('nodeTextMarkup: wraps long Chinese text into multiple tspans, keeps bold/italic/anchor=end',
    (mk.match(/<tspan/g) || []).length >= 3 && mk.includes('font-weight="700"') && mk.includes('font-style="italic"') && mk.includes('text-anchor="end"'), mk.slice(0, 200));
  const esc = G.nodeTextMarkup({ kind: 'rect', w: 160, h: 60, text: 'A<B>&"C"', style: st });
  check('nodeTextMarkup: escapes XML special chars, empty text → ""', esc.includes('A&lt;B&gt;&amp;&quot;C&quot;') && G.nodeTextMarkup({ kind: 'rect', w: 100, h: 50, text: '', style: st }) === '', esc.slice(0, 200));

  /* ---------- edgeGeom ---------- */
  const mkMap = (nodes) => { const m = {}; nodes.forEach(n => { m[n.id] = n; }); return m; };
  const A = { id: 'n_a', kind: 'rect', text: 'A', x: 0, y: 0, w: 100, h: 60, style: st };
  const B = { id: 'n_b', kind: 'rect', text: 'B', x: 300, y: 0, w: 100, h: 60, style: st };
  const map = mkMap([A, B]);
  const eo = { from: { node: 'n_a', port: 'r' }, to: { node: 'n_b', port: 'l' }, curve: 'orthogonal' };
  const go = G.edgeGeom(eo, map);
  const axis = go.pts.every((p, i) => i === 0 || Math.abs(p[0] - go.pts[i - 1][0]) < 0.01 || Math.abs(p[1] - go.pts[i - 1][1]) < 0.01);
  check('edgeGeom orthogonal r→l: starts at A right port (100,30), ends at B left port (300,30), axis-aligned segments',
    go.pts[0][0] === 100 && go.pts[0][1] === 30 && go.pts[go.pts.length - 1][0] === 300 && go.pts[go.pts.length - 1][1] === 30 && axis && go.d.startsWith('M'), go);
  check('edgeGeom orthogonal: label midpoint near (200,30)', Math.abs(go.label[0] - 200) < 2 && Math.abs(go.label[1] - 30) < 2, go.label);
  const auto = { from: { node: 'n_a', port: '' }, to: { node: 'n_b', port: '' }, curve: 'orthogonal' };
  const ga = G.edgeGeom(auto, map);
  check('edgeGeom auto ports: picks r on A and l on B', ga.pts[0][0] === 100 && ga.pts[0][1] === 30 && ga.pts[ga.pts.length - 1][0] === 300, ga.pts);
  const gs = G.edgeGeom(Object.assign({}, auto, { curve: 'straight' }), map);
  check('edgeGeom straight: single segment M..L', gs.pts.length === 2 && gs.d.includes(' L') && !gs.d.includes(' C'), gs.d);
  const gc = G.edgeGeom(Object.assign({}, auto, { curve: 'curved' }), map);
  check('edgeGeom curved: cubic bezier path (C) with positive control offsets', gc.d.includes(' C') && gc.label[0] > 60 && gc.label[0] < 340, gc);
  const C = { id: 'n_c', kind: 'rect', text: 'C', x: 0, y: 200, w: 100, h: 60, style: st };
  const map3 = mkMap([A, B, C]);
  const gdown = G.edgeGeom({ from: { node: 'n_a', port: '' }, to: { node: 'n_c', port: '' }, curve: 'orthogonal' }, map3);
  check('edgeGeom auto ports top→bottom: b on A and t on C', gdown.pts[0][1] === 60 && gdown.pts[0][0] === 50 && gdown.pts[gdown.pts.length - 1][1] === 200, gdown.pts);
  const gwp = G.edgeGeom({ from: { node: 'n_a', port: 'r' }, to: { node: 'n_b', port: 'l' }, curve: 'orthogonal', waypoints: [[200, 150]] }, map);
  const hasWp = gwp.pts.some(p => Math.abs(p[0] - 200) < 0.01 && Math.abs(p[1] - 150) < 0.01);
  check('edgeGeom waypoints: route passes through waypoint (200,150), still axis-aligned', hasWp && gwp.pts.every((p, i) => i === 0 || Math.abs(p[0] - gwp.pts[i - 1][0]) < 0.01 || Math.abs(p[1] - gwp.pts[i - 1][1]) < 0.01), gwp.pts);
  const gfree = G.edgeGeom({ from: { node: 'n_a', port: '' }, to: { x: 260, y: 200 }, curve: 'orthogonal' }, map);
  check('edgeGeom free endpoint: ends exactly at (260,200)', gfree.pts[gfree.pts.length - 1][0] === 260 && gfree.pts[gfree.pts.length - 1][1] === 200, gfree.pts);
  check('edgeGeom dangling node returns null', G.edgeGeom({ from: { node: 'n_a' }, to: { node: 'n_zzz' } }, map) === null, '');

  /* ---------- edgeSvg / arrows ---------- */
  const eoFull = { id: 'e_x', from: { node: 'n_a', port: 'r' }, to: { node: 'n_b', port: 'l' }, text: '读<写', curve: 'orthogonal',
    style: { stroke: '#C0392B', strokeWidth: 2, dash: true, arrowStart: true, arrowEnd: true }, waypoints: [] };
  const eNoArrow = G.edgeGeom(Object.assign({}, eoFull, { style: { stroke: '#C0392B', strokeWidth: 2, dash: true, arrowStart: false, arrowEnd: false } }), map);
  check('edgeGeom ignores style arrows (only geometry)', !!eNoArrow && eNoArrow.d === go.d, '');
  check('edgeGeom geometry changes when nodes move (follows node)', (() => {
    const B2 = Object.assign({}, B, { x: 420 });
    const g2 = G.edgeGeom(eo, mkMap([A, B2]));
    return g2.pts[g2.pts.length - 1][0] === 420 && g2.pts[g2.pts.length - 1][1] === 30;
  })(), '');

  /* ---------- boardBounds / boardSvgText ---------- */
  const bnd = G.boardBounds(tArch, 0);
  check('boardBounds: arch template bounds cover all nodes (x 80..1060, y 80..710)', bnd.x === 80 && bnd.y === 80 && bnd.x + bnd.w === 1060 && bnd.y + bnd.h === 710, bnd);
  const bnd2 = G.boardBounds({ nodes: [], edges: [{ from: { x: -20, y: 10 }, to: { x: 200, y: 300 } }] }, 10);
  check('boardBounds: includes free endpoints, applies padding', bnd2.x === -30 && bnd2.y === 0 && bnd2.x + bnd2.w === 210 && bnd2.y + bnd2.h === 310, bnd2);
  const bndEmpty = G.boardBounds({ nodes: [], edges: [] }, 40);
  check('boardBounds: empty board falls back to 1280x800 canvas + padding', bndEmpty.w === 1360 && bndEmpty.h === 880, bndEmpty);
  const svgText = G.boardSvgText({ title: '导出测试', mode: 'flow', nodes: T.flow.nodes, edges: T.flow.edges });
  check('boardSvgText: well-formed standalone SVG (starts xml/svg, has style & viewBox, ends </svg>)',
    svgText.startsWith('<?xml') && svgText.includes('<svg xmlns="http://www.w3.org/2000/svg"') && svgText.includes('<style>') &&
    svgText.includes('viewBox="') && svgText.trim().endsWith('</svg>') && !/undefined|NaN/.test(svgText), svgText.slice(0, 200));
  check('boardSvgText: contains node labels (开始/提交报销申请/主管审批通过？/财务打款/修改申请单/归档结束) and edge labels 是/否/重新提交',
    ['开始', '提交报销申请', '主管审批通过？', '财务打款', '修改申请单', '归档结束', '是', '否', '重新提交'].every(s => svgText.includes(s)), '');
  check('boardSvgText: hides hit layers in export CSS & keeps arrowheads (fill paths)', svgText.includes('.bd-hit,.bd-edge-hit{display:none}') &&
    (svgText.match(/<path /g) || []).length >= T.flow.edges.length, '');
  const svgEsc = G.boardSvgText({ nodes: [{ id: 'n_1', kind: 'rect', x: 0, y: 0, w: 120, h: 60, text: 'X<&>Y' }], edges: [] });
  check('boardSvgText: escapes text & no raw X<&>Y', svgEsc.includes('X&lt;&amp;&gt;Y') && !svgEsc.includes('X<&>Y'), '');
  const svgEmpty = G.boardSvgText({});
  check('boardSvgText: empty model still yields SVG with background rect', svgEmpty.includes('<rect') && svgEmpty.includes('<svg') && !/NaN/.test(svgEmpty), '');
}
console.log('PASS=' + pass + ' FAIL=' + fail);
process.exit(fail ? 1 : 0);
