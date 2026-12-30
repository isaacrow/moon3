// The early record API (/api/records: create, change, publish, archive and delete with no sign-in) is gone and stays
// gone: records are written through the signed-in routes only.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readdirSync, readFileSync } from 'node:fs';

const DIR = 'supabase/functions/server';

test('the server has no /api/records routes', () => {
  assert.ok(!existsSync(`${DIR}/recordRoutes.tsx`));
  for (const file of readdirSync(DIR).filter((f) => /\.tsx?$/.test(f))) {
    const source = readFileSync(`${DIR}/${file}`, 'utf8');
    assert.ok(!/\.(get|post|put|patch|delete)\(\s*['"`][^'"`]*\/api\/records/.test(source), file);
  }
});

test('open addresses show published records only: none reads the old copies of every record, drafts included', () => {
  const read = (f: string) => readFileSync(new URL(`../supabase/functions/server/${f}`, import.meta.url), 'utf8');
  // Every save still writes a copy to the key-value store, whatever its status. recordStore.tsx sorts them by status;
  // aiEngine.tsx is behind the sign-in of /ai/. Nothing else may read them.
  const copies = /(?:kv\.\w+|kvGet\w*)\(\s*["'`](?:bibframe:record:|record:|moon-engine:record:|moon:record:["'`$])/;
  for (const f of ['index.tsx', 'discovery.tsx']) assert.doesNotMatch(read(f), copies, f);
  const discovery = read('discoveryProviders.tsx');
  assert.doesNotMatch(discovery, /getByPrefix\(\s*["'`]/, 'only the imported copies, by their own prefix');
  assert.match(discovery, /IMPORTED = 'moon:record:imported-'/);
  assert.match(read('index.tsx'), /async function publicDocument[\s\S]{0,200}getPublishedRecord\(id\)/);
});

test('the server names one exact version of Hono: with none, a deploy takes the newest, a new major version too', () => {
  const versions = new Set<string>();
  for (const file of readdirSync(DIR).filter((f) => /\.tsx?$/.test(f))) {
    for (const m of readFileSync(`${DIR}/${file}`, 'utf8').matchAll(/["']npm:hono(@[^/"']+)?/g)) versions.add(m[1] || 'none');
  }
  assert.equal(versions.size, 1);
  assert.match([...versions][0], /^@\d+\.\d+\.\d+$/);
});
