// mooon.site/man: is the reader on its owner's rented machine on, and turning it on.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { MOST_AN_HOUR, cardsToTry, readerState, settingOf, startReader } from '../supabase/functions/server/onlineReader.tsx';

const KEY = 'x'.repeat(43), SET = 'cmabc123def456/' + KEY;
const card = (id: string, secure: number, memory = 16, availability = 'LOW') => ({ id: 'NVIDIA ' + id, memory, price: { secure }, availability });
/** A stand-in for the internet: the machines there are, how the reader's door answers, the cards, and which of them are refused. */
const net = (pods: any[], door = 502, gpus: any[] = [], gone: string[] = [], refusal = 400) => {
  const rented: any[] = [], doors: string[] = [];
  const get = async (url: string, init?: RequestInit) => {
    if (url.endsWith('/k/' + KEY)) { doors.push(url); return new Response(null, { status: door }); }
    assert.ok(url.startsWith('https://api.runpod.io/v2/'));
    assert.equal((init!.headers as any).Authorization, 'Bearer K');
    if (url.includes('/catalog/gpus?')) return Response.json({ gpus });
    if (init!.method !== 'POST') return Response.json({ pods });
    const b = JSON.parse(String(init!.body));
    if (gone.includes(b.gpu.id)) return Response.json({ detail: 'no instances' }, { status: refusal });
    rented.push(b);
    return Response.json({ id: 'new1', status: 'PROVISIONING' }, { status: 201 });
  };
  return { get, rented, doors };
};
const mine = (status: string, id = 'abc123', name = 'moon-online') => ({ id, name, status });

test('the one setting is a storage and a key, and nothing else', () => {
  assert.deepEqual(settingOf(SET), { volume: 'cmabc123def456', key: KEY });
  for (const s of [undefined, '', KEY, 'https://evil.example/k/' + KEY, 'cmabc123def456/short', SET + '/../x']) assert.equal(settingOf(s), null);
});

test('on, waking up, off, and not connected; other machines of the owner are left alone', async () => {
  const on = net([mine('RUNNING')], 303);
  assert.deepEqual(await readerState(SET, 'K', on.get), { state: 'on', link: `https://abc123-8791.proxy.runpod.net/k/${KEY}` });
  assert.deepEqual(await readerState(SET, 'K', net([mine('RUNNING')], 502).get), { state: 'starting' });
  assert.deepEqual(await readerState(SET, 'K', net([mine('EXITED'), mine('TERMINATED')], 303).get), { state: 'off' });
  const other = net([mine('RUNNING', 'zzz', 'something-else')], 303);
  assert.deepEqual(await readerState(SET, 'K', other.get), { state: 'off' });
  assert.equal(other.doors.length, 0);
  assert.deepEqual(await readerState(SET, undefined, on.get), { state: 'unset' });
  assert.deepEqual(await readerState(undefined, 'K', on.get), { state: 'unset' });
});

test('only free cards that are big enough and within the limit, cheapest first', () => {
  const ids = cardsToTry([card('dear', MOST_AN_HOUR + 0.01), card('limit', MOST_AN_HOUR, 24), card('small', 0.1, 8), card('taken', 0.2, 16, 'NONE'), card('cheap', 0.25), { ...card('AMD', 0.2), id: 'AMD x' }, { id: 'NVIDIA unknown', memory: 24 }] as any).map((g) => g.id);
  assert.deepEqual(ids, ['NVIDIA cheap', 'NVIDIA limit']);
});

test('starting rents one machine with the storage, tries the next card when one is gone, and never a second machine', async () => {
  const off = net([], 502, [card('B', 0.28, 20), card('A', 0.25)], ['NVIDIA A']);
  assert.deepEqual(await startReader(SET, 'K', off.get), { state: 'starting' });
  assert.equal(off.rented.length, 1);
  assert.equal(off.rented[0].gpu.id, 'NVIDIA B');
  assert.equal(off.rented[0].name, 'moon-online');
  assert.deepEqual(off.rented[0].mounts, { global: [{ volumeId: 'cmabc123def456', path: '/store' }] });
  assert.doesNotMatch(JSON.stringify(off.rented[0]), new RegExp(KEY));
  for (const [status, door, state] of [['RUNNING', 303, 'on'], ['PROVISIONING', 502, 'starting']] as const) {
    const n = net([mine(status)], door, [card('A', 0.25)]);
    assert.equal((await startReader(SET, 'K', n.get)).state, state);
    assert.equal(n.rented.length, 0);
  }
  await assert.rejects(startReader(SET, 'K', net([], 502, [card('A', 0.25)], ['NVIDIA A']).get), /no free gpu/);
  await assert.rejects(startReader(SET, 'K', net([], 502, [card('A', 0.25), card('B', 0.3)], ['NVIDIA A'], 402).get), /no instances/);   // no balance: said at once
});

test('strangers learn nothing, and only the Super Admin spends money', () => {
  const s = readFileSync(new URL('../supabase/functions/server/onlineReaderRoutes.tsx', import.meta.url), 'utf8');
  assert.match(s, /get\("\/online-reader", async \(c\) => \{\s*if \(!canSeeManuscripts\(await getSession\(c\)\)\) return/);
  assert.match(s, /post\("\/online-reader\/start", async \(c\) => \{\s*if \(!\(await isAdminSession\(c\)\)\) return/);
  assert.match(readFileSync(new URL('../vite.config.ts', import.meta.url), 'utf8'), /'man'/);
});
