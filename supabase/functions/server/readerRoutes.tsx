/**
 * Reader accounts in the public catalogue (readers.tsx has the rules; tables in the reader_accounts migration).
 * A reader signs in with an email and a password, apart from staff accounts; the session token travels in the
 * X-Moon-Reader header. Errors answer with a short code ({ error: "taken" }) that the catalogue words in Arabic or
 * English.
 *
 *   POST   /reader/register {email, name, password, keepHistory}   POST /reader/login {email, password}
 *   POST   /reader/logout
 *   GET    /reader/me            the account, saved books, loans and holds at the library, reading history
 *   PUT    /reader/me {name?, keepHistory?}      DELETE /reader/me {password}  (deletes everything)
 *   DELETE /reader/history       clears the reading history
 *   PUT    /reader/saved {ids}   the saved books (the whole list)
 *   POST   /reader/holds {recordId}   DELETE /reader/holds/:id
 *   GET    /reader/forgot            whether reset by email is set up
 *   POST   /reader/forgot {email, lang}  emails a reset link (the same answer whether or not the account exists)
 *   POST   /reader/reset {code, password}   sets the new password, signs out everywhere, signs in here
 *   PUT    /reader/me/photo {image}   DELETE /reader/me/photo   the picture in the catalogue header
 *
 * One sign-in for the catalogue and Moon Studio (/api/one/...) is in oneAccountRoutes.tsx; it uses the helpers
 * exported here.
 */
import { Hono } from "npm:hono@4.13.28";
import * as kv from "./kv_store.tsx";
import { getClient } from "./db.tsx";
import {
  hashPassword, verifyPassword, sha256Hex, randomHex, tryKeys, lockedFor, afterWrongTry, LIMITS, clientAddress, lockMessage,
  type TryState, type TryScope,
} from "./signInSafety.tsx";
import { readRegistration, cleanEmail, sessionExpiry, inactiveBefore, cleanRecordId, PASSWORD_MAX, PASSWORD_MIN } from "./readers.tsx";
import { cleanPhoto } from "./oneAccount.tsx";
import { AVATAR_PREFIX } from "./accountRoutes.tsx";
import { makeResetCode, normalizeCode, resetExpiry, resetLink, resetEmail, sendBrevo } from "./readerReset.tsx";

const readerRoutes = new Hono();
const P = "/reader";
const sb = (): any => getClient();
const parse = <T,>(v: unknown): T | null => { if (!v) return null; if (typeof v === "string") { try { return JSON.parse(v); } catch { return null; } } return v as T; };

export async function startSession(readerId: string): Promise<string> {
  const token = randomHex(32);
  const { error } = await sb().from("reader_sessions").insert({ token_hash: await sha256Hex(token), reader_id: readerId, expires_at: sessionExpiry(new Date()) });
  if (error) throw error;
  await sb().from("readers").update({ last_seen_at: new Date().toISOString() }).eq("id", readerId);
  return token;
}

/** The signed-in reader, or null. */
export async function readerOf(c: any): Promise<any | null> {
  const token = c.req.header("X-Moon-Reader");
  if (!token || !/^[0-9a-f]{64}$/.test(token)) return null;
  const { data } = await sb().from("reader_sessions").select("expires_at, reader:readers(id, email, name, keep_history, created_at, last_seen_at, staff_username)")
    .eq("token_hash", await sha256Hex(token)).maybeSingle();
  if (!data?.reader || new Date(data.expires_at).getTime() < Date.now()) return null;
  // Seen today: keeps the account from being deleted as unused (one write a day at most).
  if (Date.now() - new Date(data.reader.last_seen_at).getTime() > 86_400_000) {
    await sb().from("readers").update({ last_seen_at: new Date().toISOString() }).eq("id", data.reader.id);
  }
  return data.reader;
}
const signedOut = (c: any) => c.json({ error: "signin" }, 401);

/** Accounts unused for two years go, with their history and saved books (run on sign-up and sign-in). */
export async function deleteUnused() {
  await sb().from("readers").delete().lt("last_seen_at", inactiveBefore(new Date())).then(() => {}, () => {});
  await sb().from("reader_sessions").delete().lt("expires_at", new Date().toISOString()).then(() => {}, () => {});
}

export async function lockedMs(keys: Record<TryScope, string>): Promise<number> {
  const now = Date.now();
  const states = await Promise.all((Object.keys(LIMITS) as TryScope[]).map((k) => kv.get(keys[k]).then((v: unknown) => parse<TryState>(v)).catch(() => null)));
  return Math.max(0, ...states.map((s) => lockedFor(s, now)));
}
export async function countWrong(keys: Record<TryScope, string>) {
  const now = Date.now();
  await Promise.all((Object.keys(LIMITS) as TryScope[]).map(async (k) => {
    await kv.set(keys[k], afterWrongTry(parse<TryState>(await kv.get(keys[k]).catch(() => null)), LIMITS[k], now));
  })).catch(() => {});
}
const locked = (c: any, ms: number) => { c.header("Retry-After", String(Math.ceil(ms / 1000))); return c.json({ error: "locked", message: lockMessage(ms) }, 429); };

// ─── Sign up, sign in, sign out ──────────────────────────────

/** At most 10 new accounts from one address in 15 minutes: how long this caller must wait (0 = may sign up; counted). */
export async function signupWait(c: any): Promise<number> {
  const key = `moon:reader-signups:${await sha256Hex(clientAddress(c.req.header("x-forwarded-for")))}`;
  const state = parse<TryState>(await kv.get(key).catch(() => null));
  const wait = lockedFor(state, Date.now());
  if (wait) return wait;
  await kv.set(key, afterWrongTry(state, 10, Date.now()));
  return 0;
}

readerRoutes.post(`${P}/register`, async (c) => {
  const read = readRegistration(await c.req.json().catch(() => ({})));
  if ("error" in read) return c.json({ error: read.error }, 400);
  const { reg } = read;
  try {
    const wait = await signupWait(c);
    if (wait) return locked(c, wait);
    await deleteUnused();
    const pw = await hashPassword(reg.password);
    const { data, error } = await sb().from("readers").insert({
      email: reg.email, name: reg.name, keep_history: reg.keepHistory,
      password_hash: pw.passwordHash, salt: pw.salt, kdf: pw.kdf, iterations: pw.iterations,
    }).select("id").single();
    if (error) {
      if (/duplicate|unique/i.test(error.message)) return c.json({ error: "taken" }, 409);
      throw error;
    }
    return c.json({ token: await startSession(data.id) }, 201);
  } catch (e: any) {
    console.error("[readers] register:", e?.message || e);
    return c.json({ error: "failed" }, 500);
  }
});

readerRoutes.post(`${P}/login`, async (c) => {
  const body = await c.req.json().catch(() => ({}));
  const email = cleanEmail(body.email);
  const password = typeof body.password === "string" ? body.password.slice(0, PASSWORD_MAX) : "";
  if (!email || !password) return c.json({ error: "wrong" }, 401);
  const keys = await tryKeys(`reader:${email}`, clientAddress(c.req.header("x-forwarded-for")));
  const wait = await lockedMs(keys);
  if (wait) return locked(c, wait);
  try {
    await deleteUnused();
    const { data: r } = await sb().from("readers").select("id, password_hash, salt, kdf, iterations").eq("email", email).maybeSingle();
    const check = r ? await verifyPassword(password, { passwordHash: r.password_hash, salt: r.salt, kdf: r.kdf, iterations: r.iterations }) : { ok: false, upgrade: false };
    if (!r || !check.ok) { await countWrong(keys); return c.json({ error: "wrong" }, 401); }
    if (check.upgrade) {
      const pw = await hashPassword(password);
      await sb().from("readers").update({ password_hash: pw.passwordHash, salt: pw.salt, kdf: pw.kdf, iterations: pw.iterations }).eq("id", r.id);
    }
    return c.json({ token: await startSession(r.id) });
  } catch (e: any) {
    console.error("[readers] login:", e?.message || e);
    return c.json({ error: "failed" }, 500);
  }
});

readerRoutes.post(`${P}/logout`, async (c) => {
  const token = c.req.header("X-Moon-Reader");
  if (token && /^[0-9a-f]{64}$/.test(token)) await sb().from("reader_sessions").delete().eq("token_hash", await sha256Hex(token));
  return c.json({ ok: true });
});

// ─── Forgotten password ──────────────────────────────────────

const mailEnv = () => ({ apiKey: Deno.env.get("BREVO_API_KEY") || undefined, from: Deno.env.get("MOON_MAIL_FROM") || undefined, fromName: Deno.env.get("MOON_MAIL_NAME") || undefined });
const siteUrl = () => Deno.env.get("MOON_SITE_URL") || "https://mooon.site";

readerRoutes.get(`${P}/forgot`, (c) => c.json({ email: !!mailEnv().apiKey }));

readerRoutes.post(`${P}/forgot`, async (c) => {
  if (!mailEnv().apiKey) return c.json({ error: "no-email" }, 503);
  const email = cleanEmail((await c.req.json().catch(() => ({}))).email);
  if (!email) return c.json({ error: "email" }, 400);
  // At most 5 emails for one address or one account in 15 minutes (counted like wrong tries).
  const keys = await tryKeys(`reader-reset:${email}`, clientAddress(c.req.header("x-forwarded-for")));
  const wait = await lockedMs(keys);
  if (wait) return locked(c, wait);
  await countWrong(keys);
  try {
    const { data: r } = await sb().from("readers").select("id, name, email").eq("email", email).maybeSingle();
    if (r) {
      const code = makeResetCode();
      const { error } = await sb().from("reader_resets").insert({ code_hash: await sha256Hex(code), reader_id: r.id, via: "email", expires_at: resetExpiry(new Date(), "email") });
      if (error) throw error;
      const sent = await sendBrevo(mailEnv(), { email: r.email, name: r.name }, resetEmail(r.name, code, resetLink(siteUrl(), code)));
      if (!sent) console.error("[readers] reset email was not sent");
    }
    // The same answer either way, so the form does not tell anyone which emails have accounts.
    return c.json({ sent: true });
  } catch (e: any) {
    console.error("[readers] forgot:", e?.message || e);
    return c.json({ error: "failed" }, 500);
  }
});

readerRoutes.post(`${P}/reset`, async (c) => {
  const body = await c.req.json().catch(() => ({}));
  const code = normalizeCode(body.code);
  const password = typeof body.password === "string" ? body.password : "";
  if (password.length < PASSWORD_MIN || password.length > PASSWORD_MAX) return c.json({ error: "password" }, 400);
  // Wrong codes count like wrong passwords, per address.
  const address = clientAddress(c.req.header("x-forwarded-for"));
  const keys = await tryKeys(`reader-reset-code:${address}`, address);
  const wait = await lockedMs(keys);
  if (wait) return locked(c, wait);
  try {
    const { data: row } = code ? await sb().from("reader_resets").select("code_hash, reader_id, expires_at, used_at").eq("code_hash", await sha256Hex(code)).maybeSingle() : { data: null };
    if (!row || row.used_at || new Date(row.expires_at).getTime() < Date.now()) { await countWrong(keys); return c.json({ error: "code" }, 400); }
    const pw = await hashPassword(password);
    const { error } = await sb().from("readers").update({ password_hash: pw.passwordHash, salt: pw.salt, kdf: pw.kdf, iterations: pw.iterations }).eq("id", row.reader_id);
    if (error) throw error;
    await sb().from("reader_resets").update({ used_at: new Date().toISOString() }).eq("reader_id", row.reader_id).is("used_at", null);
    // Signed out everywhere (whoever had the old password), then signed in here.
    await sb().from("reader_sessions").delete().eq("reader_id", row.reader_id);
    return c.json({ token: await startSession(row.reader_id) });
  } catch (e: any) {
    console.error("[readers] reset:", e?.message || e);
    return c.json({ error: "failed" }, 500);
  }
});

// ─── The account ─────────────────────────────────────────────

readerRoutes.get(`${P}/me`, async (c) => {
  const me = await readerOf(c);
  if (!me) return signedOut(c);
  try {
    const { data: patrons } = await sb().from("patrons").select("id, library, card").eq("reader_id", me.id);
    const photo = await photoOf(me);
    const ids = (patrons || []).map((p: any) => p.id);
    const [saved, history, loans, holds] = await Promise.all([
      sb().from("reader_saved").select("record_id, added_at").eq("reader_id", me.id).order("added_at", { ascending: false }),
      sb().from("reading_history").select("id, record_id, title, library, borrowed_at, returned_at").eq("reader_id", me.id).order("returned_at", { ascending: false }).limit(500),
      ids.length ? sb().from("loans").select("id, record_id, record_title, library, loaned_at, due_at, renewals").in("patron_id", ids).is("returned_at", null).order("due_at") : { data: [] },
      ids.length ? sb().from("holds").select("id, record_id, record_title, library, status, placed_at, expires_at").in("patron_id", ids).in("status", ["waiting", "ready"]).order("placed_at") : { data: [] },
    ]);
    return c.json({
      reader: { email: me.email, name: me.name, keepHistory: me.keep_history, since: me.created_at, staffUsername: me.staff_username || null, photo },
      libraries: (patrons || []).map((p: any) => ({ library: p.library, card: p.card })),
      saved: (saved.data || []).map((s: any) => s.record_id),
      history: history.data || [],
      loans: loans.data || [],
      holds: holds.data || [],
    });
  } catch (e: any) {
    console.error("[readers] me:", e?.message || e);
    return c.json({ error: "failed" }, 500);
  }
});

readerRoutes.put(`${P}/me`, async (c) => {
  const me = await readerOf(c);
  if (!me) return signedOut(c);
  const body = await c.req.json().catch(() => ({}));
  const patch: Record<string, unknown> = {};
  if (typeof body.name === "string") {
    const name = body.name.trim().replace(/\s+/g, " ");
    if (!name || name.length > 120) return c.json({ error: "name" }, 400);
    patch.name = name;
  }
  if (typeof body.keepHistory === "boolean") patch.keep_history = body.keepHistory;
  if (!Object.keys(patch).length) return c.json({ error: "nothing" }, 400);
  const { error } = await sb().from("readers").update(patch).eq("id", me.id);
  return error ? c.json({ error: "failed" }, 500) : c.json({ ok: true });
});

readerRoutes.delete(`${P}/history`, async (c) => {
  const me = await readerOf(c);
  if (!me) return signedOut(c);
  const { error } = await sb().from("reading_history").delete().eq("reader_id", me.id);
  return error ? c.json({ error: "failed" }, 500) : c.json({ cleared: true });
});

/** Deletes the account and everything in it (history, saved books, sessions); asks for the password again. */
readerRoutes.delete(`${P}/me`, async (c) => {
  const me = await readerOf(c);
  if (!me) return signedOut(c);
  const body = await c.req.json().catch(() => ({}));
  const { data: r } = await sb().from("readers").select("password_hash, salt, kdf, iterations").eq("id", me.id).single();
  const check = await verifyPassword(String(body.password || "").slice(0, PASSWORD_MAX), { passwordHash: r.password_hash, salt: r.salt, kdf: r.kdf, iterations: r.iterations });
  if (!check.ok) return c.json({ error: "wrong" }, 401);
  const { error } = await sb().from("readers").delete().eq("id", me.id);
  return error ? c.json({ error: "failed" }, 500) : c.json({ deleted: true });
});

readerRoutes.put(`${P}/saved`, async (c) => {
  const me = await readerOf(c);
  if (!me) return signedOut(c);
  const body = await c.req.json().catch(() => ({}));
  const ids = [...new Set((Array.isArray(body.ids) ? body.ids : []).map(cleanRecordId).filter(Boolean) as string[])].slice(0, 1000);
  // The whole list, as the catalogue holds it: what was taken off goes, what was added comes, old dates stay.
  const { data: had } = await sb().from("reader_saved").select("record_id").eq("reader_id", me.id);
  const gone = (had || []).map((h: any) => h.record_id).filter((id: string) => !ids.includes(id));
  if (gone.length) {
    const { error } = await sb().from("reader_saved").delete().eq("reader_id", me.id).in("record_id", gone);
    if (error) return c.json({ error: "failed" }, 500);
  }
  if (ids.length) {
    const { error } = await sb().from("reader_saved").upsert(ids.map((record_id) => ({ reader_id: me.id, record_id })), { onConflict: "reader_id,record_id", ignoreDuplicates: true });
    if (error) return c.json({ error: "failed" }, 500);
  }
  return c.json({ saved: ids });
});

// ─── The photo in the catalogue header ───────────────────────
// One photo per person: an account joined to Moon Studio keeps it with Moon Studio (moon:avatar:<username>), so the
// same picture shows in both; any other reader keeps it in readers.photo.

async function photoOf(me: any): Promise<string | null> {
  if (me.staff_username) {
    const stored = parse<{ image?: string }>(await kv.get(AVATAR_PREFIX + String(me.staff_username).toLowerCase()).catch(() => null));
    if (stored?.image) return stored.image;
  }
  const { data } = await sb().from("readers").select("photo").eq("id", me.id).maybeSingle();
  return data?.photo || null;
}

readerRoutes.put(`${P}/me/photo`, async (c) => {
  const me = await readerOf(c);
  if (!me) return signedOut(c);
  const image = cleanPhoto((await c.req.json().catch(() => ({}))).image);
  if (!image) return c.json({ error: "photo" }, 400);
  if (me.staff_username) {
    await kv.set(AVATAR_PREFIX + String(me.staff_username).toLowerCase(), { image, updatedAt: new Date().toISOString() });
    await sb().from("readers").update({ photo: null }).eq("id", me.id);
    return c.json({ ok: true });
  }
  const { error } = await sb().from("readers").update({ photo: image }).eq("id", me.id);
  return error ? c.json({ error: "failed" }, 500) : c.json({ ok: true });
});

readerRoutes.delete(`${P}/me/photo`, async (c) => {
  const me = await readerOf(c);
  if (!me) return signedOut(c);
  if (me.staff_username) await kv.del(AVATAR_PREFIX + String(me.staff_username).toLowerCase()).catch(() => {});
  const { error } = await sb().from("readers").update({ photo: null }).eq("id", me.id);
  return error ? c.json({ error: "failed" }, 500) : c.json({ ok: true });
});

// ─── Holds from the catalogue ────────────────────────────────

readerRoutes.post(`${P}/holds`, async (c) => {
  const me = await readerOf(c);
  if (!me) return signedOut(c);
  const recordId = cleanRecordId((await c.req.json().catch(() => ({}))).recordId);
  if (!recordId || !/^[A-Za-z0-9._:-]{1,120}$/.test(recordId)) return c.json({ error: "record" }, 400);
  try {
    const { data: patrons } = await sb().from("patrons").select("id, library, blocked").eq("reader_id", me.id);
    if (!patrons?.length) return c.json({ error: "no-card" }, 409);
    const patron = patrons.find((p: any) => !p.blocked);
    if (!patron) return c.json({ error: "blocked" }, 409);
    const { data: rec } = await sb().from("records").select("id, title").eq("id", recordId).is("deleted_at", null).maybeSingle();
    if (!rec) return c.json({ error: "record" }, 404);
    const { data: dup } = await sb().from("holds").select("id").eq("record_id", recordId).eq("patron_id", patron.id).in("status", ["waiting", "ready"]).maybeSingle();
    if (dup) return c.json({ error: "already" }, 409);
    const { data, error } = await sb().from("holds").insert({ library: patron.library, record_id: recordId, record_title: rec.title, patron_id: patron.id, placed_by: "reader" }).select().single();
    if (error) throw error;
    return c.json({ hold: data }, 201);
  } catch (e: any) {
    console.error("[readers] hold:", e?.message || e);
    return c.json({ error: "failed" }, 500);
  }
});

readerRoutes.delete(`${P}/holds/:id`, async (c) => {
  const me = await readerOf(c);
  if (!me) return signedOut(c);
  const { data: patrons } = await sb().from("patrons").select("id").eq("reader_id", me.id);
  const ids = (patrons || []).map((p: any) => p.id);
  if (!ids.length) return c.json({ error: "no-card" }, 409);
  const { data, error } = await sb().from("holds").update({ status: "cancelled" }).eq("id", Number(c.req.param("id"))).in("patron_id", ids).in("status", ["waiting", "ready"]).select("id").maybeSingle();
  if (error) return c.json({ error: "failed" }, 500);
  return data ? c.json({ cancelled: true }) : c.json({ error: "record" }, 404);
});

export default readerRoutes;
