/**
 * The manuscript reader on a rented machine (Runpod), as mooon.site/man sees it: is it on, and turn it on.
 * The reader's files wait on Runpod's shared storage. Every start rents a fresh machine with whichever graphics card is free
 * and cheapest; the machine unpacks the files, and gives itself back after an hour without use (manuscript-reader/cloud).
 * Two secrets of the server, set in Supabase and never in this code:
 *   MOON_READER      <the storage's id>/<the key of the reader's private link>
 *   RUNPOD_API_KEY   the owner's Runpod key
 */
export type ReaderState = "on" | "starting" | "off" | "unset";
export type Reader = { state: ReaderState; link?: string };
type Fetch = (url: string, init?: RequestInit) => Promise<Response>;
type Pod = { id: string; name: string; status: string };
type Gpu = { id: string; manufacturer?: string; memory: number; price?: { secure?: number | null }; availability?: string };

const API = "https://api.runpod.io/v2";
const NAME = "moon-online";            // the machines this page rents, and no others, carry this name
export const MOST_AN_HOUR = 0.57;      // US dollars, the owner's limit
const LEAST_MEMORY = 16;               // GB on the card: the page reader and the chat model together
const IMAGE = "runpod/pytorch:3.1.1-cu1281-torch280-ubuntu2404";
const WAKE = 'bash -c "[ -f /store/wake.sh ] && bash /store/wake.sh > /root/wake.log 2>&1 & exec /start.sh"';

/** The storage and the key out of the one setting, or null when it is missing or something else. */
export function settingOf(setting: string | undefined): { volume: string; key: string } | null {
  const m = (setting || "").trim().match(/^([a-z0-9]{10,40})\/([\w-]{20,})$/);
  return m && { volume: m[1], key: m[2] };
}

async function runpod(apiKey: string, path: string, get: Fetch, body?: unknown): Promise<any> {
  const r = await get(API + path, {
    method: body ? "POST" : "GET", signal: AbortSignal.timeout(20_000),
    headers: { Authorization: `Bearer ${apiKey}`, ...(body ? { "Content-Type": "application/json" } : {}) },
    ...(body ? { body: JSON.stringify(body) } : {}),
  });
  const d = await r.json().catch(() => null);
  if (!r.ok || !d) throw Object.assign(new Error(String(d?.detail || d?.title || `Runpod answered ${r.status}`).slice(0, 200)), { status: r.status });
  return d;
}

/** The reader answers its own link with a step inside (303). Runpod answers for a machine that is still waking with an error page. */
async function awake(link: string, get: Fetch): Promise<boolean> {
  try {
    const r = await get(link, { redirect: "manual", signal: AbortSignal.timeout(8000) });
    await r.body?.cancel();
    return r.status === 303;
  } catch { return false; }
}

export async function readerState(setting: string | undefined, apiKey: string | undefined, get: Fetch = fetch): Promise<Reader> {
  const s = settingOf(setting);
  if (!s || !apiKey) return { state: "unset" };
  const pods = ((await runpod(apiKey, "/pods", get)).pods || []) as Pod[];
  const mine = pods.filter((p) => p.name === NAME && /^[a-z0-9]+$/.test(p.id) && ["PROVISIONING", "STARTING", "RUNNING"].includes(p.status));
  for (const p of mine) {
    const link = `https://${p.id}-8791.proxy.runpod.net/k/${s.key}`;
    if (await awake(link, get)) return { state: "on", link };
  }
  return { state: mine.length ? "starting" : "off" };
}

/** The cards that are free now, good enough and within the limit, cheapest first. */
export const cardsToTry = (gpus: Gpu[]): Gpu[] => gpus
  .filter((g) => g.id.startsWith("NVIDIA") && g.memory >= LEAST_MEMORY && !!g.price?.secure && g.price.secure <= MOST_AN_HOUR && !!g.availability && g.availability !== "NONE")
  .sort((a, b) => a.price!.secure! - b.price!.secure! || b.memory - a.memory);

/** Rents a machine unless one is on or waking. A card can go to somebody else between the list and the asking: then the next one. */
export async function startReader(setting: string | undefined, apiKey: string | undefined, get: Fetch = fetch): Promise<Reader> {
  const is = await readerState(setting, apiKey, get);
  if (is.state !== "off") return is;
  const { volume } = settingOf(setting)!;
  const { gpus } = await runpod(apiKey!, "/catalog/gpus?include=AVAILABILITY&product=POD&cloud=SECURE&minCudaVersion=12.8", get);
  for (const g of cardsToTry(gpus || [])) {
    try {
      await runpod(apiKey!, "/pods", get, {
        name: NAME, image: IMAGE, args: WAKE, cloud: "SECURE", disk: 50, ports: ["8791/http"],
        gpu: { id: g.id, count: 1, minCudaVersion: "12.8" }, mounts: { global: [{ volumeId: volume, path: "/store" }] },
      });
      return { state: "starting" };
    } catch (e) {
      if ((e as { status?: number }).status !== 400) throw e;            // 400 is how Runpod says the card is gone
      console.error("[online-reader]", g.id, (e as Error).message);
    }
  }
  throw new Error("no free gpu within the limit");
}
