/**
 * What the discovery search and its page read from a BIBFRAME document: title, people, subjects, language, date.
 *
 * Moon's published records keep contributions, titles and publication inside their Work or Instance, and write text
 * with its language ({"@value", "@language"}). Records from outside sources are flatter, with plain text. Everything
 * here reads both and always gives plain text, so the server and the page can never disagree. Pure: no database.
 */
import { fold } from './searchCore.tsx';

const BF = 'http://id.loc.gov/ontologies/bibframe/';

export interface Named {
  label: string;
  /** The entity's address; its name when it has no address. What browsing and the filters match on. */
  uri: string;
}
export interface Contributor extends Named { role: string }

const list = (v: any): any[] => (v == null ? [] : Array.isArray(v) ? v : [v]);
const get = (node: any, name: string): any[] => list(node?.[`bf:${name}`] ?? node?.[BF + name]);
const graphOf = (doc: any): any[] => list(doc?.['@graph']).filter((n) => n && typeof n === 'object');
const isA = (node: any, name: string): boolean =>
  list(node?.['@type']).some((t) => typeof t === 'string' && t.split(/[/#:]/).pop() === name);

/** Plain text of a value: a string, a language-tagged or typed literal, a labelled node, or the first of a list. */
export function textOf(v: any): string {
  for (const x of list(v)) {
    if (typeof x === 'string' || typeof x === 'number') { if (String(x)) return String(x); continue; }
    if (!x || typeof x !== 'object') continue;
    const t = x['@value'] != null ? String(x['@value']) : textOf(x['rdfs:label'] ?? x['http://www.w3.org/2000/01/rdf-schema#label']);
    if (t) return t;
  }
  return '';
}

/** A person, subject or language: a node, a link to one elsewhere in the graph, or plain text. */
function named(v: any, graph: any[]): Named | null {
  const id = typeof v === 'object' && typeof v?.['@id'] === 'string' ? v['@id'] : '';
  const label = textOf(v) || (id ? textOf(graph.find((n) => n['@id'] === id)) : '');
  return id || label ? { label: label || id, uri: id || label } : null;
}
const unique = <T extends Named>(all: (T | null)[], key = (x: T) => x.uri): T[] => {
  const seen = new Set<string>();
  return all.filter((x): x is T => !!x && !seen.has(key(x)) && !!seen.add(key(x)));
};

export function contributorsOf(doc: any): Contributor[] {
  const graph = graphOf(doc);
  const contributions = [...graph.filter((n) => isA(n, 'Contribution')), ...graph.flatMap((n) => get(n, 'contribution'))];
  return unique(contributions.flatMap((c) => get(c, 'agent').map((a) => {
    const agent = named(a, graph);
    const role = get(c, 'role')[0];
    return agent && { ...agent, role: textOf(role) || role?.['@id'] || '' };
  })), (c) => `${c.uri} ${c.role}`);
}

export function subjectsOf(doc: any): Named[] {
  const graph = graphOf(doc);
  return unique(graph.flatMap((n) => get(n, 'subject')).map((s) => named(s, graph)));
}

export function languagesOf(doc: any): Named[] {
  const graph = graphOf(doc);
  return unique(graph.flatMap((n) => get(n, 'language')).map((l) => named(l, graph)));
}

export function titleOf(doc: any): string {
  const graph = graphOf(doc);
  const main = (n: any): string => textOf(n?.['bf:mainTitle'] ?? n?.[`${BF}mainTitle`]);
  for (const node of [...graph.filter((n) => isA(n, 'Work')), ...graph.filter((n) => isA(n, 'Instance'))]) {
    for (const t of get(node, 'title')) { const s = main(t) || textOf(t); if (s) return s; }
  }
  return graph.filter((n) => isA(n, 'Title')).map(main).find(Boolean) || '';
}

/** When it was published. Never the dates of the record itself (bf:adminMetadata). */
export function dateOf(doc: any): string {
  const graph = graphOf(doc);
  const events = [...graph.filter((n) => isA(n, 'ProvisionActivity') || isA(n, 'Publication')), ...graph.flatMap((n) => get(n, 'provisionActivity'))];
  return events.map((e) => textOf(get(e, 'date'))).find(Boolean) || '';
}

export function kindsOf(doc: any): string[] {
  return ['Work', 'Instance', 'Item'].filter((k) => graphOf(doc).some((n) => isA(n, k)));
}

/** Does the record name every word of the search? Read as Moon's search reads them; who catalogued it is not searched. */
export function matches(record: { title?: string; document: any }, query: string): boolean {
  const words = fold(query).split(' ').filter(Boolean);
  const found: string[] = [record.title || ''];
  const walk = (v: any, key = '') => {
    if (typeof v === 'string') { if (key !== '@id' && key !== '@type' && key !== '@language') found.push(v); return; }
    if (Array.isArray(v)) { v.forEach((x) => walk(x, key)); return; }
    if (v && typeof v === 'object') for (const [k, x] of Object.entries(v)) if (!/adminMetadata$|^@context$/.test(k)) walk(x, k);
  };
  graphOf(record.document).filter((n) => !isA(n, 'AdminMetadata')).forEach((n) => walk(n));
  const text = fold(found.join(' '));
  return words.every((w) => text.includes(w));
}
