"""Serve the store finder. Run: uv run store-finder/server.py

O2 sends no CORS header, so the browser cannot read the export directly.
/stores.json passes the live export through.
"""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import urlopen

EXPORT_URL = "https://www.o2.cz/servis/prodejny-export/export.json"
PAGE = Path(__file__).with_name("index.html")
PORT = 8000


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/":
            self.reply(200, "text/html; charset=utf-8", PAGE.read_bytes())
        elif path == "/stores.json":
            try:
                with urlopen(EXPORT_URL, timeout=15) as response:
                    body = response.read()
            except OSError as error:
                self.log_error("Export download failed: %s", error)
                self.reply(502, "text/plain", b"Export unavailable")
            else:
                self.reply(200, "application/json", body)
        else:
            self.reply(404, "text/plain", b"Not found")

    def reply(self, status, content_type, body):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    print(f"Store finder: http://localhost:{PORT}")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
