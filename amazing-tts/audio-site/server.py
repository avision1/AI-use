"""Serve Novel Audio and optionally stream the configured library."""
import json
import library
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PUBLIC = Path(__file__).parent / "public"


class Player(BaseHTTPRequestHandler):
    def end_headers(self):
        self.send_header("X-Robots-Tag", "noindex, nofollow, nosnippet")
        super().end_headers()

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/library.json" or path.startswith("/listen/"):
            try:
                if not os.getenv("READER_ROOT"):
                    if path != "/library.json":
                        return self.send_error(404)
                    body = b"[]"
                elif path.startswith("/listen/"):
                    return library.stream(self, path[8:])
                else:
                    body = json.dumps([row for _, row in library.catalog().values()]).encode()
            except Exception as error:
                print("Drive error", type(error).__name__, flush=True)
                return self.send_error(503, "Library unavailable")
            mime = "application/json"
        elif path in ("/", "/player.js", "/style.css"):
            body = (PUBLIC / ("index.html" if path == "/" else path[1:])).read_bytes()
            mime = {"/": "text/html", "/player.js": "text/javascript", "/style.css": "text/css"}[path]
        else:
            return self.send_error(404)
        self.send_response(200)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0" if "PORT" in os.environ else "127.0.0.1",
                          int(os.getenv("PORT", 8770))), Player).serve_forever()
