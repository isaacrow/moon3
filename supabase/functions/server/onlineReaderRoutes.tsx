/**
 * mooon.site/man. Only accounts that may see the manuscripts learn anything here; only the Super Admin can start the
 * machine, because every hour of it costs its owner money.
 *   GET  /online-reader         { state: on | starting | off | unset, link?, canStart }
 *   POST /online-reader/start   the same, after renting a machine at Runpod
 */
import { Hono } from "npm:hono@4.13.28";
import { getSession, canSeeManuscripts, isAdminSession } from "./accountRoutes.tsx";
import { readerState, startReader, type Reader } from "./onlineReader.tsx";

const onlineReaderRoutes = new Hono();
const setting = () => Deno.env.get("MOON_READER")?.trim();
const key = () => Deno.env.get("RUNPOD_API_KEY")?.trim();

const answer = async (c: any, admin: boolean, ask: () => Promise<Reader>) => {
  c.header("Cache-Control", "no-store");
  try {
    return c.json({ ...(await ask()), canStart: admin });
  } catch (e) {
    const why = e instanceof Error ? e.message : "";
    console.error("[online-reader]", why);
    return c.json({ error: /no free gpu/.test(why) ? "busy" : "failed" }, 502);
  }
};

onlineReaderRoutes.get("/online-reader", async (c) => {
  if (!canSeeManuscripts(await getSession(c))) return c.json({ error: "The online reader is for the Super Admin and Manuscripts accounts" }, 403);
  return answer(c, !!(await isAdminSession(c)), () => readerState(setting(), key()));
});

onlineReaderRoutes.post("/online-reader/start", async (c) => {
  if (!(await isAdminSession(c))) return c.json({ error: "Only the Super Admin can start the online reader" }, 403);
  return answer(c, true, () => startReader(setting(), key()));
});

export default onlineReaderRoutes;
