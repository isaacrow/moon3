/**
 * The PDF library (pdf-library/) as a part of Moon: a project of its own, beside the manuscripts. The books stay on their
 * owner's computer; Moon reaches them through a small door there (pdf-library/door.py) that searches and shows pages,
 * and can do nothing else. The library's own screen opens whole inside Moon (AppStage.tsx).
 */
import { useEffect, useState } from 'react';

export const LIBRARY_URL = 'http://localhost:8087';
/** The library's own page, which Moon shows as it is. */
export const LIBRARY_PAGE = 'http://localhost:8086';
export const DOOR_VERSION = 1;
const KEY = 'moon_library_here';

export interface LibraryKind { id: string; ar: string; en: string; count: number }
export interface LibraryHello { version: number; running: boolean; books: number; read: number; scanning: boolean; categories: LibraryKind[] }
/** Where a passage stands: a book, its page and the lines on it. */
export interface Passage { file: string; title: string; page: number; start: number | null; end: number | null; category: string; boxes: number[][]; text: string; exact?: boolean }
export interface LibraryPageView { file: string; title: string; category: string; page: number; image: string; text: string; marked: string; lines: { n: number; text: string }[] }
export class LibraryAway extends Error {}

async function call(path: string, body?: unknown, signal?: AbortSignal): Promise<Response> {
  let r: Response;
  try {
    // Sent as plain text, which the door takes as JSON.
    r = await fetch(`${LIBRARY_URL}/moon/${path}`, { cache: 'no-store', signal, ...(body === undefined ? {} : { method: 'POST', body: JSON.stringify(body) }) });
  } catch (e) {
    if ((e as Error)?.name === 'AbortError') throw e;
    throw new LibraryAway('away');
  }
  if (r.ok) return r;
  const d = await r.json().catch(() => null);
  throw r.status === 503 ? new LibraryAway('away') : new Error(d?.error || `HTTP ${r.status}`);
}

export const library = {
  hello: async (signal?: AbortSignal): Promise<LibraryHello> => (await call('hello', undefined, signal)).json(),
  find: async (q: string, signal?: AbortSignal): Promise<Passage[]> => (await (await call('find', { q }, signal)).json()).hits,
  page: async (p: { file: string; page: number; boxes?: number[][]; start?: number | null; end?: number | null }, signal?: AbortSignal): Promise<LibraryPageView> => (await call('page', p, signal)).json(),
};

// ---- is it here? asked once for every screen; browsers ask the person's permission the first time
export type LibraryState = 'ask' | 'looking' | 'here' | 'asleep' | 'old' | 'away';
let state: LibraryState = 'ask';
let hello: LibraryHello | null = null;
let looking: Promise<LibraryState> | null = null;
const listeners = new Set<() => void>();
const known = () => { try { return localStorage.getItem(KEY) === '1'; } catch { return false; } };

/** What a door's greeting means: open, open with the library behind it not started, or older than Moon. */
export const stateOf = (h: LibraryHello | null): LibraryState => (!h ? 'away' : !(h.version >= DOOR_VERSION) ? 'old' : h.running ? 'here' : 'asleep');

export function findLibrary(wait = 20000): Promise<LibraryState> {
  if (looking) return looking;
  const tell = (s: LibraryState) => { state = s; listeners.forEach((f) => f()); };
  tell('looking');
  looking = (async () => {
    const stop = new AbortController();
    const t = setTimeout(() => stop.abort(), wait);
    try { hello = await library.hello(stop.signal); } catch { hello = null; } finally { clearTimeout(t); }
    const s = stateOf(hello);
    try { if (s === 'here') localStorage.setItem(KEY, '1'); } catch { /* private window */ }
    looking = null;
    tell(s);
    return s;
  })();
  return looking;
}

/** The library for a screen. It is looked for by itself only on a computer where it has been found before. */
export function useLibrary() {
  const [, tick] = useState(0);
  useEffect(() => {
    const f = () => tick((n) => n + 1);
    listeners.add(f);
    if (state === 'ask' && known()) findLibrary();
    return () => { listeners.delete(f); };
  }, []);
  return { state, hello, here: state === 'here', look: () => findLibrary() };
}
