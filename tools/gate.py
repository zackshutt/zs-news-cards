#!/usr/bin/env python3
"""Pre-post gate: Voyager's brain scores a finished draft card against what has won before.

Zack, Dec 2, 2026: "how proactive can we be to only put out bangers on fb using the spark and claude
to work together back and forth". After the card passes the layout scan, QC and banger check, and
BEFORE pitching it, ask the brain (Nemotron VL on Voyager-2, through the desk worker on Voyager-1)
for an independent read. It sees the draft next to our FB bangers and the best recent competitor
posts (scan/inspo/), scores five checks (story 0-4, subject, receipt, headline, punch 0-2), and names the fixes.

  python3 tools/gate.py ask --card 2026-12-03-foo-fb.png [--platform fb] --headline "..." --take "..." \
        [--story "one line: what happened"] [--slug foo] [--bg-source face-req] [--lane steam-valve]
                                  -> commits the card if needed, prints the gate id
  python3 tools/gate.py wait ID [--timeout 420]
                                  -> prints score, verdict, checks, fixes, and what to do (by mode)
  python3 tools/gate.py list      open gate requests
  python3 tools/gate.py calib     joins gate scores with real results in scan/judge/cards.jsonl

Mode and bar live in scan/gate/config.json (Voyager never edits it). Zack picked enforce, bar 8 (Dec 2):
  shadow  : score is logged and shown in the pitch; nothing is blocked (default until Zack says go)
  enforce : below the bar -> apply the fixes and re-ask (max 2 reworks), still below -> skip the story
  hold    : below the bar -> pitch it to Zack as "held: below the bar" and let him call it
Log the result on the post as vars.gate = {id, score, verdict, mode}.
"""
import argparse, json, os, statistics, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from deskq import ROOT, git, pull, now, new_id, load, find, save_push, wait_for  # noqa: E402

REQS = os.path.join(ROOT, "scan", "gate", "requests.json")
RES = os.path.join(ROOT, "scan", "gate", "results")
CONF = os.path.join(ROOT, "scan", "gate", "config.json")


def conf():
    c = {"mode": "shadow", "bar": 7.0, "max_reworks": 2}
    if os.path.exists(CONF):
        c.update(json.load(open(CONF)))
    return c


def ask(a):
    pull()
    card = os.path.relpath(os.path.abspath(a.card), ROOT)
    if card.startswith("..") or not os.path.exists(os.path.join(ROOT, card)):
        sys.exit(f"card must be a file inside the repo: {a.card}")
    extra = []
    if git("ls-files", "--error-unmatch", card).returncode or git("diff", "--quiet", "--", card).returncode:
        extra.append(card)  # Voyager reads the card from GitHub, so it has to be pushed
    d = load(REQS)
    rid = new_id()
    d["requests"].append({
        "id": rid, "platform": a.platform, "card": card, "slug": a.slug or "",
        "headline": a.headline, "take": a.take or "", "story": a.story or "",
        "bg_source": a.bg_source or "", "lane": a.lane or "", "round": 1,
        "status": "open", "mode": conf()["mode"], "created": now()})
    save_push(REQS, d, f"gate {rid}: {os.path.basename(card)}", extra)
    print(rid)


def verdict_line(res, c):
    s = res.get("score")
    if s is None:
        return "NO SCORE (brain error). Treat as not gated; say so in the pitch."
    ok = s >= c["bar"]
    if c["mode"] == "shadow":
        return f"SHADOW MODE: {'above' if ok else 'below'} the bar ({s} vs {c['bar']}). Post as usual; put the score in the pitch and vars.gate."
    if ok:
        return f"PASS ({s} >= {c['bar']}). Pitch it."
    if c["mode"] == "hold":
        return f"HOLD ({s} < {c['bar']}). Pitch it to Zack marked 'held: below the bar' with the fixes, and let him call it."
    return (f"BELOW THE BAR ({s} < {c['bar']}). Apply the fixes, rebuild, and `gate.py ask` again "
            f"(max {c['max_reworks']} reworks). Still below after that: skip this story and say so.")


def wait(a):
    r = find(load(REQS), a.id)
    res = wait_for(os.path.join(RES, f"{a.id}.json"), r["round"], a.timeout, f"gate {a.id}")
    c = conf()
    keys = ("score", "verdict", "one_line", "checks", "fixes", "closest_reference", "secs")
    print(json.dumps({k: res.get(k) for k in keys}, indent=1, ensure_ascii=False))
    print(verdict_line(res, c))


def lst(a):
    pull()
    for r in load(REQS)["requests"]:
        p = os.path.join(RES, f"{r['id']}.json")
        got = json.load(open(p)) if os.path.exists(p) else {}
        print(f"{r['id']}  {r['card']}  score {got.get('score', '-')}  {got.get('verdict', 'waiting')}")


def calib(a):
    """How well does the gate score predict real results? Joins by card file, then slug."""
    pull()
    rows = []
    cards_p = os.path.join(ROOT, "scan", "judge", "cards.jsonl")
    cards = [json.loads(x) for x in open(cards_p) if x.strip()] if os.path.exists(cards_p) else []
    by_img = {c.get("image"): c for c in cards if c.get("platform") == "fb"}
    by_slug = {c.get("slug"): c for c in cards if c.get("platform") == "fb"}
    for r in load(REQS)["requests"]:
        p = os.path.join(RES, f"{r['id']}.json")
        if not os.path.exists(p):
            continue
        res = json.load(open(p))
        c = by_img.get(r["card"]) or by_slug.get(r.get("slug"))
        if c and res.get("score") is not None and (c.get("metrics") or {}).get("ratio") is not None:
            rows.append((res["score"], c["metrics"]["ratio"], r["card"]))
    if len(rows) < 3:
        print(f"only {len(rows)} gated cards have results so far; need a few more before setting the bar")
        return
    for s, ratio, card in sorted(rows, reverse=True):
        print(f"{s:4.1f}  {ratio:5.2f}x  {card}")
    xs, ys = [r[0] for r in rows], [r[1] for r in rows]
    try:
        print(f"n={len(rows)}  correlation score vs ratio: {statistics.correlation(xs, ys):.2f}")
    except Exception:
        pass
    for bar in (6, 6.5, 7, 7.5, 8):
        above = [y for x, y in rows if x >= bar]
        below = [y for x, y in rows if x < bar]
        if above and below:
            print(f"bar {bar}: {len(above)} above, median {statistics.median(above):.2f}x | "
                  f"{len(below)} below, median {statistics.median(below):.2f}x")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("ask"); p.add_argument("--card", required=True); p.add_argument("--platform", default="fb", choices=["fb", "x"])
    p.add_argument("--headline", required=True); p.add_argument("--take"); p.add_argument("--story"); p.add_argument("--slug")
    p.add_argument("--bg-source"); p.add_argument("--lane"); p.set_defaults(f=ask)
    p = sp.add_parser("wait"); p.add_argument("id"); p.add_argument("--timeout", type=int, default=420); p.set_defaults(f=wait)
    p = sp.add_parser("list"); p.set_defaults(f=lst)
    p = sp.add_parser("calib"); p.set_defaults(f=calib)
    a = ap.parse_args()
    a.f(a)
