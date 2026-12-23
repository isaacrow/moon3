// Counting robots on the public search: who is asking, how fast, and how long a query may be. It only counts.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { callerOf, cappedQuery, isLong, makeLoadCounter, makeSpeedCheck, type LoadRow } from '../supabase/functions/server/searchLoad.tsx';

test('callers are told apart by the name they give', () => {
  assert.equal(callerOf('Mozilla/5.0 (Windows NT 10.0) Chrome/140.0 Safari/537.36'), 'browser');
  assert.equal(callerOf('Mozilla/5.0 (compatible; Googlebot/2.1)'), 'robot');
  assert.equal(callerOf('python-requests/2.32'), 'robot');
  assert.equal(callerOf(undefined), 'unnamed');
});

test('a pasted title is searched whole; a very long text is cut', () => {
  const title = 'لمحات اجتماعية من تاريخ العراق الحديث';
  assert.equal(cappedQuery(title), title);
  assert.equal(isLong(title), false);
  assert.equal(cappedQuery('a '.repeat(80)).split(' ').length, 32);
  assert.equal(cappedQuery('x'.repeat(5000)).length, 200);
  assert.equal(isLong('x'.repeat(5000)), true);
  assert.equal(cappedQuery(undefined), '');
});

test('more searches in a minute than a person types is fast, and the next minute starts again', () => {
  const fast = makeSpeedCheck(3);
  assert.deepEqual([1, 2, 3, 4].map(() => fast('a', 0)), [false, false, false, true]);
  assert.equal(fast('b', 0), false, 'another visitor');
  assert.equal(fast('a', 60_000), false);
});

test('a burst is written together, and nothing is lost', async () => {
  const writes: LoadRow[][] = [];
  const counter = makeLoadCounter(async (rows) => { writes.push(rows); }, 40);
  const one = { day: '2026-12-24', door: 'search' as const, caller: 'robot' as const, fast: false, long: false };
  await Promise.all(Array.from({ length: 20 }, (_, i) => counter.add({ ...one, fast: i > 15 })));
  await counter.flush();
  assert.ok(writes.length <= 2, `${writes.length} writes`);
  assert.equal(writes.flat().reduce((n, r) => n + r.searches, 0), 20);
  assert.equal(writes.flat().reduce((n, r) => n + r.fast, 0), 4);
});

test('a count that cannot be written never breaks a search', async () => {
  const counter = makeLoadCounter(async () => { throw new Error('down'); }, 0);
  const error = console.error; console.error = () => {};
  await counter.add({ day: '2026-12-24', door: 'sparql', caller: 'browser', fast: false, long: false });
  console.error = error;
});
