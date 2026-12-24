// The manuscript reader's place in Moon: it is found on this computer only when it answers, and only its code is here.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { readerIsHere, READER_URL } from '../src/app/utils/manuscriptReader';

test('the reader is here only when it answers', async () => {
  let asked = '';
  assert.equal(await readerIsHere((async (u: string) => { asked = u; return new Response(''); }) as any), true);
  assert.ok(asked.startsWith(READER_URL));
  assert.equal(await readerIsHere((async () => { throw new TypeError('refused'); }) as any), false);
  const never = ((_: string, o: any) => new Promise((_y, n) => o.signal.addEventListener('abort', () => n(new Error('late'))))) as any;
  assert.equal(await readerIsHere(never, 20), false);
});

test('no pictures of pages, data, models or settings are kept with the code', () => {
  const files = execFileSync('git', ['ls-files', 'manuscript-reader'], { encoding: 'utf8' }).split('\n').filter(Boolean);
  const stray = files.filter((f) => /^manuscript-reader\/(data|models|pics|library|runs|python|venv|ollama|app\/art|app\/paper)\//.test(f) || /\.(pt|onnx|exe|db|jsonl|pdf)$/.test(f));
  assert.deepEqual(stray, []);
});

test('the reader lets only Moon show it inside a page', () => {
  const server = readFileSync(new URL('../manuscript-reader/reader/server.py', import.meta.url), 'utf8');
  assert.match(server, /frame-ancestors 'self' https:\/\/mooon\.site/);
});
