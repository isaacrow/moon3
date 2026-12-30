/**
 * mooon.site/man. Only accounts that may see the manuscripts learn anything here; only the Super Admin can start the
 * machine, because every hour of it costs its owner money.
 *   GET  /online-reader         { state: on | starting | off | unset, link?, canStart }
 *   POST /online-reader/start   the same, after asking Runpod for the machine
 */
import { Hono } from "npm:hono@4.13.28";
import { getSession, canSeeManuscripts, isAdminSession } from "./accountRoutes.tsx";
import { readerState, startReader, type ReaderState } from "./onlineReader.tsx";

const onlineReaderRoutes = new Hono();
const link = () => Deno.env.get("MOON_READER_LINK")?.trim();
const key = () => Deno.env.get("RUNPOD_API_KEY")?.trim();

const answer = async (c: any, admin: boolean, ask: () => Promise<ReaderState>) => {
  c.header("Cache-Control", "no-store");
  try {
    const state = await ask();
    return c.json({ state, canStart: admin && !!key(), ...(state === "on" ? { link: link() } : {}) });
  } catch (e) {
    const why = e instanceof Error ? e.message : "";
    console.error("[online-reader]", why);
    return c.json({ error: /not enough free|no.*(gpu|instances)|unavailable/i.test(why) ? "busy" : "failed" }, 502);
  }
};

onlineReaderRoutes.get("/online-reader", async (c) => {
  if (!canSeeManuscripts(await getSession(c))) return c.json({ error: "The online reader is for the Super Admin and Manuscripts accounts" }, 403);
  return answer(c, !!(await isAdminSession(c)), () => readerState(link(), key()));
});

onlineReaderRoutes.post("/online-reader/start", async (c) => {
  if (!(await isAdminSession(c))) return c.json({ error: "Only the Super Admin can start the online reader" }, 403);
  return answer(c, true, () => startReader(link(), key()));
});

export default onlineReaderRoutes;
