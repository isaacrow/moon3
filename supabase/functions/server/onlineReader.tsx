/**
 * The manuscript reader on a rented machine (Runpod), as mooon.site/man sees it: is it on, and turn it on.
 * The reader's files wait on Runpod's shared storage. Every start rents a fresh machine with whichever graphics card is free
 * and cheapest; the machine unpacks the files, and gives itself back after an hour without use (manuscript-reader/cloud).
 * One secret of the server, set in Supabase and never in this code: RUNPOD_API_KEY, the owner's Runpod key.
 * The key of the reader's private link stays on the machine and is read from there; the storage is found by its name.
 */
export type ReaderState = "on" | "starting" | "stopping" | "off" | "unset";
export type Reader = { state: ReaderState; link?: string };
type Fetch = (url: string, init?: RequestInit) => Promise<Response>;
type Pod = { id: string; name: string; status: string };
type Gpu = { id: string; manufacturer?: string; memory: number; price?: { secure?: number | null }; availability?: string };

const STORAGE = "moon-reader";         // the shared storage's name at Runpod
const API = "https://api.runpod.io/v2";
const NAME = "moon-online";            // the machines this page rents, and no others, carry this name
export const MOST_AN_HOUR = 0.57;      // US dollars, the owner's limit
export const MOST_EVER = 1;             // above the limit the price is shown and must be agreed to; above this it is not even offered
const LEAST_MEMORY = 16;               // GB on the card: the page reader and the chat model together
const IMAGE = "runpod/pytorch:3.1.1-cu1281-torch280-ubuntu2404";
const WAKE = 'bash -c "[ -f /store/wake.sh ] && bash /store/wake.sh > /root/wake.log 2>&1 & exec /start.sh"';

async function runpod(apiKey: string, path: string, get: Fetch, body?: unknown, wait = 20_000): Promise<any> {
  const r = await get(API + path, {
    method: body ? "POST" : "GET", signal: AbortSignal.timeout(wait),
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

/** One line of shell on the machine: what it printed, or null when it failed or the machine is not ready for it. */
async function inside(apiKey: string, pod: string, line: string, get: Fetch): Promise<string | null> {
  try {
    const d = await runpod(apiKey, `/pods/${pod}/exec`, get, { command: ["bash", "-c", line], timeoutSeconds: 15 }, 30_000);
    return d.exitCode === 0 ? String(d.stdout || "").trim() : null;
  } catch (e) {
    if ([409, 429, 502, 503, 504].includes((e as { status?: number }).status || 0)) return null;
    throw e;
  }
}

async function myPods(apiKey: string, get: Fetch): Promise<Pod[]> {
  const pods = ((await runpod(apiKey, "/pods", get)).pods || []) as Pod[];
  return pods.filter((p) => p.name === NAME && /^[a-z0-9]+$/.test(p.id) && ["PROVISIONING", "STARTING", "RUNNING"].includes(p.status));
}

export async function readerState(apiKey: string | undefined, get: Fetch = fetch): Promise<Reader> {
  if (!apiKey) return { state: "unset" };
  const mine = await myPods(apiKey, get);
  for (const p of mine) {
    if (p.status !== "RUNNING") continue;
    const key = await inside(apiKey, p.id, "cat /workspace/moon/data/cloud.key", get);
    if (!key || !/^[\w-]{32,}$/.test(key)) continue;
    const link = `https://${p.id}-8791.proxy.runpod.net/k/${key}`;
    if (await awake(link, get)) return { state: "on", link };
  }
  return { state: mine.length ? "starting" : "off" };
}

/**
 * The machine turns itself off: it first keeps what was changed online, then gives itself back. It goes on alone, so the phone
 * that asked may be put away. A save that fails is tried again by the machine before anything is lost.
 */
export async function stopReader(apiKey: string | undefined, get: Fetch = fetch): Promise<Reader> {
  if (!apiKey) return { state: "unset" };
  const mine = await myPods(apiKey, get);
  for (const p of mine) {
    const said = await inside(apiKey, p.id, "f=/workspace/moon/idle.sh; [ -f $f ] && { nohup bash $f 1 >> /workspace/moon/runs/idle.log 2>&1 < /dev/null & echo stopping; }", get);
    if (said !== "stopping") throw new Error("the machine is not ready to be told");
  }
  return { state: mine.length ? "stopping" : "off" };
}

/** The cards that are free now, good enough and within the limit, cheapest first. */
export const cardsToTry = (gpus: Gpu[], most = MOST_AN_HOUR): Gpu[] => gpus
  .filter((g) => g.id.startsWith("NVIDIA") && g.memory >= LEAST_MEMORY && !!g.price?.secure && g.price.secure <= most && !!g.availability && g.availability !== "NONE")
  .sort((a, b) => a.price!.secure! - b.price!.secure! || b.memory - a.memory);

/** Every card within the limit is taken. `price`: what the cheapest free one costs, if it is worth offering. */
export class Busy extends Error { constructor(public price?: number) { super("no free gpu within the limit"); } }

/** Rents a machine unless one is on or waking. A card can go to somebody else between the list and the asking: then the next one. */
export async function startReader(apiKey: string | undefined, get: Fetch = fetch, agreed = MOST_AN_HOUR): Promise<Reader> {
  const is = await readerState(apiKey, get);
  if (is.state !== "off") return is;
  const volume = (((await runpod(apiKey!, "/global-volumes", get)).globalVolumes || []) as { id: string; name: string }[]).find((v) => v.name === STORAGE);
  if (!volume) throw new Error("the shared storage is not there");
  const { gpus } = await runpod(apiKey!, "/catalog/gpus?include=AVAILABILITY&product=POD&cloud=SECURE&minCudaVersion=12.8", get);
  const most = Math.min(Math.max(Number(agreed) || 0, MOST_AN_HOUR), MOST_EVER);
  for (const g of cardsToTry(gpus || [], most)) {
    try {
      await runpod(apiKey!, "/pods", get, {
        name: NAME, image: IMAGE, args: WAKE, cloud: "SECURE", disk: 50, ports: ["8791/http"],
        gpu: { id: g.id, count: 1, minCudaVersion: "12.8" }, mounts: { global: [{ volumeId: volume.id, path: "/store" }] },
      });
      return { state: "starting" };
    } catch (e) {
      if ((e as { status?: number }).status !== 400) throw e;            // 400 is how Runpod says the card is gone
      console.error("[online-reader]", g.id, (e as Error).message);
    }
  }
  throw new Busy(cardsToTry(gpus || [], MOST_EVER).find((g) => g.price!.secure! > most)?.price!.secure!);
}
