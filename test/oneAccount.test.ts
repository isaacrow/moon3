// One Moon account for the catalogue and Moon Studio: the server's joining rules, the shared session in the
// browser (both pages of mooon.site read the same storage), the way back after signing in, and the catalogue
// header (photo or initials, the ID, the menu).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { readerPlan, joinWhileSignedIn, cleanPhoto, readStaffPart, readerNameFor } from '../supabase/functions/server/oneAccount';
import {
  oneSignIn, oneSignUp, signOutEverywhere, keptStaff, keptReader, safeReturn, accountScreen, isCataloguePath, initials, accountId,
  isStaffRole, STAFF_KEY, READER_KEY,
} from '../src/app/utils/oneAccount';
import { AccountMenu, idText } from '../src/opac/AccountMenu';

// ─── A browser's storage and the server, for the session tests ──────────
const mem = new Map<string, string>();
(globalThis as any).localStorage = {
  getItem: (k: string) => (mem.has(k) ? mem.get(k)! : null),
  setItem: (k: string, v: string) => { mem.set(k, String(v)); },
  removeItem: (k: string) => { mem.delete(k); },
  clear: () => mem.clear(),
};
type Call = { url: string; headers: Record<string, string>; body: any };
let calls: Call[] = [];
let answer: (url: string, body: any) => { status: number; json: any } = () => ({ status: 404, json: {} });
(globalThis as any).fetch = async (url: string, init: any = {}) => {
  const body = init.body ? JSON.parse(init.body) : undefined;
  calls.push({ url: String(url), headers: init.headers || {}, body });
  const a = answer(String(url), body);
  return { ok: a.status < 400, status: a.status, json: async () => a.json } as any;
};
const reset = () => { mem.clear(); calls = []; };
const staffUser = { username: 'sahmed', email: 'sarah@library.iq', institution: 'Library', role: 'cataloger' };
const T1 = 'a'.repeat(64), T2 = 'b'.repeat(64);

// ─── Server rules ────────────────────────────────────────────

test('a staff sign-in uses the joined catalogue account, joins one with the same email and password, or makes one', () => {
  const staff = { username: 'sahmed', email: 'sarah@library.iq' };
  assert.deepEqual(readerPlan(staff, { id: 'r1', email: 'x@y.z', staff_username: 'sahmed' }, null, false), { kind: 'use', readerId: 'r1' });
  assert.deepEqual(readerPlan(staff, null, { id: 'r2', email: 'sarah@library.iq', staff_username: null }, true), { kind: 'join', readerId: 'r2' });
  assert.deepEqual(readerPlan(staff, null, null, false), { kind: 'create' });
});

test('an email alone never joins someone else’s catalogue account (loans and history stay private)', () => {
  const staff = { username: 'sahmed', email: 'sarah@library.iq' };
  assert.deepEqual(readerPlan(staff, null, { id: 'r2', email: 'sarah@library.iq', staff_username: null }, false), { kind: 'separate', reason: 'password' });
  assert.deepEqual(readerPlan(staff, null, { id: 'r3', email: 'sarah@library.iq', staff_username: 'someone' }, true), { kind: 'separate', reason: 'other-staff' });
});

test('signed in to both at once with the same email joins them; anything else does not', () => {
  const reader = { id: 'r1', email: 'Sarah@Library.iq', staff_username: null };
  assert.equal(joinWhileSignedIn(reader, { username: 'sahmed', email: 'sarah@library.iq' }, false), true);
  assert.equal(joinWhileSignedIn(reader, { username: 'sahmed', email: 'other@library.iq' }, false), false);
  assert.equal(joinWhileSignedIn(reader, { username: 'sahmed', email: 'sarah@library.iq' }, true), false, 'the staff account already has one');
  assert.equal(joinWhileSignedIn({ ...reader, staff_username: 'x' }, { username: 'sahmed', email: 'sarah@library.iq' }, false), false);
  assert.equal(joinWhileSignedIn(reader, null, false), false);
});

test('sign-up parts, names and photos are checked', () => {
  assert.equal(readStaffPart(undefined), null);
  assert.deepEqual(readStaffPart({ username: ' s ', institution: ' L ', inviteCode: '' }), { username: 's', institution: 'L', inviteCode: '' });
  assert.equal(readerNameFor({ username: 'sahmed', email: 'a@b.c' }), 'sahmed');
  assert.equal(cleanPhoto('data:image/jpeg;base64,AAAA'), 'data:image/jpeg;base64,AAAA');
  assert.equal(cleanPhoto('data:image/svg+xml;base64,AAAA'), null, 'no SVG (it can carry script)');
  assert.equal(cleanPhoto('javascript:alert(1)'), null);
  assert.equal(cleanPhoto('data:image/png;base64,' + 'A'.repeat(100_001)), null);
});

// ─── The shared session ──────────────────────────────────────

test('one sign-in keeps both sessions, so the catalogue and Moon Studio are both signed in', async () => {
  reset();
  answer = () => ({ status: 200, json: { success: true, staff: { token: T1, user: staffUser }, reader: { token: T2 }, separate: null, staffStatus: null } });
  const r = await oneSignIn('sarah@library.iq', 'a long password');
  assert.equal(r.ok, true);
  assert.ok(calls[0].url.endsWith('/api/one/login'));
  assert.deepEqual(calls[0].body, { identifier: 'sarah@library.iq', password: 'a long password' });
  assert.equal(keptReader(), T2, 'the catalogue reads moon-reader-session');
  assert.deepEqual(keptStaff(), { username: 'sahmed', role: 'cataloger', email: 'sarah@library.iq' }, 'Moon Studio reads moon_auth');
  assert.equal(JSON.parse(mem.get(STAFF_KEY)!).sessionToken, T1);
});

test('a reader account signs in to the catalogue only: no Moon Studio session, no editing', async () => {
  reset();
  answer = () => ({ status: 200, json: { success: true, staff: null, reader: { token: T2 }, separate: null, staffStatus: null } });
  const r = await oneSignIn('reader@example.com', 'a long password');
  assert.equal(r.ok, true);
  assert.equal(r.staffUser, null);
  assert.equal(keptReader(), T2);
  assert.equal(keptStaff(), null);
  assert.equal(mem.has(STAFF_KEY), false);
});

test('the sign-in screen can hold the Moon Studio session until its ID card is shown', async () => {
  reset();
  answer = () => ({ status: 200, json: { success: true, staff: { token: T1, user: staffUser }, reader: { token: T2 } } });
  const r = await oneSignIn('sahmed', 'a long password', { holdStaff: true });
  assert.equal(keptStaff(), null);
  assert.equal(keptReader(), T2);
  r.keepStaff!();
  assert.equal(keptStaff()?.username, 'sahmed');
});

test('a wrong password keeps nothing and says why', async () => {
  reset();
  answer = () => ({ status: 401, json: { success: false, error: 'wrong' } });
  const r = await oneSignIn('reader@example.com', 'nope');
  assert.deepEqual([r.ok, r.error], [false, 'wrong']);
  assert.equal(mem.size, 0);
});

test('sign-up sends the Moon Studio part only for library staff', async () => {
  reset();
  answer = () => ({ status: 201, json: { success: true, staff: null, reader: { token: T2 } } });
  await oneSignUp({ name: 'سارة', email: 'r@example.com', password: '12345678', keepHistory: false });
  assert.equal(calls[0].body.staff, undefined);
  assert.equal(calls[0].body.keepHistory, false);
  await oneSignUp({ name: 'Sarah', email: 's@example.com', password: '12345678', keepHistory: true, staff: { username: 'sahmed', institution: 'Library' } });
  assert.deepEqual(calls[1].body.staff, { username: 'sahmed', institution: 'Library', inviteCode: '' });
});

test('signing out on either page ends both sessions, on the server and here', async () => {
  reset();
  mem.set(STAFF_KEY, JSON.stringify({ username: 'sahmed', role: 'cataloger', sessionToken: T1 }));
  mem.set(READER_KEY, T2);
  answer = () => ({ status: 200, json: { ok: true } });
  await signOutEverywhere();
  assert.equal(mem.size, 0);
  const staffOut = calls.find((c) => c.url.endsWith('/api/accounts/logout'))!;
  const readerOut = calls.find((c) => c.url.endsWith('/reader/logout'))!;
  assert.equal(staffOut.headers['X-Moon-Session'], T1);
  assert.equal(readerOut.headers['X-Moon-Reader'], T2);
  assert.equal(readerOut.headers['X-Moon-Session'], undefined, 'the staff token does not go to the reader routes');
});

// ─── The way to the sign-in screen and back ──────────────────

test('only a page of this site is a place to come back to', () => {
  const o = 'https://mooon.site';
  assert.equal(safeReturn('/opac.html?q=ابن#w', o), '/opac.html?q=%D8%A7%D8%A8%D9%86#w');
  assert.equal(safeReturn('https://mooon.site/dashboard/', o), '/dashboard/');
  assert.equal(safeReturn('https://evil.example/x', o), null);
  assert.equal(safeReturn('//evil.example/x', o), null);
  assert.equal(safeReturn('javascript:alert(1)', o), null);
  assert.equal(safeReturn(null, o), null);
  assert.equal(accountScreen('signin', '/opac.html?w=1'), '/moon/?account=signin&return=%2Fopac.html%3Fw%3D1');
  assert.ok(accountScreen('signup').includes('signup=1'), 'opens on the sign-up tab');
  assert.equal(isCataloguePath('/opac.html?x'), true);
  assert.equal(isCataloguePath('/dashboard/'), false);
});

// ─── The catalogue header ────────────────────────────────────

test('initials in the circle, Arabic or Latin, and the ID: library card first, else the username', () => {
  assert.equal(initials('سارة أحمد'), 'سأ');
  assert.equal(initials('عبد الله'), 'عل');
  assert.equal(initials('ali.hassan'), 'AH');
  assert.equal(initials(''), '؟');
  assert.deepEqual(accountId([{ card: ' 10442 ' }], 'sahmed'), { kind: 'card', value: '10442' });
  assert.deepEqual(accountId([], 'sahmed'), { kind: 'username', value: 'sahmed' });
  assert.equal(accountId([], null), null);
  assert.equal(idText({ kind: 'card', value: '10442' }), 'بطاقة 10442');
  assert.equal(isStaffRole('reviewer'), true);
  assert.equal(isStaffRole(undefined), false);
});

const me = (over: any = {}) => ({
  reader: { email: 'r@example.com', name: 'سارة أحمد', keepHistory: true, since: '2026-11-01', staffUsername: null, photo: null, ...over.reader },
  libraries: over.libraries || [], saved: [], history: [], loans: [], holds: [],
});
const header = (m: any) => renderToStaticMarkup(createElement(AccountMenu, { me: m, onAccount() {}, onLoans() {}, onSaved() {} }));

test('the header shows the initials and the card number, and a menu button', () => {
  reset();
  const html = header(me({ libraries: [{ library: 'Main', card: '10442' }] }));
  assert.match(html, /acct-initials[^>]*>سأ</);
  assert.match(html, /aria-label="حسابك: سارة أحمد، بطاقة 10442"/);
  assert.match(html, /acct-id-word">بطاقة <\/span>10442</, 'on a phone the word hides and the number stays');
  assert.match(html, /aria-haspopup="menu"/);
  assert.match(html, /aria-expanded="false"/);
});

test('the header shows the photo when there is one, and the username for staff without a card', () => {
  reset();
  mem.set(STAFF_KEY, JSON.stringify({ username: 'sahmed', role: 'cataloger', sessionToken: T1 }));
  const html = header(me({ reader: { photo: 'data:image/jpeg;base64,AAAA', staffUsername: 'sahmed' } }));
  assert.match(html, /<img[^>]*class="acct-avatar"[^>]*src="data:image\/jpeg;base64,AAAA"/);
  assert.match(html, />sahmed</);
});
