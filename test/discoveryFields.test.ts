// The discovery search and its page read records through one file, in the shape Moon publishes and in the flat
// shape outside sources come in. Labels are always plain text: a language-tagged value would crash the page.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { contributorsOf, dateOf, kindsOf, languagesOf, matches, subjectsOf, titleOf } from '../supabase/functions/server/discoveryFields.tsx';

const ar = (v: string) => ({ '@value': v, '@language': 'ar' });
const MOON = { '@graph': [
  { '@id': 'https://mooon.site/resource/work/1', '@type': ['bf:Work', 'bf:Text'],
    'bf:title': { '@type': 'bf:Title', 'bf:mainTitle': ar('أصداء السيرة الذاتية') },
    'bf:language': { '@id': 'http://id.loc.gov/vocabulary/languages/ara', 'rdfs:label': ar('العربية') },
    'bf:subject': [{ '@id': 'https://mooon.site/resource/topic/t1', 'rdfs:label': ar('الأدباء المصريون') }],
    'bf:contribution': [
      { '@type': ['bf:Contribution', 'bf:PrimaryContribution'], 'bf:role': { '@id': 'http://id.loc.gov/vocabulary/relators/aut', 'rdfs:label': ar('مؤلف') }, 'bf:agent': { '@id': 'https://mooon.site/resource/agent/a1', 'rdfs:label': ar('محفوظ، نجيب') } },
      { '@type': 'bf:Contribution', 'bf:agent': { '@type': 'bf:Person', 'rdfs:label': 'No Address' } }],
    'bf:adminMetadata': [{ '@type': 'bf:AdminMetadata', 'bf:date': { '@value': '2026-11-05' }, 'bf:agent': { 'rdfs:label': 'secretary' } }] },
  { '@id': 'https://mooon.site/resource/instance/1', '@type': 'bf:Instance', 'bf:provisionActivity': [{ '@type': 'bf:Publication', 'bf:date': ['1995', { '@value': '1995', '@type': 'edtf' }] }] },
] };
const OUTSIDE = { '@graph': [
  { '@type': ['bf:Work'], 'bf:title': { 'bf:mainTitle': 'Midaq Alley' }, 'bf:subject': 'Cairo', 'bf:language': 'http://id.loc.gov/vocabulary/languages/eng' },
  { '@type': ['bf:Contribution'], 'bf:agent': { 'rdfs:label': 'Mahfouz, Naguib' } }, { '@type': 'bf:Publication', 'bf:date': '1966' }] };

test('a published record: people, subjects, language, title and date as plain text', () => {
  assert.deepEqual(contributorsOf(MOON), [
    { label: 'محفوظ، نجيب', uri: 'https://mooon.site/resource/agent/a1', role: 'مؤلف' }, { label: 'No Address', uri: 'No Address', role: '' }]);
  assert.deepEqual(subjectsOf(MOON), [{ label: 'الأدباء المصريون', uri: 'https://mooon.site/resource/topic/t1' }]);
  assert.deepEqual(languagesOf(MOON), [{ label: 'العربية', uri: 'http://id.loc.gov/vocabulary/languages/ara' }]);
  assert.equal(titleOf(MOON), 'أصداء السيرة الذاتية');
  assert.equal(dateOf(MOON), '1995');
  assert.deepEqual(kindsOf(MOON), ['Work', 'Instance']);
});

test('a flat record from an outside source reads the same way', () => {
  assert.equal(contributorsOf(OUTSIDE)[0].label, 'Mahfouz, Naguib');
  assert.equal(subjectsOf(OUTSIDE)[0].label, 'Cairo');
  assert.equal(titleOf(OUTSIDE), 'Midaq Alley');
  assert.equal(dateOf(OUTSIDE), '1966');
  for (const empty of [null, {}, { '@graph': [null] }]) assert.deepEqual([contributorsOf(empty), titleOf(empty), dateOf(empty)], [[], '', '']);
});

test('search: every word, in any order and Arabic spelling, and never the people who made the record', () => {
  const record = { title: 'أصداء السيرة الذاتية', document: MOON };
  for (const q of ['نجيب محفوظ', 'اصداء السيره', 'محفوظ 1995']) assert.ok(matches(record, q), q);
  for (const q of ['محفوظ 1996', 'secretary', 'AdminMetadata']) assert.ok(!matches(record, q), q);
});

test('discovery reads the storage records are kept in, and does not show a failure as nothing found', () => {
  const read = (f: string) => readFileSync(new URL(`../supabase/functions/server/${f}`, import.meta.url), 'utf8');
  for (const f of ['discovery.tsx', 'discoveryProviders.tsx']) {
    assert.match(read(f), /import \* as kv from "\.\/kv_store\.tsx"/, f);
    assert.doesNotMatch(read(f), /db\.kv/, `${f}: the table behind db.kv* does not exist`);
  }
  assert.match(read('discoveryProviders.tsx'), /every\(\(r\) => r\.status === 'rejected'\)\) throw/);
});
