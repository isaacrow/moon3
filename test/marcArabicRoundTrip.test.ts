// What the Library of Congress's Arabic records lost on their way through Moon, and no longer do: area codes of
// three parts, the number of a series held in two scripts, and Arabic forms Moon could not write again.
// (The examples are cut from LC records; found by running 137 of them that have 880 fields through Moon.)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import type { DataField, MarcRecord } from '../src/services/marc/marcRecord';
import { bibframeToMarc } from '../src/services/marc/bibframeToMarc';
import { roundTrip, toMoonDocument } from '../src/services/marc/marcRoundTrip';

const f = (tag: string, ind: string, ...subfields: [string, string][]): DataField => ({ tag, ind1: ind[0], ind2: ind[1], subfields });
const rec = (...fields: DataField[]): MarcRecord => ({ leader: '00000cam a2200000 a 4500', fields: [
  { tag: '001', data: 'x' }, { tag: '008', data: '860227s1964    iq            000 0 ara  ' }, f('245', '00', ['a', 'Tafsīr']), ...fields] });
const get = (r: MarcRecord, tag: string) => r.fields.filter((x) => x.tag === tag) as DataField[];
const val = (x: DataField, code: string) => x.subfields.filter(([c]) => c === code).map(([, v]) => v);
/** The 880 that a field's own $6 names. */
const arabicOf = (r: MarcRecord, tag: string) => {
  const n = val(get(r, tag)[0], '6')[0]?.slice(4);
  return n ? get(r, '880').find((x) => val(x, '6')[0].startsWith(`${tag}-${n}`)) : undefined;
};

test('area codes of every length come back: states, the West Bank, and more than three', () => {
  const codes = ['n-us-dc', 'awba---', 'aw-----', 'a-iq---', 't------'];
  const { back, issues } = roundTrip(rec(f('043', '  ', ...codes.map((c): [string, string] => ['a', c]))));
  assert.deepEqual(issues, []);
  assert.deepEqual(val(get(back, '043')[0], 'a'), codes);
  const bad = toMoonDocument(rec(f('043', '  ', ['a', 'not a code'], ['a', 'n-us-dc-xx'])));
  assert.ok(!JSON.stringify(bad).includes('geographicAreas'), 'what is not an area code makes no address');
});

test('a series in two scripts keeps its number in both, and its mark once', () => {
  const r = rec(
    f('490', '0 ', ['6', '880-01'], ['a', 'Tafsīr al-Kitāb al-Muqaddas ;'], ['v', '3']),
    f('880', '0 ', ['6', '490-01/(3/r'], ['a', '\u200fتفسير الكتاب المقدس ؛\u200f'], ['v', '\u200f3']),
  );
  const { back, issues } = roundTrip(r);
  assert.deepEqual(issues, []);
  assert.deepEqual([val(get(back, '490')[0], 'a'), val(get(back, '490')[0], 'v')], [['Tafsīr al-Kitāb al-Muqaddas ;'], ['3']]);
  assert.deepEqual(val(arabicOf(back, '490')!, 'v').map((v) => v.replace(/\u200f/g, '')), ['3']);
  const statement = (toMoonDocument(r) as any)['@graph'].flatMap((n: any) => n['bf:seriesStatement'] || []);
  assert.equal(statement[0], 'Tafsīr al-Kitāb al-Muqaddas ; 3');
  assert.ok(!statement.some((s: string) => /[;؛][\s\u200f]*;/u.test(s)), 'no doubled mark');
});

test('two series, each in two scripts, stay two', () => {
  const { back, issues } = roundTrip(rec(
    f('490', '0 ', ['6', '880-01'], ['a', 'Fahāris ;'], ['v', '2']),
    f('490', '0 ', ['6', '880-02'], ['a', 'Silsilat taḥqīqāt ;'], ['v', '39']),
    f('880', '0 ', ['6', '490-01/(3/r'], ['a', 'فهارس ؛'], ['v', '2']),
    f('880', '0 ', ['6', '490-02/(3/r'], ['a', 'سلسلة تحقيقات ؛'], ['v', '39']),
  ));
  assert.deepEqual(issues, []);
  assert.equal(get(back, '490').length, 2);
  assert.equal(get(back, '880').length, 2);
});

test('a series saved with the doubled mark, as Moon once read it, goes out right', () => {
  const doc = toMoonDocument(rec(f('490', '0 ', ['a', 'Fahāris ;'], ['v', '2']))) as any;
  doc['@graph'].find((n: any) => n['bf:seriesStatement'])['bf:seriesStatement'] = ['Fahāris ; ; 2', 'فهارس ؛ ; 2'];
  const back = bibframeToMarc(doc, { recordId: 'x' });
  assert.deepEqual(val(get(back, '490')[0], 'a'), ['Fahāris ;']);
  assert.deepEqual(val(get(back, '490')[0], 'v'), ['2']);
  assert.deepEqual(val(arabicOf(back, '490')!, 'a'), ['فهارس ؛']);
});

test('the Arabic publisher line keeps its own date: Arabic digits, or the two years the other way round', () => {
  for (const date of ['١٢٩٨ [١٨٨١].', '[1881] 1298.']) for (const tag of ['260', '264']) {
    const ind = tag === '264' ? ' 1' : '  ';
    const { back, issues } = roundTrip(rec(
      f(tag, ind, ['6', '880-01'], ['a', 'al-Astānah :'], ['b', 'Maṭbaʻat al-Jawāʼib,'], ['c', '1298 [1881]']),
      f('880', ind, ['6', `${tag}-01/(3/r`], ['a', 'الآستانة :'], ['b', 'مطبعة الجوائب،'], ['c', date]),
    ));
    assert.deepEqual(issues, [], `${tag} ${date}`);
    assert.equal(get(back, '880').length, 1, 'one Arabic line, not two');
    assert.deepEqual(val(arabicOf(back, tag)!, 'c'), [date]);
  }
});

test("an Arabic publisher line is Moon's own once the publisher was edited, and gone once its Arabic was removed", () => {
  const r = rec(
    f('260', '  ', ['6', '880-01'], ['b', 'Maṭbaʻat al-Jawāʼib,'], ['c', '1298']),
    f('880', '  ', ['6', '260-01/(3/r'], ['b', 'مطبعة الجوائب،'], ['c', '١٢٩٨.']),
  );
  const edited = (label: string | string[]) => {
    const doc = toMoonDocument(r) as any;
    doc['@graph'].find((n: any) => n['bf:provisionActivity'])['bf:provisionActivity'][0]['bf:agent'] = [{ 'rdfs:label': label }];
    return JSON.stringify(get(bibframeToMarc(doc, { recordId: 'x' }), '880'));
  };
  const both = edited(['Dār al-Jadīd', 'دار الجديد']);
  assert.ok(both.includes('دار الجديد') && !both.includes('الجوائب'), both);
  assert.ok(!edited(['Maṭbaʻat al-Jawāʼib', 'مطبعة أخرى']).includes('الجوائب'), 'only the Arabic was edited');
  assert.ok(!edited('Maṭbaʻat al-Jawāʼib').includes('الجوائب'), 'the Arabic was removed');
});

test('Arabic forms whose link is missing or names the other publication field are still found', () => {
  const name = roundTrip(rec(f('100', '1 ', ['a', 'Rumī, Maḥmūd ibn Ilyās,'], ['e', 'author.']), f('880', '1 ', ['6', '100-01/(3/r'], ['a', 'رومي، محمود بن إلياس.'])));
  assert.deepEqual(name.issues, []);
  assert.ok(arabicOf(name.back, '100'));
  for (const date of ['1970.', '١٩٧٠.']) {
    const pub = roundTrip(rec(
      f('264', ' 1', ['6', '880-04'], ['a', '[al-Qāhirah] :'], ['b', 'Maṭbaʻat Qāṣid Khayr,'], ['c', '1970.']),
      f('880', '  ', ['6', '260-04//r'], ['a', '[القاهرة] :'], ['b', 'مطبعة قاصد خير،'], ['c', date]),
    ));
    assert.deepEqual(pub.issues, []);
    assert.equal(val(arabicOf(pub.back, '264')!, 'c')[0].replace(/\.$/, ''), date.replace(/\.$/, ''));
  }
  // Two names without links: which one the Arabic form belongs to cannot be known, so it is given to neither.
  const two = toMoonDocument(rec(f('700', '1 ', ['a', 'Aḥmad']), f('700', '1 ', ['a', 'ʻAlī']), f('880', '1 ', ['6', '700-01/(3/r'], ['a', 'علي']))) as any;
  for (const n of two['@graph']) assert.ok(!JSON.stringify(n['bf:contribution'] || '').includes('علي'));
});

test('a publisher line in Latin letters with an Arabic comma is not lost', () => {
  const { issues } = roundTrip(rec(
    f('260', '  ', ['6', '880-01'], ['a', '[Beirut :'], ['b', 's.n.],'], ['c', '1416']),
    f('880', '  ', ['6', '260-01/(3/r'], ['a', '[Beirut :'], ['b', 's.n.]،'], ['c', '1416']),
  ));
  assert.deepEqual(issues, []);
});

test('a variant title with an Arabic label of its own comes back', () => {
  const { back, issues } = roundTrip(rec(
    f('246', '1 ', ['6', '880-01'], ['i', 'Title head of fol. 2a:'], ['a', 'Qism al-thālith']),
    f('880', '  ', ['6', '246-01/(3/r'], ['i', 'Title on top edge:'], ['a', 'قسم الثالث.']),
  ));
  assert.deepEqual(issues, []);
  assert.deepEqual(val(arabicOf(back, '246')!, 'i'), ['Title on top edge:']);
});
