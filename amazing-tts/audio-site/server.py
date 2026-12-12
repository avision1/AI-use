"""Serve only public player assets. Audio never passes through this service."""
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PUBLIC = Path(__file__).parent / "public"


class Player(BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/config.json":
            body = json.dumps({"client": os.getenv("GOOGLE_CLIENT_ID", "")}).encode()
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
