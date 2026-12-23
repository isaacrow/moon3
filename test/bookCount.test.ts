// One book count in public: every list and number of books comes from the catalogue's own list.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

test('sitemap, book list and scorecard use the list the catalogue shows', () => {
  const code = readFileSync('supabase/functions/server/index.tsx', 'utf8');
  const route = (path: string) => { const at = code.indexOf(`resource/${path}"`); assert.ok(at > 0, path); return code.slice(at, at + 1600); };
  assert.match(route('sitemap.xml'), /\(await catalogueBooks\(\)\)\.sort/);
  assert.match(route('books.txt'), /await catalogueBooks\(\)/);
  assert.match(route('score.json'), /books: catalogue\.works\.length/);
});
