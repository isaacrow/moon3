// The search test that blocks: the questions of searchQuestions.json asked of a kept copy of the public catalogue
// (test/fixtures/search/catalogue.json, 203 CC0 records of 23 December 2026), with the search the server runs. The
// live search test in the deploy only measures; this one fails the pull request when a question that worked stops
// working. Questions known not to work yet are listed in KNOWN_MISSES; when one starts to work, take it off the list.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { runBenchmark, type Question } from '../src/opac/searchBenchmark';
import { searchDocs, type SearchDoc } from '../supabase/functions/server/searchDocs.tsx';
import { matchWork, fuzzyMatchWork, setEntityNames } from '../supabase/functions/server/searchCore.tsx';

const read = (p: string) => JSON.parse(readFileSync(new URL(p, import.meta.url), 'utf8'));
const { books, names } = read('./fixtures/search/catalogue.json') as { books: any[]; names: Record<string, string[]> };
const { questions } = read('../src/opac/searchQuestions.json') as { questions: Question[] };
const KNOWN_MISSES: string[] = [
  'mehdi army', 'mehdi death', // the book is no longer in the catalogue
  'الاستشراق', // a translated title, not a spelling: needs the Arabic title on the record
  'روايات عربية', 'الأديب المصري', // broken plurals: رواية / روايات, أديب / أدباء
];

test('no question that worked has stopped working', () => {
  setEntityNames(names);
  const docs: SearchDoc<any>[] = books.map((b) => ({ record: b, work: b.work }));
  const search = (q: string) => searchDocs(docs, q, { matchWork, fuzzyMatchWork }, 0, 10).results
    .map((x) => [x.record.title, x.record.work.title, x.record.work.subtitle].filter(Boolean).join(' / '));
  const { missed } = runBenchmark(questions, search, docs.length);
  setEntityNames({});
  const now = missed.map((m) => m.q).sort();
  assert.deepEqual(now.filter((q) => !KNOWN_MISSES.includes(q)), [], 'these questions used to be answered');
  assert.deepEqual(KNOWN_MISSES.filter((q) => !now.includes(q)), [], 'these now work: take them off KNOWN_MISSES');
});
