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
