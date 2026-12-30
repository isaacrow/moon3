/**
 * Linking Moon's works to LC Works and Hubs (plan step A3; lcWorks.tsx has the matching). Library staff only.
 *
 *   GET  /lc-works                     every record, the ones not yet linked first, with what cataloguers decided
 *   GET  /lc-works/queue               the works not linked yet, each with its searches and its kept suggestions,
 *                                      best first: the batch review
 *   POST /lc-works/suggestions {items: [{id, candidates}]}
 *                                      candidates the browser found at LC, scored here and kept per record
 *   POST /lc-works/batch/preview {accept: [{id, uri}]}
 *                                      exactly what accepting them would write, record by record; nothing is written
 *   POST /lc-works/batch/apply {accept: [{id, uri, version}]}
 *                                      writes them, each record only while it is still the version previewed
 *   GET  /lc-works/batches             the recent batches
 *   POST /lc-works/batches/:job/undo   takes each link back off, on every record not saved again since
 *   GET  /lc-works/:id                 the record's work as Moon reads it, its searches and its kept suggestions
 *   POST /lc-works/:id {accept: uri} | {reject: uri} | {noMatch: true} | {clear: true}
 *        accept writes the link into the record (a new version): a Hub as bf:expressionOf, an LC Work as owl:sameAs
 *
 * LC's search (id.loc.gov suggest2) does not answer the server's addresses, so the browser asks LC and sends the
 * candidates here to be scored. Decisions (rejected candidates, "not in LC") are kept per record, as for entities
 * (reconcileQueue.tsx), and a rejected candidate is never suggested again. Nothing is linked without a person.
 */
import { Hono } from "npm:hono@4.13.28";
import { getClient } from "./db.tsx";
import * as kv from "./kv_store.tsx";
import * as recordStore from "./recordStore.tsx";
import { getSession } from "./accountRoutes.tsx";
import { readNote, applyNote, parseNoteAction, NO_MATCH_DAYS } from "./reconcileQueue.tsx";
import { workFacts, rank, searchesFor, withLcLink, withoutLcLink, lcKindOf, lcProperty, readCandidates, type Scored } from "./lcWorks.tsx";

const lcWorksRoutes = new Hono();
const sb = (): any => getClient();
const NOTE = (id: string) => `moon:lcwork:${id}`;
const SUGGESTED = (id: string) => `moon:lcsuggest:${id}`;
const BATCH = (id: string) => `moon:lcbatch:${id}`;
const MAX_BATCH = 200;
const KEEP = 5;

async function staffOf(c: any) {
  const s = await getSession(c);
  return s && ["admin", "reviewer", "cataloger"].includes(s.role) ? s : null;
}
const denied = (c: any) => c.json({ error: "Library staff only (cataloguers, reviewers and the Super Admin)" }, 403);
const validId = (id: unknown): id is string => typeof id === "string" && /^[A-Za-z0-9._:-]{1,120}$/.test(id);
const valueOf = (n: any) => n?.value ?? n;
const fresh = (note: any) => !(note.noMatch && Date.now() - new Date(note.noMatch.at).getTime() < NO_MATCH_DAYS * 86_400_000);

async function allNotes(prefix: string): Promise<Map<string, any>> {
  const out = new Map<string, any>();
  for (const n of (await kv.getByPrefix(prefix).catch(() => [])) as any[]) { const v = valueOf(n); if (v?.id) out.set(v.id, v); }
  return out;
}
async function liveRecords(): Promise<any[]> {
  const { data, error } = await sb().from("records").select("id, title, status, document, current_version, updated_at").is("deleted_at", null).order("updated_at", { ascending: false }).limit(2000);
  if (error) throw new Error(error.message);
  return data || [];
}
/** Kept suggestions, scored again against the record as it is now: rejected and linked ones left out. */
const rescored = (facts: any, note: any, kept: any): Scored[] => rank(facts, readCandidates(kept?.candidates), [...note.rejected, ...facts.linked], 0.35, KEEP);

lcWorksRoutes.get("/lc-works", async (c) => {
  if (!(await staffOf(c))) return denied(c);
  try {
    const data = await liveRecords();
    const byId = await allNotes("moon:lcwork:");
    const rows = data.map((r: any) => {
      const f = workFacts(r.document);
      return { id: r.id, title: r.title, status: r.status, linked: f.linked, decision: readNote(byId.get(r.id)) };
    }).filter((r: any) => fresh(r.decision));
    const order = (r: any) => (r.linked.length ? 2 : r.decision.checkedAt ? 1 : 0);
    rows.sort((a: any, b: any) => order(a) - order(b) || String(a.title).localeCompare(String(b.title), "ar"));
    return c.json({ records: rows, linked: rows.filter((r: any) => r.linked.length).length, total: rows.length });
  } catch (e: any) {
    console.error("[lc-works] list:", e?.message || e);
    return c.json({ error: "The records could not be read" }, 500);
  }
});

lcWorksRoutes.get("/lc-works/queue", async (c) => {
  if (!(await staffOf(c))) return denied(c);
  try {
    const [data, notes, kept] = await Promise.all([liveRecords(), allNotes("moon:lcwork:"), allNotes("moon:lcsuggest:")]);
    const rows = data.flatMap((r: any) => {
      const facts = workFacts(r.document);
      const note = readNote(notes.get(r.id));
      if (facts.linked.length || !fresh(note)) return [];
      const k = kept.get(r.id);
      return [{
        id: r.id, title: r.title, status: r.status, version: r.current_version ?? null,
        facts: { titles: facts.titles.slice(0, 4), contributors: facts.contributors.slice(0, 4), language: facts.language, year: facts.year },
        searches: searchesFor(facts), askedAt: k?.at || null, candidates: k ? rescored(facts, note, k) : [], rejected: note.rejected.length,
      }];
    });
    rows.sort((a: any, b: any) => (b.candidates[0]?.score ?? -1) - (a.candidates[0]?.score ?? -1) || String(a.title).localeCompare(String(b.title), "ar"));
    return c.json({ records: rows, total: rows.length, asked: rows.filter((r: any) => r.askedAt).length });
  } catch (e: any) {
    console.error("[lc-works] queue:", e?.message || e);
    return c.json({ error: "The records could not be read" }, 500);
  }
});

lcWorksRoutes.post("/lc-works/suggestions", async (c) => {
  const s = await staffOf(c);
  if (!s) return denied(c);
  const body = await c.req.json().catch(() => ({}));
  const items = (Array.isArray(body?.items) ? body.items : []).filter((x: any) => validId(x?.id)).slice(0, 25);
  if (!items.length) return c.json({ error: "No records to score" }, 400);
  try {
    const out = [];
    for (const it of items) {
      const rec: any = await recordStore.getRecord(it.id);
      if (!rec) continue;
      const facts = workFacts(rec.document);
      const note = readNote(await kv.get(NOTE(it.id)).catch(() => null));
      const candidates = rank(facts, readCandidates(it.candidates), [...note.rejected, ...facts.linked], 0.35, KEEP);
      await kv.set(SUGGESTED(it.id), { id: it.id, at: new Date().toISOString(), by: s.username, candidates });
      out.push({ id: it.id, candidates });
    }
    return c.json({ items: out });
  } catch (e: any) {
    console.error("[lc-works] suggestions:", e?.message || e);
    return c.json({ error: "The suggestions could not be kept" }, 500);
  }
});

/** What accepting each link would write, from the records as they are now. */
async function plan(accept: any[]) {
  const rows: any[] = [];
  for (const a of accept.slice(0, MAX_BATCH)) {
    const kind = lcKindOf(a?.uri);
    if (!validId(a?.id) || !kind) { rows.push({ id: String(a?.id || ""), uri: String(a?.uri || ""), state: "invalid" }); continue; }
    const rec: any = await recordStore.getRecord(a.id);
    if (!rec) { rows.push({ id: a.id, uri: a.uri, state: "missing" }); continue; }
    const facts = workFacts(rec.document);
    const kept = valueOf(await kv.get(SUGGESTED(a.id)).catch(() => null));
    const label = readCandidates(kept?.candidates).find((x) => x.uri === a.uri)?.label || a.uri;
    const already = facts.linked.includes(a.uri);
    const document = already ? null : withLcLink(rec.document, a.uri, kind);
    const state = already ? "linked" : !document ? "noWork" : "ok";
    rows.push({ id: a.id, title: rec.title, uri: a.uri, kind, property: lcProperty(kind), label, version: rec.version ?? null, state, rec, document });
  }
  return rows;
}
const shown = (r: any) => { const { rec: _r, document: _d, ...rest } = r; return rest; };

lcWorksRoutes.post("/lc-works/batch/preview", async (c) => {
  if (!(await staffOf(c))) return denied(c);
  const body = await c.req.json().catch(() => ({}));
  const accept = Array.isArray(body?.accept) ? body.accept : [];
  if (!accept.length) return c.json({ error: "Check the links to accept first" }, 400);
  if (accept.length > MAX_BATCH) return c.json({ error: `At most ${MAX_BATCH} links in one batch` }, 400);
  try {
    const rows = await plan(accept);
    return c.json({ rows: rows.map(shown), writes: rows.filter((r) => r.state === "ok").length, max: MAX_BATCH });
  } catch (e: any) {
    console.error("[lc-works] preview:", e?.message || e);
    return c.json({ error: "The records could not be read" }, 500);
  }
});

lcWorksRoutes.post("/lc-works/batch/apply", async (c) => {
  const s = await staffOf(c);
  if (!s) return denied(c);
  const body = await c.req.json().catch(() => ({}));
  const accept = Array.isArray(body?.accept) ? body.accept : [];
  if (!accept.length) return c.json({ error: "Check the links to accept first" }, 400);
  if (accept.length > MAX_BATCH) return c.json({ error: `At most ${MAX_BATCH} links in one batch` }, 400);
  try {
    const previewed = new Map(accept.map((a: any) => [`${a?.id} ${a?.uri}`, a?.version ?? null]));
    const jobId = `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;
    const changes: any[] = [];
    for (const r of await plan(accept)) {
      if (r.state !== "ok") { changes.push({ ...shown(r), applied: false, why: r.state }); continue; }
      // Written only while the record is the version the person saw in the preview.
      if ((r.version ?? null) !== previewed.get(`${r.id} ${r.uri}`)) { changes.push({ ...shown(r), applied: false, why: "changed" }); continue; }
      try {
        const versionAfter = await recordStore.saveRecord({ ...r.rec, document: r.document, saved: new Date().toISOString() }, s.username, `LC ${r.kind} linked (batch ${jobId}): ${r.uri}`, Number.isInteger(r.version) ? r.version : undefined);
        await kv.set(NOTE(r.id), { id: r.id, ...applyNote(await kv.get(NOTE(r.id)).catch(() => null), { checked: true }, s.username) });
        changes.push({ ...shown(r), applied: true, versionAfter });
      } catch (e: any) {
        console.error("[lc-works] batch write:", r.id, e?.message || e);
        changes.push({ ...shown(r), applied: false, why: e instanceof recordStore.VersionConflictError ? "changed" : "failed" });
      }
    }
    const job = { id: jobId, by: s.username, at: new Date().toISOString(), total: changes.length, applied: changes.filter((x) => x.applied).length, changes };
    await kv.set(BATCH(jobId), job);
    return c.json({ job });
  } catch (e: any) {
    console.error("[lc-works] apply:", e?.message || e);
    return c.json({ error: "The links could not be written" }, 500);
  }
});

lcWorksRoutes.get("/lc-works/batches", async (c) => {
  if (!(await staffOf(c))) return denied(c);
  const jobs = [...(await allNotes("moon:lcbatch:")).values()].sort((a, b) => String(b.at).localeCompare(String(a.at))).slice(0, 10);
  return c.json({ jobs });
});

lcWorksRoutes.post("/lc-works/batches/:job/undo", async (c) => {
  const s = await staffOf(c);
  if (!s) return denied(c);
  const id = c.req.param("job");
  if (!/^[a-z0-9]{6,20}$/.test(id)) return c.json({ error: "No such batch" }, 404);
  const job = valueOf(await kv.get(BATCH(id)).catch(() => null));
  if (!job?.id) return c.json({ error: "No such batch" }, 404);
  if (job.undoneAt) return c.json({ error: "This batch was undone already" }, 409);
  if (job.by !== s.username && s.role === "cataloger") return c.json({ error: "Only who made the batch, or a reviewer, can undo it" }, 403);
  // Marked first, so a second undo finds it taken.
  await kv.set(BATCH(id), { ...job, undoneAt: new Date().toISOString(), undoneBy: s.username });
  let restored = 0, kept = 0;
  for (const ch of (job.changes || []).filter((x: any) => x.applied)) {
    try {
      const rec: any = await recordStore.getRecord(ch.id);
      const kind = lcKindOf(ch.uri);
      // A record saved again since the batch is left alone, as in bulk changes.
      if (!rec || !kind || rec.version !== ch.versionAfter) { kept++; continue; }
      const document = withoutLcLink(rec.document, ch.uri, kind);
      if (!document) { kept++; continue; }
      await recordStore.saveRecord({ ...rec, document, saved: new Date().toISOString() }, s.username, `undo LC batch ${id}: ${ch.uri}`, rec.version);
      restored++;
    } catch (e: any) {
      console.error("[lc-works] undo:", ch.id, e?.message || e);
      kept++;
    }
  }
  await kv.set(BATCH(id), { ...job, undoneAt: new Date().toISOString(), undoneBy: s.username, restored, kept });
  return c.json({ restored, kept });
});

lcWorksRoutes.get("/lc-works/:id", async (c) => {
  if (!(await staffOf(c))) return denied(c);
  const id = c.req.param("id");
  if (!validId(id)) return c.json({ error: "Not a record number" }, 400);
  try {
    const rec: any = await recordStore.getRecord(id);
    if (!rec) return c.json({ error: "No record has this number" }, 404);
    const facts = workFacts(rec.document);
    const note = readNote(await kv.get(NOTE(id)).catch(() => null));
    const kept = valueOf(await kv.get(SUGGESTED(id)).catch(() => null));
    return c.json({ id, title: rec.title, facts, searches: searchesFor(facts), candidates: kept ? rescored(facts, note, kept) : [], askedAt: kept?.at || null, decision: note });
  } catch (e: any) {
    console.error("[lc-works] record:", e?.message || e);
    return c.json({ error: "The record could not be read" }, 500);
  }
});

lcWorksRoutes.post("/lc-works/:id", async (c) => {
  const s = await staffOf(c);
  if (!s) return denied(c);
  const id = c.req.param("id");
  if (!validId(id)) return c.json({ error: "Not a record number" }, 400);
  const body = await c.req.json().catch(() => ({}));
  try {
    if (typeof body.accept === "string") {
      const uri = body.accept.trim();
      const kind = lcKindOf(uri);
      if (!kind) return c.json({ error: "Not an LC Work or Hub address" }, 400);
      const rec: any = await recordStore.getRecord(id);
      if (!rec) return c.json({ error: "No record has this number" }, 404);
      const document = withLcLink(rec.document, uri, kind);
      if (!document) return c.json({ error: "This record has no Work to link" }, 409);
      await recordStore.saveRecord({ ...rec, document, saved: new Date().toISOString() }, s.username, `LC ${kind} linked: ${uri}`, Number.isInteger(rec.version) ? rec.version : undefined);
      await kv.set(NOTE(id), { id, ...applyNote(await kv.get(NOTE(id)).catch(() => null), { checked: true }, s.username) });
      return c.json({ linked: uri, kind, facts: workFacts(document) });
    }
    const action = parseNoteAction(body);
    if (!action) return c.json({ error: "Accept, reject, no match, or clear?" }, 400);
    const note = applyNote(await kv.get(NOTE(id)).catch(() => null), action, s.username);
    await kv.set(NOTE(id), { id, ...note });
    return c.json({ decision: note });
  } catch (e: any) {
    if (/conflict|version/i.test(e?.message || "")) return c.json({ error: "Someone saved this record just now; try again" }, 409);
    console.error("[lc-works] decide:", e?.message || e);
    return c.json({ error: "The decision could not be saved" }, 500);
  }
});

export default lcWorksRoutes;
