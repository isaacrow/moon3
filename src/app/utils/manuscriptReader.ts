// Where the manuscript reader (manuscript-reader/) answers on the computer it runs on.
export const READER_URL = 'http://localhost:8790';

/** Whether the reader answers on this computer. No-cors: its data is not read, only that it is there. */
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
