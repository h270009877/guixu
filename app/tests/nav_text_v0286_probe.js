// v0.28.6 端到端探针：在不同窗口宽度下加载真实归墟页面，量出侧栏/导航项/文字槽宽度，判断是否有文字被截断。
// 由 tests/e2e_nav_text_v0286.py 用归墟桌面端自带的 Electron 启动（隐藏窗口，不弹界面）。
// 用法：由 tests/e2e_nav_text_v0286.py 设置环境变量 GX_NAV_PROBE_URL / GX_NAV_PROBE_WIDTHS / GX_NAV_PROBE_SHOTS 后启动
// （不走命令行参数：Electron 在「参数里同时有 http:// 地址 + 第二个参数」时会异常退出，与脚本无关）
const { app, BrowserWindow } = require('electron');
const fs = require('fs');
const path = require('path');

const url = process.env.GX_NAV_PROBE_URL || 'http://127.0.0.1:8765/';
const widths = String(process.env.GX_NAV_PROBE_WIDTHS || '1440,1366,1280,1120,1024')
  .split(',').map((x) => Number(x.trim())).filter((n) => Number.isFinite(n) && n >= 800);
const shotDir = process.env.GX_NAV_PROBE_SHOTS || '';

app.on('window-all-closed', () => {});

app.whenReady().then(async () => {
  for (const w of widths) {
    const win = new BrowserWindow({
      width: w, height: 920, show: false,
      webPreferences: { contextIsolation: true, sandbox: true },
    });
    try {
      await win.loadURL(url);
      await new Promise((r) => setTimeout(r, 900));
      const info = await win.webContents.executeJavaScript(`(() => {
        const rect = (el) => { const b = el.getBoundingClientRect(); return { x: Math.round(b.x), y: Math.round(b.y), w: Math.round(b.width), h: Math.round(b.height) }; };
        const side = document.querySelector('.app > .sidebar');
        const nav = document.querySelector('#sideNav');
        const items = [...document.querySelectorAll('#sideNav .v5n-item')];
        return {
          vw: innerWidth,
          sidebar: side ? rect(side) : null,
          nav: nav ? rect(nav) : null,
          items: items.map((i) => {
            const t = i.querySelector('.v5n-tx');
            const tb = t.getBoundingClientRect();
            return {
              id: i.id,
              label: (t.textContent || '').trim(),
              w: rect(i).w, h: rect(i).h,
              txW: Math.round(tb.width),
              txScroll: t.scrollWidth,
              clipped: t.scrollWidth > Math.ceil(tb.width) + 1,
              justify: getComputedStyle(i).justifyContent,
            };
          }),
        };
      })()`);
      console.log('RESULT ' + JSON.stringify(Object.assign({ width: w }, info)));
      if (shotDir) {
        const img = await win.webContents.capturePage();
        fs.writeFileSync(path.join(shotDir, 'navtext_w' + w + '.png'), img.toPNG());
      }
    } catch (e) {
      console.log('RESULT ' + JSON.stringify({ width: w, error: String((e && e.message) || e) }));
    }
    win.destroy();
  }
  app.quit();
});
