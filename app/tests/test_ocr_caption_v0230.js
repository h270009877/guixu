// 归墟 v0.23.0 · 图片图注（gx-cap）渲染与前端静态契约单测（node 直接运行，无浏览器）
// 运行：node app/tests/test_ocr_caption.js
const fs = require('fs'), vm = require('vm'), path = require('path');
const WEB = path.join(__dirname, '..', 'web');
const appSrc = fs.readFileSync(path.join(WEB, 'app.js'), 'utf8');
const beSrc = fs.readFileSync(path.join(WEB, 'body-edit.js'), 'utf8');
const cssSrc = fs.readFileSync(path.join(WEB, 'app.css'), 'utf8');
const a = appSrc.indexOf('/* ---------- 详情：Markdown 渲染（本地附件离线展示）');
const b = appSrc.indexOf('const SUM_ST = { draft:');
const ctx = { console };
vm.createContext(ctx);
vm.runInContext(appSrc.match(/function esc\(s\) \{[\s\S]*?\n\}/)[0], ctx);
vm.runInContext(appSrc.slice(a, b), ctx);
let pass = 0, fail = 0;
function check(name, cond, extra) {
  if (cond) pass++; else { fail++; console.log('FAIL', name, extra === undefined ? '' : String(extra).slice(0, 500)); }
}
const ID = 'kb_1';
const imgA = '/api/v1/items/' + ID + '/asset/' + '附件/assets/a.png'.split('/').map(encodeURIComponent).join('/');
const figOpen = '<figure class="md-media md-figure"><img src="' + imgA + '" alt="主图" loading="lazy" decoding="async">';

/* ---------- A. app.js mdToHtml：图注（gx-cap）渲染 ---------- */
let h = ctx.mdToHtml('![主图](附件/assets/a.png)\n<!--gx-cap 木质材质产品精修-->', ID);
check('A1 图注紧跟图片下一行 → figure 内 figcaption.fig-cap-live（可见文字）',
  h === figOpen + '<figcaption class="fig-cap-live">木质材质产品精修</figcaption></figure>', h);
check('A2 无图注的普通图片输出与旧版逐字节一致（不加空 figcaption）',
  ctx.mdToHtml('![主图](附件/assets/a.png)', ID) === figOpen + '</figure>', '');
h = ctx.mdToHtml('<!--gx-img w=480 a=left s=round-->\n![主图](附件/assets/a.png)\n<!--gx-cap 图注甲 -->\n\n正文', ID);
check('A3 gx-img 属性注释 + 图注 + 正文：属性/对齐/样式照旧，图注写入同一 figure，注释行不残留',
  h.indexOf('style="width:480px;max-width:100%"') >= 0 && h.indexOf('fig-st-round') >= 0 && h.indexOf('text-align:left') >= 0
  && h.indexOf('<figcaption class="fig-cap-live">图注甲</figcaption></figure>') >= 0 && h.indexOf('<p>正文</p>') >= 0 && h.indexOf('gx-cap') < 0, h);
h = ctx.mdToHtml('![图](附件/assets/a.png)\n\n<!--gx-cap 隔空行图注 -->', ID);
check('A4 图片与图注之间隔空行也能关联', h.indexOf('<figcaption class="fig-cap-live">隔空行图注</figcaption></figure>') >= 0, h);
h = ctx.mdToHtml('![主图](附件/assets/a.png)\n<!--gx-cap 图注 <b>一</b> & "二" -->', ID);
check('A5 图注 HTML 转义（尖括号 / & / 引号不注入标签）',
  h.indexOf('<figcaption class="fig-cap-live">图注 &lt;b&gt;一&lt;/b&gt; &amp; &quot;二&quot;</figcaption>') >= 0 && h.indexOf('<b>一</b>') < 0, h);
h = ctx.mdToHtml('![主图](附件/assets/a.png)\n<!--gx-cap 第一段 --> 第二 -->', ID);
check('A6 图注文字本身含 --> 也能完整保留（贪婪到行尾结束符）',
  h.indexOf('<figcaption class="fig-cap-live">第一段 --&gt; 第二</figcaption></figure>') >= 0, h);
h = ctx.mdToHtml('<!--gx-cap 孤立图注 -->\n\n正文一段', ID);
check('A7 不紧跟图片的孤立 gx-cap 注释行被忽略（不显示成正文文字）',
  h === '<p>正文一段</p>' && h.indexOf('gx-cap') < 0, h);
h = ctx.mdToHtml('![图](附件/assets/a.png)\n<!--gx-cap 图注甲-->\n\n![图二](附件/assets/a.png)', ID);
check('A8 图注只归属前一张图片，后一张没有图注不会被串用',
  (h.match(/figcaption class="fig-cap-live">图注甲/g) || []).length === 1 && h.split('</figure>')[1].indexOf('figcaption') < 0, h);
h = ctx.mdToHtml('![主图](附件/assets/a.png)\n<!--gx-cap   前后多空格   中间   -->', ID);
check('A9 图注空白规整：首尾去空、连续空白压成一个空格', h.indexOf('<figcaption class="fig-cap-live">前后多空格 中间</figcaption>') >= 0, h);
h = ctx.mdToHtml('[![外链图](附件/assets/a.png)](https://x.test/p.html)\n<!--gx-cap 带链接图的图注-->', ID);
check('A10 外链图（[![alt](src)](href)）同样支持图注',
  h.indexOf('</a><figcaption class="fig-cap-live">带链接图的图注</figcaption></figure>') >= 0, h);
h = ctx.mdToHtml('![图](https://img.test/x.png)\n<!--gx-cap 外链未本地化不显示图注-->', ID);
check('A11 未本地化外链图（p.md-ext-img 占位）不生成图注节点、不残留 gx-cap 文字',
  h.indexOf('figcaption') < 0 && h.indexOf('gx-cap') < 0 && h.indexOf('md-ext-img') >= 0, h);

/* ---------- B. 前端源码静态契约 ---------- */
check('B1 app.js 定义 GX_CAP_RE 且 mdImageBlock 支持 caption 参数',
  /const GX_CAP_RE = \/\^\\s\*<!--\\s\*gx-cap/.test(appSrc) && /function mdImageBlock\(line, itemId, edit, meta, caption\)/.test(appSrc), '');
const altBtn = beSrc.indexOf('data-fig="alt"');
const ocrBtn = beSrc.indexOf('data-fig="ocr"');
const alignBtn = beSrc.indexOf('data-fig="align"');
check('B2 body-edit.js 浮动工具栏：OCR 按钮紧跟在「描述」之后、在「对齐」之前，label 为 OCR',
  altBtn > 0 && ocrBtn > altBtn && alignBtn > ocrBtn && beSrc.slice(ocrBtn, ocrBtn + 520).indexOf('<span>OCR</span>') >= 0
  && beSrc.indexOf('FIG_ICO.ocr') > 0 && beSrc.indexOf("if (act === 'ocr') { closeFigPops(); runFigOcr(); return; }") > 0, '');
check('B3 序列化：图片行下一行写入 <!--gx-cap 文字-->，同时保留 gx-img 注释在图片上一行',
  beSrc.indexOf("'<!--gx-img ' + gm + '-->\\n'") >= 0 && beSrc.indexOf("'\\n<!--gx-cap ' + capTx + '-->'") >= 0, '');
check('B4 图注编辑：确认后写入 figcaption.fig-cap-live 并标记未保存；预填只是编辑框内容（旧值单独存 old）',
  beSrc.indexOf('function figCapSetLive(fig, text)') > 0 && beSrc.indexOf("live.className = 'fig-cap-live'") > 0
  && beSrc.indexOf("figCapOpen(fig, 'cap', initial, old)") > 0 && beSrc.indexOf("toast(v ? '已更新图片图注，保存后写入正文' : '已清除图片图注，保存后写入正文')") > 0, '');
check('B5 OCR 流程：调本地 /ocr 接口、识别结果按行拼成单行预填、请求中防重复点击、失败有提示',
  beSrc.indexOf("api('/ocr', {") > 0 && beSrc.indexOf('timeout: 120000') > 0 && beSrc.indexOf('if (figOcrBusy) {') > 0
  && beSrc.indexOf("toast('正在识别图片文字…')") > 0 && beSrc.indexOf("toast((e && e.message) || '图片文字识别失败')") > 0
  && beSrc.indexOf("if (!txt) { toast('图片里没有识别到文字，可直接手写图注'); return; }") > 0, '');
check('B6 「描述」编辑时隐藏已有图注、结束时恢复（两者不上下重复显示）',
  beSrc.indexOf("if (live) live.style.display = 'none';") > 0 && beSrc.indexOf("if (st.live && st.live.isConnected) st.live.style.display = '';") > 0, '');
check('B7 app.css：图注显示样式（居中 / 图下 / 跟随左右对齐）+ OCR 按钮忙碌态样式',
  cssSrc.indexOf('.md figure.md-figure > figcaption.fig-cap-live{') >= 0 && cssSrc.indexOf('.fb-btn.is-busy{') >= 0
  && cssSrc.indexOf('figure.md-figure[style*="text-align:left"] > figcaption.fig-cap-live') >= 0, '');

console.log('PASS=' + pass + ' FAIL=' + fail);
process.exit(fail ? 1 : 0);
