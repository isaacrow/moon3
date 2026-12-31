/**
 * Roles of names in MARC: $e holds the word ("editor"), $4 the LC relator as a code ("edt") or as its address
 * (http://id.loc.gov/vocabulary/relators/edt, as LC writes it now). In BIBFRAME both are one bf:Role.
 */
import type { DataField } from './marcRecord';

const RELATORS = 'http://id.loc.gov/vocabulary/relators/';

/** LC's words for the relators common in catalogue records (id.loc.gov/vocabulary/relators). */
export const RELATOR_TERMS: Record<string, string> = {
  ann: 'annotator', arr: 'arranger', art: 'artist', aui: 'author of introduction, etc.', aut: 'author', bnd: 'binder',
  cll: 'calligrapher', cmm: 'commentator', cmp: 'composer', com: 'compiler', cre: 'creator', ctb: 'contributor',
  ctg: 'cartographer', cwt: 'commentator for written text', dnr: 'donor', drt: 'director', dst: 'distributor', dte: 'dedicatee',
  dto: 'dedicator', edt: 'editor', fmo: 'former owner', ill: 'illustrator', ilu: 'illuminator', ins: 'inscriber',
  isb: 'issuing body', mfr: 'manufacturer', nrt: 'narrator', own: 'owner', pbl: 'publisher', pht: 'photographer',
  prf: 'performer', prt: 'printer', scr: 'scribe', spk: 'speaker', spn: 'sponsor', ths: 'thesis advisor', trc: 'transcriber',
  trl: 'translator',
};

const wordOf = (v: string) => v.trim().replace(/[\s.,;:،؛]+$/u, '');

/** The roles a name field gives, each once: a relator with its word when both are given, else the one there is. */
export function rolesOf(f: DataField): any[] {
  const codes = [...new Set(f.subfields.filter(([c]) => c === '4')
    .map(([, v]) => v.trim().match(/^(?:https?:\/\/id\.loc\.gov\/vocabulary\/relators\/)?([a-z]{3})$/)?.[1] || '').filter(Boolean))];
  let words = f.subfields.filter(([c]) => c === 'e').map(([, v]) => wordOf(v)).filter(Boolean);
  const word = new Map<string, string>();
  for (const code of codes) {
    const own = words.find((w) => w.toLowerCase() === RELATOR_TERMS[code]);
    if (own) { word.set(code, own); words = words.filter((w) => w !== own); }
  }
  // What is left pairs in order when there are as many words as relators; otherwise nobody can say which is whose.
  const left = codes.filter((c) => !word.has(c));
  if (left.length === words.length) { left.forEach((c, i) => word.set(c, words[i])); words = []; }
  return [
    ...codes.map((c) => ({ '@id': RELATORS + c, '@type': 'bf:Role', 'rdfs:label': word.get(c) || c })),
    ...words.map((w) => ({ '@type': 'bf:Role', 'rdfs:label': w })),
  ];
}
