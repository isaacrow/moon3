// How much of the public search is robots (move 7 of the full plan). It only counts; nobody is refused or slowed.
// Kept for each day: how many searches each public door had, by kind of visitor, and how many came from somebody asking
// faster than a person types. No address, browser name or search is kept: who asked is held in memory for a minute,
// under a key that cannot be turned back (visitorKey), and an address alone never marks anybody, since a whole library
// or university can share one.
import { isBot } from "./opacVisits.tsx";

export type Caller = "browser" | "robot" | "unnamed";
export const DOORS = ["catalogue", "search", "authorities", "sparql"] as const;
export type Door = typeof DOORS[number];

/** Longer than any title a reader pastes; the rest of a longer text is not searched. */
export const MAX_QUERY_CHARS = 200;
export const MAX_QUERY_WORDS = 32;
/** More searches than this in a minute is not a person typing. */
export const FAST_PER_MINUTE = 30;

export function callerOf(userAgent: string | undefined): Caller {
  if (!userAgent || !userAgent.trim()) return "unnamed";
  return isBot(userAgent) ? "robot" : "browser";
}

/** The words searched for, cut to a length a person would type. */
export function cappedQuery(q: string | undefined | null): string {
  const cut = String(q ?? "").slice(0, MAX_QUERY_CHARS);
  const words = cut.trim().split(/\s+/);
  return words.length > MAX_QUERY_WORDS ? words.slice(0, MAX_QUERY_WORDS).join(" ") : cut;
}
export const isLong = (q: string | undefined | null) => cappedQuery(q) !== String(q ?? "");

/** Counts one visitor's searches in the last minute; true when they pass FAST_PER_MINUTE. */
export function makeSpeedCheck(limit = FAST_PER_MINUTE, maxVisitors = 5000) {
  let minute = -1;
  let seen = new Map<string, number>();
  return (key: string, now = Date.now()): boolean => {
    const m = Math.floor(now / 60_000);
    if (m !== minute) { minute = m; seen = new Map(); }
    const n = (seen.get(key) || 0) + 1;
    if (n > 1 || seen.size < maxVisitors) seen.set(key, n);
    return n > limit;
  };
}

export interface LoadRow { day: string; door: Door; caller: Caller; searches: number; fast: number; long: number }

/** Adds searches up and hands them on in one go, at most every `every` ms, so a robot does not cost a write a search. */
export function makeLoadCounter(write: (rows: LoadRow[]) => Promise<unknown>, every = 5000) {
  let rows = new Map<string, LoadRow>();
  let timer: ReturnType<typeof setTimeout> | null = null;
  let last = 0;
  const flush = async () => {
    if (timer) { clearTimeout(timer); timer = null; }
    if (!rows.size) return;
    const out = [...rows.values()];
    rows = new Map();
    last = Date.now();
    await write(out).catch((e) => console.error("Search count error:", e));
  };
  /** Returns the work left to do, for the server to finish after it has answered. */
  const add = (x: { day: string; door: Door; caller: Caller; fast: boolean; long: boolean }): Promise<void> => {
    const key = `${x.day}|${x.door}|${x.caller}`;
    const row = rows.get(key) || { day: x.day, door: x.door, caller: x.caller, searches: 0, fast: 0, long: 0 };
    row.searches++;
    if (x.fast) row.fast++;
    if (x.long) row.long++;
    rows.set(key, row);
    const wait = last + every - Date.now();
    if (wait <= 0) return flush();
    if (timer) return Promise.resolve();
    return new Promise((done) => { timer = setTimeout(() => { timer = null; flush().then(done); }, wait); });
  };
  return { add, flush };
}
