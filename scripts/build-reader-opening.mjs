// Builds Moon's opening for the manuscript reader: node scripts/build-reader-opening.mjs [folder of the reader's app]
import { build } from 'esbuild';
import { copyFileSync, mkdirSync } from 'node:fs';
import path from 'node:path';

const root = path.resolve(import.meta.dirname, '..');
const out = path.resolve(process.argv[2] || path.join(root, 'manuscript-reader/app'));
mkdirSync(out, { recursive: true });
await build({
  entryPoints: [path.join(root, 'src/reader-opening/main.tsx')], outfile: path.join(out, 'opening.js'),
  bundle: true, minify: true, format: 'iife', target: 'es2020', jsx: 'automatic', legalComments: 'none',
  define: { 'process.env.NODE_ENV': '"production"' }, loader: { '.css': 'empty' },
});
copyFileSync(path.join(root, 'src/assets/white.png'), path.join(out, 'moonwhite.png'));
console.log('opening written to', out);
