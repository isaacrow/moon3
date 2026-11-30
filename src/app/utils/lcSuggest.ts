/**
 * Asking the Library of Congress from the browser (plan step A3). LC's search, id.loc.gov suggest2, answers
 * browsers (it allows any origin) but not Moon's server, so the browser runs each search for Works and Hubs, reads
 * the answers (lcWorks.tsx parseHits) and sends the candidates to the server, which scores and keeps them.
 */
import { moonFetch } from './moonApi';
import { parseHits, type Candidate, type LcKind, type Scored } from '../../../supabase/functions/server/lcWorks.tsx';

const LC_TIMEOUT = 15_000;

async function suggest(q: string, kind: LcKind, signal?: AbortSignal): Promise<Candidate[]> {
  const url = `https://id.loc.gov/resources/${kind}s/suggest2?q=${encodeURIComponent(q)}&searchtype=keyword&count=10`;
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), LC_TIMEOUT);
  const stop = () => ctl.abort();
  signal?.addEventListener('abort', stop);
  try {
    const r = await fetch(url, { signal: ctl.signal });
    if (!r.ok) throw new Error(`LC ${kind}s: ${r.status}`);
    return parseHits(await r.json(), kind);
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener('abort', stop);
  }
}

/** Every candidate LC gives for the searches; `down` when LC answered none of them. */
export async function askLc(searches: string[], signal?: AbortSignal): Promise<{ candidates: Candidate[]; down: boolean }> {
  const got = await Promise.allSettled(searches.flatMap((q) => (['work', 'hub'] as const).map((k) => suggest(q, k, signal))));
  const seen = new Set<string>();
  const candidates = got.flatMap((g) => (g.status === 'fulfilled' ? g.value : [])).filter((c) => !seen.has(c.uri) && !!seen.add(c.uri));
  return { candidates, down: got.length > 0 && got.every((g) => g.status === 'rejected') };
}

/** Sends what LC gave to the server, which scores it against each record and keeps the best. */
export async function scoreOnServer(items: Array<{ id: string; candidates: Candidate[] }>): Promise<Map<string, Scored[]>> {
  const r = await moonFetch<any>('/lc-works/suggestions', { body: { items } });
  if (!r.ok) throw new Error(r.data?.error || 'The suggestions could not be kept');
  return new Map((r.data.items || []).map((x: any) => [x.id, x.candidates || []]));
}
