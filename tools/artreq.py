#!/usr/bin/env python3
"""Ask Voyager to MAKE background art: ~20 AI-generated options for a news card or a YouTube thumbnail,
ranked top 3 against our banger cards. Use it when no real photo sells the take (a concept, a metaphor,
a scene that can't be photographed, an absurd what-if), never as a stand-in for a real event photo.

Model: Z-Image-Turbo on Voyager-1 (Apache 2.0, fine for paid and monetized posts). Voyager's local qwen
writes 5 concepts from your direction (or uses your --prompts), renders ~20, qwen vision scores them,
then the brain picks the top 3 next to scan/bangers.json.

  python3 tools/artreq.py ask --subject "a graphics card melting into a puddle on a desk" \
        --direction "overheating disaster, orange glow, dark room, close and dramatic" \
        [--format fb|x|yt] [--story "one line on the story/take"] [--kind scene|object|concept|texture] \
        [--avoid "..."] [--n 20] [--prompts "full prompt 1" "full prompt 2" ...]
                                    -> prints the request id (about 3 to 6 min for 20 options)
  python3 tools/artreq.py wait ID [--timeout 600]   -> top 3 with scores, brain's why, and the contact sheet
  python3 tools/artreq.py more ID --feedback "too busy, want one clean object and more empty space up top"
  python3 tools/artreq.py done ID [--pick assets/art/<id>/r1a.jpg]
  python3 tools/artreq.py list

Rules (Voyager enforces them too):
- Never a real person. Faces come from facereq.py / the face library. A request naming anyone in
  assets/faces/people.json is refused. Generated people are anonymous only (from behind, silhouette, hands).
- No text or logos in the art; the card adds the headline and real logos on top.
- Never present AI art as a photo of a real event. Products: prefer the real press shot (assetreq.py).
Files: assets/art/<id>/r<round><a|b|c>.jpg (top 3) + r<round>-sheet.jpg (every option, numbered).
Judge on the built card, not the thumbnail. Max 3 rounds. Log vars.bg_source: ai-art and
vars.art_req: {id, rounds, pick}.
"""
import argparse, json, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from deskq import ROOT, pull, now, new_id, load, find, save_push, wait_for  # noqa: E402

REQS = os.path.join(ROOT, "scan", "art-requests.json")
RES = os.path.join(ROOT, "scan", "art-results")
KINDS = ["scene", "object", "concept", "texture", "other"]


def people_hit(text):
    p = os.path.join(ROOT, "assets", "faces", "people.json")
    if not os.path.exists(p):
        return None
    t = " " + "".join(c if c.isalnum() else " " for c in text.lower()) + " "
    for x in json.load(open(p)).get("people", []):
        for n in [x["slug"].replace("-", " ")] + [a for a in x.get("aliases", []) if len(a) > 3 and not a.lower().endswith(" ceo")]:
            if f" {n.lower()} " in t:
                return n
    return None


def ask(a):
    who = people_hit(" ".join([a.subject, a.direction] + (a.prompts or [])))
    if who:
        sys.exit(f"names a real person ({who}): AI art never shows real people. Use tools/facereq.py for faces.")
    pull()
    d = load(REQS)
    rid = new_id()
    d["requests"].append({
        "id": rid, "kind": a.kind, "format": a.format, "subject": a.subject, "direction": a.direction,
        "story": a.story or "", "avoid": a.avoid or "", "prompts": a.prompts or [], "n": a.n,
        "round": 1, "feedback": "", "status": "open", "created": now()})
    save_push(REQS, d, f"art request {rid}: {a.format} / {a.subject[:60]}")
    print(rid)


def show(res, rnd):
    rr = next((x for x in res.get("rounds", []) if x.get("round") == rnd), None)
    if not rr:
        return
    if rr.get("refused"):
        print("REFUSED:", rr["refused"])
        return
    print(f"round {rnd}: made {rr.get('generated')} with {rr.get('model')}, {rr.get('eligible')} cleared the bar, "
          f"best {rr.get('best_score')}, brain: {rr.get('brain')}  ({rr.get('secs')}s)")
    if rr.get("sheet"):
        print("all options:", rr["sheet"])
    if rr.get("advice"):
        print("brain's advice for a next round:", rr["advice"])
    if not rr.get("candidates"):
        print("NOTHING GOOD: try `more` with sharper direction or your own --prompts, or fall back.")
    for c in rr.get("candidates", []):
        print(json.dumps({k: c.get(k) for k in ("file", "rank", "score", "match", "scroll_stop", "clean",
                                                "headline_room", "note", "brain_why", "concept")}, ensure_ascii=False))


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
    if a.prompts and people_hit(" ".join(a.prompts)):
        sys.exit("a prompt names a real person: not allowed")
    r["round"] += 1
    r["feedback"] = a.feedback
    if a.direction:
        r["direction"] = a.direction
    if a.avoid:
        r["avoid"] = (r.get("avoid", "") + "; " + a.avoid).strip("; ")
    if a.prompts is not None:
        r["prompts"] = a.prompts
    r["status"] = "open"
    save_push(REQS, d, f"art request {a.id}: round {r['round']}")
    print(f"{a.id} round {r['round']}")


def done(a):
    pull()
    d = load(REQS)
    r = find(d, a.id)
    r["status"] = "done"
    r["closed"] = now()
    if a.pick:
        r["picked"] = a.pick
    save_push(REQS, d, f"art request {a.id}: done")
    print("closed", a.id)


def lst(a):
    pull()
    for r in load(REQS)["requests"]:
        if r.get("status") == "open":
            p = os.path.join(RES, f"{r['id']}.json")
            got = json.load(open(p)).get("round", 0) if os.path.exists(p) else 0
            print(f"{r['id']}  {r['format']} / {r['subject'][:50]}  round {r['round']} (answered {got})")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("ask"); p.add_argument("--subject", required=True); p.add_argument("--direction", required=True)
    p.add_argument("--format", default="fb", choices=["fb", "x", "yt"]); p.add_argument("--kind", default="scene", choices=KINDS)
    p.add_argument("--story"); p.add_argument("--avoid"); p.add_argument("--n", type=int, default=20)
    p.add_argument("--prompts", nargs="*"); p.set_defaults(f=ask)
    p = sp.add_parser("wait"); p.add_argument("id"); p.add_argument("--timeout", type=int, default=600); p.set_defaults(f=wait)
    p = sp.add_parser("more"); p.add_argument("id"); p.add_argument("--feedback", required=True)
    p.add_argument("--direction"); p.add_argument("--avoid"); p.add_argument("--prompts", nargs="*")
    p.add_argument("--force", action="store_true"); p.set_defaults(f=more)
    p = sp.add_parser("done"); p.add_argument("id"); p.add_argument("--pick"); p.set_defaults(f=done)
    p = sp.add_parser("list"); p.set_defaults(f=lst)
    a = ap.parse_args()
    a.f(a)
