/**
 * One Moon account for the catalogue and Moon Studio (the rules are in oneAccount.tsx):
 *
 *   POST /api/one/login    {identifier, password}
 *        identifier: an email, or a Moon Studio username. Answers
 *        { success, staff: {token, user} | null, reader: {token} | null, separate, staffStatus }
 *        staff    a Moon Studio session (only for Moon Studio accounts; their role decides what Moon Studio allows)
 *        reader   a catalogue session (saved books, loans, holds, history), for everyone who signed in
 *        separate "password" when a catalogue account with this email has another password (not joined)
 *        staffStatus "pending" | "rejected" when the Moon Studio account cannot be used
 *   POST /api/one/register {name, email, password, keepHistory, staff?: {username, institution, inviteCode}}
 *        makes the catalogue account, and the Moon Studio account too when `staff` is sent. Same answer as login.
 *
 * Errors answer { success: false, error, message? } with the reader codes (readerAccount.ts words them).
 * The old routes (/api/accounts/login, /reader/login, ...) still work for pages loaded before this change.
 */
import { Hono } from "npm:hono@4.13.28";
import { getClient } from "./db.tsx";
import * as kv from "./kv_store.tsx";
import { hashPassword, verifyPassword, tryKeys, clientAddress, lockMessage } from "./signInSafety.tsx";
import { cleanEmail, readRegistration, PASSWORD_MAX } from "./readers.tsx";
import {
  checkStaff, createSession, countWrongTry, getAccount, getSession, lockedMs as staffLockedMs, registerStaff, staffEmailTaken,
  touchLastSeen, SUPER_ADMIN_EMAIL, SUPER_ADMIN_USERNAME,
} from "./accountRoutes.tsx";
import { countWrong as readerCountWrong, deleteUnused, lockedMs as readerLockedMs, signupWait, startSession } from "./readerRoutes.tsx";
import { joinWhileSignedIn, readerNameFor, readerPlan, readStaffPart, type ReaderRow } from "./oneAccount.tsx";

const oneAccountRoutes = new Hono();
const sb = (): any => getClient();
const READER_COLS = "id, email, staff_username, password_hash, salt, kdf, iterations";
const hashOf = (r: any) => ({ passwordHash: r.password_hash, salt: r.salt, kdf: r.kdf, iterations: r.iterations });
const hashCols = (h: { passwordHash: string; salt: string; kdf?: string; iterations?: number }) =>
  ({ password_hash: h.passwordHash, salt: h.salt, kdf: h.kdf, iterations: h.iterations });
const STAFF_SCOPES = ["pair", "account", "address"] as const;

async function readerByEmail(email: string): Promise<any | null> {
  const { data } = await sb().from("readers").select(READER_COLS).eq("email", email.trim().toLowerCase()).maybeSingle();
  return data || null;
}
async function readerOfStaff(username: string): Promise<any | null> {
  const { data } = await sb().from("readers").select(READER_COLS).eq("staff_username", username.toLowerCase()).maybeSingle();
  return data || null;
}

/** The catalogue account that goes with a Moon Studio sign-in: joined, joined now, made now, or none (kept apart). */
async function readerForStaff(staff: { username: string; email: string; account?: any }, password: string): Promise<{ readerId: string | null; separate: string | null }> {
  const joined = await readerOfStaff(staff.username);
  const sameEmail = joined ? null : await readerByEmail(staff.email);
  const fits = !!sameEmail && !sameEmail.staff_username && (await verifyPassword(password, hashOf(sameEmail))).ok;
  const plan = readerPlan({ username: staff.username, email: staff.email }, joined as ReaderRow | null, sameEmail as ReaderRow | null, fits);
  // One password: once joined, the catalogue account takes the Moon Studio password (copied, not worked out again).
  const staffHash = staff.account ? hashCols(staff.account) : null;
  if (plan.kind === "use") {
    if (staffHash && joined.password_hash !== staffHash.password_hash) await sb().from("readers").update(staffHash).eq("id", joined.id);
    return { readerId: joined.id, separate: null };
  }
  if (plan.kind === "join") {
    const { error } = await sb().from("readers").update({ staff_username: staff.username.toLowerCase(), ...(staffHash || {}) }).eq("id", plan.readerId).is("staff_username", null);
    return error ? { readerId: null, separate: "failed" } : { readerId: plan.readerId, separate: null };
  }
  if (plan.kind === "create") {
    const email = cleanEmail(staff.email);
    if (!email) return { readerId: null, separate: null };
    const { data, error } = await sb().from("readers").insert({
      email, name: readerNameFor(staff), staff_username: staff.username.toLowerCase(),
      // Made for them, not chosen by them: reading history starts off; they can turn it on in the catalogue.
      keep_history: false,
      ...(staffHash || hashCols(await hashPassword(password))),
    }).select("id").single();
    if (error) { console.error("[one-account] make reader:", error.message); return { readerId: null, separate: null }; }
    return { readerId: data.id, separate: null };
  }
  return { readerId: null, separate: plan.reason };
}

oneAccountRoutes.post("/api/one/login", async (c) => {
  const body = await c.req.json().catch(() => ({}));
  const id = String(body.identifier || "").trim().toLowerCase();
  const password = typeof body.password === "string" ? body.password.slice(0, PASSWORD_MAX) : "";
  if (!id || !password) return c.json({ success: false, error: "wrong" }, 400);
  const address = clientAddress(c.req.header("x-forwarded-for"));
  const email = cleanEmail(id);
  try {
    await deleteUnused();
    const staffKeys = await tryKeys(id === SUPER_ADMIN_EMAIL ? SUPER_ADMIN_USERNAME : id, address);
    const readerKeys = email ? await tryKeys(`reader:${email}`, address) : null;
    const staffLock = await staffLockedMs(staffKeys, [...STAFF_SCOPES]);
    const readerLock = readerKeys ? await readerLockedMs(readerKeys) : 0;

    // Moon Studio first: it decides the staff session and which catalogue account goes with it.
    const staff = staffLock ? null : await checkStaff(id, password);
    if (staff?.kind === "ok") {
      await kv.del(staffKeys.pair).catch(() => {});
      const token = await createSession(staff.username, staff.role);
      await touchLastSeen(staff.username, true).catch(() => {});
      const { readerId, separate } = await readerForStaff(staff, password);
      return c.json({
        success: true, staff: { token, user: staff.user },
        reader: readerId ? { token: await startSession(readerId) } : null, separate, staffStatus: null,
      });
    }

    // Then the catalogue account with this email.
    const r = email && !readerLock ? await readerByEmail(email) : null;
    const check = r ? await verifyPassword(password, hashOf(r)) : { ok: false, upgrade: false };
    if (r && check.ok) {
      if (check.upgrade) await sb().from("readers").update(hashCols(await hashPassword(password))).eq("id", r.id);
      // Signed in to Moon Studio in this browser with the same email: join the two now.
      const s = await getSession(c);
      if (s) {
        const staffEmail = s.role === "admin" ? SUPER_ADMIN_EMAIL : (await getAccount(s.username))?.email || "";
        const already = !!(await readerOfStaff(s.username));
        if (joinWhileSignedIn(r, { username: s.username, email: staffEmail }, already)) {
          await sb().from("readers").update({ staff_username: s.username.toLowerCase() }).eq("id", r.id).is("staff_username", null);
        }
      }
      const status = staff && (staff.kind === "pending" || staff.kind === "rejected") ? staff.kind : null;
      return c.json({ success: true, staff: null, reader: { token: await startSession(r.id) }, separate: null, staffStatus: status });
    }

    // Wrong: count it where an account exists (or, for an unknown name, once, so names cannot be tried fast).
    if (staff?.kind === "wrong") await countWrongTry(staffKeys, [...STAFF_SCOPES]);
    if (r) await readerCountWrong(readerKeys!);
    if (!r && (!staff || staff.kind === "none")) {
      if (readerKeys && !readerLock) await readerCountWrong(readerKeys);
      else if (!staffLock) await countWrongTry(staffKeys, [...STAFF_SCOPES]);
    }
    const lock = Math.max(staffLock, readerLock);
    if (lock) {
      c.header("Retry-After", String(Math.ceil(lock / 1000)));
      return c.json({ success: false, error: "locked", message: lockMessage(lock) }, 429);
    }
    if (staff && (staff.kind === "pending" || staff.kind === "rejected")) return c.json({ success: false, error: staff.kind }, 403);
    return c.json({ success: false, error: "wrong" }, 401);
  } catch (e: any) {
    console.error("[one-account] login:", e?.message || e);
    return c.json({ success: false, error: "failed" }, 500);
  }
});

oneAccountRoutes.post("/api/one/register", async (c) => {
  const body = await c.req.json().catch(() => ({}));
  const read = readRegistration(body);
  if ("error" in read) return c.json({ success: false, error: read.error }, 400);
  const { reg } = read;
  const staffPart = readStaffPart(body.staff);
  try {
    const wait = await signupWait(c);
    if (wait) {
      c.header("Retry-After", String(Math.ceil(wait / 1000)));
      return c.json({ success: false, error: "locked", message: lockMessage(wait) }, 429);
    }
    await deleteUnused();
    // One account per email, on both sides: whoever has one signs in instead (and is joined then).
    if (await readerByEmail(reg.email) || await staffEmailTaken(reg.email)) return c.json({ success: false, error: "taken" }, 409);

    let staff: { token: string; user: unknown } | null = null;
    let account: any = null;
    if (staffPart) {
      const made = await registerStaff(c, { ...staffPart, email: reg.email, password: reg.password });
      if (made.status !== 200 || !made.account) {
        for (const [k, v] of Object.entries(made.headers || {})) c.header(k, v);
        return c.json({ success: false, error: "staff", message: made.body.message }, made.status as any);
      }
      staff = { token: String(made.body.token), user: made.body.user };
      account = made.account;
    }
    const { data, error } = await sb().from("readers").insert({
      email: reg.email, name: reg.name, keep_history: reg.keepHistory,
      staff_username: account ? account.username.toLowerCase() : null,
      ...(account ? hashCols(account) : hashCols(await hashPassword(reg.password))),
    }).select("id").single();
    if (error) {
      if (staff) return c.json({ success: true, staff, reader: null, separate: null, staffStatus: null }, 201);
      if (/duplicate|unique/i.test(error.message)) return c.json({ success: false, error: "taken" }, 409);
      throw error;
    }
    return c.json({ success: true, staff, reader: { token: await startSession(data.id) }, separate: null, staffStatus: null }, 201);
  } catch (e: any) {
    console.error("[one-account] register:", e?.message || e);
    return c.json({ success: false, error: "failed" }, 500);
  }
});

export default oneAccountRoutes;
