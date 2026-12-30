/**
 * The manuscript reader (manuscript-reader/) as a part of Moon. It runs on the reader's own computer and answers Moon at
 * the addresses under /moon/ only (manuscript-reader/reader/moon.py): Moon's screens ask it for pages, people, verses,
 * hadith, the mind map and catalogue records, so the collection itself never leaves that computer.
 */
import { useEffect, useState } from 'react';
import type { MarcRecord } from '../../services/marc/marcRecord';

export const READER_URL = 'http://localhost:8790';
/** What Moon needs the reader to be (VERSION in manuscript-reader/reader/moon.py); an older one is asked to update. */
export const READER_VERSION = 1;
const KEY = 'moon_reader_here';

export interface ReaderBook { key: string; title: string; author: string; call: string; date: string; script?: string | null }
export interface ReaderHit extends ReaderBook { n: number; text: string }
export interface ReaderLine { n: number; text: string; conf: number; fixed?: string | null; kind?: string | null; poly: [number, number][] }
export interface Tafsir { book: { ar: string; en: string }; a: number; b: number; text: string }
export interface ReaderFacts {
  people: { lines: number[]; said: string; who?: { name: string; died?: number | null; text?: string } | null }[];
  verses: { name: string; en: string; sura: number; verse: number; to: number; text: string; lines: number[]; tafsir: Tafsir[] }[];
  hadith: { text: string; book: { ar: string; en: string }; volume: number; page: number; lines: number[]; ruling: { kind: string; by: { ar: string; en: string }; text: string | null } | null }[];
}
export interface ReaderPage extends ReaderBook { size: [number, number]; lines: ReaderLine[]; facts: ReaderFacts }
export interface GuideStep { kind: string; lines: number[]; boxes: [number, number, number, number][]; ar: string; en: string; key?: string }
export interface MapItem { name: string; sub?: string; key?: string; page?: string; n?: number; share?: [string, string] }
export interface ReaderMap { key: string; title: string; sub: string; branches: { kind: string; items: MapItem[] }[] }
export interface About { unclear?: boolean; few?: boolean; topic: string; summary: string; points: { text: string; lines: number[] }[] }
export interface ReaderHello { version: number; manuscripts: number; read: number }
export interface ReaderRecord { key: string; leader: string; fields: any[]; url?: string; call?: string }
/** What the reader read, put aside for the editor. */
export interface ReaderLink { key: string; call?: string }

export const thumbUrl = (key: string) => `${READER_URL}/thumb?key=${encodeURIComponent(key)}`;
export const imageUrl = (key: string) => `${READER_URL}/image?key=${encodeURIComponent(key)}`;
export const readerPageUrl = (key: string) => `${READER_URL}/#${encodeURIComponent(key)}`;

export class ReaderAway extends Error {}

async function call(path: string, init: RequestInit = {}): Promise<Response> {
  let r: Response;
  try {
    r = await fetch(`${READER_URL}/moon/${path}`, { cache: 'no-store', ...init });
  } catch (e) {
    if ((e as Error)?.name === 'AbortError') throw e;
    throw new ReaderAway('away');
  }
  if (!r.ok) throw new Error((await r.json().catch(() => null))?.error || `HTTP ${r.status}`);
  return r;
}
const query = (o: Record<string, string>) => new URLSearchParams(o).toString();
const get = async <T,>(path: string, signal?: AbortSignal): Promise<T> => (await call(path, { signal })).json();
// Sent as plain text, which the reader takes as JSON.
const post = (path: string, body: unknown, signal?: AbortSignal) => call(path, { method: 'POST', body: typeof body === 'string' || body instanceof Blob ? body : JSON.stringify(body), signal });

export const reader = {
  hello: (signal?: AbortSignal) => get<ReaderHello>('hello', signal),
  search: (q: string, limit = 40, signal?: AbortSignal) => get<{ total: number; pages: number; read: number; books: ReaderBook[]; lines: ReaderHit[] }>(`search?${query({ q, limit: String(limit) })}`, signal),
  page: (key: string, signal?: AbortSignal) => get<ReaderPage>(`page?${query({ key })}`, signal),
  guide: async (key: string) => (await get<{ steps: GuideStep[] }>(`guide?${query({ key })}`)).steps,
  map: (key: string) => get<ReaderMap>(`map?${query({ key })}`),
  share: (kind: string, what: string, key: string) => get<{ all: number; items: ReaderBook[]; tafsir: Tafsir[] }>(`share?${query({ kind, what, key })}`),
  record: (key: string) => get<ReaderRecord>(`record?${query({ key })}`),
  match: (o: { call?: string; title?: string; url?: string }, signal?: AbortSignal) => get<{ how: 'number' | 'title'; total: number; pages: ReaderBook[] }>(`match?${query({ call: o.call || '', title: o.title || '', url: o.url || '' })}`, signal),
  ask: async (key: string, q: string, lang: string): Promise<GuideStep> => (await post('ask', { key, q, lang })).json(),
  about: async (key: string, lang: string, signal?: AbortSignal): Promise<About> => lastEvent(await (await post('about', { key, lang }, signal)).text()),
  photo: async (file: File) => ((await (await post(`photo?${query({ name: file.name })}`, file)).json()) as { id: string }).id,
  job: (id: string) => get<{ id: string; state: string; total?: number; read?: number; first?: string | null; error?: string | null }>(`job?${query({ id })}`),
};

/** The reader's long answers come as one JSON line per step; the last says the result, or what went wrong. */
export function lastEvent(text: string): About {
  const all = text.split('\n').filter(Boolean).map((l) => JSON.parse(l));
  const bad = all.find((e) => e.error);
  if (bad) throw new Error(bad.error);
  const end = all.reverse().find((e) => e.about);
  if (!end) throw new Error('No answer');
  return end.about;
}

/** The reader's catalogue record, as Moon's MARC reader takes it. */
export const toMarcRecord = (r: ReaderRecord): MarcRecord => ({ leader: r.leader.padEnd(24, ' ').slice(0, 24), fields: r.fields });

// ---- is it here? asked once for every screen; browsers ask the person's permission the first time
export type ReaderState = 'ask' | 'looking' | 'here' | 'old' | 'away';
let state: ReaderState = 'ask';
let hello: ReaderHello | null = null;
let looking: Promise<ReaderState> | null = null;
const listeners = new Set<() => void>();
const known = () => { try { return localStorage.getItem(KEY) === '1'; } catch { return false; } };
const set = (s: ReaderState) => { state = s; listeners.forEach((f) => f()); };

/** Asks whether the reader answers on this computer. `wait` leaves time for the browser's permission question. */
export async function readerAnswers(fetcher: typeof fetch = fetch, wait = 4000): Promise<ReaderHello | null> {
  const stop = new AbortController();
  const t = setTimeout(() => stop.abort(), wait);
  try {
    const r = await fetcher(`${READER_URL}/moon/hello`, { cache: 'no-store', signal: stop.signal });
    // A reader from before this part of Moon has no such address: it is here, but older.
    return r.ok ? await r.json() : { version: 0, manuscripts: 0, read: 0 };
  } catch {
    return null;
  } finally {
    clearTimeout(t);
  }
}

/** A reader older than Moon's own door does not let Moon read its answers, but it can still be told that it is there. */
export async function readerIsHere(fetcher: typeof fetch = fetch, wait = 4000): Promise<boolean> {
  const stop = new AbortController();
  const t = setTimeout(() => stop.abort(), wait);
  try {
    await fetcher(`${READER_URL}/icon.png`, { mode: 'no-cors', cache: 'no-store', signal: stop.signal });
    return true;
  } catch {
    return false;
  } finally {
    clearTimeout(t);
  }
}

export function findReader(wait = 20000): Promise<ReaderState> {
  if (looking) return looking;
  set('looking');
  looking = (async () => {
    hello = await readerAnswers(fetch, wait);
    const s: ReaderState = hello ? (hello.version >= READER_VERSION ? 'here' : 'old') : (await readerIsHere(fetch, 4000)) ? 'old' : 'away';
    // Remembered, so that later visits look for it without being asked; forgotten only when the person looked and it was not there.
    try { if (s === 'here' || s === 'old') localStorage.setItem(KEY, '1'); } catch { /* private window */ }
    set(s);
    looking = null;
    return s;
  })();
  return looking;
}

/** The reader for a screen. It is looked for by itself only on a computer where it has been found before. */
export function useReader() {
  const [, tick] = useState(0);
  useEffect(() => {
    const f = () => tick((n) => n + 1);
    listeners.add(f);
    if (state === 'ask' && known()) findReader();
    return () => { listeners.delete(f); };
  }, []);
  return { state, hello, here: state === 'here', look: () => findReader() };
}

/** Which reader page a Moon record came from, kept in the record's own metadata. */
export const readerLinkOf = (record: any): ReaderLink | null => (record?.metadata?.manuscriptReader?.key ? record.metadata.manuscriptReader : null);

/** The manuscript a message from the reader names; '' when it shows another of its screens, null when it is no such message. */
export function keyFrom(data: unknown): string | null {
  const at = (data as { moonReader?: unknown } | null)?.moonReader;
  if (typeof at !== 'string') return null;
  return /^[\w.~-]{1,120}$/.test(at) ? at : '';
}
