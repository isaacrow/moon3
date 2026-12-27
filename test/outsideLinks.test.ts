// Made-up and unread addresses: named by shape, stopped at the publish gate, counted by the audit, and repaired
// in old records without losing what the record says.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { isMadeUp, linkProblems } from '../supabase/functions/server/outsideLinks.tsx';
import { missingForPublish } from '../supabase/functions/server/publishGate.tsx';
import { finishPublished } from '../supabase/functions/server/publishedOutput.tsx';
import { auditNTriples } from '../supabase/functions/server/ldAudit.tsx';
import * as T from '../supabase/functions/server/bibframeTerms.generated.tsx';
import { fixLegacyDocument } from '../src/services/legacyRecordFix';

const qabasat = () => JSON.parse(readFileSync('test/fixtures/legacy/record-1789649846891.json', 'utf8')).document;

test('addresses with a shape their source never uses are made up; real ones and unknown kinds are not', () => {
  for (const u of [
    'http://id.loc.gov/resources/hubs/mir-damad-qabasat', 'http://id.loc.gov/resources/works/al-dhariah',
    'http://id.loc.gov/resources/instances/b125923', 'http://id.loc.gov/authorities/names/PJ7840.A85',
    'https://www.wikidata.org/entity/Mutanabbi', 'https://viaf.org/viaf/ibn-khaldun',
  ]) assert.equal(isMadeUp(u), true, u);
  for (const u of [
    'http://id.loc.gov/resources/works/21056431', 'http://id.loc.gov/resources/instances/in00024776390',
    'http://id.loc.gov/resources/hubs/59025bb6-5f04-2e46-a99d-f043a7f44d80', 'http://id.loc.gov/authorities/names/no2006101722',
    'http://id.loc.gov/authorities/names/n50052785.html', 'http://id.loc.gov/authorities/subjects/sh2009008682-781',
    'http://id.loc.gov/authorities/genreForms/gf2014026139', 'http://www.wikidata.org/entity/Q9294', 'https://viaf.org/viaf/34505419',
    'https://isni.org/isni/0000000121296275', 'http://id.loc.gov/vocabulary/languages/ara', 'http://id.loc.gov/authorities/classification/B740-B753',
    'https://mooon.site/resource/hub/mir-damad-qabasat', 'not an address', undefined,
  ]) assert.equal(isMadeUp(u), false, String(u));
});

test('a link kept under "uri" is reported as unread, unless the node has its real link', () => {
  const doc = { '@graph': [{ '@id': 'w', 'bf:contribution': { 'bf:agent': { uri: 'http://id.loc.gov/authorities/names/n79021164', type: 'bf:Person', 'rdfs:label': 'Austen, Jane' } },
    'bf:subject': { '@id': 'http://id.loc.gov/authorities/subjects/sh1', uri: 'http://id.loc.gov/authorities/subjects/sh1' } }] };
  assert.deepEqual(linkProblems(doc), [{ kind: 'unread', uri: 'http://id.loc.gov/authorities/names/n79021164', label: 'Austen, Jane' }]);
});

test('the publish gate stops a made-up address and names it in both languages', () => {
  const lc = (p: string) => ({ '@id': `http://id.loc.gov/vocabulary/${p}` });
  const doc: any = { '@graph': [
    { '@id': 'https://mooon.site/resource/work/r1', '@type': 'bf:Work', 'bf:title': { '@type': 'bf:Title', 'bf:mainTitle': 'القبسات' }, 'bf:content': lc('contentTypes/txt'),
      'bf:expressionOf': { '@id': 'http://id.loc.gov/resources/hubs/mir-damad-qabasat' } },
    { '@id': 'https://mooon.site/resource/instance/r1', '@type': 'bf:Instance', 'bf:title': { '@type': 'bf:Title', 'bf:mainTitle': 'القبسات' },
      'bf:instanceOf': { '@id': 'https://mooon.site/resource/work/r1' }, 'bf:media': lc('mediaTypes/n'), 'bf:carrier': lc('carriers/nc'), 'bf:issuance': lc('issuance/mono') },
  ] };
  const missing = missingForPublish(doc);
  assert.equal(missing.length, 1);
  assert.match(missing[0].en, /real address.*mir-damad-qabasat/);
  assert.match(missing[0].ar, /عنوان حقيقي/);
  doc['@graph'][0]['bf:expressionOf'] = { '@id': 'https://mooon.site/resource/hub/mir-damad-qabasat' };
  assert.deepEqual(missingForPublish(doc), []);
});

test('the audit counts made-up addresses in the published data', () => {
  const r = auditNTriples(readFileSync('test/fixtures/ld-audit/live-2026-11-07.nt', 'utf8'), {
    bfClasses: T.BF_CLASSES, bfObject: T.BF_OBJECT_PROPERTIES, bfData: T.BF_DATATYPE_PROPERTIES,
    bflcClasses: T.BFLC_CLASSES, bflcObject: T.BFLC_OBJECT_PROPERTIES, bflcData: T.BFLC_DATATYPE_PROPERTIES,
  });
  const m = r.measures.find((x) => x.key === 'madeUpAddresses')!;
  assert.equal(m.target, 'none');
  assert.ok(m.value >= 3, String(m.value));
});

test('the old-record repair takes the made-up addresses out of القبسات and keeps what it says', () => {
  const { document, changed } = fixLegacyDocument(qabasat());
  assert.equal(changed, true);
  assert.deepEqual(linkProblems(document).filter((p) => p.kind === 'made-up'), []);
  const text = JSON.stringify(document);
  for (const kept of ['الذريعة الى تصانيف الشيعة (الرقم 183)', 'نسخة مخطوطة كاملة 1061 هـ.', 'النسخة المخطوطة المحفوظة في العتبة العباسية', 'مكتبة العتبة العباسية المقدسة', 'الميرداماد، محمد باقر بن محمد، توفي 1041 هجري. القبسات']) {
    assert.ok(text.includes(kept), kept);
  }
  const work = document['@graph'].find((n: any) => n['@id'].includes('/work/'));
  const instance = document['@graph'].find((n: any) => n['@id'].includes('/instance/'));
  assert.ok([work['bf:hasInstance']].flat().some((x: any) => x['@id'] === instance['@id']), 'the Work points at its own Instance');
  assert.equal(work['bf:expressionOf']['@id'], undefined, 'no address, so the linking job gives it Moon\'s own hub');
  assert.equal(instance['bf:itemOf'], undefined, 'an Instance is not a copy of something');
  assert.equal([instance['bf:hasItem']].flat()[0]['@id'], 'https://mooon.site/resource/item/record-1789649846891');
  assert.equal(fixLegacyDocument(document).changed, false, 'running it twice changes nothing more');
});

test('fields the old editor saved without a prefix are published when nothing else says them', () => {
  const [w, i] = finishPublished({ '@graph': [
    { '@id': 'https://mooon.site/resource/work/x', '@type': 'bf:Work', title: 'كتاب', geographicAreaCode: [{ '@id': 'http://id.loc.gov/vocabulary/geographicAreas/a-iq' }], shelfMark: 'B1',
      'bf:subject': { uri: 'http://id.loc.gov/authorities/subjects/sh1', type: 'bf:Topic', 'rdfs:label': 'English literature' } },
    { '@id': 'https://mooon.site/resource/instance/x', '@type': 'bf:Instance', 'bf:identifiedBy': [{ '@type': 'bf:Isbn', isbn: '978-0-13-468599-1' }], copyrightDate: '' },
  ] })['@graph'];
  assert.equal(w['bf:title']['bf:mainTitle']['@value'] ?? w['bf:title']['bf:mainTitle'], 'كتاب');
  assert.equal([w['bf:geographicCoverage']].flat()[0]['@id'], 'http://id.loc.gov/vocabulary/geographicAreas/a-iq');
  assert.equal(w['bf:subject']['@type'], 'bf:Topic');
  assert.equal(w['bf:subject']['@id'], undefined, 'an unchecked link is not published');
  assert.equal(w['bf:shelfMark'], undefined, 'a shelf mark belongs to an Item, not a Work');
  assert.equal(i['bf:identifiedBy'][0]['rdf:value'], '978-0-13-468599-1');
  assert.equal(i['bf:copyrightDate'], undefined);
});

test('no published record carries a field without a prefix', () => {
  const live = JSON.parse(readFileSync('test/fixtures/ld-audit/live-2026-11-07.jsonld', 'utf8'));
  const bare = new Set<string>();
  const visit = (v: any): void => {
    if (Array.isArray(v)) { v.forEach(visit); return; }
    if (!v || typeof v !== 'object') return;
    for (const [k, x] of Object.entries(v)) { if (!k.startsWith('@') && !k.includes(':')) bare.add(k); visit(x); }
  };
  visit(finishPublished({ '@graph': live['@graph'] })['@graph']);
  visit(finishPublished(qabasat())['@graph']);
  assert.deepEqual([...bare], []);
});
