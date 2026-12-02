#!/usr/bin/env python3
"""Ask Voyager (Zack's DGX Spark) for a specific photo of a person, judge what comes back, ask again.

The cloud card run never pulls a real person's photo off the web itself. Voyager does the sourcing:
it watches scan/face-requests.json about once a minute, searches, runs its face gate and a local
vision model against Claude's direction, files its top 3 shots into assets/faces/<slug>/ as
<tag>-r<round><a|b|c>.jpg and writes scan/face-results/<id>.json with scores and notes.

  python3 tools/facereq.py ask --person "Jensen Huang" --tag shrug \
        --direction "mid-shrug on stage, palms up, half-smile, like he's admitting the price is wild" \
        [--avoid "holding a GPU, leather jacket logo close-up"] [--queries "q1" "q2"]
                                    -> prints the request id
  python3 tools/facereq.py wait ID [--timeout 300]
                                    -> waits for Voyager's answer to the current round, prints candidates
  python3 tools/facereq.py more ID --feedback "too smiley, want genuinely caught off guard"
                                    -> next round with feedback (skips photos already shown)
  python3 tools/facereq.py done ID [--pick assets/faces/jensen-huang/shrug-r2b.jpg]
  python3 tools/facereq.py list     open requests

After `wait`, build the card with each candidate (faces.py bg <slug> --tag <tag>-r1a ...) and
judge the full card, not just the photo. Max 3 rounds per request; then fall back.
"""
import argparse, datetime, json, os, re, subprocess, sys, time, uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REQS = os.path.join(ROOT, "scan", "face-requests.json")
RES = os.path.join(ROOT, "scan", "face-results")
sys.path.insert(0, os.path.join(ROOT, "tools"))


def norm(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def slug_for(name):
    try:
        from faces import resolve
        return resolve(name)
    except Exception:
        return norm(name)


def git(*a, check=False):
    r = subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True)
    if check and r.returncode:
        sys.exit(f"git {' '.join(a)} failed: {r.stderr.strip()[-300:]}")
    return r


def pull():
    git("pull", "--rebase", "--autostash", "-q")


def load():
    d = json.load(open(REQS)) if os.path.exists(REQS) else {"requests": []}
    if isinstance(d, list):
        d = {"requests": d}
    d.setdefault("requests", [])
    return d


def save_push(d, msg):
    json.dump(d, open(REQS, "w"), indent=1)
    git("add", REQS)
    if git("diff", "--cached", "--quiet").returncode == 0:
        return
    git("commit", "-q", "-m", msg, "--", REQS)
    for attempt in range(4):
        if git("push", "-q", "origin", "HEAD:main").returncode == 0:
            return
        # Voyager pushed results meanwhile (it never edits face-requests.json), so a rebase is clean
        if git("pull", "--rebase", "--autostash", "-q").returncode:
            git("rebase", "--abort")
            sys.exit("rebase conflict on face-requests.json (another run edited it): pull, then re-run")
        time.sleep(2 + attempt * 3)
    sys.exit("push failed 4 times")


def find(d, rid):
    for r in d["requests"]:
        if r.get("id") == rid:
            return r
    sys.exit(f"no request {rid}")


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def ask(a):
    pull()
    d = load()
    rid = datetime.datetime.now().strftime("%m%d-%H%M") + "-" + uuid.uuid4().hex[:4]
    d["requests"].append({
        "id": rid, "person": a.person, "slug": slug_for(a.person), "tag": norm(a.tag),
        "direction": a.direction, "avoid": a.avoid or "", "queries": a.queries or [],
        "round": 1, "feedback": "", "status": "open", "created": now()})
    save_push(d, f"face request {rid}: {a.person} / {a.tag}")
    print(rid)


def show(res, rnd):
    rr = next((x for x in res.get("rounds", []) if x.get("round") == rnd), None)
    if not rr:
        return False
    print(f"round {rnd}: searched {rr.get('searched')} images, {rr.get('passed_gate')} passed the face gate, "
          f"{rr.get('scored')} scored, best {rr.get('best_score')}  ({rr.get('secs')}s)")
    cands = rr.get("candidates", [])
    if not cands:
        print("NOTHING GOOD: no shot cleared the bar. Try `more` with different direction or queries, or fall back.")
    for c in cands:
        print(json.dumps({k: c.get(k) for k in ("file", "tag", "score", "expression_match", "scroll_stop", "clean", "note", "source")}))
    return True


def wait(a):
    deadline = time.time() + a.timeout
    while True:
        pull()
        r = find(load(), a.id)
        p = os.path.join(RES, f"{a.id}.json")
        res = json.load(open(p)) if os.path.exists(p) else {}
        if res.get("round", 0) >= r["round"]:
            show(res, r["round"])
            return
        if time.time() > deadline:
            sys.exit(f"TIMEOUT: Voyager has not answered round {r['round']} of {a.id} in {a.timeout}s "
                     "(Spark may be off or busy). Build the logo / hardware / scene version instead.")
        time.sleep(20)


def more(a):
    pull()
    d = load()
    r = find(d, a.id)
    if r["round"] >= 3 and not a.force:
        sys.exit("already 3 rounds: close it (`done`) and fall back, or pass --force")
    r["round"] += 1
    r["feedback"] = a.feedback
    if a.direction:
        r["direction"] = a.direction
    if a.avoid:
        r["avoid"] = (r.get("avoid", "") + "; " + a.avoid).strip("; ")
    if a.queries:
        r["queries"] = a.queries
    r["status"] = "open"
    save_push(d, f"face request {a.id}: round {r['round']}")
    print(f"{a.id} round {r['round']}")


def done(a):
    pull()
    d = load()
    r = find(d, a.id)
    r["status"] = "done"
    r["closed"] = now()
    if a.pick:
        r["picked"] = a.pick
    save_push(d, f"face request {a.id}: done" + (f" ({os.path.basename(a.pick)})" if a.pick else ""))
    print("closed", a.id)


def lst(a):
    pull()
    for r in load()["requests"]:
        if r.get("id") and r.get("status") == "open":
            p = os.path.join(RES, f"{r['id']}.json")
            got = json.load(open(p)).get("round", 0) if os.path.exists(p) else 0
            print(f"{r['id']}  {r['person']} / {r['tag']}  round {r['round']} (answered {got})  {r['direction'][:60]}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("ask"); p.add_argument("--person", required=True); p.add_argument("--tag", required=True)
    p.add_argument("--direction", required=True); p.add_argument("--avoid"); p.add_argument("--queries", nargs="*")
    p.set_defaults(f=ask)
    p = sp.add_parser("wait"); p.add_argument("id"); p.add_argument("--timeout", type=int, default=300); p.set_defaults(f=wait)
    p = sp.add_parser("more"); p.add_argument("id"); p.add_argument("--feedback", required=True)
    p.add_argument("--direction"); p.add_argument("--avoid"); p.add_argument("--queries", nargs="*")
    p.add_argument("--force", action="store_true"); p.set_defaults(f=more)
    p = sp.add_parser("done"); p.add_argument("id"); p.add_argument("--pick"); p.set_defaults(f=done)
    p = sp.add_parser("list"); p.set_defaults(f=lst)
    a = ap.parse_args()
    a.f(a)
