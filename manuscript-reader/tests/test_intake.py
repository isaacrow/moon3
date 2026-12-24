"""python -m tests.test_intake      the file queue: counting, order, stopping, a bad page"""
import tempfile
import time
from pathlib import Path


def main():
    from reader import intake as q
    q.PACE = Path(tempfile.mkdtemp()) / "pace.json"
    q._pace.update(make=.02, read=.05)
    seen = []

    def read(k):
        time.sleep(.03)
        seen.append(k)
        if k.startswith("bad"):
            raise ValueError("no")
    q._hands["read"] = read
    late = q.add("old", 30, None, "pdf", [f"o{i}" for i in range(20)], [f"r{i}" for i in range(10)], late=True)
    time.sleep(.2)
    first = q.show()[0]
    assert 33 <= first["percent"] < 75 and first["left"] > 0, first
    new = q.add("new", 5, lambda: iter([f"n{i}" for i in range(5)]), "pdf")
    p = []
    while new["state"] != "done":
        p.append(next(x["percent"] for x in q.show() if x["id"] == new["id"]))
        time.sleep(.01)
    assert p == sorted(p) or max(a - b for a, b in zip(p, p[1:])) <= 12, p
    assert late["state"] == "waiting" or late["read"] < 30, "the new file went first"
    assert not any(k.startswith("r") for k in seen), "pages read before are not read again"
    bad = q.add("bad", 3, lambda: iter(["bad1", "ok1", "ok2"]), "pdf")
    gone = q.add("gone", 1, lambda: iter(["never"]))
    q.stop(gone["id"])
    while bad["state"] != "done" or late["state"] != "done":
        time.sleep(.02)
    assert bad["failed"] == 1 and "never" not in seen and seen.count("o3") == 1 and late["read"] == 30
    assert all(x["percent"] == 100 for x in q.show() if x["state"] == "done")
    fail = q.add("broken", 1, lambda: iter([1 / 0]))
    while fail["state"] in q_live:
        time.sleep(.02)
    assert fail["state"] == "failed" and fail["error"]
    print("ok   the file queue")


q_live = ("waiting", "making", "reading")
if __name__ == "__main__":
    main()
