/**
 * From the manuscript reader to a Moon record: its catalogue record becomes a linked Work / Instance / Item draft, and what
 * it found on the pages is added only when the cataloguer presses it.
 */
import { readImport } from './marc/marcSource';
import { toMoonRecord } from './marc/marcBatch';
import { generateRecordId } from './uriMintingService';
import { toMarcRecord, type About, type ReaderFacts, type ReaderLine, type ReaderRecord } from '../app/utils/manuscriptReader';

const list = (v: any): any[] => (Array.isArray(v) ? v : v ? [v] : []);
const labelOf = (n: any): string => { const l = typeof n === 'string' ? n : n?.['rdfs:label'] ?? ''; return String(Array.isArray(l) ? l[0] : l?.['@value'] ?? l); };
const plain = (s: string) => s.replace(/[\u064b-\u0652\u0640]/g, '').replace(/[أإآ]/g, 'ا').replace(/\s+/g, ' ').trim();

/** An unsaved draft for Moon Studio, on the manuscript template; it remembers the page it came from. */
export function readerDraft(r: ReaderRecord, cataloger = '', id = generateRecordId()) {
  const record: any = toMoonRecord(readImport(toMarcRecord(r)), id, cataloger, 'Manuscript reader');
  record.metadata = { ...record.metadata, templateId: 'manuscript', catalogingInterface: 'Manuscript reader', resourceType: 'Manuscript', materialType: 'manuscript', carrierKind: 'print', manuscriptReader: { key: r.key, call: r.call || '' } };
  return record;
}

export interface Offer { id: string; kind: 'summary' | 'incipit' | 'person' | 'topic'; label: string; lines: number[] }

/** The first lines of the text as the note cataloguers write: "أوله: …" */
export function incipit(lines: ReaderLine[]): string {
  const body = lines.filter((l) => l.kind !== 'margin' && (l.fixed || (l.text && l.conf >= 0.8)));
  const words = body.slice(0, 3).flatMap((l) => (l.fixed || l.text).split(/\s+/)).slice(0, 22);
  return words.length >= 5 ? `أوله: ${words.join(' ')}…` : '';
}

/** What a page offers to the open record, without what the record already says. */
export function readerOffers(work: any, lines: ReaderLine[], facts: ReaderFacts, about?: About | null): Offer[] {
  const out: Offer[] = [];
  const has = (prop: string, label: string) => list(work?.[prop]).some((n) => plain(labelOf(n)) === plain(label));
  if (about?.summary && !has('bf:summary', about.summary)) out.push({ id: 'summary', kind: 'summary', label: about.summary, lines: [] });
  const first = incipit(lines);
  if (first && !list(work?.['bf:note']).some((n) => /^\s*أ[\u064b-\u0652]*وله/.test(labelOf(n)))) out.push({ id: 'incipit', kind: 'incipit', label: first, lines: [] });
  const seen = new Set<string>();
  for (const p of facts.people) {
    const name = p.who && [p.who.name.replace(/^[[\]\d\s–.-]+/, '').trim(), p.who.died ? `توفي ${p.who.died} هجري` : ''].filter(Boolean).join('، ');
    if (name && !seen.has(plain(name)) && !has('bf:subject', name)) { seen.add(plain(name)); out.push({ id: `person:${name}`, kind: 'person', label: name, lines: p.lines }); }
  }
  return out;
}

/** The Work with one offer added. Machine-made text says so, for whoever reviews the record. */
export function withOffer(work: any, o: Offer): any {
  const add = (prop: string, node: any) => ({ ...work, [prop]: [...list(work?.[prop]), node] });
  if (o.kind === 'summary') return add('bf:summary', { '@type': 'bf:Summary', 'rdfs:label': o.label, 'bf:note': { '@type': 'bf:Note', 'rdfs:label': 'Machine-made from one page by the manuscript reader; checked by the cataloguer who added it.' } });
  if (o.kind === 'incipit') return add('bf:note', { '@type': 'bf:Note', 'rdfs:label': o.label });
  return add('bf:subject', { '@type': o.kind === 'person' ? 'bf:Person' : 'bf:Topic', 'rdfs:label': o.label });
}

/** What of an open record tells the reader which manuscript it is. */
export function recordClues(work: any, instance: any, item?: any): { call: string; title: string } {
  const title = list(work?.['bf:title'])[0] ?? list(instance?.['bf:title'])[0];
  const main = title?.['bf:mainTitle'] ?? '';
  const mark = [...list(item?.['bf:identifiedBy']), ...list(item?.['bf:shelfMark']), ...list(instance?.['bf:identifiedBy'])]
    .find((n) => list(n?.['@type']).some((t: string) => /ShelfMark|shelfMark/.test(t)) || typeof n === 'string');
  const call = typeof mark === 'string' ? mark : mark?.['rdf:value'] ?? mark?.['rdfs:label'] ?? '';
  return { call: String(list(call)[0] ?? ''), title: String((Array.isArray(main) ? main.find((m: any) => /[\u0600-\u06ff]/.test(String(m))) ?? main[0] : main?.['@value'] ?? main) ?? '') };
}
