"""Shared queue helpers for the cloud side of the Voyager desk (gate.py, assetreq.py, inspo.py).

Same pattern as facereq.py: the cloud appends a request to a JSON file in this repo and pushes;
Voyager's desk worker (tools/desk/deskworker.py, running on Voyager-1) answers in a results folder.
Voyager never edits the request files, so a rebase on push is always clean.
"""
import datetime, json, os, subprocess, sys, time, uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def git(*a, check=False):
    r = subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True)
    if check and r.returncode:
        sys.exit(f"git {' '.join(a)} failed: {r.stderr.strip()[-300:]}")
    return r


def pull():
    git("pull", "--rebase", "--autostash", "-q")


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def new_id():
    return datetime.datetime.now().strftime("%m%d-%H%M") + "-" + uuid.uuid4().hex[:4]


def load(path):
    d = json.load(open(path)) if os.path.exists(path) else {"requests": []}
    if isinstance(d, list):
        d = {"requests": d}
    d.setdefault("requests", [])
    return d


def find(d, rid):
    for r in d["requests"]:
        if r.get("id") == rid:
            return r
    sys.exit(f"no request {rid}")


def push(paths, msg):
    """Commit the given paths and push to main, rebasing on Voyager's result commits if needed."""
    git("add", *paths)
    if git("diff", "--cached", "--quiet").returncode == 0:
        return
    git("commit", "-q", "-m", msg, "--", *paths)
    for attempt in range(4):
        if git("push", "-q", "origin", "HEAD:main").returncode == 0:
            return
        if git("pull", "--rebase", "--autostash", "-q").returncode:
            git("rebase", "--abort")
            sys.exit(f"rebase conflict on {paths} (another run edited it): pull, then re-run")
        time.sleep(2 + attempt * 3)
    sys.exit("push failed 4 times")


def save_push(path, d, msg, extra=()):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump(d, open(path, "w"), indent=1, ensure_ascii=False)
    push([path, *extra], msg)


def wait_for(res_path, want_round, timeout, what):
    """Poll GitHub until Voyager's result file reaches want_round. Returns the result dict."""
    deadline = time.time() + timeout
    while True:
        pull()
        res = json.load(open(res_path)) if os.path.exists(res_path) else {}
        if res.get("round", 0) >= want_round:
            return res
        if time.time() > deadline:
            sys.exit(f"TIMEOUT: Voyager has not answered {what} in {timeout}s (Spark off or busy). "
                     "Don't block the run: carry on without it and say so in the pitch.")
        time.sleep(15)
