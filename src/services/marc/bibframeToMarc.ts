/**
 * BIBFRAME → MARC 21 bibliographic record, from the same validated graph every other export uses
 * (buildW3CJsonLd). It follows LC's BIBFRAME-to-MARC conventions for the fields Moon catalogues:
 * leader, 001/005/008, 010/020/022, 040, 050/082, 1XX/7XX, 245, 250, 264, 300, 336-338, 490, 5XX,
 * 6XX and 856. Authority links travel as $0 and relator codes as $4.
 */
import type { DataField, MarcField, MarcRecord, Subfield } from './marcRecord';
import { nodeToEvent, eventsToMarc, type TransmissionEvent } from '../transmission';
import { autoFill008 } from './marc008Auto';
import { fromMarcKey } from './marcKey';
import { ARABIC_SCRIPT, lettersOf, MAPPED, reads880Code, READS_880 } from './marcToBibframe';
import { RELATOR_TERMS } from './relators';
import { conditionOf, ITEM_ACTIONS, MARK_KINDS } from '../specialVocab';

const BF = 'http://id.loc.gov/ontologies/bibframe/';
const all = (v: any): any[] => (v === undefined || v === null ? [] : Array.isArray(v) ? v : [v]);
const types = (n: any): string[] => all(n?.['@type']).map((t: any) => String(t).replace(BF, 'bf:'));
const isA = (n: any, t: string) => types(n).includes(t);
const get = (n: any, p: string) => n?.[`bf:${p}`] ?? n?.[p];

/** Every text in a value (literals, labels, main titles), in order. */
function texts(v: any): string[] {
  const out: string[] = [];
  for (const x of all(v)) {
    if (x === undefined || x === null) continue;
    if (typeof x === 'string' || typeof x === 'number') { if (String(x).trim()) out.push(String(x).trim()); continue; }
    if (x['@value'] !== undefined) { if (String(x['@value']).trim()) out.push(String(x['@value']).trim()); continue; }
    out.push(...texts(x['rdfs:label'] ?? x.label ?? x['rdf:value'] ?? x['bf:mainTitle']));
  }
  return out;
}
const text = (v: any) => texts(v)[0] || '';
const uri = (v: any): string => {
  const x = all(v)[0];
  const id = typeof x === 'string' ? x : x?.['@id'];
  return typeof id === 'string' && /^https?:\/\//.test(id) ? id : '';
};
const codeIn = (v: any, vocab: string) => (uri(v).match(new RegExp(`/vocabulary/${vocab}/([^/#]+)$`)) || [])[1] || '';
/** Resolves a reference to a node elsewhere in the graph (agents and places are hoisted to the top). */
const resolve = (v: any, graph: any[]) => {
  const x = all(v)[0];
  const id = x?.['@id'];
  return (id && graph.find((n) => n['@id'] === id && n !== x)) || x;
};

const field = (tag: string, ind1: string, ind2: string, subfields: (Subfield | null | false | undefined)[]): DataField | null => {
  const subs = subfields.filter((s): s is Subfield => !!s && !!s[1]);
  return subs.length ? { tag, ind1, ind2, subfields: subs } : null;
};
const sf = (code: string, value: string | undefined): Subfield | null => (value ? [code, value] : null);

/** A subfield that may have a parallel Arabic-script value: [code, value, Arabic value]. */
type PSub = [code: string, main: string, alt?: string];
/** The romanized value and its Arabic-script parallel, when a value is held in both; else the one value. */
function scripts(v: any): { main: string; alt?: string } {
  const all = texts(v);
  const roman = all.find((t) => !ARABIC_SCRIPT.test(t));
  const arabic = all.find((t) => ARABIC_SCRIPT.test(t));
  return roman && arabic ? { main: roman, alt: arabic } : { main: all[0] || '' };
}

const LEADER_TYPE: Record<string, string> = { txt: 'a', tct: 'a', ntm: 'c', tcm: 'c', cri: 'e', crd: 'e', crm: 'e', sti: 'k', prm: 'j', spw: 'i', tdi: 'g', cod: 'm' };
const LEADER_LEVEL: Record<string, string> = { mono: 'm', serl: 's', intg: 'i', mulm: 'm' };
const ROLE_FIELDS: Record<string, [string, string]> = { 'bf:Person': ['00', '1'], 'bf:Family': ['00', '3'], 'bf:Organization': ['10', '2'], 'bf:Jurisdiction': ['10', '1'], 'bf:Meeting': ['11', '2'] };
const PROVISION_IND2: Record<string, string> = { 'bf:Production': '0', 'bf:Publication': '1', 'bf:Distribution': '2', 'bf:Manufacture': '3' };

/**
 * The graph with references to its own nodes written out in place: a Work whose bf:title is
 * {"@id": "_:b1"} gets the bf:Title node itself, as the fields below expect. The Work, Instance, Item and
 * AdminMetadata stay references (they are the record's top-level resources), and a node is never written
 * inside itself, so a loop cannot run forever.
 */
function inlineReferences(graph: any[]): any[] {
  const byId = new Map(graph.filter((n) => typeof n?.['@id'] === 'string').map((n) => [n['@id'], n]));
  const top = (n: any) => ['bf:Work', 'bf:Instance', 'bf:Item', 'bf:AdminMetadata'].some((t) => isA(n, t));
  const walk = (v: any, path: Set<any>): any => {
    if (Array.isArray(v)) return v.map((x) => walk(x, path));
    if (!v || typeof v !== 'object') return v;
    const keys = Object.keys(v);
    if (keys.length === 1 && keys[0] === '@id') {
      const target = byId.get(v['@id']);
      if (target && !top(target) && !path.has(target)) return walk(target, new Set([...path, target]));
      return v;
    }
    const out: any = {};
    for (const [k, x] of Object.entries(v)) out[k] = k.startsWith('@') ? x : walk(x, new Set([...path, v]));
    return out;
  };
  return graph.map((n) => walk(n, new Set([n])));
}

export function bibframeToMarc(doc: { '@graph': any[] }, options: { recordId?: string; now?: Date } = {}): MarcRecord {
  const graph = inlineReferences(doc['@graph'] || []);
  // The record's Work: the first that does not express another Work of the graph (one may express a Hub, its uniform title).
  const works = graph.filter((n) => isA(n, 'bf:Work'));
  const work = works.find((n) => !works.some((w) => w !== n && !!w['@id'] && all(get(n, 'expressionOf')).some((x) => x?.['@id'] === w['@id']))) || works[0] || {};
  const instance = graph.find((n) => isA(n, 'bf:Instance')) || {};
  const item = graph.find((n) => isA(n, 'bf:Item')) || {};
  const admin = graph.find((n) => isA(n, 'bf:AdminMetadata')) || {};
  const now = options.now || new Date();
  const fields: MarcField[] = [];
  const push = (f: MarcField | null) => { if (f) fields.push(f); };
  /** The record's own MARC, kept at import for what BIBFRAME does not hold. */
  const keptAll = all(instance['moonext:marcField']).map(fromMarcKey).filter((x): x is DataField => !!x);
  const link6 = (f: DataField) => f.subfields.find(([c]) => c === '6')?.[1] || '';
  const unlinked = (f: DataField): DataField => ({ ...f, subfields: f.subfields.filter(([c]) => c !== '6') });
  /** A role's word ($e): its label, or LC's word for the relator when it has none (a saved record keeps the link only).
   *  Not for "contributor", which is what Moon saves when no role was given. */
  const roleWord = (r: any) => { const t = text(r); return t ? (/^[a-z]{3}$/.test(t) ? '' : t) : (codeIn(r, 'relators') !== 'ctb' && RELATOR_TERMS[codeIn(r, 'relators')]) || ''; };

  // Parallel scripts, as LC records them: when a value is held in both Arabic script and romanization,
  // the field carries the romanization and $6 880-NN, and a linked 880 carries the Arabic ($6 TAG-NN/(3/r).
  let linkCount = 0;
  const ps = (code: string, v: any): PSub | null => {
    const { main, alt } = scripts(v);
    return main ? [code, main, alt] : null;
  };
  const pfield = (tag: string, ind1: string, ind2: string, parts: (PSub | null)[]) => {
    const subs = parts.filter((p): p is PSub => !!p && !!p[1]);
    if (!subs.length) return;
    if (!subs.some((p) => p[2])) { push(field(tag, ind1, ind2, subs.map(([c, m]) => [c, m] as Subfield))); return; }
    const n = String(++linkCount).padStart(2, '0');
    push({ tag, ind1, ind2, subfields: [['6', `880-${n}`], ...subs.map(([c, m]) => [c, m] as Subfield)] });
    push({ tag: '880', ind1, ind2, subfields: [['6', `${tag}-${n}/(3/r`], ...subs.map(([c, m, a]) => [c, a || m] as Subfield)] });
  };

  // ---- Leader and control fields ----
  const content = codeIn(get(work, 'content'), 'contentTypes');
  const issuance = codeIn(get(instance, 'issuance'), 'issuance');
  const type = isA(instance, 'bf:Manuscript') && LEADER_TYPE[content] === 'a' ? 't' : LEADER_TYPE[content] || 'a';
  const leader = `00000n${type}${LEADER_LEVEL[issuance] || 'm'} a2200000 c 4500`;

  const id = options.recordId || String(work['@id'] || '').split('/').pop() || '';
  if (id) push({ tag: '001', data: id });
  push({ tag: '005', data: now.toISOString().replace(/[-:T]/g, '').slice(0, 14) + '.0' });

  const provisions = all(get(instance, 'provisionActivity'));
  const pub = provisions.find((p) => isA(p, 'bf:Publication')) || provisions[0];
  const year = (texts(get(pub, 'date')).concat(texts(get(work, 'originDate'))).join(' ').match(/\b(\d{4})\b/) || [])[1];
  const entered = (text(get(admin, 'creationDate')) || now.toISOString()).replace(/-/g, '').slice(2, 8);
  const country = all(get(pub, 'place')).map((p) => codeIn(resolve(p, graph), 'countries')).find(Boolean) || 'xx';
  const lang = codeIn(get(work, 'language'), 'languages') || 'und';
  // 008: date entered, one known year (s) or none (n), place, 17 positions not coded (|), language, source d.
  push({ tag: '008', data: `${entered}${year ? 's' + year : 'nuuuu'}    ${country.padEnd(3, ' ').slice(0, 3)}${'|'.repeat(17)}${lang.slice(0, 3)} d` });

  // ---- Numbers and codes ----
  for (const ident of all(get(instance, 'identifiedBy'))) {
    const value = text(get(ident, 'value') ?? ident['rdf:value']);
    if (isA(ident, 'bf:Lccn')) push(field('010', ' ', ' ', [sf('a', value)]));
    else if (isA(ident, 'bf:Isbn')) push(field('020', ' ', ' ', [sf('a', value)]));
    else if (isA(ident, 'bf:Issn')) push(field('022', ' ', ' ', [sf('a', value)]));
    else if (isA(ident, 'bf:Local')) {
      const agency = text(get(ident, 'assigner'));
      push(field('035', ' ', ' ', [sf('a', agency ? `(${agency})${value}` : value)]));
    } else {
      const ind1 = { 'bf:Isrc': '0', 'bf:Upc': '1', 'bf:Ismn': '2', 'bf:Ean': '3', 'bf:Sici': '4' }[types(ident).find((t) => /^bf:(Isrc|Upc|Ismn|Ean|Sici)$/.test(t)) || ''] || '7';
      const scheme = isA(ident, 'bf:Doi') ? 'doi' : isA(ident, 'bf:Hdl') ? 'hdl' : isA(ident, 'bf:Isni') ? 'isni' : text(get(ident, 'source'));
      if (value && (ind1 !== '7' || scheme)) push(field('024', ind1, ' ', [sf('a', value), ind1 === '7' ? sf('2', scheme) : null]));
    }
  }
  // More than one language: all of them in 041 (the 008 holds the first). The record's own 041 goes back as it was
  // (its first indicator 1 marks a translation, $h the language translated from) while the languages are still the
  // same; when they were edited, the new ones take their place and the rest of the field stays.
  const languages = [...new Set(all(get(work, 'language')).map((l) => codeIn(l, 'languages')).filter(Boolean))];
  const kept041 = keptAll.filter((x) => x.tag === '041').map(unlinked);
  const codes041 = [...new Set(kept041.flatMap((f) => f.subfields.filter(([c]) => c === 'a' || c === 'd').flatMap(([, v]) => v.trim().toLowerCase().match(/[a-z]{3}/g) || [])).filter((c) => !/^(und|zxx|mul)$/.test(c)))];
  // (The first language comes from the 008, which can name one the 041 does not.)
  const sameLanguages = codes041.every((c) => languages.includes(c)) && languages.slice(1).every((c) => codes041.includes(c));
  const original = all(get(work, 'translationOf'))[0];
  if (kept041.length && sameLanguages) kept041.forEach(push);
  else if (kept041.length && languages.length) push(field('041', kept041[0].ind1, kept041[0].ind2, [...languages.map((l) => sf('a', l)), ...kept041[0].subfields.filter(([c]) => !/[ad]/.test(c))]));
  else if (original && languages.length) {
    const from = codeIn(get(resolve(original, graph), 'language'), 'languages');
    push(field('041', '1', ' ', [...languages.map((l) => sf('a', l)), sf('h', from)]));
  } else if (languages.length > 1) push(field('041', '0', ' ', languages.map((l) => sf('a', l))));
  push(field('040', ' ', ' ', [sf('b', codeIn(get(admin, 'descriptionLanguage'), 'languages')), sf('e', codeIn(get(admin, 'descriptionConventions'), 'descriptionConventions'))]));
  // Geographic area codes (MARC 043, padded to seven characters: "a-iq---"), from the Work's coverage.
  const areas = [...new Set(all(get(work, 'geographicCoverage')).map((g) => codeIn(g, 'geographicAreas')).filter(Boolean))];
  if (areas.length) push(field('043', ' ', ' ', areas.map((a) => sf('a', a.padEnd(7, '-')))));
  for (const c of all(get(work, 'classification'))) {
    const portion = text(get(c, 'classificationPortion'));
    if (isA(c, 'bf:ClassificationLcc')) push(field('050', ' ', '4', [sf('a', portion), sf('b', text(get(c, 'itemPortion')))]));
    else if (isA(c, 'bf:ClassificationDdc')) push(field('082', '0', '4', [sf('a', portion)]));
  }

  // ---- Names: the primary contributor is the 1XX, everyone else a 7XX ----
  let has1xx = false;
  for (const c of all(get(work, 'contribution'))) {
    const agent = resolve(get(c, 'agent'), graph);
    const name = text(agent);
    if (!name) continue;
    const kind = Object.keys(ROLE_FIELDS).find((t) => isA(agent, t)) || 'bf:Person';
    const [suffix, ind1] = ROLE_FIELDS[kind];
    const primary = isA(c, 'bf:PrimaryContribution') && !has1xx;
    if (primary) has1xx = true;
    const roles = all(get(c, 'role'));
    const plain = (s: Subfield | null): PSub | null => (s ? [s[0], s[1]] : null);
    // The name as it came from MARC (bflc:marcKey), when it is a name field and the name is in one script:
    // its parts keep their subfields ($a $b $c $d $q …); roles and the link are added as usual.
    const key = fromMarcKey(agent?.['bflc:marcKey']);
    if (key && /^[1678](00|10|11)$/.test(key.tag)) {
      const tag = `${primary ? '1' : '7'}${suffix}`;
      const extra = [
        ...roles.map((r) => sf('e', roleWord(r))).filter((s): s is Subfield => !!s),
        ...[sf('0', uri(agent))].filter((s): s is Subfield => !!s),
        ...roles.map((r) => sf('4', codeIn(r, 'relators'))).filter((s): s is Subfield => !!s),
      ];
      const alt = scripts(agent?.['rdfs:label'] ?? agent).alt;
      if (!alt) { push({ tag, ind1: key.ind1 || ind1, ind2: ' ', subfields: [...key.subfields, ...extra] }); continue; }
      // Also in Arabic script: the romanized field keeps its parts from the marcKey; in the 880 the parts after
      // the name ($d dates …) are split off the end of the Arabic-script name where they are found there.
      let rest = alt;
      const tail: Subfield[] = [];
      for (const [c, v] of [...key.subfields].reverse()) {
        if (c === 'a') break;
        const core = v.replace(/[\s.,:;،]+$/u, '').trim();
        const at = core ? rest.lastIndexOf(core) : -1;
        if (at <= 0 || rest.slice(at + core.length).replace(/[\s\u200f.,:;،]/gu, '')) break;
        tail.unshift([c, rest.slice(at).trim()]);
        rest = rest.slice(0, at).trimEnd();
      }
      const n = String(++linkCount).padStart(2, '0');
      push({ tag, ind1: key.ind1 || ind1, ind2: ' ', subfields: [['6', `880-${n}`], ...key.subfields, ...extra] });
      push({ tag: '880', ind1: key.ind1 || ind1, ind2: ' ', subfields: [['6', `${tag}-${n}/(3/r`], ['a', rest], ...tail, ...extra] });
      continue;
    }
    pfield(`${primary ? '1' : '7'}${suffix}`, ind1, ' ', [
      ps('a', agent),
      ...roles.map((r) => plain(sf('e', roleWord(r)))),
      plain(sf('0', uri(agent))),
      ...roles.map((r) => plain(sf('4', codeIn(r, 'relators')))),
    ]);
  }

  // ---- Title and statements ----
  const title = all(get(instance, 'title')).find((t) => !isA(t, 'bf:VariantTitle')) || all(get(work, 'title'))[0];
  const nonSort = text(title?.['bflc:nonSortNum']);
  pfield('245', has1xx ? '1' : '0', /^\d$/.test(nonSort) ? nonSort : '0', [
    ps('a', get(title, 'mainTitle')),
    ps('b', get(title, 'subtitle')),
    ps('n', get(title, 'partNumber')),
    ps('p', get(title, 'partName')),
    ps('c', get(instance, 'responsibilityStatement')),
  ]);
  // Variant and parallel titles (246), the second indicator from the variant's type.
  const VARTYPE_IND2: Record<string, string> = { por: '0', dis: '2', cov: '4', atp: '5', cap: '6', run: '7', spi: '8' };
  for (const v of all(get(instance, 'title')).filter((x) => isA(x, 'bf:VariantTitle') || isA(x, 'bf:ParallelTitle'))) {
    const vt = types(v).map((t) => (t.match(/vartitletype\/(\w+)$/) || [])[1]).find(Boolean) || '';
    const ind2 = isA(v, 'bf:ParallelTitle') ? '1' : VARTYPE_IND2[vt] ?? ' ';
    const kind = text(get(v, 'variantType'));
    pfield('246', ind2 === ' ' && kind ? '1' : '3', ind2, [
      kind && ind2 === ' ' ? (['i', `${kind}:`] as PSub) : null,
      ps('a', get(v, 'mainTitle')), ps('b', get(v, 'subtitle')), ps('n', get(v, 'partNumber')), ps('p', get(v, 'partName')),
    ]);
  }
  pfield('250', ' ', ' ', [ps('a', get(instance, 'editionStatement'))]);
  for (const p of provisions) {
    const ind2 = PROVISION_IND2[types(p).find((t) => PROVISION_IND2[t] !== undefined) || 'bf:Publication'];
    pfield('264', ' ', ind2, [
      ...all(get(p, 'place')).map((pl) => ps('a', resolve(pl, graph))),
      ...all(get(p, 'agent')).map((a) => ps('b', resolve(a, graph))),
      ps('c', text(get(p, 'date')) || text(p['bflc:simpleDate'])),
    ]);
  }
  // ISBD punctuation gives the subfields back: '180 pages : illustrations' is $a 180 pages : $b illustrations.
  const extent = texts(get(instance, 'extent')).join(' ; ');
  const colon = extent.indexOf(' : ');
  push(field('300', ' ', ' ', colon > 0
    ? [sf('a', extent.slice(0, colon) + ' :'), sf('b', extent.slice(colon + 3)), sf('c', text(get(instance, 'dimensions')))]
    : [sf('a', extent), sf('c', text(get(instance, 'dimensions')))]));
  const rda = (tag: string, v: any, vocab: string, source: string) => {
    for (const x of all(v)) push(field(tag, ' ', ' ', [sf('a', text(x) || codeIn(x, vocab)), sf('b', codeIn(x, vocab)), sf('2', source), sf('0', uri(x))]));
  };
  rda('336', get(work, 'content'), 'contentTypes', 'rdacontent');
  rda('337', get(instance, 'media'), 'mediaTypes', 'rdamedia');
  rda('338', get(instance, 'carrier'), 'carriers', 'rdacarrier');
  // A series statement given in both scripts is one series with an 880; otherwise one 490 per statement.
  // 'Series ; 7' is $a Series ; $v 7 (the last ' ; ' parts the volume from the title). A title that already ends
  // in the mark ('Silsilah ; ; 7', as Moon once read them) gets it once.
  const seriesParts = (s: string): [string, string] => {
    const semi = s.lastIndexOf(' ; ');
    if (semi <= 0) return [s, ''];
    return [s.slice(0, semi).replace(/[\s;؛\u200e\u200f]+$/u, '') + (ARABIC_SCRIPT.test(s) ? ' ؛' : ' ;'), s.slice(semi + 3).replace(/^[\s\u200e\u200f]+/u, '')];
  };
  const statements = texts(get(instance, 'seriesStatement'));
  for (let i = 0; i < statements.length; i++) {
    const [one, next] = [statements[i], statements[i + 1]];
    // The two scripts of one series stand next to each other, romanized first (either way round when they are all there is).
    const paired = next !== undefined && ARABIC_SCRIPT.test(one) !== ARABIC_SCRIPT.test(next) && (!ARABIC_SCRIPT.test(one) || statements.length === 2);
    const [a, v] = seriesParts(paired && ARABIC_SCRIPT.test(one) ? next : one);
    const [altA, altV] = paired ? seriesParts(ARABIC_SCRIPT.test(one) ? one : next) : ['', ''];
    pfield('490', '0', ' ', [['a', a, altA || undefined], v ? ['v', v, altV || undefined] : null]);
    if (paired) i++;
  }

  // ---- Notes ----
  // Typed notes go to their own fields (546 language, 588 source of description, 586 awards); the rest are 500.
  const NOTE_TAG: Record<string, string> = { language: '546', 'description source': '588', awards: '586' };
  for (const n of [...all(get(work, 'note')), ...all(get(instance, 'note'))]) {
    const noteType = text(get(n, 'noteType')).toLowerCase();
    push(field(NOTE_TAG[noteType] || '500', ' ', ' ', [sf('a', text(n))]));
  }
  for (const d of all(get(work, 'dissertation'))) {
    push(field('502', ' ', ' ', [sf('a', text(d['rdfs:label'])), sf('b', text(get(d, 'degree'))), sf('c', text(get(d, 'grantingInstitution'))), sf('d', text(get(d, 'date')))]));
  }
  for (const s of all(get(instance, 'supplementaryContent'))) {
    if (/bibliograph/i.test(`${uri(s)} ${text(s['rdfs:label'])}`)) push(field('504', ' ', ' ', [sf('a', text(get(s, 'note')) || text(s))]));
  }
  for (const p of all(get(instance, 'usageAndAccessPolicy'))) push(field(isA(p, 'bf:UsePolicy') ? '540' : '506', ' ', ' ', [sf('a', text(p))]));
  for (const s of all(get(work, 'summary'))) push(field('520', ' ', ' ', [sf('a', text(s))]));
  // Contents and audience, as LC's bibframe2marc writes them.
  for (const t of [...all(get(work, 'tableOfContents')), ...all(get(instance, 'tableOfContents'))]) push(field('505', '0', ' ', [sf('a', text(t))]));
  for (const a of all(get(work, 'intendedAudience'))) push(field('521', ' ', ' ', [sf('a', text(a))]));

  // ---- Subjects and genre (LCSH / LCGFT when the link says so) ----
  for (const s of all(get(work, 'subject'))) {
    const node = resolve(s, graph);
    const link = uri(node);
    const lcsh = /id\.loc\.gov\/authorities\/(subjects|names)\//.test(link);
    if (/^uncontrolled$/i.test(text(get(node, 'source')))) { push(field('653', ' ', ' ', [sf('a', text(node))])); continue; }
    if (isA(node, 'bf:Temporal')) { push(field('648', ' ', lcsh ? '0' : '4', [sf('a', text(node)), sf('0', link)])); continue; }
    const tag = isA(node, 'bf:Place') ? '651' : isA(node, 'bf:Person') ? '600' : isA(node, 'bf:Organization') ? '610' : '650';
    // The heading as it came from MARC: its subdivisions keep their subfields ($x $y $z $v).
    const key = fromMarcKey(node?.['bflc:marcKey']);
    if (key && /^6\d\d$/.test(key.tag)) {
      push({ tag: key.tag, ind1: key.ind1, ind2: key.ind2, subfields: [...key.subfields, ...[sf('0', link)].filter((x): x is Subfield => !!x)] });
      continue;
    }
    push(field(tag, tag === '600' ? '1' : tag === '610' ? '2' : ' ', lcsh ? '0' : '4', [sf('a', text(node)), sf('0', link)]));
  }
  for (const g of all(get(work, 'genreForm'))) {
    const node = resolve(g, graph);
    const link = uri(node);
    const lcgft = /authorities\/genreForms\//.test(link);
    const gkey = fromMarcKey(node?.['bflc:marcKey']);
    if (gkey && gkey.tag === '655') { push({ tag: '655', ind1: gkey.ind1, ind2: gkey.ind2, subfields: [...gkey.subfields, ...[sf('0', link)].filter((x): x is Subfield => !!x)] }); continue; }
    push(field('655', ' ', lcgft ? '7' : '4', [sf('a', text(node)), lcgft ? sf('2', 'lcgft') : null, sf('0', link)]));
  }

  // Series the Work belongs to (830), from its series relations, with the volume ($v) and the series' URI.
  for (const rel of all(get(work, 'relation'))) {
    if (!/relationship\/series$|^series$/.test(uri(get(rel, 'relationship')) || text(get(rel, 'relationship')))) continue;
    const hub = resolve(get(rel, 'associatedResource'), graph);
    const skey = fromMarcKey(hub?.['bflc:marcKey']);
    if (skey && /^8(00|10|11|30)$/.test(skey.tag)) { push({ ...skey, subfields: [...skey.subfields, ...[sf('1', uri(hub))].filter((x): x is Subfield => !!x)] }); continue; }
    const name = text(get(get(hub, 'title'), 'mainTitle')) || text(hub?.['bflc:aap']);
    push(field('830', ' ', '0', [sf('a', name), sf('v', text(get(rel, 'seriesEnumeration'))), sf('1', uri(hub))]));
  }

  // Works named in fields, as they came from MARC (bflc:marcKey): the Work this one expresses (130 / 240),
  // related and contained works (7XX $t, 730). A Work made in Moon has no such key and is not written here.
  const named = [
    ...all(get(work, 'expressionOf')),
    ...all(get(work, 'relation')).filter((rel) => !/relationship\/series$|^series$/.test(uri(get(rel, 'relationship')) || text(get(rel, 'relationship')))).map((rel) => get(rel, 'associatedResource')),
    ...all(get(work, 'hasPart')),
  ];
  for (const h of named) {
    const hub = resolve(h, graph);
    const key = fromMarcKey(hub?.['bflc:marcKey']);
    if (!key || !/^(130|240|7(00|10|11|30))$/.test(key.tag)) continue;
    push({ ...key, subfields: [...key.subfields, ...[sf('1', uri(hub))].filter((x): x is Subfield => !!x)] });
  }
  // Works contained in this volume entered in Moon (a majmūʿ, S12): an analytical added entry for each,
  // 700 _2 $a author $t title, or 740 02 $a title when no author is given (as LC's bibframe2marc does).
  for (const h of all(get(work, 'hasPart'))) {
    const part = resolve(h, graph);
    if (!part || typeof part !== 'object' || part['bflc:marcKey']) continue;
    const title = get(get(part, 'title'), 'mainTitle') ?? part['rdfs:label'];
    if (!text(title)) continue;
    const agent = resolve(get(all(get(part, 'contribution'))[0], 'agent'), graph);
    const link = sf('0', uri(agent));
    if (agent && text(agent)) pfield('700', '1', '2', [ps('a', agent), ps('t', title), link ? [link[0], link[1]] : null]);
    else pfield('740', '0', '2', [ps('a', title)]);
  }

  // The Work this Instance is an instance of, by its URI (758), as LC's bibframe2marc writes it.
  const workUri = typeof work['@id'] === 'string' && /^https?:\/\//.test(work['@id']) ? work['@id'] : '';
  if (workUri) push(field('758', ' ', ' ', [sf('4', 'http://id.loc.gov/ontologies/bibframe/instanceOf'), sf('a', text(get(work, 'title'))), sf('1', workUri)]));
  for (const loc of all(get(item, 'electronicLocator'))) push(field('856', '4', '0', [sf('u', uri(loc) || text(loc))]));

  // A manuscript's notes recorded as events on its copies (ijāzah, samāʿ, ownership, waqf …): 561 and 500
  // notes and a 700 for each person, placed among the other fields by tag (880s stay where they are).
  const events = graph.filter((n) => isA(n, 'bf:Item')).flatMap((n) => all(n['moon:transmission']).map(nodeToEvent).filter((e): e is TransmissionEvent => !!e));
  for (const f of eventsToMarc(events)) {
    const at = fields.findIndex((x) => x.tag > f.tag && x.tag !== '880');
    if (at < 0) fields.push(f); else fields.splice(at, 0, f);
  }
  // Each copy's physical description (ARM, S24): 563 binding, 583 actions (digitised, condition reviewed,
  // retention committed …) with the copy's condition in the review, 590 for its seals and marks; $3 names the copy.
  for (const node of graph.filter((n) => isA(n, 'bf:Item'))) {
    const d = conditionOf(node);
    const copy = text(node['bf:shelfMark']) || text(node['bf:enumerationAndChronology']);
    const which = copy ? [sf('3', copy)] : [];
    const out: Array<MarcField | null> = [];
    if (d.binding) out.push(field('563', ' ', ' ', [...which, sf('a', d.binding)]));
    for (const a of d.actions || []) {
      const label = ITEM_ACTIONS.find((x) => x.id === a.kind)?.en.toLowerCase() || a.kind;
      out.push(field('583', '1', ' ', [...which, sf('a', label), sf('c', a.date || ''), sf('k', a.by || ''),
        sf('l', a.kind === 'condition-reviewed' ? d.condition || '' : ''), sf('z', a.note || '')]));
    }
    if (d.condition && !(d.actions || []).some((a) => a.kind === 'condition-reviewed')) out.push(field('583', '1', ' ', [...which, sf('a', 'condition reviewed'), sf('l', d.condition)]));
    for (const m of d.marks || []) {
      const kind = MARK_KINDS.find((x) => x.id === m.kind)?.en || m.kind;
      out.push(field('590', ' ', ' ', [...which, sf('a', `${kind}: ${m.text}${m.place ? ` (${m.place})` : ''}`)]));
    }
    for (const f of out) {
      if (!f) continue;
      const at = fields.findIndex((x) => x.tag > f.tag && x.tag !== '880');
      if (at < 0) fields.push(f); else fields.splice(at, 0, f);
    }
  }

  // Fields kept from MARC that Moon maps only in part (020, 250, 502, 505): the kept field takes the place of
  // Moon's own when it still says the same (its words, punctuation aside); if the record was edited since,
  // Moon's own stays. Compared on the subfields Moon maps.
  // A pre-RDA 260 takes the place of the 264 Moon writes for it. The field keeps Moon's own link to its 880
  // ($6), and that 880 is told the field's tag.
  const PART = /^(010|020|082|250|260|490|502|505|520|856)$/;
  const WRITTEN_AS: Record<string, string> = { '260': '264' };
  const MAPPED_CODES: Record<string, RegExp> = { '010': /a/, '020': /a/, '082': /a/, '250': /a/, '260': /[abc]/, '264': /[abc]/, '490': /[av]/, '502': /[a-d]/, '505': /[agrt]/, '520': /a/, '856': /u/ };
  const words = (f: DataField) => {
    let of = f.subfields.filter(([c]) => MAPPED_CODES[f.tag].test(c));
    // Moon reads the first date of a 260 that gives two (a reprint: $a Berlin, $c 1861 $a [Baghdad, $c 1964]).
    if (f.tag === '260') { const first = of.find(([c]) => c === 'c'); of = of.filter((s) => s[0] !== 'c' || s === first); }
    // An ISBN is its number, without "(pbk.)".
    const letters = of.map(([, v]) => (f.tag === '020' ? v.replace(/\(.*$/, '') : v).replace(/[\s\p{P}\p{S}]/gu, '').toLowerCase());
    // Several titles in one 490 are read as one, in their order; elsewhere the order does not matter.
    return f.tag === '490' ? letters.join('') : letters.sort().join('|');
  };
  /** A kept field with none of the subfields Moon reads (020 with a price alone, a cancelled number): only the original has it. */
  const onlyKept = (f: DataField) => PART.test(f.tag) && (f.tag === '020' ? !/\d/.test(words(f)) : !words(f).replace(/\|/g, ''));
  const replaced = new Set<number>();
  for (const k of keptAll.filter((x) => PART.test(x.tag) && !onlyKept(x))) {
    const as = WRITTEN_AS[k.tag] || k.tag;
    const at = fields.findIndex((x, i) => !replaced.has(i) && x.tag === as && 'subfields' in x && words(x as DataField) === words(k));
    if (at < 0) continue;
    replaced.add(at);
    const ownLink = (fields[at] as DataField).subfields.find(([c]) => c === '6');
    const subfields = k.subfields.filter(([c]) => c !== '6');
    fields[at] = { ...k, subfields: ownLink ? [ownLink, ...subfields] : subfields };
    const n = ownLink?.[1].match(/^880-(\d+)/)?.[1];
    const alt = n ? fields.find((x) => x.tag === '880' && 'subfields' in x && x.subfields.some(([c, v]) => c === '6' && v.startsWith(`${as}-${n}`))) as DataField | undefined : undefined;
    if (alt) { alt.ind1 = k.ind1; alt.ind2 = k.ind2; }
    if (alt) alt.subfields = alt.subfields.map(([c, v]) => (c === '6' ? [c, k.tag + v.slice(3)] : [c, v]) as Subfield);
  }

  // Fields kept from MARC that Moon has no BIBFRAME for (moonext:marcField), placed among the others by tag.
  // Its $6 is written again below, with the number it gets in this record.
  for (const f of keptAll.filter((x) => (!MAPPED.test(x.tag) && x.tag !== '041') || onlyKept(x)).map(unlinked)) {
    if (fields.some((x) => x.tag === f.tag && 'subfields' in x && JSON.stringify(x.subfields) === JSON.stringify(f.subfields))) continue;
    const at = fields.findIndex((x) => x.tag > f.tag && x.tag !== '880');
    if (at < 0) fields.push(f); else fields.splice(at, 0, f);
  }

  // Arabic forms kept as MARC (880 of a subject, a note …): each goes out with the field it pairs, when that field is
  // still what it was; if the record was edited since, the old Arabic form is left out rather than put on other words.
  const wordsOf = (f: DataField) => f.subfields.filter(([c]) => /[a-z]/.test(c)).map(([, v]) => v).join('').replace(/[\s\p{P}\p{S}]/gu, '').toLowerCase();
  let last880 = Math.max(linkCount, ...fields.map((x) => ('subfields' in x ? Number(link6(x).match(/^880-(\d+)/)?.[1] || 0) : 0)));
  for (const alt of keptAll.filter((x) => x.tag === '880')) {
    const [, tag, n, rest] = link6(alt).match(/^(\d{3})-(\d+)(.*)$/s) || [];
    if (!tag || n === '00') { fields.push(alt); continue; }
    const base = keptAll.find((x) => x.tag === tag && link6(x).startsWith(`880-${n}`));
    // The words of the exported field may be fewer than the kept one's (Moon writes the subfields it maps).
    const says = (x: MarcField): x is DataField => !!base && x.tag === tag && 'subfields' in x && !!wordsOf(x) && wordsOf(base).startsWith(wordsOf(x));
    const read = READS_880.test(tag) && !(tag.startsWith('7') && base?.subfields.some(([c]) => c === 't'));
    // Moon wrote an 880 for this field from the Arabic it read, but some of it (the date in Arabic digits …) only the
    // original has: the original takes its place while everything Moon read of it is still the same.
    const own = read && fields.filter(says).map((x) => fields.find((y): y is DataField => y.tag === '880' && 'subfields' in y && !!link6(x) && link6(y).startsWith(`${tag}-${link6(x).slice(4)}`))).find((y) => {
      if (!y) return false;
      const values = (f: DataField, c: string) => f.subfields.filter(([d]) => d === c).map(([, v]) => lettersOf(v));
      return y.subfields.filter(([c]) => /[a-df-z]/.test(c)).every(([c, v]) => {
        const kept = values(alt, c);
        return kept.includes(lettersOf(v)) || kept.join('') === lettersOf(v) || ((!reads880Code(tag, c) || !kept.length) && values(base!, c).includes(lettersOf(v)));
      });
    });
    if (own) {
      const number = link6(own).slice(4, 6);
      own.ind1 = alt.ind1; own.ind2 = alt.ind2;
      own.subfields = alt.subfields.map(([c, v]) => (c === '6' ? [c, `${tag}-${number}${rest}`] : [c, v]) as Subfield);
      continue;
    }
    // Arabic that Moon reads but no longer has was taken out by a person: it does not come back.
    if (read && alt.subfields.some(([c, v]) => reads880Code(tag, c) && ARABIC_SCRIPT.test(lettersOf(v)))) continue;
    const target = fields.find((x): x is DataField => says(x) && !link6(x));
    if (!target) continue;
    const number = String(++last880).padStart(2, '0');
    target.subfields = [['6', `880-${number}`], ...target.subfields];
    fields.push({ ...alt, subfields: alt.subfields.map(([c, v]) => (c === '6' ? [c, `${tag}-${number}${rest}`] : [c, v]) as Subfield) });
  }

  // The 008 filled from what the record says (dates, place, illustrations, contents, index, literary form,
  // language), as the MARC editor fills it, so FOLIO and other systems get a coded 008, not one left blank.
  // A language or country taken from the BIBFRAME above stays. Leader/18: RDA records carry ISBD punctuation.
  const at008 = fields.findIndex((f) => f.tag === '008');
  if (at008 >= 0) {
    const keep = new Set<number>([0, 1, 2, 3, 4, 5, ...(lang !== 'und' ? [35, 36, 37] : []), ...(country !== 'xx' ? [15, 16, 17] : [])]);
    const f008 = fields[at008] as { tag: string; data: string };
    f008.data = autoFill008(f008.data, { leader, fields }, keep, now).value;
  }
  const rdaRecord = fields.some((f) => f.tag === '040' && 'subfields' in f && f.subfields.some(([c, v]) => c === 'e' && v === 'rda'));
  return { leader: rdaRecord ? leader.slice(0, 18) + 'i' + leader.slice(19) : leader, fields };
}
