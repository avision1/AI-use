"""Only expose completed narration exports under the configured reader root."""
import hashlib
import os
import re
import threading
import time

API = "https://www.googleapis.com/drive/v3/files"
NAME = re.compile(r"amazingtts-(cast|narrator)-(book|chapter-\d+)-[a-f0-9]{16}\.m4b")
FOLDER = "mimeType='application/vnd.google-apps.folder'"
lock = threading.Lock()
cache = {}
expires = 0


def session():
    import google.auth
    from google.auth.transport.requests import AuthorizedSession
    credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/drive.readonly"])
    return AuthorizedSession(credentials)


def files(client, query):
    params = {"q": "trashed=false and " + query, "pageSize": 1000,
              "fields": "nextPageToken,files(id,name,parents,size,modifiedTime)"}
    while True:
        response = client.get(API, params=params, timeout=15)
        response.raise_for_status()
        data = response.json()
        yield from data.get("files", [])
        if not data.get("nextPageToken"):
            break
        params["pageToken"] = data["nextPageToken"]


def scan(client, root):
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", root):
        raise ValueError("Invalid reader folder")
    meta = client.get(f"{API}/{root}", params={"fields": "mimeType,trashed"}, timeout=15)
    meta.raise_for_status()
    if meta.json().get("trashed") or meta.json()["mimeType"] != "application/vnd.google-apps.folder":
        raise ValueError("Reader folder unavailable")
    books = {f["id"]: f["name"] for f in files(client, FOLDER + f" and '{root}' in parents")}
    folders = {}
    for f in files(client, FOLDER + " and name='audio'"):
        for parent in f.get("parents", []):
            if parent in books:
                folders[f["id"]] = books[parent]
    result = {}
    for f in files(client, "name contains 'amazingtts-'"):
        parent = next(iter(f.get("parents", [])), None)
        if parent not in folders or not NAME.fullmatch(f["name"]) or not int(f.get("size", 0)):
            continue
        key = hashlib.sha256(f["id"].encode()).hexdigest()
        result[key] = (f["id"], dict(book=folders[parent], name=f["name"], size=int(f["size"]),
                                    modifiedTime=f.get("modifiedTime"), stream="/listen/" + key))
    return result


def catalog():
    global cache, expires
    with lock:
        if time.monotonic() >= expires:
            with session() as client:
                cache = scan(client, os.environ["READER_ROOT"])
            expires = time.monotonic() + 120
        return cache


def interval(header, size):
    if not header:
        return 0, size - 1
    match = re.fullmatch(r"bytes=(\d*)-(\d*)", header)
    if not match or not any(match.groups()):
        raise ValueError
    left, right = match.groups()
    start = int(left) if left else max(0, size - int(right))
    end = min(size - 1, int(right)) if left and right else size - 1
    if start > end:
        raise ValueError
    return start, end


def stream(handler, key):
    if not re.fullmatch("[0-9a-f]{64}", key):
        return handler.send_error(404)
    item = catalog().get(key)
    if not item:
        return handler.send_error(404)
    file_id, info = item
    size = info["size"]
    header = handler.headers.get("Range")
    try:
        start, end = interval(header, size)
    except ValueError:
        handler.send_response(416)
        handler.send_header("Content-Range", f"bytes */{size}")
        return handler.end_headers()
    with session() as client:
        headers = {"Range": f"bytes={start}-{end}"} if header else {}
        with client.get(f"{API}/{file_id}", params={"alt": "media"}, headers=headers,
                        timeout=30, stream=True) as response:
            if response.status_code != (206 if header else 200):
                return handler.send_error(502)
            handler.protocol_version = "HTTP/1.1"
            handler.close_connection = True
            handler.send_response(response.status_code)
            handler.send_header("Content-Type", "audio/mp4")
            handler.send_header("Accept-Ranges", "bytes")
            handler.send_header("Cache-Control", "private, max-age=86400")
            if header:
                handler.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            # Stream incrementally, including exports above Cloud Run's buffered response limit.
            handler.send_header("Transfer-Encoding", "chunked")
            handler.send_header("Connection", "close")
            handler.end_headers()
            try:
                for chunk in response.iter_content(65536):
                    if chunk:
                        handler.wfile.write(f"{len(chunk):x}\r\n".encode() + chunk + b"\r\n")
                handler.wfile.write(b"0\r\n\r\n")
            except Exception:
                handler.close_connection = True
