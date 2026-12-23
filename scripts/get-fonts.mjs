// Copies Moon's fonts (all under the SIL Open Font License) from Google Fonts into public/fonts, with one style sheet,
// public/fonts/moon.css. Moon's pages read them from mooon.site, so a reader's address is never sent to Google.
// Run by hand when a font or weight is added: node scripts/get-fonts.mjs
import { mkdir, rm, writeFile } from 'node:fs/promises';

const FAMILIES = [
  'IBM+Plex+Sans+Arabic:wght@300;400;500;600;700',
  'Noto+Naskh+Arabic:wght@400..700',
  'Cairo:wght@200..1000',
  'Tajawal:wght@300;400;500;700;800;900',
  'Inter:wght@100..900',
  'Playfair+Display:wght@400..900',
  'DM+Sans:opsz,wght@9..40,100..1000',
];
const SCRIPTS = new Set(['arabic', 'latin', 'latin-ext']); // latin-ext holds the ʿ ʾ ā ḥ of romanised Arabic
const OUT = new URL('../public/fonts/', import.meta.url);
const UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36'; // gets woff2

const css = await (await fetch(`https://fonts.googleapis.com/css2?${FAMILIES.map((f) => `family=${f}`).join('&')}&display=swap`, { headers: { 'User-Agent': UA } })).text();
await rm(OUT, { recursive: true, force: true });
await mkdir(OUT, { recursive: true });
const files = new Map();
const faces = [];
for (const [, script, face] of css.matchAll(/\/\* ([\w-]+) \*\/\s*(@font-face \{[\s\S]*?\})/g)) {
  if (!SCRIPTS.has(script)) continue;
  const url = face.match(/url\(([^)]+)\)/)[1];
  const family = face.match(/font-family: '([^']+)'/)[1].toLowerCase().replace(/ /g, '-');
  const weight = face.match(/font-weight: ([^;]+);/)[1].replace(' ', '-');
  if (!files.has(url)) files.set(url, `${family}-${weight}-${script}.woff2`);
  faces.push(face.replace(url, `./${files.get(url)}`));
}
await Promise.all([...files].map(async ([url, name]) => {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${name}: ${r.status}`);
  await writeFile(new URL(name, OUT), Buffer.from(await r.arrayBuffer()));
}));
await writeFile(new URL('moon.css', OUT), `/* Made by scripts/get-fonts.mjs. Fonts: SIL Open Font License 1.1, https://openfontlicense.org */\n${faces.join('\n')}\n`);
console.log(`${files.size} files, ${faces.length} faces`);
