// Renders an exported widget (.jsx) to a standalone .svg: first frame only, so hook-driven motion is frozen.
// Widget code is UNTRUSTED. It is transpiled here (esbuild only parses) and evaluated in a child node with the
// permission model: read-only fs limited to tools/ and a temp dir, no child processes or workers, empty env.
// Network is NOT blocked by node 22's permission model: run in a container without network for a hard boundary.
// The output is sanitised (no script, foreignObject or on* handlers) as defence in depth, not as the boundary.
// Token values below are placeholders; the real --cds-* palette is unknown. Deps: see tools/package.json.
// usage: node tools/render_svg.mjs widget.jsx out.svg
import {transformSync} from 'esbuild';
import {spawnSync} from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const [src, dst] = process.argv.slice(2);
const fail = (msg) => { console.error(msg); process.exit(1); };

const js = transformSync(fs.readFileSync(src, 'utf8'), {loader: 'jsx', format: 'cjs'}).code;
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'widget-'));
const mod = path.join(tmp, 'widget.cjs');
fs.writeFileSync(mod, js);
const run = spawnSync(process.execPath, [
  '--permission', `--allow-fs-read=${here}`, `--allow-fs-read=${tmp}`,
  path.join(here, 'eval_widget.mjs'), mod,
], {env: {}, encoding: 'utf8', timeout: 30000, maxBuffer: 8e6});
fs.rmSync(tmp, {recursive: true, force: true});
if (run.error || run.status !== 0) fail((run.error?.message ?? run.stderr.trim().split('\n').slice(-5).join('\n')) || 'evaluator failed');

let svg = run.stdout.trim();
if (!/^<svg[\s>]/.test(svg)) fail('widget did not render an <svg> root');
svg = svg
  .replace(/<script[\s\S]*?<\/script>/gi, '')
  .replace(/<foreignObject[\s\S]*?<\/foreignObject>/gi, '')
  .replace(/\son[a-z]+\s*=\s*("[^"]*"|'[^']*')/gi, '');
const css = '<style>svg{--cds-text-primary:#1b1b1b;--cds-text-secondary:#5c5c5c;--cds-chart-axis:#8a8a8a;--cds-chart-grid:#e0e0e0;--cds-chart-categorical-1:#2563eb;--cds-chart-reference-tint:#f3f4f6}@media(prefers-color-scheme:dark){svg{--cds-text-primary:#f2f2f2;--cds-text-secondary:#b0b0b0;--cds-chart-axis:#8a8a8a;--cds-chart-grid:#3a3a3a;--cds-chart-categorical-1:#6ea0ff;--cds-chart-reference-tint:#262626}}</style>';
svg = svg.replace(/^<svg(\s[^>]*)?>/, (open, attrs = '') =>
  `<svg${/\sxmlns=/.test(attrs) ? '' : ' xmlns="http://www.w3.org/2000/svg"'}${attrs}>${css}`);
fs.writeFileSync(dst, svg);
