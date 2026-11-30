/**
 * Suggested links from Moon's works to the Library of Congress's Works and Hubs (plan step A3, after Illinois 2025
 * and Ford 2025): LC's suggest service is searched with the work's contributor and title, each candidate is scored
 * with the contributors weighted above the title (two works may share a title; a work keeps its author), and a
 * cataloguer accepts or rejects each. An accepted Hub becomes the work's bf:expressionOf, an accepted LC Work its
 * owl:sameAs. Nothing is linked without a person.
 * Pure: lcWorksRoutes.tsx fetches LC and saves the records.
 */
import { fold } from "./searchCore.tsx";
import { crossKeys } from "./crossScript.tsx";

export type LcKind = "work" | "hub";
export const LC_BASE: Record<LcKind, string> = { work: "http://id.loc.gov/resources/works/", hub: "http://id.loc.gov/resources/hubs/" };

export interface WorkFacts {
  /** Every title: main title with subtitle, the main title alone, variant titles, the uniform title of the access point. */
  titles: string[];
  /** The main titles alone (no subtitle, edition or series), which is what LC's search matches. */
  mainTitles?: string[];
  contributors: string[];
  language?: string;
  year?: number;
  lccns: string[];
  /** LC Works and Hubs the work is linked to already. */
  linked: string[];
}

const list = (v: any): any[] => (Array.isArray(v) ? v : v == null ? [] : [v]);
const typesOf = (n: any) => list(n?.["@type"]).filter((t) => typeof t === "string").map((t: string) => t.replace(/^.*[/#:]/, ""));
function texts(v: any, depth = 0): string[] {
  if (v == null || depth > 4) return [];
  if (typeof v === "string" || typeof v === "number") return [String(v)];
  if (Array.isArray(v)) return v.flatMap((x) => texts(x, depth + 1));
  if (typeof v === "object") return [v["@value"], v["rdfs:label"], v["bf:mainTitle"], v.mainTitle, v.label, v["rdf:value"], v.value].flatMap((x) => texts(x, depth + 1));
  return [];
}
const prop = (n: any, name: string) => [...list(n?.[`bf:${name}`]), ...list(n?.[name])];

/** What a Moon record says about its work, for matching. */
export function workFacts(document: any): WorkFacts {
  const graph: any[] = Array.isArray(document?.["@graph"]) ? document["@graph"] : [document];
  const byId = new Map(graph.filter((n) => n?.["@id"]).map((n) => [n["@id"], n]));
  const deref = (x: any) => (x && typeof x === "object" && x["@id"] && byId.has(x["@id"]) ? { ...byId.get(x["@id"]), ...x } : x);
  const work = graph.find((n) => typesOf(n).some((t) => t === "Work" || t === "Text")) || {};
  const instances = graph.filter((n) => typesOf(n).some((t) => /^(Instance|Print|Electronic|Manuscript)$/.test(t)));
  const titleNodes = [work, ...instances].flatMap((n) => [...prop(n, "title"), ...prop(n, "variantTitle")]).map(deref);
  const mainTitles = uniq(titleNodes.flatMap((t) => texts(t?.["bf:mainTitle"] ?? t?.mainTitle ?? t)).map(cleanTitle));
  const fullTitles = titleNodes.flatMap((t) => {
    const main = texts(t?.["bf:mainTitle"] ?? t?.mainTitle ?? t);
    const sub = texts(t?.["bf:subtitle"] ?? t?.subtitle);
    return main.map((m) => (sub[0] ? `${m} ${sub[0]}` : m));
  }).map(cleanTitle);
  const contributors = uniq([work, ...instances].flatMap((n) => prop(n, "contribution")).map(deref)
    .flatMap((c) => texts(deref(prop(c, "agent")[0])?.["rdfs:label"] ?? deref(prop(c, "agent")[0])))
    .map((s) => s.trim()));
  // The authorized access point ("Austen, Jane, 1775-1817. Pride and prejudice") carries the uniform title.
  const uniform = list(work?.["bflc:aap"]).flatMap((a) => texts(a)).flatMap((a) => {
    const who = contributors.find((c) => fold(a).startsWith(fold(c)));
    return who ? [a.slice(who.length).replace(/^[\s.,،]+/, "")] : contributors.length ? [] : [a];
  }).map(cleanTitle);
  const titles = uniq([...fullTitles, ...mainTitles, ...uniform]);
  const lang = words(prop(work, "language")).map((w) => w.replace(/^.*\//, "")).find((w) => /^[a-z]{3}$/.test(w));
  const yearText = instances.flatMap((i) => prop(i, "provisionActivity").map(deref).flatMap((p) => texts(p?.["bf:date"] ?? p?.["bflc:simpleDate"] ?? p?.date))).join(" ");
  const y = yearText.match(/(1[0-9]\d\d|20\d\d)/);
  const lccns = instances.flatMap((i) => prop(i, "identifiedBy")).map(deref).filter((x) => typesOf(x).includes("Lccn"))
    .flatMap((x) => texts(x?.["rdf:value"] ?? x)).map(normLccn).filter(Boolean);
  const linked = [...prop(work, "expressionOf"), ...list(work?.["owl:sameAs"])].map((x) => (typeof x === "string" ? x : x?.["@id"]))
    .filter((u): u is string => typeof u === "string" && /id\.loc\.gov\/resources\/(works|hubs)\//.test(u));
  return { titles, mainTitles: mainTitles.length ? mainTitles : titles, contributors, ...(lang ? { language: lang } : {}), ...(y ? { year: Number(y[1]) } : {}), lccns, linked };
}
const uniq = (xs: string[]) => [...new Set(xs.filter((s) => s && !/^https?:/.test(s)))];
/** A title without its trailing punctuation, series in brackets or edition ("History of the Arabs, Revised 10th Edition"). */
export function cleanTitle(s: string): string {
  return s.trim().replace(/\s*\([^()]*\)\s*$/, "").replace(/\s*[,:;]\s*(?:[^,:;]{0,30}\s)?edition\.?$/i, "").replace(/[\s:;/.,،]+$/, "").trim();
}
function words(v: any): string[] {
  return list(v).flatMap((x) => (typeof x === "string" ? [x] : x && typeof x === "object" ? [x["@id"], x.code, ...texts(x)].filter((s) => typeof s === "string") : [])).map((s: string) => s.toLowerCase());
}
const normLccn = (s: string) => s.trim().split(/\s+\/|\s{2,}|\/\//)[0].replace(/\s+/g, "").replace(/^([a-z]*)(\d{2,4})-?(\d+)$/i, (_m, p, a, b) => `${p}${a}${b.padStart(6, "0")}`).toLowerCase();

export interface Candidate {
  uri: string; kind: LcKind; label: string; titles: string[]; contributors: string[];
  languages: string[]; dates: string[]; identifiers: string[];
}

/** Candidates from LC's suggest2 answer for /resources/works or /resources/hubs. */
export function parseHits(json: any, kind: LcKind): Candidate[] {
  return list(json?.hits).filter((h) => typeof h?.uri === "string").map((h) => {
    const more = h.more || {};
    const contributors = list(more.contributors).filter((s) => typeof s === "string");
    // An authorized access point is "Name. Title"; the title is what follows a contributor's name.
    const aaps = list(more.aaps).concat(h.aLabel || []).filter((s) => typeof s === "string");
    const fromAap = aaps.map((a: string) => {
      const who = contributors.find((c) => a.startsWith(c));
      return (who ? a.slice(who.length) : a).replace(/^[\s.,]+/, "");
    });
    // A variant title may carry its Arabic-script form glued on: "Muqaddimahمقدمة".
    const variants = list(more.varianttitles).filter((s) => typeof s === "string").flatMap((v: string) => v.split(/(?<=[^؀-ۿ\s])(?=[؀-ۿ])/));
    return {
      uri: h.uri, kind, label: String(h.aLabel || h.suggestLabel || h.uri),
      titles: [...new Set([...fromAap, ...variants].map((s) => s.trim()).filter(Boolean))],
      contributors,
      languages: list(more.languages).filter((s) => typeof s === "string"),
      dates: list(more.pubdates).filter((s) => typeof s === "string"),
      identifiers: list(more.identifiers).filter((s) => typeof s === "string").map(normLccn),
    };
  });
}

const tokens = (s: string) => fold(s).split(" ").filter((w) => w.length > 1 && !/^\d+$/.test(w) && !/^(al|el|the|a|an|of|and|wa|fi|li|bi|ال)$/.test(w));
/** How alike two texts are: the share of the shorter one's words found in the longer (articles and dates aside). */
export function alike(a: string, b: string): number {
  const x = new Set(tokens(a)), y = new Set(tokens(b));
  if (!x.size || !y.size) return 0;
  const [small, big] = x.size <= y.size ? [x, y] : [y, x];
  let hit = 0;
  for (const w of small) if (big.has(w) || [...big].some((v) => v.length > 3 && w.length > 3 && (v.startsWith(w) || w.startsWith(v)))) hit++;
  // A long title matched by a two-word one is weaker than two titles of the same length.
  return (hit / small.size) * (0.7 + 0.3 * (small.size / big.size));
}
const best = (xs: string[], ys: string[]) => Math.max(0, ...xs.flatMap((x) => ys.map((y) => alike(x, y))));

const ARABIC = /[\u0600-\u06FF]/;
/** A name without its dates: "Maḥfūẓ, Najīb, 1911-2006" is "Maḥfūẓ, Najīb"; "…، توفي 1041 هجري" loses its death year. */
export const withoutDates = (s: string) => s
  .replace(/[,،]?\s*(?:approximately\s+|active\s+|born\s+|died\s+)?\d{2,4}\??(?:\s*(?:B\.C\.|A\.H\.|هـ|هجري))?\s*-\s*(?:approximately\s+)?(?:\d{2,4}\??)?(?:\s*(?:B\.C\.|A\.H\.|هـ|هجري))?\.?/gi, "")
  .replace(/[,،]?\s*(?:توفي|ولد|died|born|d\.|b\.)\s*(?:سنة\s*)?\d{2,4}.*$/i, "")
  .replace(/[\s,،.]+$/, "").trim();
/** The birth year in a name's dates ("1911-2006", "approximately 756-approximately 810"); none for hijri years. */
export function birthYear(s: string): number | null {
  const m = s.match(/(?:^|[\s,،])(?:approximately\s+)?(\d{3,4})\??\s*-/i);
  return m && !/هـ|هجري|A\.H\./.test(s) ? Number(m[1]) : null;
}
/**
 * How alike two names are, dates aside. A name in Arabic script against its romanized form ("محفوظ، نجيب" and
 * "Maḥfūẓ, Najīb") is compared by its consonants (crossScript.tsx): the share of the shorter name's words found in
 * the longer, and at least one word of three consonants or more must be among them.
 */
export function nameAlike(a: string, b: string): number {
  const x = withoutDates(a), y = withoutDates(b);
  if (ARABIC.test(x) === ARABIC.test(y)) return alike(x, y);
  const ws = (t: string) => t.split(/[\s,،.]+/).map((w) => [...crossKeys(w)]).filter((k) => k.length);
  const [p, q] = [ws(x), ws(y)];
  if (!p.length || !q.length) return 0;
  const [small, big] = p.length <= q.length ? [p, q] : [q, p];
  const bigKeys = new Set(big.flat());
  const hits = small.filter((k) => k.some((v) => bigKeys.has(v)));
  if (!hits.some((k) => k.some((v) => v.length >= 3 && bigKeys.has(v)))) return 0;
  return (hits.length / small.length) * (0.7 + 0.3 * (small.length / big.length));
}
/** The best pair of names: how alike, and whose birth years disagree (another person of the same name). */
function bestName(xs: string[], ys: string[]): { score: number; dates: "same" | "other" | null } {
  let top = { score: 0, dates: null as "same" | "other" | null };
  for (const x of xs) for (const y of ys) {
    const score = nameAlike(x, y);
    if (score <= top.score) continue;
    const [bx, by] = [birthYear(x), birthYear(y)];
    top = { score, dates: bx && by ? (Math.abs(bx - by) <= 1 ? "same" : "other") : null };
  }
  return top;
}

const LANGUAGE_NAMES: Record<string, string> = { ara: "arabic", per: "persian", fas: "persian", eng: "english", fre: "french", ger: "german", tur: "turkish", ota: "turkish, ottoman", urd: "urdu", heb: "hebrew", spa: "spanish", ita: "italian", rus: "russian", alb: "albanian", ind: "indonesian", may: "malay", bos: "bosnian", dut: "dutch", por: "portuguese", kur: "kurdish", pus: "pushto", aze: "azerbaijani", uzb: "uzbek", ben: "bengali", hin: "hindi", chi: "chinese", jpn: "japanese", swe: "swedish", pol: "polish", gre: "greek, modern", lat: "latin", syr: "syriac", amh: "amharic", swa: "swahili", tat: "tatar", kaz: "kazakh" };
/** A Hub's last part when it names a translation or selections: "… Muqaddimah. English", "… Dīvān. Selections". */
const PART = /\.\s*(Selections|[A-Z][a-z]+(?:,? [A-Z][a-z]+)?(?: & [A-Z][a-z]+)?)\.?$/;
const isPart = (p: string) => p === "Selections" || Object.values(LANGUAGE_NAMES).includes(p.toLowerCase().split(" & ")[0]);
/** The share of LC's title words that Moon's title does not have (a translation's or selections' last part aside). */
function extraWords(moon: string, lc: string): number {
  const part = lc.match(PART);
  const ys = tokens(part && isPart(part[1]) ? lc.slice(0, part.index) : lc), xs = tokens(moon);
  if (!ys.length) return 1;
  const missing = ys.filter((w) => !xs.some((v) => v === w || (v.length > 3 && w.length > 3 && (v.startsWith(w) || w.startsWith(v)))));
  return missing.length / ys.length;
}

export interface Scored extends Candidate { score: number; reasons: string[] }
/** From this score a suggestion is shown as close; below it a person should look harder. */
export const HIGH = 0.85;

/**
 * A candidate's score (0 to 1): contributors weigh 0.6, the title 0.4; the same LCCN settles it. A candidate
 * scores HIGH or more only with a contributor in common and a title that has fewer than one word in five that Moon's
 * title lacks: the same author's other book, or the same title by nobody named, stays below.
 */
export function scoreCandidate(f: WorkFacts, c: Candidate): Scored {
  const reasons: string[] = [];
  if (f.lccns.some((l) => c.identifiers.includes(l))) return { ...c, score: 0.99, reasons: ["same LCCN"] };
  const title = best(f.titles, c.titles);
  const name = f.contributors.length && c.contributors.length ? bestName(f.contributors, c.contributors) : null;
  // Two people of the same name with other birth years are other people.
  const who = name === null ? null : name.dates === "other" ? 0 : name.score;
  let score = who === null ? title * (c.contributors.length ? 0.75 : 0.9) : 0.6 * who + 0.4 * title;
  if (title >= 0.8) reasons.push("title"); else if (title >= 0.5) reasons.push("title in part");
  if (who !== null && who >= 0.8) reasons.push("contributor"); else if (who !== null && who >= 0.5) reasons.push("contributor in part");
  else if (who !== null) reasons.push("other contributor");
  if (name?.dates === "same" && who !== null && who >= 0.5) { score += 0.04; reasons.push("dates"); }
  if (name?.dates === "other") reasons.push("other dates");
  if (f.language && c.languages.some((l) => l.toLowerCase() === LANGUAGE_NAMES[f.language!])) { score += 0.05; reasons.push("language"); }
  if (c.kind === "work" && f.year && c.dates.some((d) => d.includes(String(f.year)))) { score += 0.03; reasons.push("year"); }
  // A Hub of a translation or of selections ("… Muqaddimah. English") is another expression than the original.
  const part = c.label.match(PART);
  if (c.kind === "hub" && part && isPart(part[1])) {
    const same = f.language && part[1].toLowerCase().includes(LANGUAGE_NAMES[f.language] || "-");
    if (!same) { score -= part[1] === "Selections" ? 0.1 : 0.2; reasons.push(part[1] === "Selections" ? "selections" : "other language"); }
  }
  const strongTitle = f.titles.some((x) => c.titles.some((y) => alike(x, y) >= 0.8 && extraWords(x, y) < 0.2));
  if (who === null) reasons.push("title only");
  if (who === null || who < 0.8 || !strongTitle) score = Math.min(score, HIGH - 0.01);
  return { ...c, score: Math.min(0.98, Math.round(score * 100) / 100), reasons };
}

/**
 * The surname to search with: before the comma of an inverted name, else the last word ("Samuel Noah Kramer"),
 * with the word before it when that is a particle ("Ibn Khaldūn", "Abū Nuwās", "van Gelder").
 */
function surnameOf(who: string): string {
  const base = withoutDates(who);
  const ws = base.split(/\s+/);
  const last = ws.length > 1 && /^(ibn|bin|bint|abu|abū|abi|abī|umm|van|von|de|ابن|بن|أبو|ابو|أبي|ابي|أم)$/i.test(ws[ws.length - 2]) ? ws.slice(-2).join(" ") : ws[ws.length - 1];
  const part = /[,،]/.test(base) ? base.split(/[,،]/)[0] : last;
  return tokens(part).slice(0, 2).join(" ");
}
/** A title as LC's search reads it: the part before a subtitle's colon. */
const searchTitle = (t: string) => cleanTitle(t.split(/\s+[:;]\s*|:\s+/)[0]);

/**
 * What to ask LC, at most four searches. LC's keyword search matches the access point ("Name. Main title"), every
 * word, so a search is short: the surname and three words of the main title, then four words of the title alone;
 * in Latin script first, then in Arabic script when the record has an Arabic title (LC keeps many in both).
 */
export function searchesFor(f: WorkFacts): string[] {
  const mains = (f.mainTitles?.length ? f.mainTitles : f.titles).map(searchTitle).filter(Boolean);
  const out: string[] = [];
  for (const arabic of [false, true]) {
    // The shortest main title: LC's access point has no subtitle, and a record may hold its title in several forms.
    let title = mains.filter((t) => ARABIC.test(t) === arabic && tokens(t).length).sort((x, y) => tokens(x).length - tokens(y).length)[0];
    if (!title) continue;
    const who = f.contributors.find((c) => ARABIC.test(c) === arabic);
    const surname = who ? surnameOf(who) : "";
    // A main title that is only the author's name, with the title in the subtitle ("Nurbakhsh : Sufi symbolism").
    if (surname && tokens(title).join(" ") === surname) title = f.titles.find((t) => ARABIC.test(t) === arabic && tokens(t).length > surname.split(" ").length) || title;
    let t = tokens(title);
    if (surname && t.length > 1 && t.slice(0, surname.split(" ").length).join(" ") === surname) t = t.slice(surname.split(" ").length);
    if (surname && t.length) out.push(`${surname} ${t.slice(0, 3).join(" ")}`);
    if (t.length) out.push(t.slice(0, 4).join(" "));
  }
  if (!out.length && f.titles[0]) out.push(tokens(f.titles[0]).slice(0, 4).join(" "));
  return [...new Set(out.filter(Boolean))].slice(0, 4);
}

/** Candidates scored, best first, the rejected ones and those below `min` left out. */
export function rank(f: WorkFacts, cands: Candidate[], rejected: string[] = [], min = 0.35, max = 8): Scored[] {
  const seen = new Set<string>();
  return cands.filter((c) => !rejected.includes(c.uri) && !seen.has(c.uri) && seen.add(c.uri))
    .map((c) => scoreCandidate(f, c)).filter((c) => c.score >= min)
    .sort((a, b) => b.score - a.score).slice(0, max);
}

/** The record's document with the accepted link on its Work: a Hub as bf:expressionOf, an LC Work as owl:sameAs. */
export function withLcLink(document: any, uri: string, kind: LcKind): any | null {
  const doc = JSON.parse(JSON.stringify(document));
  const graph: any[] = Array.isArray(doc?.["@graph"]) ? doc["@graph"] : [];
  const work = graph.find((n) => typesOf(n).some((t) => t === "Work" || t === "Text"));
  if (!work) return null;
  const key = lcProperty(kind);
  const have = list(work[key]).filter((x) => x != null);
  if (have.some((x) => (typeof x === "string" ? x : x?.["@id"]) === uri)) return doc;
  const next = [...have, { "@id": uri }];
  work[key] = next.length === 1 ? next[0] : next;
  return doc;
}

/** An LC Work or Hub address, and which: http://id.loc.gov/resources/works/… or …/hubs/…; null otherwise. */
export function lcKindOf(uri: unknown): LcKind | null {
  if (typeof uri !== "string") return null;
  const m = uri.match(/^http:\/\/id\.loc\.gov\/resources\/(works|hubs)\/[\w-]{1,80}$/);
  return m ? (m[1] === "hubs" ? "hub" : "work") : null;
}
/** Where an accepted link is written on the Work. */
export const lcProperty = (kind: LcKind) => (kind === "hub" ? "bf:expressionOf" : "owl:sameAs");

/**
 * Candidates sent by the browser (it asks LC itself: LC's search does not answer the server), checked: an LC
 * address whose kind matches, short strings, short lists. Anything else is dropped; the server scores the rest.
 */
export function readCandidates(input: unknown, max = 80): Candidate[] {
  const strs = (v: unknown, n = 20) => (Array.isArray(v) ? v : []).filter((s): s is string => typeof s === "string" && s.length <= 500).slice(0, n);
  return (Array.isArray(input) ? input : []).slice(0, max).flatMap((c: any) => {
    const kind = lcKindOf(c?.uri);
    if (!kind || (c.kind && c.kind !== kind)) return [];
    return [{
      uri: c.uri, kind, label: typeof c.label === "string" && c.label ? c.label.slice(0, 500) : c.uri,
      titles: strs(c.titles), contributors: strs(c.contributors), languages: strs(c.languages, 8), dates: strs(c.dates, 8), identifiers: strs(c.identifiers, 8),
    }];
  });
}

/** The record's document without one LC link on its Work (undoing a batch); null when the link is not there. */
export function withoutLcLink(document: any, uri: string, kind: LcKind): any | null {
  const doc = JSON.parse(JSON.stringify(document));
  const graph: any[] = Array.isArray(doc?.["@graph"]) ? doc["@graph"] : [];
  const work = graph.find((n) => typesOf(n).some((t) => t === "Work" || t === "Text"));
  if (!work) return null;
  const key = lcProperty(kind);
  const have = list(work[key]).filter((x) => x != null);
  const rest = have.filter((x) => (typeof x === "string" ? x : x?.["@id"]) !== uri);
  if (rest.length === have.length) return null;
  if (!rest.length) delete work[key]; else work[key] = rest.length === 1 ? rest[0] : rest;
  return doc;
}
