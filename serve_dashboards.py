#!/usr/bin/env python3
"""Serve exports/dashboards on this machine only, so a page can send picks and notes straight back.

  python3 serve_dashboards.py                  # serve on http://127.0.0.1:8765 (loopback only)
  python3 serve_dashboards.py --wait           # block until a page sends something new (a burst of deletes counts once), print it, exit
  python3 serve_dashboards.py --reply "text" [--picks file]   # text the page shows under its Send button; with picks, a "Load Claude's version" button

A page posts JSON to /send (same origin only, header X-Bench: 1); each post is kept as
exports/inbox/<stamp>.json. /reply returns exports/inbox/reply.json. Files are served with Range
support so previews can be scrubbed. Nothing outside exports/dashboards is served.
"""
import json, os, sys, time, glob, re
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT, INBOX, PORT = ROOT + "/exports/dashboards", ROOT + "/exports/inbox", 8765
ORIGINS = {f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}"}


class H(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=OUT, **k)

    def log_message(self, *a):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        self.send_header("Accept-Ranges", "bytes")
        super().end_headers()

    def _json(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        if self.path.split("?")[0] == "/reply":
            try:
                return self._json(200, json.load(open(INBOX + "/reply.json")))
            except Exception:
                return self._json(200, {})
        rng = self.headers.get("Range")
        path = self.translate_path(self.path)
        m = re.match(r"bytes=(\d*)-(\d*)$", rng or "")
        if not (m and os.path.isfile(path)):
            return super().do_GET()
        size = os.path.getsize(path)
        a = int(m.group(1)) if m.group(1) else max(0, size - int(m.group(2) or 0))
        b = min(int(m.group(2)), size - 1) if (m.group(1) and m.group(2)) else size - 1
        if a > b or a >= size:
            self.send_response(416); self.send_header("Content-Range", f"bytes */{size}"); self.end_headers(); return
        self.send_response(206)
        self.send_header("Content-Type", self.guess_type(path))
        self.send_header("Content-Range", f"bytes {a}-{b}/{size}")
        self.send_header("Content-Length", str(b - a + 1))
        self.end_headers()
        with open(path, "rb") as f:
            f.seek(a); left = b - a + 1
            try:
                while left > 0:
                    chunk = f.read(min(65536, left))
                    if not chunk: break
                    self.wfile.write(chunk); left -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def do_POST(self):
        origin = self.headers.get("Origin")
        n = int(self.headers.get("Content-Length") or 0)
        if self.path != "/send" or self.headers.get("X-Bench") != "1" or (origin and origin not in ORIGINS) or not 0 < n < 1_000_000:
            return self._json(403, {"ok": False})
        try:
            body = json.loads(self.rfile.read(n))
        except Exception:
            return self._json(400, {"ok": False})
        os.makedirs(INBOX, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        body["id"] = stamp
        json.dump(body, open(f"{INBOX}/{stamp}.json", "w"), indent=1, ensure_ascii=False)
        self._json(200, {"ok": True, "id": stamp})


def unseen():
    seen = set(open(INBOX + "/seen.txt").read().split()) if os.path.exists(INBOX + "/seen.txt") else set()
    return [f for f in sorted(glob.glob(INBOX + "/2*.json")) if os.path.basename(f) not in seen]


if __name__ == "__main__":
    os.makedirs(INBOX, exist_ok=True)
    if "--reply" in sys.argv:
        d = dict(at=time.strftime("%H:%M"), text=sys.argv[sys.argv.index("--reply") + 1])
        if "--picks" in sys.argv: d["picks"] = open(sys.argv[sys.argv.index("--picks") + 1]).read()
        json.dump(d, open(INBOX + "/reply.json", "w"), ensure_ascii=False)
    elif "--wait" in sys.argv:
        # A run of deletes comes as one send each, seconds apart: hold until 40 s have passed with nothing new,
        # so a burst wakes the session once. A plain Send (or a note sent with Return) comes through at once.
        while True:
            new = unseen()
            if new:
                last = json.load(open(new[-1])).get("text", "")
                if not last.startswith("event: deleted") or time.time() - os.path.getmtime(new[-1]) > 40:
                    break
            time.sleep(1)
        for f in unseen():
            d = json.load(open(f))
            print(f"SENT FROM PAGE ({d.get('page', '?')}) at {d['id']}, file exports/inbox/{os.path.basename(f)}")
            print(d.get("text", ""))
            open(INBOX + "/seen.txt", "a").write(os.path.basename(f) + "\n")
    else:
        ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
