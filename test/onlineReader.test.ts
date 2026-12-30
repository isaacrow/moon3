// mooon.site/man: is the reader on its owner's rented machine on, and turning it on.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { Busy, MOST_AN_HOUR, cardsToTry, readerState, startReader, stopReader } from '../supabase/functions/server/onlineReader.tsx';

const KEY = 'x'.repeat(43);
const card = (id: string, secure: number, memory = 16, availability = 'LOW') => ({ id: 'NVIDIA ' + id, memory, price: { secure }, availability });
/** A stand-in for the internet: the machines there are, how the reader's door answers, the cards, and which of them are refused. */
const net = (pods: any[], door = 502, gpus: any[] = [], gone: string[] = [], refusal = 400, said: { key?: string; status?: number; exit?: number } = {}) => {
  const rented: any[] = [], doors: string[] = [], told: string[] = [];
  const get = async (url: string, init?: RequestInit) => {
    if (url.endsWith('/k/' + KEY)) { doors.push(url); return new Response(null, { status: door }); }
    assert.ok(url.startsWith('https://api.runpod.io/v2/'));
    assert.equal((init!.headers as any).Authorization, 'Bearer K');
    if (url.includes('/catalog/gpus?')) return Response.json({ gpus });
    if (url.endsWith('/global-volumes')) return Response.json({ globalVolumes: [{ id: 'wrong', name: 'other' }, { id: 'cmabc123def456', name: 'moon-reader' }] });
    if (url.endsWith('/exec')) {
      const line = JSON.parse(String(init!.body)).command[2];
      told.push(line);
      if (said.status) return Response.json({ detail: 'container not up' }, { status: said.status });
      return Response.json({ stdout: (line.startsWith('cat ') ? said.key ?? KEY : 'stopping') + '\n', exitCode: said.exit ?? 0 });
    }
    if (init!.method !== 'POST') return Response.json({ pods });
    const b = JSON.parse(String(init!.body));
    if (gone.includes(b.gpu.id)) return Response.json({ detail: 'no instances' }, { status: refusal });
    rented.push(b);
    return Response.json({ id: 'new1', status: 'PROVISIONING' }, { status: 201 });
  };
  return { get, rented, doors, told };
};
const mine = (status: string, id = 'abc123', name = 'moon-online') => ({ id, name, status });

test('on, waking up, off, and not connected; other machines of the owner are left alone', async () => {
  const on = net([mine('RUNNING')], 303);
  assert.deepEqual(await readerState('K', on.get), { state: 'on', link: `https://abc123-8791.proxy.runpod.net/k/${KEY}` });
  assert.deepEqual(await readerState('K', net([mine('RUNNING')], 502).get), { state: 'starting' });
  assert.deepEqual(await readerState('K', net([mine('EXITED'), mine('TERMINATED')], 303).get), { state: 'off' });
  const other = net([mine('RUNNING', 'zzz', 'something-else')], 303);
  assert.deepEqual(await readerState('K', other.get), { state: 'off' });
  assert.equal(other.doors.length, 0);
  assert.deepEqual(await readerState(undefined, on.get), { state: 'unset' });
  for (const said of [{ status: 409 }, { exit: 1 }, { key: 'short' }, { key: 'x/../y'.repeat(9) }]) {
    const n = net([mine('RUNNING')], 303, [], [], 400, said);
    assert.deepEqual(await readerState('K', n.get), { state: 'starting' });
    assert.equal(n.doors.length, 0);
  }
});

test('only free cards that are big enough and within the limit, cheapest first', () => {
  const ids = cardsToTry([card('dear', MOST_AN_HOUR + 0.01), card('limit', MOST_AN_HOUR, 24), card('small', 0.1, 8), card('taken', 0.2, 16, 'NONE'), card('cheap', 0.25), { ...card('AMD', 0.2), id: 'AMD x' }, { id: 'NVIDIA unknown', memory: 24 }] as any).map((g) => g.id);
  assert.deepEqual(ids, ['NVIDIA cheap', 'NVIDIA limit']);
});

test('starting rents one machine with the storage, tries the next card when one is gone, and never a second machine', async () => {
  const off = net([], 502, [card('B', 0.28, 20), card('A', 0.25)], ['NVIDIA A']);
  assert.deepEqual(await startReader('K', off.get), { state: 'starting' });
  assert.equal(off.rented.length, 1);
  assert.equal(off.rented[0].gpu.id, 'NVIDIA B');
  assert.equal(off.rented[0].name, 'moon-online');
  assert.deepEqual(off.rented[0].mounts, { global: [{ volumeId: 'cmabc123def456', path: '/store' }] });
  assert.doesNotMatch(JSON.stringify(off.rented[0]), new RegExp(KEY));
  for (const [status, door, state] of [['RUNNING', 303, 'on'], ['PROVISIONING', 502, 'starting']] as const) {
    const n = net([mine(status)], door, [card('A', 0.25)]);
    assert.equal((await startReader('K', n.get)).state, state);
    assert.equal(n.rented.length, 0);
  }
  await assert.rejects(startReader('K', net([], 502, [card('A', 0.25)], ['NVIDIA A']).get), /no free gpu/);
  await assert.rejects(startReader('K', net([], 502, [card('A', 0.25), card('B', 0.3)], ['NVIDIA A'], 402).get), /no instances/);   // no balance: said at once
});

test('when every card within the limit is taken the price of the next is said, and it is rented only when agreed to', async () => {
  const gpus = [card('A', 0.25, 16, 'NONE'), card('L4', 0.69, 24), card('huge', 2.69, 96)];
  const no = net([], 502, gpus);
  await assert.rejects(startReader('K', no.get), (e: any) => e instanceof Busy && e.price === 0.69);
  assert.equal(no.rented.length, 0);
  const yes = net([], 502, gpus);
  assert.deepEqual(await startReader('K', yes.get, 0.69), { state: 'starting' });
  assert.equal(yes.rented[0].gpu.id, 'NVIDIA L4');
  const greedy = net([], 502, [card('huge', 2.69, 96)]);
  await assert.rejects(startReader('K', greedy.get, 50), (e: any) => e instanceof Busy && e.price === undefined);
  assert.equal(greedy.rented.length, 0);
});

test('turning off lets the machine keep the changes and give itself back; nothing else is told anything', async () => {
  const n = net([mine('RUNNING'), mine('RUNNING', 'zzz', 'something-else')], 303);
  assert.deepEqual(await stopReader('K', n.get), { state: 'stopping' });
  assert.equal(n.told.length, 1);
  assert.match(n.told[0], /nohup bash \$f 1 /);
  assert.deepEqual(await stopReader('K', net([]).get), { state: 'off' });
  await assert.rejects(stopReader('K', net([mine('STARTING')], 502, [], [], 400, { status: 409 }).get), /not ready/);
});

test('strangers learn nothing, and only the Super Admin spends money', () => {
  const s = readFileSync(new URL('../supabase/functions/server/onlineReaderRoutes.tsx', import.meta.url), 'utf8');
  assert.match(s, /get\("\/online-reader", async \(c\) => \{\s*if \(!canSeeManuscripts\(await getSession\(c\)\)\) return/);
  assert.match(s, /post\("\/online-reader\/start", async \(c\) => \{\s*if \(!\(await isAdminSession\(c\)\)\) return/);
  assert.match(s, /post\("\/online-reader\/stop", async \(c\) => \{\s*if \(!\(await isAdminSession\(c\)\)\) return/);
  assert.match(readFileSync(new URL('../vite.config.ts', import.meta.url), 'utf8'), /'man'/);
});
