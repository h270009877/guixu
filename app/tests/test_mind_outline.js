/* v0.18.0 mind outline unit test (Node, no browser).
   Loads app/web/office-mind.js (top level only touches window.OfficeEditors),
   checks OE.mind.outline.md / OE.mind.outline.escape pure functions. */
'use strict';
const fs = require('fs'), path = require('path'), vm = require('vm');
const src = fs.readFileSync(path.join(__dirname, '..', 'web', 'office-mind.js'), 'utf8');
const ctx = { console, window: {} };
vm.createContext(ctx);
vm.runInContext(src, ctx);
const O = ctx.window.OfficeEditors && ctx.window.OfficeEditors.mind && ctx.window.OfficeEditors.mind.outline;
let pass = 0, fail = 0;
function check(name, cond, extra) {
  if (cond) pass++; else { fail++; console.log('FAIL', name, extra === undefined ? '' : String(extra).slice(0, 400)); }
}
check('OE.mind.outline exports md / escape', !!(O && typeof O.md === 'function' && typeof O.escape === 'function'), typeof O);
if (O) {
  const model = {
    title: 'X',
    root: { id: 'n_root', title: 'X', children: [
      { title: 'A *b*', children: [] },
      { title: 'C', children: [
        { title: 'C1', children: [{ title: 'C1a', children: [] }] },
        { title: 'C2', children: [] }
      ] }
    ] }
  };
  const md = O.md(model);
  const expectMd = '# X\n- A \\*b\\*\n- C\n  - C1\n    - C1a\n  - C2\n';
  check('outline: root as h1, branches indented by 2 spaces per level', md === expectMd, md);
  check('outline: trailing newline', md.slice(-1) === '\n', JSON.stringify(md.slice(-4)));
  const one = O.md({ title: 'S', root: { title: 'S', children: [] } });
  check('outline: no branches -> only heading line', one === '# S\n', one);
  const noRoot = O.md({ title: 'T' });
  check('outline: missing root falls back to title', noRoot === '# T\n', noRoot);
  const weird = O.md({ root: { title: 'a`b_c[d]<e>|f~g\\h', children: [{ title: 'x\ny\tz', children: [] }] } });
  check('outline: inline markdown symbols escaped', weird === '# a\\`b\\_c\\[d\\]\\<e\\>\\|f\\~g\\\\h\n- x y z\n', weird);
  check('escape: leading # - + >', O.escape('# H') === '\\# H' && O.escape('- i') === '\\- i' &&
    O.escape('+ i') === '\\+ i' && O.escape('> q') === '\\> q', O.escape('# H'));
  check('escape: leading number. / number) but not mid-sentence', O.escape('1. first') === '1\\. first' &&
    O.escape('2) second') === '2\\) second' && O.escape('v 1.2') === 'v 1.2', O.escape('1. first'));
  check('escape: plain text and non-leading symbols untouched', O.escape('abc 2026') === 'abc 2026' &&
    O.escape('a-b c+d') === 'a-b c+d' && O.escape('') === '' && O.escape(null) === '', O.escape('a-b c+d'));
  const full = O.md({ root: { title: 'R', note: 'n', link: 'https://x.test', markers: ['priority_1'], style: { fillColor: '#fff' },
    summaries: [{ id: 'g_1', title: 's' }], children: [{ title: 'K', note: 'n', children: [] }] } });
  check('outline: extra node attrs do not change outline text', full === '# R\n- K\n', full);
}
console.log('PASS=' + pass + ' FAIL=' + fail);
process.exit(fail ? 1 : 0);
