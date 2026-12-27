/**
 * Addresses at LC, VIAF, Wikidata, ISNI and FAST: could this one be real, and can programs read it?
 *
 * - Made up: the address has a shape its source never gives out (http://id.loc.gov/resources/hubs/mir-damad-qabasat;
 *   LC's hubs have numbers). Only the shape is judged, so a real-looking number may still name someone else: that is
 *   the link checker's work (linkChecker.tsx). An address of a kind not listed here is never called made up.
 * - Unread: the old editor kept a link under "uri" instead of "@id". No linked-data tool reads it, and it was never
 *   checked (one named Jane Austen with Mark Twain's number), so a person picks the link again.
 *
 * Pure, with no imports: the publish gate, the audit, the old-record repair and the tests all use it.
 */

const RULES: Array<[RegExp, RegExp]> = [
  [/^id\.loc\.gov\/resources\/(?:works|instances|items)\/(.+)$/, /^(?:in|c|e)?\d+(?:-[\w-]+)?$/i],
  [/^id\.loc\.gov\/resources\/hubs\/(.+)$/, /^(?=.*\d)[a-z0-9-]+$/i],
  [/^id\.loc\.gov\/(?:authorities|rwo)\/(?:names|agents)\/(.+)$/, /^n[a-z]?\d+$/],
  [/^id\.loc\.gov\/authorities\/subjects\/(.+)$/, /^s[a-z]{1,2}\d+(?:-\d+)?$/],
  [/^id\.loc\.gov\/authorities\/genreForms\/(.+)$/, /^gf\d+$/],
  [/^wikidata\.org\/(?:entity|wiki)\/(.+)$/, /^[QPL]\d+$/],
  [/^viaf\.org\/viaf\/(.+)$/, /^\d+$/],
  [/^isni\.org\/(?:isni\/)?(.+)$/, /^\d{15}[\dX]$/],
  [/^id\.worldcat\.org\/fast\/(.+)$/, /^(?:fst)?\d+$/],
];

/** Whether an address has a shape its source never gives out. */
export function isMadeUp(uri: unknown): boolean {
  if (typeof uri !== "string") return false;
  const u = uri.trim();
  if (!/^https?:\/\/\S+$/.test(u)) return false;
  const path = u.replace(/^https?:\/\/(?:www\.)?/, "").replace(/#.*$/, "").replace(/\/$/, "").replace(/\.(?:html|json|jsonld|rdf|nt|ttl)$/, "");
  for (const [place, real] of RULES) {
    const m = path.match(place);
    if (m) return !real.test(m[1]);
  }
  return false;
}

export interface LinkProblem { kind: "made-up" | "unread"; uri: string; label: string }

const list = (v: any): any[] => (Array.isArray(v) ? v : v == null ? [] : [v]);
const labelOf = (v: any): string => {
  for (const x of list(v)) {
    if (typeof x === "string") return x;
    if (x && typeof x === "object") { const t = labelOf(x["@value"] ?? x["rdfs:label"] ?? x["bflc:aap"]); if (t) return t; }
  }
  return "";
};

/** The made-up and unread addresses in a record's document, once each. */
export function linkProblems(document: any): LinkProblem[] {
  const out = new Map<string, LinkProblem>();
  const add = (kind: LinkProblem["kind"], uri: string, node: any) => {
    if (!out.has(`${kind} ${uri}`)) out.set(`${kind} ${uri}`, { kind, uri, label: labelOf(node?.["rdfs:label"] ?? node?.["bflc:aap"]) });
  };
  const visit = (v: any) => {
    if (typeof v === "string") { if (isMadeUp(v)) add("made-up", v.trim(), null); return; }
    if (Array.isArray(v)) { v.forEach(visit); return; }
    if (!v || typeof v !== "object" || "@value" in v) return;
    if (isMadeUp(v["@id"])) add("made-up", v["@id"].trim(), v);
    if (typeof v.uri === "string" && /^https?:\/\//.test(v.uri) && !v["@id"]) add("unread", v.uri.trim(), v);
    for (const [k, x] of Object.entries(v)) {
      if (k.startsWith("@") || k === "uri") continue;
      // An old copy without a prefix is never read when the real field is beside it.
      if (!k.includes(":") && v[`bf:${k}`] !== undefined) continue;
      visit(x);
    }
  };
  visit(Array.isArray(document?.["@graph"]) ? document["@graph"] : []);
  return [...out.values()];
}
