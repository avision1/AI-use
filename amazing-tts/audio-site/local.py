"""Optional loopback bridge for the existing Proofread Drive mount."""
import argparse
import hashlib
import json
import re
import shutil
from pathlib import Path

from server import Player, ThreadingHTTPServer

NAME = re.compile(r"amazingtts-(cast|narrator)-(book|chapter-\d+)-[a-f0-9]{16}\.m4b")


def recordings(root):
    library = {}
    for book in root.iterdir():
        folder = book / "audio"
        if book.is_symlink() or folder.is_symlink() or not folder.is_dir():
            continue
        for path in folder.iterdir():
            if NAME.fullmatch(path.name) and not path.is_symlink() and path.is_file():
                key = hashlib.sha256(str(path).encode()).hexdigest()
                library["/recording/" + key] = path
    return library


class Mounted(Player):
    def do_GET(self):
        if self.headers.get("Host") not in ("127.0.0.1:8771", "localhost:8771"):
            return self.send_error(403)
        if self.path == "/mounted" or self.path.startswith("/recording/"):
            if self.headers.get("X-Novel-Audio") != "local":
                return self.send_error(403)
            try:
                if self.path == "/mounted":
                    tracks = recordings(self.server.root)
                    body = json.dumps([dict(book=p.parent.parent.name, name=p.name,
                                            size=p.stat().st_size, mounted=url)
                                       for url, p in tracks.items()]).encode()
                    self.server.tracks = tracks
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    return self.wfile.write(body)
                path = self.server.tracks.get(self.path)
                if not path or path.resolve() != path:
                    return self.send_error(404)
                with path.open("rb") as data:
                    self.send_response(200)
                    self.send_header("Content-Type", "audio/mp4")
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    return shutil.copyfileobj(data, self.wfile)
            except OSError:
                return self.send_error(503)
        return super().do_GET()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path("/mnt/g/My Drive/NovelScraper"))
    server = ThreadingHTTPServer(("127.0.0.1", 8771), Mounted)
    server.root = parser.parse_args().root.resolve(strict=True)
    server.tracks = {}
    server.serve_forever()
