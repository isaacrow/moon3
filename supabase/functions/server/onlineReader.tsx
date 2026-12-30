/**
 * The manuscript reader on its owner's rented machine (Runpod), as mooon.site/man sees it: is it on, and turn it on.
 * Two secrets of the server, set in Supabase and never in this code:
 *   MOON_READER_LINK   the reader's private link, https://<machine>-8791.proxy.runpod.net/k/<key>
 *   RUNPOD_API_KEY     the owner's Runpod key; without it the page can open the reader but not start it
 * The machine stops itself after an hour without use (manuscript-reader/cloud/idle.sh), so there is no way to stop it here.
 */
export type ReaderState = "on" | "starting" | "off" | "unset";
const LINK = /^https:\/\/([a-z0-9]{6,40})-8791\.proxy\.runpod\.net\/k\/[\w-]{20,}$/;

/** The machine's id out of its private link, or null when the link is missing or something else. */
export const machineOf = (link: string | undefined): string | null => (link || "").trim().match(LINK)?.[1] ?? null;

type Fetch = (url: string, init?: RequestInit) => Promise<Response>;

/** The reader answers its own link with a step inside (303). Runpod answers for a stopped or waking machine with an error page. */
async function awake(link: string, get: Fetch): Promise<boolean> {
  try {
    const r = await get(link, { redirect: "manual", signal: AbortSignal.timeout(8000) });
    await r.body?.cancel();
    return r.status === 303;
  } catch { return false; }
}

async function runpod(key: string, query: string, get: Fetch): Promise<any> {
  const r = await get("https://api.runpod.io/graphql", {
    method: "POST", headers: { "Content-Type": "application/json", Authorization: `Bearer ${key}` },
    body: JSON.stringify({ query }), signal: AbortSignal.timeout(20_000),
  });
  const d = await r.json().catch(() => null);
  if (!r.ok || !d || d.errors?.length) throw new Error(String(d?.errors?.[0]?.message || `Runpod answered ${r.status}`).slice(0, 200));
  return d.data;
}

export async function readerState(link: string | undefined, key: string | undefined, get: Fetch = fetch): Promise<ReaderState> {
  const id = machineOf(link);
  if (!id) return "unset";
  if (await awake(link!.trim(), get)) return "on";
  if (!key) return "off";
  const pod = (await runpod(key, `query { pod(input: { podId: "${id}" }) { desiredStatus } }`, get))?.pod;
  return pod?.desiredStatus === "RUNNING" ? "starting" : "off";
}

/** Asks for the machine with its one graphics card again. Runpod refuses when somebody else has the card just now. */
export async function startReader(link: string | undefined, key: string | undefined, get: Fetch = fetch): Promise<ReaderState> {
  const now = await readerState(link, key, get);
  if (now !== "off" || !key) return now;
  await runpod(key, `mutation { podResume(input: { podId: "${machineOf(link)}", gpuCount: 1 }) { id desiredStatus } }`, get);
  return "starting";
}
