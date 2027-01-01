/* 归墟 v0.23.1 · 图片悬浮工具栏定位（positionFigBar）纯逻辑单测（Node，无浏览器）
 * 从 web/body-edit.js 原样抽取 positionFigBar，在 vm 沙箱里用假 rect 驱动：
 *  N1  上方空间充足 → 仍贴图片上方 10px（原行为不变），水平居中
 *  N2  上方放不下 + 有图注 → 放到图注文字下方 10px（不再压在字上）
 *  N3  描述 / 图注编辑框更高（figcaption）→ 同样放在编辑框下方，不压文字
 *  N4  隐藏的图注（rect 高 0）忽略 → 回退贴图片下方 10px（原行为）
 *  N5  无图注 → 贴图片下方 10px（与原 r.bottom + 10 一致）
 *  N6  上下都放不下（小视口）→ 回退编辑区顶部 = pane.top + 56（只压图片，不压图注）
 *  N7  图片在编辑区顶部只露一点点（img 底 < paneTop+56）→ 浮条隐藏并关闭弹出层
 *  N8  水平夹取：图片很靠左 / 很靠右时 left 落在 [8, innerWidth - 条宽 - 8]
 *  N9  选中的图不在编辑区（article.contains 为 false）→ clearFigSel 兜底
 *  N10 未选图片 / 裁剪中 → 浮条隐藏
 * 运行：node tests/test_figbar_pos_v0231.js
 */
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const src = fs.readFileSync(path.join(__dirname, '..', 'web', 'body-edit.js'), 'utf8');
const a = src.indexOf('function positionFigBar() {');
const b = src.indexOf('  function selectFig(fig) {', a);
if (a < 0 || b < 0) throw new Error('未找到 positionFigBar 函数');
const fnSrc = src.slice(a, b).replace(/\n\s*$/, '');

const PASS = [];
const FAIL = [];
function check(name, cond, extra) {
  (cond ? PASS : FAIL).push(name);
  console.log((cond ? 'PASS ' : 'FAIL ') + name + (cond || extra === undefined ? '' : ' :: ' + JSON.stringify(extra)));
}

function mkCtx() {
  const calls = { clear: 0, close: 0 };
  const bar = { hidden: false, offsetWidth: 481, offsetHeight: 40, style: {} };
  const ctx = {
    Math: Math,
    figBar: bar,
    figCrop: null,
    cur: null,
    paneTop: 86,
    clearFigSel: () => { calls.clear++; },
    closeFigPops: () => { calls.close++; },
    window: { innerHeight: 871, innerWidth: 1584 },
    document: {
      querySelector: (sel) => (sel === '#detailPane' ? { getBoundingClientRect: () => ({ top: ctx.paneTop }) } : null),
    },
    calls: calls,
    bar: bar,
  };
  vm.createContext(ctx);
  vm.runInContext(fnSrc, ctx);
  return ctx;
}

function figOf(o) {
  const img = { getBoundingClientRect: () => o.img };
  const caps = (o.caps || []).map(c => ({
    getBoundingClientRect: () => ({ top: c.t, bottom: c.b, height: c.h == null ? Math.max(0, c.b - c.t) : c.h }),
  }));
  return {
    querySelector: (sel) => (sel === 'img' ? img : null),
    querySelectorAll: (sel) => (sel === 'figcaption' ? caps : []),
  };
}

function run(ctx, o) {
  /* 默认视口 / 编辑区顶部与真实 E2E 一致；每次重置，避免上一用例的 vh 污染下一用例 */
  ctx.window.innerHeight = o.vh != null ? o.vh : 871;
  ctx.window.innerWidth = o.vw != null ? o.vw : 1584;
  ctx.paneTop = o.paneTop != null ? o.paneTop : 86;
  ctx.bar.hidden = false;
  ctx.bar.style = {};
  ctx.calls.clear = 0;
  ctx.calls.close = 0;
  ctx.figCrop = o.figCrop || null;
  if (o.noSel) ctx.cur = { selFig: null, article: { contains: () => true } };
  else ctx.cur = { selFig: figOf(o), article: { contains: () => o.inArticle !== false } };
  vm.runInContext('positionFigBar()', ctx);
  return {
    top: parseInt(ctx.bar.style.top, 10),
    left: parseInt(ctx.bar.style.left, 10),
    hidden: ctx.bar.hidden,
    clear: ctx.calls.clear,
    close: ctx.calls.close,
  };
}

const ctx = mkCtx();

/* N1 上方空间充足 → 图片上方 10px（原行为不变） */
let r = run(ctx, { img: { top: 386, bottom: 667, left: 629, width: 603 }, caps: [{ t: 675, b: 716 }] });
check('N1 上方空间充足：仍贴图片上方 10px（top = img.top - 40 - 10），水平居中（left = 690）',
  r.hidden === false && r.top === 336 && r.left === 690, r);

/* N2 上方放不下 + 有图注 → 图注文字下方 10px */
r = run(ctx, { img: { top: 146, bottom: 427, left: 629, width: 603 }, caps: [{ t: 435, b: 476 }] });
check('N2 上方放不下 + 有图注：放到图注底 + 10px（不压图注文字）', r.hidden === false && r.top === 486, r);

/* N3 描述 / 图注编辑框（更高的 figcaption）→ 编辑框下方 10px */
r = run(ctx, { img: { top: 146, bottom: 427, left: 629, width: 603 }, caps: [{ t: 0, b: 0, h: 0 }, { t: 435, b: 544 }] });
check('N3 编辑框更高（多个 figcaption 取底边最大且忽略隐藏的）：放到编辑框底 + 10px', r.hidden === false && r.top === 554, r);

/* N4 隐藏的图注（rect 高 0）忽略 → 图片下方 10px */
r = run(ctx, { img: { top: 146, bottom: 427, left: 629, width: 603 }, caps: [{ t: 0, b: 0, h: 0 }] });
check('N4 图注隐藏（rect 高 0）：忽略，回退图片底 + 10px（原行为）', r.hidden === false && r.top === 437, r);

/* N5 无图注 → 图片下方 10px（与原 r.bottom + 10 一致） */
r = run(ctx, { img: { top: 146, bottom: 427, left: 629, width: 603 }, caps: [] });
check('N5 无图注：贴图片下方 10px = 原 r.bottom + 10 行为', r.hidden === false && r.top === 437, r);

/* N6 上下都放不下（小视口）→ 回退编辑区顶部 minTop = paneTop + 56 */
r = run(ctx, { vh: 380, img: { top: 146, bottom: 405, left: 598, width: 555 }, caps: [{ t: 413, b: 454 }] });
check('N6 上下都放不下（vh=380）：回退编辑区顶部 paneTop+56（只压图片，不压图注）', r.hidden === false && r.top === 142, r);

/* N7 图片几乎滚出编辑区顶部 → 隐藏 + closeFigPops */
r = run(ctx, { img: { top: 20, bottom: 100, left: 629, width: 603 }, caps: [{ t: 108, b: 150 }] });
check('N7 图片底边在编辑区顶部之上（< paneTop+56）：浮条隐藏并关闭弹出层',
  r.hidden === true && r.close === 1, r);

/* N8 水平夹取 */
r = run(ctx, { img: { top: 386, bottom: 667, left: 10, width: 100 }, caps: [] });
const leftMin = r.left;
r = run(ctx, { img: { top: 386, bottom: 667, left: 1500, width: 80 }, caps: [] });
check('N8 水平夹取：图片很靠左 left=8、很靠右 left=innerWidth-条宽-8=1095',
  leftMin === 8 && r.left === 1584 - 481 - 8, { leftMin, leftRight: r.left });

/* N9 选中的图不在编辑区 → clearFigSel 兜底 */
r = run(ctx, { img: { top: 386, bottom: 667, left: 629, width: 603 }, inArticle: false });
check('N9 选中的图不在编辑区：调用 clearFigSel 兜底（不定位）', r.clear === 1 && ctx.bar.style.top === undefined, r);

/* N10 未选图片 / 裁剪中 → 隐藏 */
r = run(ctx, { noSel: true });
check('N10 未选图片：浮条隐藏', r.hidden === true && ctx.bar.style.top === undefined, r);
r = run(ctx, { figCrop: { img: {} }, img: { top: 386, bottom: 667, left: 629, width: 603 } });
check('N10 裁剪中（figCrop 存在）：浮条隐藏', r.hidden === true && ctx.bar.style.top === undefined, r);

console.log('\nPASS=' + PASS.length + ' FAIL=' + FAIL.length);
process.exit(FAIL.length ? 1 : 0);
