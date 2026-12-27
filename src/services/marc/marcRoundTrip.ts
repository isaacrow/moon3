/**
 * MARC → Moon → MARC, and what did not come back (Phase 13 S17). A record goes through Moon's import
 * (marcToBibframe) and export (bibframeToMarc); each field of the original is looked for in the result:
 * - lost: no field with that tag came back;
 * - subfields lost: the field came back without one of its subfields;
 * - changed: the subfield came back with other words (punctuation and spacing aside).
 * - an indicator that says something came back different: 041 1 (a translation), 490 1 (a traced series).
 * - an 880 (the Arabic form of a field) whose words did not come back is lost.
 * Fields Moon makes itself (001, 003, 005, 008, 040, 336-338 …) are left out of the comparison.
 * Kept free of the browser so CI and the tests can run it.
 */
import type { DataField, MarcRecord } from './marcRecord';
import { isControl } from './marcRecord';
import { marcToBibframe } from './marcToBibframe';
import { bibframeToMarc } from './bibframeToMarc';

export interface RoundTripIssue { tag: string; kind: 'lost' | 'subfield-lost' | 'changed'; code?: string; before?: string; after?: string }

/** Tags whose content Moon rebuilds rather than carries (compared elsewhere, or system fields). */
const SKIP = /^(001|003|005|008|035|040|066|336|337|338|880|9\d\d)$/;
/** Fields whose first indicator is a statement of its own: a translation (041), a traced series (490). */
const INDICATOR = /^(041|490)$/;
const norm = (s: string) => s.normalize('NFC').replace(/[\s.,:;/=+،؛]+$/u, '').replace(/^[\s[(]+|[\s\])]+$/g, '').replace(/\s+/g, ' ').trim().toLowerCase();

export function toMoonDocument(r: MarcRecord): { '@graph': any[] } {
  const { work, instance, item } = marcToBibframe(r);
  const w = { '@id': 'https://mooon.site/resource/work/rt', ...work };
  const i = { '@id': 'https://mooon.site/resource/instance/rt', ...instance, 'bf:instanceOf': { '@id': w['@id'] } };
  const graph = [w, i];
  if (item && Object.keys(item).length > 1) graph.push({ '@id': 'https://mooon.site/resource/item/rt', ...item, 'bf:itemOf': { '@id': i['@id'] } });
  return { '@graph': graph };
}

export function roundTrip(r: MarcRecord, now?: Date): { back: MarcRecord; issues: RoundTripIssue[] } {
  const back = bibframeToMarc(toMoonDocument(r) as any, { recordId: 'rt', now });
  return { back, issues: compareRecords(r, back) };
}

/** What of the original `r` is not in `back`. */
export function compareRecords(r: MarcRecord, back: MarcRecord): RoundTripIssue[] {
  const issues: RoundTripIssue[] = [];
  const out = back.fields.filter((f): f is DataField => !isControl(f));
  // An 880 came back when one 880 of the result has all its words (names' roles, $e, are rebuilt, so not compared).
  const letters = (v: string) => v.normalize('NFC').replace(/[\s\p{P}\p{S}\u200e\u200f\u202a-\u202e]/gu, '').toLowerCase();
  const arabicForms = out.filter((g) => g.tag === '880').map((g) => g.subfields.filter(([d]) => !/\d/.test(d)).map(([, v]) => letters(v)).join('|'));
  const cameBack = (f: DataField) => arabicForms.some((g) => f.subfields.every(([d, v]) => /[\de]/.test(d) || g.includes(letters(v))));
  for (const f of r.fields) {
    if (!isControl(f) && f.tag === '880' && !cameBack(f)) {
      issues.push({ tag: '880', kind: 'lost', before: f.subfields.map(([c, v]) => `$${c}${v}`).join('') });
    }
    if (isControl(f) || SKIP.test(f.tag)) continue;
    const same = out.filter((g) => g.tag === f.tag);
    if (!same.length) { issues.push({ tag: f.tag, kind: 'lost' }); continue; }
    // The returned field of this tag that shares most subfields with the original. (Not the $6 number: it is new
    // in each record, so another field may carry it now.)
    const score = (g: DataField) => f.subfields.filter(([c, v]) => c !== '6' && g.subfields.some(([d, w]) => d === c && norm(w) === norm(v))).length;
    const best = same.reduce((a, g) => (score(g) > score(a) ? g : a), same[0]);
    if (INDICATOR.test(f.tag) && best.ind1 !== f.ind1) issues.push({ tag: f.tag, kind: 'changed', code: 'ind1', before: f.ind1, after: best.ind1 });
    for (const [code, value] of f.subfields) {
      if (/^[0-9]$/.test(code) || !norm(value)) continue; // links and system subfields ($0 $1 $6 …) are compared elsewhere
      const there = best.subfields.filter(([c]) => c === code);
      if (!there.length) issues.push({ tag: f.tag, kind: 'subfield-lost', code, before: value });
      else if (!there.some(([, v]) => norm(v) === norm(value))) issues.push({ tag: f.tag, kind: 'changed', code, before: value, after: there[0][1] });
    }
  }
  return issues;
}

/** Many records: how often each tag (or tag$code) is lost or changed, most frequent first. */
export function roundTripReport(records: MarcRecord[]): { records: number; clean: number; counts: Array<[string, number]> } {
  const counts = new Map<string, number>();
  let clean = 0;
  for (const r of records) {
    let issues: RoundTripIssue[];
    try { issues = roundTrip(r).issues; } catch { issues = [{ tag: '*', kind: 'lost' }]; }
    if (!issues.length) clean++;
    for (const k of new Set(issues.map((i) => `${i.kind} ${i.tag}${i.code ? '$' + i.code : ''}`))) counts.set(k, (counts.get(k) || 0) + 1);
  }
  return { records: records.length, clean, counts: [...counts.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])) };
}

/** A field as one line, the way MarcEdit shows it: "245 10 $aTitle /$cby X." (blank indicators as \). */
export function fieldLine(f: MarcRecord['fields'][number]): string {
  if (isControl(f)) return `${f.tag} ${f.data}`;
  const ind = (c: string) => (c && c !== ' ' ? c : '\\');
  return `${f.tag} ${ind(f.ind1)}${ind(f.ind2)} ${f.subfields.map(([c, v]) => `$${c}${v}`).join('')}`;
}

export interface PublicRoundTrip {
  converter: string;
  set: { name: string; source: string; records: number };
  clean: number;
  counts: Array<[string, number]>;
  records: Array<{ id: string; title: string; issues: RoundTripIssue[]; before: string[]; after: string[] }>;
}

/**
 * The public round-trip report (plan step A2): for a fixed set of records, each record's MARC as it went in and as
 * Moon gave it back, and what did not come back. Nothing in it changes with the day (005 is left out, and 008's
 * date entered is the fixed REPORT_DATE), so the same converter always gives the same report;
 * test/roundTripPublic.test.ts checks the published one is current.
 */
export const REPORT_DATE = new Date('2026-11-25T12:00:00Z');

export function publicRoundTrip(records: MarcRecord[], set: { name: string; source: string }): PublicRoundTrip {
  const summary = roundTripReport(records);
  return {
    converter: 'Moon: marcToBibframe, then bibframeToMarc',
    set: { ...set, records: records.length },
    clean: summary.clean,
    counts: summary.counts,
    records: records.map((r) => {
      const { back, issues } = roundTrip(r, REPORT_DATE);
      const f245 = r.fields.find((f) => f.tag === '245');
      const title = f245 && !isControl(f245) ? f245.subfields.filter(([c]) => /[abnp]/.test(c)).map(([, v]) => v).join(' ').replace(/\s*[/:;=.,]\s*$/, '') : '';
      const id = r.fields.find((f) => f.tag === '001');
      return {
        id: id && isControl(id) ? id.data.trim() : '',
        title,
        issues,
        before: r.fields.map(fieldLine),
        after: back.fields.filter((f) => f.tag !== '005').map(fieldLine),
      };
    }),
  };
}
