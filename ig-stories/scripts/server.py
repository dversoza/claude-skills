"""Local receiver: the browser posts a list of media addresses, this saves the files.

Binds to 127.0.0.1 only. Addresses are used for the download and never logged.
"""
import json
import os
import re
import sys
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlsplit

if sys.argv[1:] == ["--selftest"]:
    OUT, PORT = "", 0
else:
    OUT = sys.argv[1]
    PORT = int(sys.argv[2])
SUMMARY = os.path.join(OUT, "summary.json")
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
PAGE = b"""<!doctype html><meta charset=utf-8><title>saving</title><body>saving...
<script>
const payload = decodeURIComponent(location.hash.slice(1));
history.replaceState(null, '', '/');
fetch('/save', {method: 'POST', body: payload})
  .then(r => r.text()).then(t => { document.body.textContent = t; })
  .catch(e => { document.body.textContent = 'failed: ' + e; });
</script>"""


def allowed(url):
    """Only https addresses on Instagram's media hosts. Any page can reach this port, so be strict."""
    parts = urlsplit(str(url))
    host = parts.hostname or ""
    return parts.scheme == "https" and host.endswith((".fbcdn.net", ".cdninstagram.com"))


def safe(name):
    return re.sub(r"[^A-Za-z0-9._-]", "_", name)[:80]


def fetch(url, path):
    request = urllib.request.Request(url, headers={"User-Agent": UA, "Referer": "https://www.instagram.com/"})
    with urllib.request.urlopen(request, timeout=120) as response, open(path, "wb") as out:
        kind = response.headers.get("Content-Type", "")
        size = 0
        while True:
            chunk = response.read(1 << 16)
            if not chunk:
                break
            out.write(chunk)
            size += len(chunk)
    return size, kind


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(PAGE)

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        results = []
        try:
            items = json.loads(body)
        except ValueError:
            items = []
        for item in items:
            label = safe(str(item.get("label", "item")))
            for index, url in enumerate(item.get("urls", [])):
                if not allowed(url):
                    results.append({"label": label, "part": index, "error": "host not allowed"})
                    continue
                ext = "mp4" if ".mp4" in url.split("?")[0] else "jpg"
                path = os.path.join(OUT, f"{label}__{index}.{ext}")
                try:
                    size, kind = fetch(url, path)
                    results.append({"label": label, "part": index, "file": os.path.basename(path), "bytes": size, "type": kind})
                except Exception as error:  # noqa: BLE001
                    results.append({"label": label, "part": index, "error": type(error).__name__ + ": " + str(error)[:80]})
        previous = []
        if os.path.exists(SUMMARY):
            with open(SUMMARY) as handle:
                previous = json.load(handle)
        with open(SUMMARY, "w") as handle:
            json.dump(previous + results, handle, indent=1)
        text = f"saved {sum(1 for r in results if 'file' in r)} files, {sum(1 for r in results if 'error' in r)} errors"
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(text.encode())


if not OUT:
    good = ["https://scontent.cdninstagram.com/v/a.mp4?x=1", "https://instagram.fcwb1-1.fna.fbcdn.net/a.jpg"]
    bad = ["http://scontent.cdninstagram.com/a.mp4", "https://evil.example/?.fbcdn.net", "https://evil.example?.fbcdn.net",
           "file:///etc/hosts#.fbcdn.net", "https://fbcdn.net.evil.example/a.jpg", "", None]
    assert all(allowed(u) for u in good) and not any(allowed(u) for u in bad)
    sys.exit("selftest ok")
os.makedirs(OUT, exist_ok=True)
print("receiver pid", os.getpid(), "port", PORT, flush=True)
HTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
