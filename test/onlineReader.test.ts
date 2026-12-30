// mooon.site/man: is the reader on its owner's rented machine on, and turning it on.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { machineOf, readerState, startReader } from '../supabase/functions/server/onlineReader.tsx';

const LINK = 'https://abc123def456-8791.proxy.runpod.net/k/' + 'x'.repeat(43);
/** A stand-in for the internet: how the reader's link answers, how the machine stands, and what was asked of Runpod. */
const net = (door: number, status: string, refuse = '') => {
  const asked: string[] = [];
  const get = async (url: string, init?: RequestInit) => {
    if (url === LINK) return new Response(null, { status: door });
    assert.equal(url, 'https://api.runpod.io/graphql');
    assert.equal((init!.headers as any).Authorization, 'Bearer K');
    const q = JSON.parse(String(init!.body)).query as string;
    asked.push(q);
    if (refuse && q.startsWith('mutation')) return Response.json({ errors: [{ message: refuse }] });
    return Response.json({ data: { pod: { desiredStatus: status }, podResume: { id: 'x' } } });
  };
  return { get, asked };
};

test('the machine is named by its private link and by nothing else', () => {
  assert.equal(machineOf(LINK), 'abc123def456');
  for (const l of [undefined, '', 'https://evil.example/k/' + 'x'.repeat(43), LINK.replace('https', 'http'), LINK + '/../x', 'https://abc"){x}-8791.proxy.runpod.net/k/' + 'x'.repeat(43)]) assert.equal(machineOf(l), null);
});

test('on, waking up, off, and not connected', async () => {
  assert.equal(await readerState(LINK, 'K', net(303, 'RUNNING').get), 'on');
  assert.equal(await readerState(LINK, 'K', net(502, 'RUNNING').get), 'starting');
  assert.equal(await readerState(LINK, 'K', net(404, 'EXITED').get), 'off');
  assert.equal(await readerState(LINK, undefined, net(404, 'RUNNING').get), 'off');
  assert.equal(await readerState(undefined, 'K', net(303, 'RUNNING').get), 'unset');
});

test('starting asks for the machine only when it is off, and says when Runpod refuses', async () => {
  const off = net(404, 'EXITED');
  assert.equal(await startReader(LINK, 'K', off.get), 'starting');
  assert.match(off.asked.at(-1)!, /podResume\(input: \{ podId: "abc123def456", gpuCount: 1 \}\)/);
  const on = net(303, 'RUNNING');
  assert.equal(await startReader(LINK, 'K', on.get), 'on');
  assert.equal(on.asked.length, 0);
  await assert.rejects(startReader(LINK, 'K', net(404, 'EXITED', 'There are not enough free GPUs').get), /not enough free/);
});

test('strangers learn nothing, and only the Super Admin spends money', () => {
  const s = readFileSync(new URL('../supabase/functions/server/onlineReaderRoutes.tsx', import.meta.url), 'utf8');
  assert.match(s, /get\("\/online-reader", async \(c\) => \{\s*if \(!canSeeManuscripts\(await getSession\(c\)\)\) return/);
  assert.match(s, /post\("\/online-reader\/start", async \(c\) => \{\s*if \(!\(await isAdminSession\(c\)\)\) return/);
  assert.match(readFileSync(new URL('../vite.config.ts', import.meta.url), 'utf8'), /'man'/);
});
