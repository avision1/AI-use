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


def rollout(name, region):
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
    if protected(url):
        print(name, "already sends noindex")
        return
    old = serving(service)
    revision = json.loads(run("gcloud", "run", "revisions", "describe", old, *flags, "--format=json"))
    image = revision["status"]["imageDigest"]
    host = region + "-docker.pkg.dev"
    repo = f"{host}/{PROJECT}/cloud-run-source-deploy/{name}"
    if not image.startswith(repo + "@sha256:") or len(revision["spec"]["containers"]) != 1:
        raise ValueError("Unexpected production image or container layout")
    stamp = "ni" + str(int(time.time()))
    updated = repo + ":" + stamp
    run("gcloud", "auth", "configure-docker", host, "--quiet")
    run("docker", "pull", image)
    with tempfile.TemporaryDirectory() as tmp:
        path = "/workspace/main.py"
        container = run("docker", "create", image)
        source = Path(tmp) / "patched.py"
        try:
            run("docker", "cp", container + ":" + path, str(source))
        finally:
            run("docker", "rm", container)
        source.write_text(patch(source.read_text()))
        source.chmod(0o644)
        (Path(tmp) / "Dockerfile").write_text(f"FROM {image}\nCOPY patched.py {path}\n")
        run("docker", "build", "-t", updated, tmp)
        run("docker", "push", updated)
    if serving(describe()) != old:
        raise ValueError("Production changed during build")
    traffic = ["gcloud", "run", "services", "update-traffic", name, *flags]
    print("Rollback:", shlex.join(traffic + ["--to-revisions", old + "=100"]), flush=True)
    run("gcloud", "run", "services", "update", name, *flags,
        "--image", updated, "--no-traffic", "--tag", stamp)
    candidate, = [t for t in describe()["status"]["traffic"] if t.get("tag") == stamp]
    try:
        for _ in range(6):
            if protected(candidate["url"]):
                break
            time.sleep(3)
        else:
            raise RuntimeError("Staged header check failed")
        status = describe()["status"]
        if status["latestReadyRevisionName"] != candidate["revisionName"] or not any(
                t.get("revisionName") == old and t.get("percent") == 100 for t in status["traffic"]):
            raise RuntimeError("Traffic or revision changed during verification")
        run(*traffic, "--to-latest")
        for _ in range(6):
            if protected(url):
                print(name, url, "verified noindex")
                return
            time.sleep(3)
        raise RuntimeError("Production verification failed. Check the printed rollback command.")
    finally:
        run(*traffic, "--remove-tags", stamp)


if __name__ == "__main__":
    failed = []
    for service, location in SERVICES.items():
        print("Checking", service, flush=True)
        try:
            rollout(service, location)
        except Exception as exc:
            print(service, exc)
            failed.append(service)
    if failed:
        raise SystemExit("Needs review: " + ", ".join(failed))
