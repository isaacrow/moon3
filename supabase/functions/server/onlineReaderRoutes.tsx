/**
 * mooon.site/man. Only accounts that may see the manuscripts learn anything here; only the Super Admin can turn the
 * machine on and off, because every hour of it costs its owner money.
 *   GET  /online-reader         { state: on | starting | stopping | off | unset, link?, canStart }
 *   POST /online-reader/start   the same, after renting a machine at Runpod; body { agreed? }: a price an hour above the limit that was said yes to
 *   POST /online-reader/stop    the machine keeps what was changed, then gives itself back
 */
import { Hono } from "npm:hono@4.13.28";
import { getSession, canSeeManuscripts, isAdminSession } from "./accountRoutes.tsx";
import { Busy, readerState, startReader, stopReader, type Reader } from "./onlineReader.tsx";

const onlineReaderRoutes = new Hono();
const key = () => Deno.env.get("RUNPOD_API_KEY")?.trim();

const answer = async (c: any, admin: boolean, ask: () => Promise<Reader>) => {
  c.header("Cache-Control", "no-store");
  try {
    return c.json({ ...(await ask()), canStart: admin });
  } catch (e) {
    const why = e instanceof Error ? e.message : "";
    console.error("[online-reader]", why);
    return c.json(e instanceof Busy ? { error: "busy", price: e.price } : { error: "failed" }, 502);
  }
};

onlineReaderRoutes.get("/online-reader", async (c) => {
  if (!canSeeManuscripts(await getSession(c))) return c.json({ error: "The online reader is for the Super Admin and Manuscripts accounts" }, 403);
  return answer(c, !!(await isAdminSession(c)), () => readerState(key()));
});

onlineReaderRoutes.post("/online-reader/start", async (c) => {
  if (!(await isAdminSession(c))) return c.json({ error: "Only the Super Admin can start the online reader" }, 403);
  const { agreed } = await c.req.json().catch(() => ({}));
  return answer(c, true, () => startReader(key(), fetch, typeof agreed === "number" ? agreed : undefined));
});

onlineReaderRoutes.post("/online-reader/stop", async (c) => {
  if (!(await isAdminSession(c))) return c.json({ error: "Only the Super Admin can turn off the online reader" }, 403);
  return answer(c, true, () => stopReader(key()));
});

export default onlineReaderRoutes;
