"""Cloud Shell rollout. Patch the current image of each NovelReader service."""
import ast
import json
import shlex
import subprocess
import tempfile
import time
from pathlib import Path

PROJECT = "novelreader-498904"
SERVICES = {
    "novel-website": "us-central1",
    "novel-reader-asia": "asia-south1",
    "novel-api": "us-central1",
}
DIRECTIVE = "noindex, nofollow, nosnippet"
MARKER = "# NovelReader search policy"


def patch(source):
    if MARKER in source:
        return source
    tree = ast.parse(source)
    assignment, = [n for n in tree.body if isinstance(n, ast.Assign)
                   and any(getattr(t, "id", "") == "app" for t in n.targets)
                   and isinstance(n.value, ast.Call) and getattr(n.value.func, "id", "") == "Flask"]
    line = assignment.end_lineno
    block = f'''
{MARKER}
@app.after_request
def novel_search_policy(response):
    response.headers["X-Robots-Tag"] = "{DIRECTIVE}"
    return response

'''
    lines = source.splitlines(keepends=True)
    lines.insert(line, block)
    result = "".join(lines)
    compile(result, "<patched>", "exec")
    return result


def run(*args):
    return subprocess.check_output(args, text=True).strip()


def protected(url):
    # Exercise an inexpensive application 404 without fetching any novel.
    result = subprocess.run(["curl", "-sS", "--max-time", "15", "-D", "-", "-o",
                             "/dev/null", url + "/__novel_noindex_check__"],
                            text=True, capture_output=True)
    return result.returncode == 0 and any(
        h.lower().startswith("x-robots-tag:") and "noindex" in h.lower()
        for h in result.stdout.splitlines())


REPAIR = "# NovelReader library repair v1"
TARGETS = {"novel-reader-asia": "novel-reader-asia-00016-sir", "novel-api": "novel-api-00010-cav"}


def repair_source(source):
    if REPAIR in source:
        return source
    tree = ast.parse(source)
    lookup, = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "get_file_by_name"]
    parent, filename = [a.arg for a in lookup.args.args]
    query, = [n for n in lookup.body if isinstance(n, ast.Assign)
              and any(getattr(t, "id", "") == "query" for t in n.targets)]
    lines = source.splitlines(keepends=True)
    lines[query.lineno-1:query.end_lineno] = [
        f"    {REPAIR}\n",
        f"    _safe_name = {filename}.replace(chr(92), chr(92)*2).replace(chr(39), chr(92)+chr(39))\n",
        f"""    query = f"'{'{'+parent+'}'}' in parents and name = '{{_safe_name}}' and trashed=false"\n""",
    ]
    source = "".join(lines)
    # Avoid a separate folder search per book on a cold start. Ambiguous
    # names and incomplete listings retain the original per-book fallback.
    if "_FOLDER_ID_CACHE" in source and "for novel_name, data in index_data.items():" in source:
        prefetch = '''
    try:
        _page = drive_service.files().list(
            q=f"'{ROOT_FOLDER_ID}' in parents and trashed=false and mimeType='application/vnd.google-apps.folder'",
            fields="nextPageToken,files(id,name)", pageSize=1000).execute()
        if not _page.get("nextPageToken"):
            _unique = {}
            for _folder in _page.get("files", []):
                _name = _folder["name"]
                _unique[_name] = None if _name in _unique else _folder["id"]
            for _name, _id in _unique.items():
                if _id:
                    _FOLDER_ID_CACHE.setdefault(_name, _id)
    except Exception:
        pass
'''
        anchor = "    for novel_name, data in index_data.items():"
        source = source.replace("\n" + anchor, prefetch + anchor, 1)
    compile(source, "<library repair>", "exec")
    return source


def valid_library(name, body):
    if name == "novel-api":
        data = json.loads(body)
        return (isinstance(data, dict) and data.get("status") == "success"
                and isinstance(data.get("data"), list) and bool(data["data"])
                and all(isinstance(row, dict) and row.get("folder_name") for row in data["data"]))
    return b"<html" in body.lower() and b"/novel/" in body


def healthy(name, url):
    import urllib.request
    import urllib.error
    endpoint = url + ("/library" if name == "novel-api" else "/")
    print("Checking", endpoint, "(cold library may take several minutes)", flush=True)
    try:
        with urllib.request.urlopen(endpoint, timeout=260) as response:
            body = response.read()
            return (response.status == 200 and response.url == endpoint
                    and "noindex" in response.headers.get("X-Robots-Tag", "").lower()
                    and valid_library(name, body))
    except (OSError, ValueError) as error:
        print("Library check failed:", error, flush=True)
        return False


def rollout(name, region, repair=False):
    flags = ["--project", PROJECT, "--region", region]
    def describe():
        return json.loads(run("gcloud", "run", "services", "describe", name, *flags, "--format=json"))

    def serving(service):
        active, = [t for t in service["status"]["traffic"] if t.get("percent", 0) > 0]
        if active["percent"] != 100 or not active.get("latestRevision"):
            raise ValueError("Traffic is split or pinned. Leaving service unchanged.")
        return active["revisionName"]

    service = describe()
    url = service["status"]["url"]
    if not repair and protected(url):
        print(name, "already sends noindex")
        return
    old = serving(service)
    if repair and TARGETS.get(name) != old:
        if healthy(name, url):
            print(name, "already healthy")
            return
        raise ValueError("Unexpected revision. Review current traffic before patching.")
    revision = json.loads(run("gcloud", "run", "revisions", "describe", old, *flags, "--format=json"))
    image = revision["status"]["imageDigest"]
    host = region + "-docker.pkg.dev"
    repo = f"{host}/{PROJECT}/cloud-run-source-deploy/{name}"
    if not image.startswith(repo + "@sha256:") or len(revision["spec"]["containers"]) != 1:
        raise ValueError("Unexpected production image or container layout")
    stamp = "ni" + str(int(time.time()))
    updated = repo + ":" + stamp
    subprocess.run(["docker", "pull", image], check=True)
    with tempfile.TemporaryDirectory() as tmp:
        path = "/workspace/main.py"
        container = run("docker", "create", image)
        source = Path(tmp) / "patched.py"
        try:
            run("docker", "cp", container + ":" + path, str(source))
        finally:
            run("docker", "rm", container)
        code = patch(source.read_text())
        source.write_text(repair_source(code) if repair else code)
        source.chmod(0o644)
        (Path(tmp) / "Dockerfile").write_text(f"FROM {image}\nCOPY patched.py {path}\n")
        subprocess.run(["gcloud", "builds", "submit", tmp, *flags, "--tag", updated], check=True)
    if serving(describe()) != old:
        raise ValueError("Production changed during build")
    traffic = ["gcloud", "run", "services", "update-traffic", name, *flags]
    print("Rollback:", shlex.join(traffic + ["--to-revisions", old + "=100"]), flush=True)
    options = []
    if repair:
        if any(e["name"] == "GUNICORN_CMD_ARGS" for e in revision["spec"]["containers"][0].get("env", [])):
            raise ValueError("Existing Gunicorn options require review")
        options = ["--update-env-vars=GUNICORN_CMD_ARGS=--timeout 240"]
    run("gcloud", "run", "services", "update", name, *flags, *options,
        "--image", updated, "--no-traffic", "--tag", stamp)
    candidate, = [t for t in describe()["status"]["traffic"] if t.get("tag") == stamp]
    try:
        for _ in range(6):
            if protected(candidate["url"]):
                break
            time.sleep(3)
        else:
            raise RuntimeError("Staged header check failed")
        if repair and not healthy(name, candidate["url"]):
            raise RuntimeError("Staged library failed. Previous revision still serves traffic.")
        status = describe()["status"]
        if status["latestReadyRevisionName"] != candidate["revisionName"] or not any(
                t.get("revisionName") == old and t.get("percent") == 100 for t in status["traffic"]):
            raise RuntimeError("Traffic or revision changed during verification")
        run(*traffic, "--to-latest")
        if repair:
            if healthy(name, url):
                print(name, "verified live library and noindex")
                return
            if serving(describe()) == candidate["revisionName"]:
                run(*traffic, "--to-revisions", old + "=100")
                raise RuntimeError("Live check failed. Restored previous traffic.")
            raise RuntimeError("Live check failed and traffic changed. Review manually.")
        for _ in range(6):
            if protected(url):
                print(name, url, "verified noindex")
                return
            time.sleep(3)
        raise RuntimeError("Production verification failed. Check the printed rollback command.")
    finally:
        run(*traffic, "--remove-tags", stamp)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--repair", action="store_true", help="Repair Asia and API library loading")
    repair = parser.parse_args().repair
    failed = []
    for service, location in SERVICES.items():
        if repair and service not in TARGETS:
            continue
        print("Checking", service, flush=True)
        try:
            rollout(service, location, repair)
        except Exception as exc:
            print(service, exc)
            failed.append(service)
    if failed:
        raise SystemExit("Needs review: " + ", ".join(failed))
