// The manuscript reader as a part of Moon: its records become linked drafts, its findings are offered and never added
// by themselves, and its door on the computer lets in Moon alone.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { incipit, readerDraft, readerOffers, recordClues, withOffer } from '../src/services/readerRecord';
import { keyFrom, lastEvent, readerAnswers, readerLinkOf, READER_VERSION, type ReaderFacts, type ReaderLine } from '../src/app/utils/manuscriptReader';
import { buildW3CJsonLd } from '../src/services/w3cJsonLdBuilder';

const rec = {
  key: '1_MS1', call: 'MS1', leader: '00000ntm a2200000 i 4500',
  fields: [
    { tag: '008', data: '110829n1755    xx            000 0 ara d' },
    { tag: '100', ind1: '1', ind2: ' ', subfields: [['a', 'الجرجاني، علي بن محمد،'], ['d', '740-816 هجري،'], ['e', 'مؤلف.']] },
    { tag: '245', ind1: '1', ind2: '0', subfields: [['a', 'كتاب التعريفات /'], ['c', 'الشريف الجرجاني.']] },
    { tag: '336', ind1: ' ', ind2: ' ', subfields: [['a', 'نص'], ['b', 'txt'], ['2', 'rdacontent']] },
  ],
};
const line = (n: number, text: string, more: Partial<ReaderLine> = {}): ReaderLine => ({ n, text, conf: 0.95, poly: [[0, 0], [1, 1]], ...more });
const facts: ReaderFacts = { verses: [], hadith: [], people: [
  { lines: [2], said: 'الكليني', who: { name: 'محمد بن يعقوب الكليني', died: 329 } }, { lines: [4], said: 'الكليني', who: { name: 'محمد بن يعقوب الكليني', died: 329 } }, { lines: [5], said: 'أحمد', who: null }] };

test('a reader record becomes an unsaved, linked manuscript draft that remembers its page', () => {
  const d = readerDraft(rec, 'zed', 'abc123');
  assert.equal(d.work['bf:hasInstance']['@id'], d.instance['@id']);
  assert.equal(d.instance['bf:instanceOf']['@id'], d.work['@id']);
  assert.match(JSON.stringify(d.work['bf:title']), /كتاب التعريفات/);
  assert.equal(d.metadata.templateId, 'manuscript');
  assert.equal(d.metadata.storageId, undefined);
  assert.deepEqual(readerLinkOf(d), { key: '1_MS1', call: 'MS1' });
  assert.ok(JSON.stringify(buildW3CJsonLd({ workData: d.work, instanceData: d.instance, uriSet: d.metadata.uriSet })).includes('كتاب التعريفات'));
});

test('findings are offered once, added on request, and not offered again', () => {
  const lines = [line(1, 'هامش', { kind: 'margin' }), line(2, 'الحمد لله الذي أوضح لنا مناهج الهدى'), line(3, 'غير واضح', { conf: 0.3 })];
  const about = { topic: 'م', summary: 'خلاصة الصفحة.', points: [] };
  let work: any = { '@type': 'bf:Work' };
  const offers = readerOffers(work, lines, facts, about);
  assert.deepEqual(offers.map((o) => o.kind), ['summary', 'incipit', 'person']);
  assert.equal(JSON.stringify(work), '{"@type":"bf:Work"}');
  for (const o of offers) work = withOffer(work, o);
  assert.deepEqual(readerOffers(work, lines, facts, about), []);
  assert.match(work['bf:summary'][0]['bf:note']['rdfs:label'], /Machine-made/);
  assert.equal(work['bf:subject'][0]['@type'], 'bf:Person');
  assert.equal(incipit(lines), 'أوله: الحمد لله الذي أوضح لنا مناهج الهدى…');
});

test('an open record says which manuscript it is', () => {
  assert.deepEqual(recordClues({ 'bf:title': { 'bf:mainTitle': ['al-Kafi', 'الكافي'] } }, {}, { 'bf:identifiedBy': [{ '@type': 'bf:ShelfMark', 'rdf:value': 'MS60' }] }), { call: 'MS60', title: 'الكافي' });
  assert.deepEqual(recordClues({}, {}), { call: '', title: '' });
});

test('the reader is known by its version; its last word is the answer', async () => {
  assert.equal((await readerAnswers((async () => new Response('{"version":1}')) as any))?.version, 1);
  assert.equal((await readerAnswers((async () => new Response('', { status: 404 })) as any))?.version, 0);
  assert.equal(await readerAnswers((async () => { throw new TypeError('refused'); }) as any), null);
  assert.equal(lastEvent('{"piece":3}\n{"about":{"topic":"a","summary":"b","points":[]}}\n').topic, 'a');
  assert.throws(() => lastEvent('{"piece":3}\n{"error":"stopped"}\n'), /stopped/);
});

test('the reader\'s door lets in Moon only, and only at its own addresses', () => {
  const door = readFileSync(new URL('../manuscript-reader/reader/moon.py', import.meta.url), 'utf8');
  assert.equal(Number(door.match(/^VERSION = (\d+)/m)![1]), READER_VERSION);
  const sites = [...door.match(/^SITES = \{(.+)\}/m)![1].matchAll(/"([^"]+)"/g)].map((m) => m[1]);
  assert.deepEqual(sites, ['https://mooon.site', 'https://www.mooon.site']);
  assert.match(door, /startswith\("\/moon\/"\)/);
});

test('Moon follows the page open in the reader, and takes nothing else from its messages', () => {
  assert.equal(keyFrom({ moonReader: '1_MS1.2' }), '1_MS1.2');
  assert.equal(keyFrom({ moonReader: '' }), '');
  assert.equal(keyFrom({ moonReader: '../x?y=<b>' }), '');
  assert.equal(keyFrom({ other: 1 }), null);
  assert.equal(keyFrom(null), null);
  const app = readFileSync(new URL('../manuscript-reader/app/app.js', import.meta.url), 'utf8');
  assert.match(app, /postMessage\(\{moonReader:/);
});
