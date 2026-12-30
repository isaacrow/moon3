"""Sends the folder made by tools/cloud.py to a rented Linux machine over SSH, in parts. If the internet drops, run it again: parts that arrived are not sent twice.
python tools/send.py "D:\\Moon Cloud" "ssh root@1.2.3.4 -p 10022 -i C:/Users/me/.ssh/id_ed25519"      (the line RunPod shows under Connect, "SSH over exposed TCP")
The files arrive in /workspace/moon."""
import hashlib
import shlex
import subprocess
import sys
import tarfile
import time
from pathlib import Path

PART, AT = 200_000_000, "/workspace/moon"


def parts(top):
    """[(name, files)]; the name changes when anything inside does"""
    out, now, size = [], [], 0
    F = sorted((f for f in top.rglob("*") if f.is_file() and f.relative_to(top).parts[0] not in ("runs", "tmp") and f.suffix not in (".part", ".pyc") and f.name != "cloud.key"), key=lambda f: f.relative_to(top).as_posix())
    for f in F:
        now.append(f)
        size += f.stat().st_size
        if size > PART:
            out, now, size = [*out, now], [], 0
    if now:
        out.append(now)
    named = []
    for L in out:
        h = hashlib.sha1()
        for f in L:
            s = f.stat()
            h.update(f"{f.relative_to(top).as_posix()} {s.st_size} {int(s.st_mtime)}\n".encode())
        named.append((h.hexdigest()[:16], L))
    return named


class Count:
    def __init__(self, to):
        self.to, self.n = to, 0

    def write(self, b):
        self.to.write(b)
        self.n += len(b)
        return len(b)


def send(top, ssh, L, name, at):
    """One part. It counts as arrived only when the other side has unpacked all of it."""
    far = f"mkdir -p {at}/.got && tar -x -C {at} --no-same-owner && [ $(stat -c %s {' '.join(shlex.quote(at + '/' + f.relative_to(top).as_posix()) for f in L[-1:])}) = {L[-1].stat().st_size} ] && touch {at}/.got/{name}"
    p = subprocess.Popen([*ssh, far], stdin=subprocess.PIPE)
    try:
        c = Count(p.stdin)
        with tarfile.open(fileobj=c, mode="w|", format=tarfile.GNU_FORMAT) as t:
            for f in L:
                t.add(f, f.relative_to(top).as_posix(), recursive=False)
        p.stdin.close()
    except OSError:
        pass
    return p.wait() == 0


def main(top, ssh, at=AT):
    top = Path(top).absolute()
    ssh = shlex.split(ssh.replace("\\", "/")) if isinstance(ssh, str) else ssh
    if ssh[0] == "ssh":
        ssh = [ssh[0], "-o", "ServerAliveInterval=15", "-o", "ConnectTimeout=20", *ssh[1:]]
    P = parts(top)
    r = subprocess.run([*ssh, f"mkdir -p {at}/.got && ls {at}/.got"], capture_output=True, text=True)
    if r.returncode:
        sys.exit("Could not reach the machine:\n" + r.stderr[-600:])
    got = set(r.stdout.split())
    total, done, t, sent = sum(f.stat().st_size for _, L in P for f in L), 0, time.time(), 0
    for i, (name, L) in enumerate(P, 1):
        size = sum(f.stat().st_size for f in L)
        for turn in range(6):
            if name in got or send(top, ssh, L, name, at):
                break
            print(f"part {i} was cut off; trying again", flush=True)
            time.sleep(5 * (turn + 1))
        else:
            sys.exit("The connection keeps dropping. Run this again later; it goes on from here.")
        done += size
        sent += size * (name not in got)
        left = (total - done) / (sent / (time.time() - t)) / 60 if sent else 0
        print(f"{100 * done / total:3.0f}%  part {i} of {len(P)}  {left:.0f} min left", flush=True)
    print("All there. On the machine:  bash " + at + "/start.sh")


if __name__ == "__main__":
    main(*sys.argv[1:3])
