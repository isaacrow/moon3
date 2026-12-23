// The original MARC stays with an imported record, its losses are named, and Arabic forms (880) of any field come back.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { parseMrk } from '../src/services/marc/marcRecord.ts';
import { roundTrip, toMoonDocument } from '../src/services/marc/marcRoundTrip.ts';
import { bibframeToMarc } from '../src/services/marc/bibframeToMarc.ts';
import { marcSourceOf, readImport } from '../src/services/marc/marcSource.ts';
import { publicMetadata } from '../supabase/functions/server/catalogueRecord.tsx';
import { importMarcBatch } from '../src/services/marc/marcBatch.ts';

const MRK = `=LDR  00000nam a2200000 a 4500
=001  koha-1
=008  860227s1985    iq            000 0 ara d
=100  1\\$6880-01$aWardi, Ali,$d1913-1995.
=245  10$6880-02$aLamahat ijtimaiyya /$cAli al-Wardi.
=260  \\\\$6880-03$aBaghdad :$bMatbaat al-Irshad,$c1985.
=300  \\\\$a300 p. ;$c24 cm +$e1 map
=500  \\\\$6880-04$aFirst printed in parts.
=541  \\\\$cGift of the family$h25000 IQD
=650  \\0$6880-05$aSocial change$zIraq.
=651  \\0$aIraq$xHistory.
=773  0\\$6880-06$tCollected works
=880  1\\$6100-01/(3/r$aالوردي، علي،$d1913-1995.
=880  10$6245-02/(3/r$aلمحات اجتماعية /$cعلي الوردي.
=880  \\\\$6260-03/(3/r$aبغداد :$bمطبعة الإرشاد،$c1985.
=880  \\\\$6500-04/(3/r$aطبع أولاً في أجزاء.
=880  \\0$6650-05/(3/r$aالتغير الاجتماعي$zالعراق.
=880  0\\$6773-06/(3/r$tالأعمال الكاملة
=880  \\\\$6500-00/(3/r$aملاحظة بلا مقابل.
`;
const record = parseMrk(MRK)[0];
const arabic = (fields: any[]) => fields.filter((f) => f.tag === '880');

test('every Arabic form comes back, each linked to its own field', () => {
  const { back, issues } = roundTrip(record);
  assert.deepEqual(issues.filter((i) => i.tag === '880'), []);
  assert.equal(arabic(back.fields).length, 7);
  const links = back.fields.flatMap((f: any) => (f.tag !== '880' && f.subfields ? f.subfields.filter(([c]: any) => c === '6').map(([, v]: any) => `${f.tag}-${v.slice(4, 6)}`) : []));
  const targets = arabic(back.fields).map((f) => f.subfields[0][1].slice(0, 6)).filter((v) => !v.endsWith('-00'));
  assert.deepEqual([...links].sort(), [...targets].sort());
  assert.equal(new Set(targets.map((v) => v.slice(4))).size, targets.length, 'no number twice');
  assert.equal(back.fields.filter((f) => f.tag === '650').length, 1, 'the subject is not doubled');
  assert.equal(back.fields.filter((f) => f.tag === '500').length, 1, 'nor the note');
});

test('an Arabic form is not put on words that were changed since', () => {
  const doc = toMoonDocument(record);
  const work = doc['@graph'][0];
  work['bf:subject'][0] = { '@type': 'bf:Topic', 'rdfs:label': 'Bedouins' };
  const back = bibframeToMarc(doc as any, { recordId: 'x' });
  assert.ok(!arabic(back.fields).some((f) => f.subfields[0][1].startsWith('650')));
});

test('the original and what was lost are kept', () => {
  const s = marcSourceOf(record, 'koha.mrc', new Date('2026-12-23T00:00:00Z'));
  assert.deepEqual(parseMrk(s.mrk)[0].fields, record.fields);
  assert.deepEqual(s.lost, ['300 $e: 1 map']);
  assert.deepEqual(s.marcOnly, ['541', '773']);
  assert.equal(s.file, 'koha.mrc');
});

test('a batch keeps the original with each record and names the losses', async () => {
  const saved: any[] = [];
  const result = await importMarcBatch([readImport(record)], {
    cataloger: 'c', fileName: 'koha.mrc', newId: () => 'record-1',
    findDuplicates: async () => [], save: async (r) => { saved.push(r); return { id: 'record-1' }; },
  });
  assert.match(saved[0].metadata.marcSource.mrk, /25000 IQD/);
  assert.deepEqual(result.losses.map((l) => l.lost), [['300 $e: 1 map']]);
});

test('the public never gets the original MARC', () => {
  assert.deepEqual(publicMetadata({ templateId: 't', marcSource: marcSourceOf(record) }), { templateId: 't' });
  assert.deepEqual(publicMetadata(null), {});
});
