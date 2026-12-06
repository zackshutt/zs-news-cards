#!/usr/bin/env python3
"""Ask Voyager for any image a card needs that isn't a face-library shot: a product, a game moment,
a stage or event photo, a scene, a screenshot of a thing. Same loop as facereq.py (which stays the
tool for a specific person's face).

Cloud card runs never pull real people's photos off the web; if the image may contain people (an
event, a crowd, a stage), it has to come through here or facereq.py, never from the cloud.

  python3 tools/assetreq.py ask --kind product|game|scene|event|screenshot|other \
        --subject "RTX 5090 Founders Edition" --tag fe-hero \
        --direction "the card alone, 3/4 angle, dramatic dark background, fills the frame, no box" \
        [--avoid "renders with text, retailer watermarks, hands"] [--queries "q1" "q2"] \
        [--like scan/inspo/img/<id>.jpg]   (a competitor post whose look we want to match)
        [--url https://outlet/story-or-facebook-post]   (the story's source page: Voyager takes its og:image,
         through the logged-in webdesk browser if the outlet blocks it or it is a facebook.com post. PASS IT.)
                                    -> prints the request id
  python3 tools/assetreq.py wait ID [--timeout 300]   -> candidates with scores + notes
  python3 tools/assetreq.py more ID --feedback "too small in frame, want it closer and lit from the side"
  python3 tools/assetreq.py done ID [--pick assets/req/<id>/r1a.jpg]
  python3 tools/assetreq.py list

Sources (Dec 6): Brave images, plus at once the --url page's og:image, Steam (game kinds) and Wikimedia
Commons; each candidate says which one it came from ("via"). Voyager files its top 3 per round as assets/req/<id>/r<round><a|b|c>.jpg with the source page URL
in scan/asset-results/<id>.json. Judge on the built card, not the thumbnail. Max 3 rounds. Log
vars.bg_source: asset-req and vars.asset_req: {id, rounds, pick}.
"""
import argparse, json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from deskq import ROOT, pull, now, new_id, load, find, save_push, wait_for  # noqa: E402

REQS = os.path.join(ROOT, "scan", "asset-requests.json")
RES = os.path.join(ROOT, "scan", "asset-results")
KINDS = ["product", "game", "scene", "event", "screenshot", "other"]


def norm(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def ask(a):
    pull()
    if a.like and not os.path.exists(os.path.join(ROOT, a.like)):
        sys.exit(f"--like must be a repo path (e.g. scan/inspo/img/<id>.jpg): {a.like}")
    d = load(REQS)
    rid = new_id()
    d["requests"].append({
        "id": rid, "kind": a.kind, "subject": a.subject, "tag": norm(a.tag or a.subject)[:40],
        "direction": a.direction, "avoid": a.avoid or "", "queries": a.queries or [],
        "like": a.like or "", "source_url": a.url or "", "round": 1, "feedback": "", "status": "open", "created": now()})
    save_push(REQS, d, f"asset request {rid}: {a.kind} / {a.subject}")
    print(rid)


def show(res, rnd):
    rr = next((x for x in res.get("rounds", []) if x.get("round") == rnd), None)
    if not rr:
        return
    print(f"round {rnd}: searched {rr.get('searched')} images, {rr.get('passed_gate')} passed the size/sharpness gate, "
          f"{rr.get('scored')} scored, best {rr.get('best_score')}  ({rr.get('secs')}s)")
    if not rr.get("candidates"):
        print("NOTHING GOOD: no image cleared the bar. Try `more` with different direction or queries, or fall back.")
    if rr.get("sources"):
        print("sources:", json.dumps(rr["sources"]))
    for c in rr.get("candidates", []):
        print(json.dumps({k: c.get(k) for k in ("file", "score", "match", "scroll_stop", "clean", "has_people", "note", "via", "source")},
                         ensure_ascii=False))


def wait(a):
    r = find(load(REQS), a.id)
    res = wait_for(os.path.join(RES, f"{a.id}.json"), r["round"], a.timeout, f"round {r['round']} of {a.id}")
    show(res, r["round"])


def more(a):
    pull()
    d = load(REQS)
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
    if a.url:
        r["source_url"] = a.url
    r["status"] = "open"
    save_push(REQS, d, f"asset request {a.id}: round {r['round']}")
    print(f"{a.id} round {r['round']}")


def done(a):
    pull()
    d = load(REQS)
    r = find(d, a.id)
    r["status"] = "done"
    r["closed"] = now()
    if a.pick:
        r["picked"] = a.pick
    save_push(REQS, d, f"asset request {a.id}: done")
    print("closed", a.id)


def lst(a):
    pull()
    for r in load(REQS)["requests"]:
        if r.get("status") == "open":
            p = os.path.join(RES, f"{r['id']}.json")
            got = json.load(open(p)).get("round", 0) if os.path.exists(p) else 0
            print(f"{r['id']}  {r['kind']} / {r['subject']}  round {r['round']} (answered {got})  {r['direction'][:60]}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("ask"); p.add_argument("--kind", required=True, choices=KINDS); p.add_argument("--subject", required=True)
    p.add_argument("--tag"); p.add_argument("--direction", required=True); p.add_argument("--avoid")
    p.add_argument("--queries", nargs="*"); p.add_argument("--like"); p.add_argument("--url"); p.set_defaults(f=ask)
    p = sp.add_parser("wait"); p.add_argument("id"); p.add_argument("--timeout", type=int, default=300); p.set_defaults(f=wait)
    p = sp.add_parser("more"); p.add_argument("id"); p.add_argument("--feedback", required=True)
    p.add_argument("--direction"); p.add_argument("--avoid"); p.add_argument("--queries", nargs="*")
    p.add_argument("--url"); p.add_argument("--force", action="store_true"); p.set_defaults(f=more)
    p = sp.add_parser("done"); p.add_argument("id"); p.add_argument("--pick"); p.set_defaults(f=done)
    p = sp.add_parser("list"); p.set_defaults(f=lst)
    a = ap.parse_args()
    a.f(a)
