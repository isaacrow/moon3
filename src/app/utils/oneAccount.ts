/**
 * One Moon account for the catalogue (opac.html) and Moon Studio (/moon/, /dashboard/ ...), in the browser.
 *
 * Both pages are on mooon.site, so they share this browser's storage: one sign-in keeps
 *   - the Moon Studio session in "moon_auth" (AuthContext.tsx reads it; only Moon Studio accounts get one), and
 *   - the catalogue session in "moon-reader-session" (src/opac/readerAccount.ts reads it; everyone gets one).
 * Signing out on either page ends both. The server side is supabase/functions/server/oneAccountRoutes.tsx.
 * Sign in and sign up happen on one screen, Moon Studio's (LoginPage.tsx), reached from both pages with
 * ?account=signin|signup&return=<the page to go back to>.
 */
import { MOON_API, moonHeaders } from './moonApi';

export const STAFF_KEY = 'moon_auth';
export const READER_KEY = 'moon-reader-session';
/** Sent on this page when the account changes here; other tabs hear the "storage" event. */
export const ACCOUNT_EVENT = 'moon-account-changed';

export interface StaffUser { username: string; email: string; institution: string; role: string; status?: string; registeredAt?: string }

export interface OneResult {
  ok: boolean;
  /** Signed in to Moon Studio too (a staff account). */
  staffUser?: StaffUser | null;
  /** Signed in to the catalogue. */
  reader?: boolean;
  /** "password": a catalogue account with this email has another password and was not joined. */
  separate?: string | null;
  /** The Moon Studio account cannot be used yet ("pending") or was declined ("rejected"). */
  staffStatus?: string | null;
  /** An error code: wrong, taken, email, name, password, locked, staff, pending, rejected, network, failed. */
  error?: string;
  message?: string;
  /** With holdStaff: keeps the Moon Studio session when called (after the ID card on the sign-in screen). */
  keepStaff?: () => void;
}

const store = (): Storage | null => { try { return globalThis.localStorage ?? null; } catch { return null; } };
const write = (key: string, value: string | null) => {
  const s = store();
  if (!s) return;
  try { if (value) s.setItem(key, value); else s.removeItem(key); } catch { /* private window */ }
};

/** Tells this page that the account changed (the other pages of mooon.site hear it through storage). */
export function announce(): void {
  try { globalThis.dispatchEvent?.(new Event(ACCOUNT_EVENT)); } catch { /* not in a browser */ }
}

/** Keeps a Moon Studio session the way AuthContext.tsx reads it. */
export function keepStaff(user: StaffUser, token: string): void {
  write(STAFF_KEY, JSON.stringify({
    username: user.username, email: user.email, institution: user.institution, role: user.role,
    accessToken: token, sessionToken: token,
  }));
}
export function keepReader(token: string | null): void { write(READER_KEY, token); }

/** The Moon Studio account kept in this browser (username and role), or null. */
export function keptStaff(): { username: string; role: string; email?: string } | null {
  try {
    const raw = store()?.getItem(STAFF_KEY);
    const v = raw ? JSON.parse(raw) : null;
    return v?.username && typeof v.sessionToken === 'string' ? { username: v.username, role: v.role, email: v.email } : null;
  } catch { return null; }
}
export const keptReader = (): string | null => { try { return store()?.getItem(READER_KEY) ?? null; } catch { return null; } };

async function post(path: string, body: unknown): Promise<{ ok: boolean; status: number; data: any }> {
  try {
    const res = await fetch(`${MOON_API}${path}`, { method: 'POST', headers: moonHeaders({ 'Content-Type': 'application/json' }), body: JSON.stringify(body) });
    return { ok: res.ok, status: res.status, data: await res.json().catch(() => ({})) };
  } catch {
    return { ok: false, status: 0, data: { error: 'network' } };
  }
}

function keep(data: any, holdStaff = false): OneResult {
  const staff = data?.staff?.token && data.staff.user ? () => { keepStaff(data.staff.user, data.staff.token); announce(); } : null;
  if (data?.reader?.token) keepReader(data.reader.token);
  if (staff && !holdStaff) staff();
  else announce();
  return {
    ok: true, staffUser: data?.staff?.user || null, reader: !!data?.reader?.token, separate: data?.separate || null,
    staffStatus: data?.staffStatus || null, ...(staff && holdStaff ? { keepStaff: staff } : {}),
  };
}

/** Signs in with an email (or a Moon Studio username) and the password: one sign-in for both pages. */
export async function oneSignIn(identifier: string, password: string, opts: { holdStaff?: boolean } = {}): Promise<OneResult> {
  const r = await post('/api/one/login', { identifier: identifier.trim(), password });
  if (!r.ok || !r.data?.success) return { ok: false, error: r.data?.error || 'failed', message: r.data?.message };
  return keep(r.data, !!opts.holdStaff);
}

export interface OneSignUp {
  name: string; email: string; password: string; keepHistory: boolean;
  /** Only for library staff who catalogue in Moon Studio. */
  staff?: { username: string; institution: string; inviteCode?: string } | null;
}
export async function oneSignUp(d: OneSignUp): Promise<OneResult> {
  const r = await post('/api/one/register', {
    name: d.name.trim(), email: d.email.trim(), password: d.password, keepHistory: d.keepHistory,
    ...(d.staff ? { staff: { username: d.staff.username.trim(), institution: d.staff.institution.trim(), inviteCode: (d.staff.inviteCode || '').trim() } } : {}),
  });
  if (!r.ok || !r.data?.success) return { ok: false, error: r.data?.error || 'failed', message: r.data?.message };
  return keep(r.data);
}

/** Signs out of both: ends the two sessions on the server and forgets them here. */
export async function signOutEverywhere(): Promise<void> {
  const staff = (() => { try { return JSON.parse(store()?.getItem(STAFF_KEY) || 'null')?.sessionToken || null; } catch { return null; } })();
  const reader = keptReader();
  write(STAFF_KEY, null);
  write(READER_KEY, null);
  announce();
  const base = moonHeaders({ 'Content-Type': 'application/json' });
  delete base['X-Moon-Session'];
  await Promise.all([
    staff ? fetch(`${MOON_API}/api/accounts/logout`, { method: 'POST', headers: { ...base, 'X-Moon-Session': staff }, body: '{}' }).catch(() => {}) : null,
    reader ? fetch(`${MOON_API}/reader/logout`, { method: 'POST', headers: { ...base, 'X-Moon-Reader': reader }, body: '{}' }).catch(() => {}) : null,
  ]);
}

/** Calls `fn` whenever the account changes, on this page or another page of mooon.site. Returns the way to stop. */
export function onAccountChange(fn: () => void): () => void {
  const onStorage = (e: StorageEvent) => { if (e.key === null || e.key === STAFF_KEY || e.key === READER_KEY) fn(); };
  globalThis.addEventListener?.(ACCOUNT_EVENT, fn);
  globalThis.addEventListener?.('storage', onStorage as EventListener);
  return () => {
    globalThis.removeEventListener?.(ACCOUNT_EVENT, fn);
    globalThis.removeEventListener?.('storage', onStorage as EventListener);
  };
}

// ─── Where to go: the one sign-in screen, and back ───────────

export const CATALOGUE_PATH = '/opac.html';
export const STUDIO_PATH = '/dashboard/';

/**
 * The page to go back to after signing in, if it is safe: a path on this site (never another site, never a
 * script address). Null otherwise.
 */
export function safeReturn(raw: string | null | undefined, origin: string): string | null {
  if (!raw || raw.length > 2000) return null;
  try {
    const u = new URL(raw, origin);
    if (u.origin !== origin || !/^https?:$/.test(u.protocol)) return null;
    return u.pathname + u.search + u.hash;
  } catch { return null; }
}

/** The address of the one sign-in screen, opened on sign in or sign up, coming back to `returnTo`. */
export function accountScreen(mode: 'signin' | 'signup', returnTo?: string): string {
  const q = new URLSearchParams({ account: mode });
  if (mode === 'signup') q.set('signup', '1');
  if (returnTo) q.set('return', returnTo);
  return `/moon/?${q.toString()}`;
}

/** Whether a page address is the public catalogue (so a reader goes back there, not into Moon Studio). */
export const isCataloguePath = (path: string | null | undefined) => !!path && /^\/opac\.html(?:[?#]|$)/.test(path);

// ─── What the catalogue header shows ─────────────────────────

/** Up to two letters for the circle when there is no photo (Arabic or Latin names alike). */
export function initials(name: string | null | undefined): string {
  const words = String(name || '').replace(/[@._-]+/g, ' ').trim().split(/\s+/).filter(Boolean);
  if (!words.length) return '؟';
  const first = (w: string) => Array.from(w.replace(/^(?:ال)(?=\S{2})/, ''))[0] || '';
  return (words.length === 1 ? first(words[0]) : first(words[0]) + first(words[words.length - 1])).toUpperCase();
}

/**
 * The account's ID in the header: the library card (borrower) number when the library has linked a card,
 * else the Moon Studio username; null for a reader with neither.
 */
export function accountId(cards: Array<{ card: string }> | undefined, staffUsername: string | null | undefined):
  { kind: 'card' | 'username'; value: string } | null {
  const card = (cards || []).map((c) => String(c.card || '').trim()).find(Boolean);
  if (card) return { kind: 'card', value: card };
  if (staffUsername && staffUsername.trim()) return { kind: 'username', value: staffUsername.trim() };
  return null;
}

/** Moon Studio roles that may work in the editor (any staff account; the role decides what it may do there). */
export const isStaffRole = (role: string | null | undefined) => !!role && ['admin', 'tester', 'cataloger', 'reviewer', 'manuscripts'].includes(role);

/** An error code from the server, in the visitor's language. */
export function accountError(code: string | undefined, ar: boolean, message?: string): string {
  const t = (a: string, e: string) => (ar ? a : e);
  switch (code) {
    case 'email': return t('اكتب بريدًا إلكترونيًا صحيحًا.', 'Type a valid email address.');
    case 'name': return t('اكتب اسمك.', 'Type your name.');
    case 'password': return t('كلمة المرور ٨ أحرف على الأقل.', 'The password needs at least 8 characters.');
    case 'taken': return t('يوجد حساب بهذا البريد. سجّل الدخول.', 'There is already an account with this email. Sign in instead.');
    case 'wrong': return t('البريد أو كلمة المرور غير صحيحة.', 'The email or the password is wrong.');
    case 'locked': return t('محاولات خاطئة كثيرة. حاول بعد قليل.', message || 'Too many tries. Try again later.');
    case 'pending': return t('حساب Moon Studio ينتظر الموافقة.', 'Your Moon Studio account is waiting for approval.');
    case 'rejected': return t('رُفض طلب حساب Moon Studio.', 'Your Moon Studio account request was declined.');
    case 'staff': return message || t('تعذّر إنشاء حساب Moon Studio.', 'Could not make the Moon Studio account.');
    case 'network': return t('تعذّر الاتصال. حاول مرة أخرى.', 'Could not connect. Try again.');
    default: return t('حدث خطأ. حاول مرة أخرى.', 'Something went wrong. Try again.');
  }
}
