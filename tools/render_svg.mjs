// Proof of concept, NOT part of the package. Renders a stateless exported widget (.jsx) to a standalone .svg.
// Dev-only deps (not installed by the exporter): react, react-dom, esbuild. Needs Nano's go before adoption.
// Token values below are placeholders; the real --cds-* palette is unknown. Stateful widgets render their first frame only.
// usage: node tools/render_svg.mjs widgets/<id>.jsx out.svg
import {transformSync} from 'esbuild'; import React from 'react'; import {renderToStaticMarkup} from 'react-dom/server'; import fs from 'fs';
globalThis.React = React;
const src = fs.readFileSync(process.argv[2],'utf8');
const js = transformSync(src,{loader:'jsx',format:'cjs'}).code;
const m={exports:{}}; new Function('module','exports','React',js)(m,m.exports,React);
const svg = renderToStaticMarkup(React.createElement(m.exports.default));
const css='<style>svg{--cds-text-primary:#1b1b1b;--cds-text-secondary:#5c5c5c;--cds-chart-axis:#8a8a8a;--cds-chart-grid:#e0e0e0;--cds-chart-categorical-1:#2563eb;--cds-chart-reference-tint:#f3f4f6}@media(prefers-color-scheme:dark){svg{--cds-text-primary:#f2f2f2;--cds-text-secondary:#b0b0b0;--cds-chart-axis:#8a8a8a;--cds-chart-grid:#3a3a3a;--cds-chart-categorical-1:#6ea0ff;--cds-chart-reference-tint:#262626}}</style>';
fs.writeFileSync(process.argv[3], svg.replace('<svg ','<svg xmlns="http://www.w3.org/2000/svg" ').replace(/(<svg[^>]*>)/,'$1'+css));
console.log(svg.length);
