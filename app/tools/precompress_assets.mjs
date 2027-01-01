// Build-time helper: generate Brotli/gzip sidecars for browser assets.
// Runtime never needs Node. Usage: node precompress_assets.mjs <dist-dir>
import fs from 'node:fs';
import path from 'node:path';
import zlib from 'node:zlib';

const root = path.resolve(process.argv[2] || '');
if (!process.argv[2] || !fs.existsSync(root)) throw new Error('dist directory required');
const result = {};

function walk(dir) {
  for (const name of fs.readdirSync(dir).sort()) {
    const full = path.join(dir, name);
    if (fs.statSync(full).isDirectory()) { walk(full); continue; }
    if (!/\.(js|css|html)$/.test(name)) continue;
    const rel = path.relative(root, full).replaceAll(path.sep, '/');
    const raw = fs.readFileSync(full);
    const br = zlib.brotliCompressSync(raw, {
      params: {
        [zlib.constants.BROTLI_PARAM_MODE]: zlib.constants.BROTLI_MODE_TEXT,
        [zlib.constants.BROTLI_PARAM_QUALITY]: 11,
        [zlib.constants.BROTLI_PARAM_SIZE_HINT]: raw.length,
      },
    });
    const gz = zlib.gzipSync(raw, { level: 9 });
    fs.writeFileSync(full + '.br', br);
    fs.writeFileSync(full + '.gz', gz);
    result[rel] = { br: br.length, gzip: gz.length, raw: raw.length };
  }
}

walk(root);
process.stdout.write(JSON.stringify(result));
