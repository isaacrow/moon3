"""Reads pages in helpers of their own, several at once.

Following the curves of the writing is slow work for one processor core (3 of the 4 seconds a page takes), so three
helpers work side by side. They end by themselves after two idle minutes. When the graphics card fails inside one,
only that helper ends; a new one reads the page again, and the app never notices.
"""
from . import QUIET, ROOT
import json
import queue
import subprocess
import sys
import threading
import time

HELPERS, IDLE = 3, 120


def make(key, path, finder):
    from .core import crop_lines, open_page
    from .harvest import PAGES
    from .pack import small
    im, blob, lines = open_page(path), b"", []
    for c, ln in crop_lines(im, finder(im)):
        j, w = small(c)
        lines.append(dict(o=len(blob), s=len(j), w=w, cw=c.width, base=[list(map(int, p)) for p in ln.baseline],
                          poly=[list(map(int, p)) for p in ln.boundary]))
        blob += j
    PAGES.mkdir(parents=True, exist_ok=True)
    (PAGES / f"{key}.bin").write_bytes(blob)
    t = PAGES / f"{key}.part"                                        # the .json appears only when all is there
    t.write_text(json.dumps(dict(path=str(path), size=im.size, lines=lines)), encoding="utf-8")
    t.replace(PAGES / f"{key}.json")


def letters(key, R, how=""):
    """Reads the letters of a page whose lines are known. R: the readers opened so far.
    how: "careful" always looks several times, "plain" never, "" only where the reader doubts."""
    from . import careful, index, teach
    from .core import BEST_MODEL, open_reader
    from .harvest import page_crops
    f = teach.HANDS / f"{teach.group(key)[0]}.pt"                    # lessons on this manuscript's other leaves
    f = f if len(teach.group(key)[1]) > 1 and f.exists() else BEST_MODEL
    now = f.stat().st_mtime if f.exists() else 0
    if R.get("is") != (f, now):
        R.clear()
        R.update({"is": (f, now), "rec": open_reader(f if f.exists() else None)})
    if how != "plain" and f == BEST_MODEL and careful.both(R["rec"]):
        from . import wider
        wider.apply(key)
    ims = page_crops(key)[2]
    out, was = (R["rec"].read(ims, 16), False) if how == "plain" else careful.page(R["rec"], key, ims, how == "careful")
    c = index.connect()
    index.save(c, R["rec"], key, ims, out, was)
    if f != BEST_MODEL:
        c.execute("update page set model=? where page=?", (f"hand-{int(time.time())}" + "+" * was, key))
        c.commit()


class Ahead:
    def __init__(self, before=lambda key, first: None, how=lambda: ""):
        """before: called before every page; may wait until the graphics card is free."""
        self.q, self.jobs, self.lock, self.alive, self.n, self.before, self.how = queue.PriorityQueue(), {}, threading.Lock(), 0, 0, before, how

    def ask(self, key, path, first=False, how=None):
        """-> dict(ev: set when the page is read or given up, bad: why not). first: someone is waiting for this page."""
        with self.lock:
            j = self.jobs.get(key)
            if j and (j["first"] or not first or j["on"]):
                return j
            j = j or dict(ev=threading.Event(), bad=None, on=False, how=how)
            j["first"] = first
            self.jobs[key], self.n = j, self.n + 1
            self.q.put((not first, self.n, key, str(path)))
            if self.alive < min(HELPERS, self.q.qsize()):
                self.alive += 1
                threading.Thread(target=self.serve, daemon=True).start()
        return j

    def read(self, key, path, first=False, wait=240, how=None):
        j = self.ask(key, path, first, how)
        done = j["ev"].wait(wait)
        with self.lock:
            if self.jobs.get(key) is j:
                del self.jobs[key]
        if not done or j["bad"]:
            raise ValueError(j["bad"] or "This page took too long. Open it to try again.")

    def drop(self, keys):
        """Pages nobody waits for any more."""
        with self.lock:
            for k in keys:
                self.jobs.pop(k, None)

    def serve(self):
        p = None
        try:
            while True:
                try:
                    late, _, key, path = self.q.get(timeout=IDLE)
                except queue.Empty:
                    return
                with self.lock:
                    j = self.jobs.get(key)
                    if not j or j["on"]:
                        continue                                     # stopped, or asked for twice
                    j["on"] = True
                try:
                    for turn in range(3):
                        self.before(key, not late)
                        l = ""
                        try:
                            if p is None or p.poll() is not None:
                                p = subprocess.Popen([sys.executable, "-X", "utf8", "-W", "ignore", "-m", "reader.lines"], cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                                     stderr=subprocess.DEVNULL, text=True, encoding="utf-8", creationflags=QUIET)
                            p.stdin.write(json.dumps([key, path, self.how() if j["how"] is None else j["how"]]) + "\n")
                            p.stdin.flush()
                            while (l := p.stdout.readline()) and not l.startswith("##"):
                                pass
                        except OSError:
                            pass
                        if l.startswith("##ok"):
                            break
                        if l.startswith("##no"):
                            j["bad"] = l[5:].strip() or "This page could not be read."
                            break
                        if p:                                        # the helper itself went down: a new one tries again
                            p.kill()
                            p = None
                        print("a reading helper stopped, starting another", key, l.strip()[:200], flush=True)
                    else:
                        j["bad"] = "The graphics card is full right now. This page is read when you open it later."
                finally:
                    j["ev"].set()
        finally:
            with self.lock:
                self.alive -= 1
            if p:
                try:
                    p.stdin.close()
                    p.wait(10)
                except (OSError, subprocess.TimeoutExpired):
                    p.kill()


def work():
    import torch
    torch.set_num_threads(2)
    from .core import LineFinder
    from .harvest import PAGES
    if torch.cuda.is_available():
        torch.cuda.set_per_process_memory_fraction(.25)
    f, R = None, {}
    for l in sys.stdin:
        key, path, how = json.loads(l)
        try:
            for turn in range(4):
                try:
                    if not (PAGES / f"{key}.json").exists():
                        f = f or LineFinder()
                        make(key, path, f)
                    letters(key, R, how)
                    break
                except torch.cuda.OutOfMemoryError:
                    torch.cuda.empty_cache()
                    if turn == 3:
                        raise
                    time.sleep(4 + 6 * turn)
            if torch.cuda.is_available():
                torch.cuda.empty_cache()                             # leaves room for the language model
            print("##ok", flush=True)
        except Exception as e:
            if "CUDA" in str(e):                                     # after such an error nothing works in this process any more
                print("##dead", repr(e)[:150].replace("\n", " "), flush=True)
                return
            print("##no", (f"{e}" or type(e).__name__)[:200].replace("\n", " "), flush=True)


if __name__ == "__main__":
    work()
