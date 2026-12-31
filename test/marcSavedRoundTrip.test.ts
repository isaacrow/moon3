// A MARC record keeps everything on its way through Moon, also when it was saved in between: MARC → BIBFRAME → the
// graph the editor saves and exports (buildW3CJsonLd) → MARC. Each case here was lost once.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { parseMarcXml, type DataField, type MarcRecord } from '../src/services/marc/marcRecord';
import { marcToBibframe } from '../src/services/marc/marcToBibframe';
import { bibframeToMarc } from '../src/services/marc/bibframeToMarc';
import { compareRecords, roundTrip } from '../src/services/marc/marcRoundTrip';
import { rolesOf } from '../src/services/marc/relators';
import { buildW3CJsonLd } from '../src/services/w3cJsonLdBuilder';

const u = (kind: string) => `https://mooon.site/resource/${kind}/record-1`;
const uriSet = { work: u('work'), instance: u('instance'), item: u('item'), expression: u('expression'), admin: u('admin') };
const save = ({ work, instance, item }: any) => buildW3CJsonLd({ workData: work, instanceData: instance, itemData: item, uriSet });
const f = (tag: string, ind: string, ...subfields: [string, string][]): DataField => ({ tag, ind1: ind[0], ind2: ind[1], subfields });
const rec = (...fields: DataField[]): MarcRecord => ({ leader: '00000cam a2200000 a 4500', fields: [
  { tag: '001', data: 'x' }, { tag: '008', data: '860227s1964    iq            000 0 ara  ' }, f('245', '00', ['a', 'Tafsīr']), ...fields] });
const get = (r: MarcRecord, tag: string) => r.fields.filter((x) => x.tag === tag) as DataField[];
const val = (x: DataField | undefined, code: string) => (x?.subfields || []).filter(([c]) => c === code).map(([, v]) => v);
/** Whole both ways: straight through the converters, and saved in between. Returns what the saved record exports. */
function whole(r: MarcRecord): MarcRecord {
  assert.deepEqual(roundTrip(r).issues, [], 'converters');
  const back = bibframeToMarc(save(marcToBibframe(r)), { recordId: 'x' });
  assert.deepEqual(compareRecords(r, back), [], 'saved in between');
  return back;
}

test('every record of the public set comes back whole after it was saved', () => {
  for (const r of parseMarcXml(readFileSync('test/fixtures/round-trip/lc-set.xml', 'utf8'))) {
    assert.deepEqual(compareRecords(r, bibframeToMarc(save(marcToBibframe(r)))), [], JSON.stringify(r.fields[0]));
  }
});

test('fields kept as MARC survive a save, once each', () => {
  const back = whole(rec(f('501', '  ', ['a', 'With: al-Lumʻah al-Māridīnīyah.']), f('510', '4 ', ['a', 'Brockelmann. GAL,'], ['c', 'GII, p. 208']), f('561', '  ', ['a', 'Purchase, 1945.'], ['5', 'DLC'])));
  for (const tag of ['501', '510', '561']) assert.equal(get(back, tag).length, 1, tag);
});

test('the uniform title (240) survives a save, and the Work is still the record\'s own', () => {
  const r = rec(f('100', '1 ', ['a', 'Jurjānī,']), f('240', '10', ['a', 'Taʻrīfāt']));
  const back = whole(r);
  assert.equal(val(get(back, '758')[0], '1')[0], uriSet.work);
  const work: any = save(marcToBibframe(r))['@graph'].find((n: any) => n['@id'] === uriSet.work);
  assert.ok(JSON.stringify(work['bf:expressionOf']).includes('Taʻrīfāt'));
  // A bare link between the record's own entities is still built by Moon, never copied from the form.
  const bare: any = buildW3CJsonLd({ workData: { 'bf:title': { 'bf:mainTitle': 'x' }, 'bf:expressionOf': { '@id': u('old') } }, instanceData: {}, uriSet })['@graph'][0];
  assert.equal(bare['bf:expressionOf'], undefined);
});

test('a role given as a word and as an address is one role, and both come back', () => {
  const edt = 'http://id.loc.gov/vocabulary/relators/edt';
  assert.deepEqual(rolesOf(f('700', '1 ', ['a', 'x'], ['e', 'editor.'], ['4', edt])), [{ '@id': edt, '@type': 'bf:Role', 'rdfs:label': 'editor' }]);
  assert.equal(rolesOf(f('700', '1 ', ['e', 'author'], ['4', 'aut'], ['4', 'http://id.loc.gov/vocabulary/relators/aut'])).length, 1);
  // The order of the words need not be the order of the codes.
  assert.deepEqual(rolesOf(f('700', '1 ', ['e', 'editor'], ['e', 'translator'], ['4', 'trl'], ['4', 'edt'])).map((r) => r['rdfs:label']), ['translator', 'editor']);
  // Two words, one code neither names: which is whose is not guessed.
  assert.deepEqual(rolesOf(f('700', '1 ', ['e', 'dancer'], ['e', 'singer'], ['4', 'zzz'])).map((r) => [r['@id'], r['rdfs:label']]),
    [['http://id.loc.gov/vocabulary/relators/zzz', 'zzz'], [undefined, 'dancer'], [undefined, 'singer']]);
  const back = whole(rec(f('100', '1 ', ['a', 'Qalbawī'], ['e', 'author'], ['4', 'aut']), f('700', '1 ', ['a', 'Ṣiqillī'], ['e', 'editor'], ['4', edt])));
  assert.deepEqual([val(get(back, '700')[0], 'e'), val(get(back, '700')[0], '4')], [['editor'], ['edt']]);
});

test('a former owner or an editor is not made the author by a save', () => {
  const back = whole(rec(f('700', '1 ', ['a', 'Manṣūrī, Maḥmūd al-Imām,'], ['e', 'former owner.']), f('710', '2 ', ['a', 'Library of Congress.'])));
  assert.equal(get(back, '100').length + get(back, '110').length, 0);
  const primary = (role: any) => JSON.stringify(buildW3CJsonLd({ workData: { 'bf:contribution': [{ 'bf:agent': { 'rdfs:label': 'x' }, ...(role ? { 'bf:role': role } : {}) }] }, instanceData: {}, uriSet })).includes('PrimaryContribution');
  assert.deepEqual([undefined, 'aut', { 'rdfs:label': 'مؤلف' }, 'edt', { 'rdfs:label': 'editor' }].map(primary), [true, true, true, false, false]);
});

test('a translation stays marked as one (041 first indicator 1), with the language it was translated from', () => {
  for (const codes of [[['a', 'eng'], ['a', 'ara']], [['a', 'ara'], ['h', 'per']], [['a', 'araeng'], ['h', 'per']]] as [string, string][][]) {
    const back = whole(rec(f('041', '1 ', ...codes)));
    assert.equal(get(back, '041').length, 1);
    assert.deepEqual([get(back, '041')[0].ind1, get(back, '041')[0].subfields], ['1', codes]);
  }
  // Its languages were edited: the new ones, and still a translation from Persian.
  const read = marcToBibframe(rec(f('041', '1 ', ['a', 'ara'], ['h', 'per'])));
  read.work['bf:language'] = ['ara', 'fre'].map((l) => ({ '@id': `http://id.loc.gov/vocabulary/languages/${l}` }));
  const edited = get(bibframeToMarc(save(read)), '041');
  assert.deepEqual(edited.map((x) => [x.ind1, x.subfields]), [['1', [['a', 'ara'], ['a', 'fre'], ['h', 'per']]]]);
  // A translation made in Moon says so too.
  const made = bibframeToMarc(buildW3CJsonLd({ workData: { 'bf:title': { 'bf:mainTitle': 'x' }, 'bf:language': 'eng', 'bf:translationOf': { '@id': u('other'), '@type': 'bf:Work', 'rdfs:label': 'القبسات' } }, instanceData: {}, uriSet }));
  assert.deepEqual(get(made, '041').map((x) => [x.ind1, x.subfields]), [['1', [['a', 'eng']]]]);
});

test('what only the original field says comes back: cancelled numbers, prices, sources, a traced series', () => {
  const back = whole(rec(
    f('010', '  ', ['a', '  2002529895'], ['z', '   88930849 ']),
    f('020', '  ', ['a', '9780394740676 (pbk.)'], ['c', '$7.95']), f('020', '  ', ['c', '$15.00 (U.S.)']), f('020', '  ', ['z', '9780394740683']),
    f('490', '1 ', ['6', '880-01'], ['a', 'Silsilat turāth.'], ['a', 'al-Turāth al-tafsīrī ;'], ['v', '2']),
    f('520', '3 ', ['a', 'A commentary.'], ['c', 'World Digital Library.']),
    f('880', '1 ', ['6', '490-01/(3/r'], ['a', 'سلسلة تراث.'], ['a', 'التراث التفسيري ؛'], ['v', '2']),
  ));
  assert.equal(get(back, '020').length, 3);
  assert.deepEqual([get(back, '490')[0].ind1, val(get(back, '490')[0], 'a').length], ['1', 2]);
  assert.deepEqual([get(back, '880').length, get(back, '880')[0].ind1, val(get(back, '880')[0], 'a').length], [1, '1', 2]);
  assert.equal(get(back, '520')[0].ind1, '3');
  // Edited since: the record's own summary goes out, not the old one.
  const read = marcToBibframe(rec(f('520', '  ', ['a', 'Old.'], ['c', 'WDL.'])));
  read.work['bf:summary'] = { '@type': 'bf:Summary', 'rdfs:label': 'New.' };
  assert.deepEqual(get(bibframeToMarc(save(read)), '520').map((x) => x.subfields), [[['a', 'New.']]]);
});

test('a reprint\'s second date in one 260 comes back', () => {
  const back = whole(rec(f('260', '  ', ['a', 'Berlin,'], ['c', '1861'], ['a', '[Bagdad,'], ['b', 'Maktabat-al-Muthanná,'], ['c', '1964?]'])));
  assert.equal(get(back, '264').length, 0);
});

test('the comparison tells two works by one author apart, and sees a changed translation mark', () => {
  const two = rec(f('700', '12', ['6', '880-02'], ['a', 'Thaʻālibī.'], ['t', 'Ījāz.']), f('700', '12', ['6', '880-03'], ['a', 'Thaʻālibī.'], ['t', 'Bard.']));
  const renumbered = rec(f('700', '12', ['6', '880-03'], ['a', 'Thaʻālibī.'], ['t', 'Ījāz.']), f('700', '12', ['6', '880-04'], ['a', 'Thaʻālibī.'], ['t', 'Bard.']));
  assert.deepEqual(compareRecords(two, renumbered), []);
  assert.deepEqual(compareRecords(rec(f('041', '1 ', ['a', 'eng'])), rec(f('041', '0 ', ['a', 'eng']))), [{ tag: '041', kind: 'changed', code: 'ind1', before: '1', after: '0' }]);
});
