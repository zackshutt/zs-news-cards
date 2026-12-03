#!/usr/bin/env python3
"""Competitor watch: what's winning on other tech/gaming pages, and why.

Daily, a cloud run reads the pages in scan/inspo/pages.json (FB pages in Zack's Chrome, read like a
person scrolling; X accounts through the X API), and logs each post that is clearly beating its page's
normal numbers. The cloud logs only the post URL, the image URL, the text and the numbers. Voyager's
desk worker downloads the image (people photos are Voyager's job), has the brain break down why it
works, keeps a phone-size copy in scan/inspo/img/<id>.jpg for reference, and writes
scan/inspo/breakdowns.jsonl. These images are reference only: never put one on a ZS card.

  python3 tools/inspo.py add --page "VideoCardz" --platform fb --url POST_URL --image-url IMG_URL \
        --text "post text / headline" --reactions 4200 --comments 310 --shares 120 \
        [--views N] [--page-median 600] [--posted-at 2026-12-02T15:00Z]
        (X: --likes --reposts --replies --quotes --bookmarks --impressions instead of reactions/comments/shares)
  python3 tools/inspo.py add-json FILE.json     a list of the same fields (keys as above, snake_case)
  python3 tools/inspo.py add-fb --page "VideoCardz" FILE   FILE = what tools/inspo_fb.js returned on that
                                  page; keeps posts at 2.5x+ the page's median (150+ engagements), top 3
  python3 tools/inspo.py top [--days 7] [--n 15]
                                  -> best posts by ratio with Voyager's breakdowns: the input for design moves
  python3 tools/inspo.py pending  posts Voyager hasn't broken down yet
"""
import argparse, datetime, hashlib, json, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from deskq import ROOT, pull, now, push  # noqa: E402

DIR = os.path.join(ROOT, "scan", "inspo")
QUEUE = os.path.join(DIR, "queue.jsonl")
BREAK = os.path.join(DIR, "breakdowns.jsonl")
METRICS = ("reactions", "comments", "shares", "views", "likes", "reposts", "replies", "quotes", "bookmarks", "impressions")


def jl(path):
    if not os.path.exists(path):
        return []
    out = []
    for ln in open(path, encoding="utf-8"):
        if ln.strip():
            try:
                out.append(json.loads(ln))
            except ValueError:
                pass
    return out


def row_from(d):
    url = d.get("url") or d.get("post_url")
    if not url:
        sys.exit("each post needs url")
    m = {k: int(d[k]) for k in METRICS if d.get(k) not in (None, "")}
    eng = (m.get("reactions", 0) + m.get("comments", 0) + m.get("shares", 0)) if d.get("platform", "fb") == "fb" else m.get("likes", 0)
    med = d.get("page_median")
    return {
        "id": hashlib.sha1(url.encode()).hexdigest()[:10], "page": d["page"], "platform": d.get("platform", "fb"),
        "url": url, "image_url": d.get("image_url") or "", "text": (d.get("text") or "")[:600],
        "posted_at": d.get("posted_at") or "", "metrics": m, "eng": eng,
        "page_median": med, "ratio": round(eng / float(med), 2) if med else None, "added": now()}


def add_rows(rows):
    pull()
    have = {r["id"] for r in jl(QUEUE)}
    new = [r for r in rows if r["id"] not in have]
    if not new:
        print("nothing new")
        return
    os.makedirs(DIR, exist_ok=True)
    with open(QUEUE, "a", encoding="utf-8") as f:
        for r in new:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    push([QUEUE], f"inspo: {len(new)} competitor posts for Voyager")
    for r in new:
        print(r["id"], r["page"], r["eng"], r["ratio"])


def add(a):
    d = {k: v for k, v in vars(a).items() if k not in ("f", "cmd")}
    add_rows([row_from(d)])


def add_json(a):
    add_rows([row_from(d) for d in json.load(open(a.file))])


def add_fb(a):
    """Decode what tools/inspo_fb.js returned for one page, pick its standouts, queue them for Voyager."""
    import statistics
    raw = open(a.file, encoding="utf-8").read().strip().strip('"')
    raw = raw.replace("~E~", "=").replace("~A~", "&").replace("~Q~", "?").replace('\\"', '"')
    d = json.loads(raw)
    posts = d["posts"] if isinstance(d, dict) else d
    for p in posts:
        p["eng"] = (p.get("reactions") or 0) + (p.get("comments") or 0) + (p.get("shares") or 0)
    n = d.get("n", len(posts)) if isinstance(d, dict) else len(posts)
    if n < 5:
        print(f"{a.page}: only {n} image posts seen, too few to judge what's above normal; skipped")
        return
    med = max(d.get("median") if isinstance(d, dict) and "median" in d else statistics.median(p["eng"] for p in posts), 1)
    wins = sorted([p for p in posts if p["eng"] >= a.min_ratio * med and p["eng"] >= a.min_eng],
                  key=lambda p: p["eng"], reverse=True)[:a.max]
    print(f"{a.page}: {n} image posts, median {med:g} engagements, {len(wins)} standouts")
    if wins:
        add_rows([row_from({**p, "page": a.page, "platform": "fb", "page_median": med}) for p in wins])


def top(a):
    pull()
    cut = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=a.days)).isoformat()
    bd = {b["id"]: b for b in jl(BREAK)}
    rows = [r for r in jl(QUEUE) if r.get("added", "") >= cut[:19]]
    rows.sort(key=lambda r: (r.get("ratio") or 0, r.get("eng") or 0), reverse=True)
    for r in rows[:a.n]:
        b = bd.get(r["id"], {})
        print(f"\n## {r['page']} ({r['platform']}) {r['eng']} eng, {r.get('ratio')}x page median  {r['url']}")
        print(f"   text: {r['text'][:160]}")
        if b.get("image"):
            print(f"   image: {b['image']}")
        br = b.get("breakdown") or {}
        for k in ("subject", "layout", "hook_type", "why_it_works", "steal_this", "avoid"):
            if br.get(k):
                print(f"   {k}: {br[k]}")
        if not b:
            print("   (Voyager hasn't broken this one down yet)")


def pending(a):
    pull()
    done = {b["id"] for b in jl(BREAK)}
    for r in jl(QUEUE):
        if r["id"] not in done:
            print(r["id"], r["page"], r["url"])


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("add"); p.add_argument("--page", required=True); p.add_argument("--platform", default="fb", choices=["fb", "x"])
    p.add_argument("--url", required=True); p.add_argument("--image-url"); p.add_argument("--text")
    p.add_argument("--posted-at"); p.add_argument("--page-median", type=float)
    for k in METRICS:
        p.add_argument("--" + k, type=int)
    p.set_defaults(f=add)
    p = sp.add_parser("add-json"); p.add_argument("file"); p.set_defaults(f=add_json)
    p = sp.add_parser("add-fb"); p.add_argument("--page", required=True); p.add_argument("file")
    p.add_argument("--min-ratio", type=float, default=2.5); p.add_argument("--min-eng", type=int, default=150)
    p.add_argument("--max", type=int, default=3); p.set_defaults(f=add_fb)
    p = sp.add_parser("top"); p.add_argument("--days", type=int, default=7); p.add_argument("--n", type=int, default=15); p.set_defaults(f=top)
    p = sp.add_parser("pending"); p.set_defaults(f=pending)
    a = ap.parse_args()
    a.f(a)
