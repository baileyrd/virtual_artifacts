// Runs under `node --permission` (see render_svg.mjs). Prints the widget's first-frame markup to stdout.
import {createRequire} from 'node:module';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';

globalThis.React = React;
const widget = createRequire(import.meta.url)(process.argv[2]);
process.stdout.write(renderToStaticMarkup(React.createElement(widget.default)));
