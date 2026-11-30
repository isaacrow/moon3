// Suggested links to LC Works and Hubs (lcWorks.tsx, plan step A3), on LC's real suggest answers kept in
// test/fixtures/lc-works: contributors weigh more than titles, the same LCCN settles it, a translation Hub ranks
// below the original, rejected candidates are not offered again, and an accepted link lands on the Work.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { workFacts, parseHits, scoreCandidate, rank, searchesFor, withLcLink, alike } from '../supabase/functions/server/lcWorks.tsx';

const fixture = (f: string) => JSON.parse(readFileSync(`test/fixtures/lc-works/${f}`, 'utf8'));
const doc = (title: string, who: string[], extra: any = {}) => ({ '@graph': [
  { '@id': 'https://mooon.site/resource/work/x', '@type': ['bf:Work', 'bf:Text'], 'bf:title': { '@type': 'bf:Title', 'bf:mainTitle': title },
    'bf:language': { '@id': 'http://id.loc.gov/vocabulary/languages/ara' },
    'bf:contribution': who.map((n) => ({ '@type': 'bf:Contribution', 'bf:agent': { '@type': 'bf:Person', 'rdfs:label': n } })), ...extra },
  { '@id': 'https://mooon.site/resource/instance/x', '@type': ['bf:Instance', 'bf:Print'], 'bf:instanceOf': { '@id': 'https://mooon.site/resource/work/x' },
    'bf:provisionActivity': { '@type': 'bf:Publication', 'bf:date': '1984' } },
] });

test('what Moon reads from its own record', () => {
  const f = workFacts(doc('al-Muqaddimah', ['Ibn Khaldūn, 1332-1406', 'ابن خلدون'], { 'bf:expressionOf': { '@id': 'http://id.loc.gov/resources/hubs/abc' } }));
  assert.deepEqual(f.titles, ['al-Muqaddimah']);
  assert.deepEqual(f.contributors, ['Ibn Khaldūn, 1332-1406', 'ابن خلدون']);
  assert.equal(f.language, 'ara');
  assert.equal(f.year, 1984);
  assert.deepEqual(f.linked, ['http://id.loc.gov/resources/hubs/abc']);
  assert.deepEqual(searchesFor(f), ['ibn khaldun muqaddimah', 'muqaddimah']);
});

test("LC's answer read: titles after the contributor's name, Arabic-script variants split off", () => {
  const hubs = parseHits(fixture('hubs-muqaddimah.json'), 'hub');
  assert.ok(hubs.length >= 3);
  const main = hubs.find((h) => /Muqaddimah$/.test(h.label))!;
  assert.ok(main.titles.some((t) => /^Kitāb al-ʻibar\. Muqaddimah$/.test(t)), main.titles.join(' | '));
  assert.ok(main.contributors.some((c) => c.startsWith('Ibn Khaldūn')));
});

test('the original Hub first, its translations below; contributors weigh more than titles', () => {
  const f = workFacts(doc('al-Muqaddimah', ['Ibn Khaldūn, 1332-1406']));
  const ranked = rank(f, parseHits(fixture('hubs-muqaddimah.json'), 'hub'));
  assert.match(ranked[0].label, /Kitāb al-ʻibar\. Muqaddimah$/);
  const english = ranked.find((c) => /Muqaddimah\. English$/.test(c.label));
  if (english) assert.ok(english.score < ranked[0].score && english.reasons.includes('other language'));

  const k = workFacts(doc('The tragedy of Karbala', ['Naquvi, Syed-Mohsin']));
  const works = rank(k, [...parseHits(fixture('works-karbala.json'), 'work'), ...parseHits(fixture('works-karbala-title.json'), 'work')]);
  assert.match(works[0].label, /^Naquvi, Syed-Mohsin\. The tragedy of Karbala/);
  const other = works.find((c) => !/Naquvi/.test(c.label) && /tragedy of Karbala/i.test(c.label));
  if (other) assert.ok(other.score < 0.6 && other.reasons.includes('other contributor'), 'the same title by another author is far below');
});

test('the same LCCN settles it; rejected and already linked candidates are left out', () => {
  const f = { titles: ['x'], contributors: [], lccns: ['57000086'], linked: [] };
  const c = { uri: 'http://id.loc.gov/resources/works/1', kind: 'work' as const, label: 'Something else', titles: ['y'], contributors: [], languages: [], dates: [], identifiers: ['57000086'] };
  assert.equal(scoreCandidate(f, c).score, 0.99);
  assert.deepEqual(rank(f, [c], [c.uri]), []);
  assert.ok(alike('Tārīkh Baghdād', 'tarikh baghdad') > 0.95, 'accents and case aside');
  assert.ok(alike('al-Muqaddimah', 'Muqaddimah') > 0.95, 'the article aside');
});

test('an accepted link lands on the Work: a Hub as bf:expressionOf, an LC Work as owl:sameAs, once', () => {
  const d = doc('al-Muqaddimah', ['Ibn Khaldūn']);
  const hub = 'http://id.loc.gov/resources/hubs/59025bb6-5f04-2e46-a99d-f043a7f44d80';
  const withHub = withLcLink(d, hub, 'hub');
  assert.deepEqual(withHub['@graph'][0]['bf:expressionOf'], { '@id': hub });
  assert.equal(d['@graph'][0]['bf:expressionOf'], undefined, 'the original is not touched');
  const twice = withLcLink(withHub, hub, 'hub');
  assert.deepEqual(twice['@graph'][0]['bf:expressionOf'], { '@id': hub });
  const both = withLcLink(withHub, 'http://id.loc.gov/resources/works/123', 'work');
  assert.deepEqual(both['@graph'][0]['owl:sameAs'], { '@id': 'http://id.loc.gov/resources/works/123' });
  assert.deepEqual(workFacts(both).linked.sort(), [hub, 'http://id.loc.gov/resources/works/123'].sort());
  assert.equal(withLcLink({ '@graph': [{ '@type': 'bf:Instance' }] }, hub, 'hub'), null);
});

// Plan step A3, the batch: searches LC can answer, names in both scripts, dates, and suggestions kept below
// "high" unless a contributor and the title both agree.
import { nameAlike, birthYear, withoutDates, cleanTitle, HIGH } from '../supabase/functions/server/lcWorks.tsx';

test('searches LC can answer: the surname of a name in either order, the main title without its subtitle', () => {
  const kramer = workFacts(doc('Sumerians', ['Samuel Noah Kramer'], { 'bf:title': { '@type': 'bf:Title', 'bf:mainTitle': 'Sumerians', 'bf:subtitle': 'Their History, Culture, and Character' } }));
  assert.deepEqual(kramer.mainTitles, ['Sumerians']);
  assert.deepEqual(searchesFor(kramer), ['kramer sumerians', 'sumerians']);
  const ranked = rank(kramer, parseHits(fixture('works-kramer-sumerians.json'), 'work'));
  assert.match(ranked[0].label, /^Kramer, Samuel Noah, 1897-1990\. The Sumerians/);
  assert.ok(ranked[0].score >= HIGH);
  // The edition and the series in brackets are not part of the title.
  assert.equal(cleanTitle('History of the Arabs, Revised 10th Edition'), 'History of the Arabs');
  assert.equal(cleanTitle('The Inner Journey (PARABOLA Anthology Series)'), 'The Inner Journey');
  assert.deepEqual(searchesFor(workFacts(doc('Ibn Khaldun', ['Ibn Khaldūn'], { 'bf:title': { 'bf:mainTitle': 'Ibn Khaldūn', 'bf:subtitle': 'Muqaddimah' } }))).slice(0, 1), ['ibn khaldun muqaddimah'], 'a main title that is the name: the subtitle is searched');
});

test("the uniform title in the record's access point is matched too", () => {
  const f = workFacts(doc('Children of the alley', ['Maḥfūẓ, Najīb, 1911-2006'], { 'bflc:aap': { '@value': 'Maḥfūẓ, Najīb, 1911-2006. Awlād ḥāritnā' } }));
  assert.ok(f.titles.includes('Awlād ḥāritnā'), f.titles.join(' | '));
  const g = workFacts(doc('Ali b. Abi Talib', [], { 'bflc:aap': 'Ali b. Abi Talib' }));
  assert.deepEqual(g.titles, ['Ali b. Abi Talib'], 'no contributor: the access point is the title');
});

test('a name in Arabic script matches its romanized form; dates aside, and other birth years mean another person', () => {
  assert.ok(nameAlike('نجيب محفوظ', 'Maḥfūẓ, Najīb, 1911-2006') >= 0.8);
  assert.ok(nameAlike('محفوظ، نجيب، 1911-2006', 'Maḥfūẓ, Najīb') >= 0.8);
  assert.equal(nameAlike('علي', 'Ali, Tariq'), 0, 'a short name alone never matches across scripts');
  assert.equal(withoutDates('Abū Nuwās, approximately 756-approximately 810'), 'Abū Nuwās');
  assert.equal(withoutDates('الميرداماد، محمد باقر بن محمد، توفي 1041 هجري'), 'الميرداماد، محمد باقر بن محمد');
  assert.equal(birthYear('Maḥfūẓ, Najīb, 1911-2006'), 1911);
  assert.equal(birthYear('Garnett, Lucy Mary Jane, -1934'), null);

  const palace = workFacts(doc('Palace Walk', ['نجيب محفوظ']));
  const ranked = rank(palace, parseHits(fixture('works-palace-walk.json'), 'work'));
  assert.match(ranked[0].label, /^Maḥfūẓ, Najīb, 1911-2006\. Palace walk/);
  assert.ok(ranked[0].score >= HIGH && ranked[0].reasons.includes('contributor'));

  const c = { uri: 'http://id.loc.gov/resources/works/2', kind: 'work' as const, label: 'Lee, Harper, 1890-1950. Eden', titles: ['Eden'], contributors: ['Lee, Harper, 1890-1950'], languages: [], dates: [], identifiers: [] };
  const other = scoreCandidate({ titles: ['Eden'], contributors: ['Lee, Harper, 1926-2016'], lccns: [], linked: [] }, c);
  assert.ok(other.score < 0.6 && other.reasons.includes('other dates'), `${other.score} ${other.reasons}`);
  const same = scoreCandidate({ titles: ['Eden'], contributors: ['Lee, Harper, 1890-1950'], lccns: [], linked: [] }, c);
  assert.ok(same.score >= HIGH && same.reasons.includes('dates'));
});

test('below "high": the same author\'s other book, a title with nobody named, a translation into another language', () => {
  const adamson = workFacts(doc('Philosophy in the Islamic World', ['Peter Adamson'], { 'bf:language': { '@id': 'http://id.loc.gov/vocabulary/languages/eng' } }));
  const ranked = rank(adamson, parseHits(fixture('works-adamson-philosophy.json'), 'work'));
  assert.equal(ranked[0].label, 'Adamson, Peter, 1972-. Philosophy in the Islamic world');
  for (const c of ranked.filter((x) => /jurisprudence|very short|volume 4/i.test(x.label))) assert.ok(c.score < HIGH, `${c.label} ${c.score}`);

  const guide = workFacts(doc('Baghdad', ['Catherine Arnold'], { 'bf:title': { 'bf:mainTitle': 'Baghdad', 'bf:subtitle': 'The Bradt City Guide' } }));
  for (const c of rank(guide, parseHits(fixture('works-baghdad-title.json'), 'work'))) assert.ok(c.score < HIGH, `${c.label} ${c.score}`);

  const irshad = workFacts(doc('Irshad', ['Muzaffer Ozak'], { 'bf:language': { '@id': 'http://id.loc.gov/vocabulary/languages/eng' } }));
  const hub = rank(irshad, parseHits(fixture('hubs-ozak-irshad.json'), 'hub'))[0];
  assert.ok(hub && /Albanian/.test(hub.label) && hub.score < HIGH && hub.reasons.includes('other language'), `${hub?.label} ${hub?.score}`);
});
