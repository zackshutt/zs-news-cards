#!/usr/bin/env python3
"""velocity_merge (Dec 21, 2026): one ranked velocity list from every source.

  python3 tools/desk/velocity_merge.py

Reads scan/inspo/velocity-latest.json (Voyager-1: listed FB pages + home feed) and scan/inspo/social-velocity.json
(Reddit + X, from social_velocity.py), groups posts about the same story, writes scan/inspo/velocity-all.json and prints
it. Rank = how many different outlets carry the story (IGN on FB and IGN on X count once), then the strongest post's gain over its
own source's bar. Raw gains aren't comparable across sites, so never sort them against each other directly.
A source that is missing or stale is named in `health`; the others still count.
"""
import datetime as dt, json, os, re

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "scan", "inspo")
BAR = {"fb": 500, "feed": 1000, "public": 1000, "reddit": 1000, "x": 1000}
MAX_AGE_MIN = 90
STOP = set("the a an of to in on for and is are be by with your you it this that from at as now just new has have was its "
           "after over his her their they will can not but all out more than who what when how why about into game games "
           "gaming says said".split())


def words(t):
    return {w for w in re.findall(r"[a-z0-9]+", (t or "").lower()) if w not in STOP and (len(w) > 2 or w.isdigit())}


def same_post(h, posts):
    """The same Facebook post found by the logged-in read and the no-login one: keep one."""
    f = {"fb", "feed", "public"}
    a = h["text_head"][:32].lower()
    return h["source"] in f and len(a) >= 20 and any(
        p["source"] in f and outlet(p["page"]) == outlet(h["page"]) and p["text_head"][:32].lower() == a for p in posts)


def load(name, health):
    try:
        d = json.load(open(os.path.join(ROOT, name)))
    except (OSError, ValueError) as e:
        health.append(f"{name}: missing or unreadable ({type(e).__name__})")
        return None
    age = (dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(d["at"])).total_seconds() / 60
    if age > MAX_AGE_MIN:
        health.append(f"{name}: stale, {age:.0f} min old")
        return None
    health.extend(f"{name}: {e}" for e in d.get("errors") or [])
    return d


def log_new(pub):
    """New no-login hits join the box's hit log, so the lane's 24 h backlog holds hits from every read."""
    if not pub:
        return
    path = os.path.join(ROOT, "velocity-log.jsonl")
    have = {json.loads(x).get("url") for x in open(path, encoding="utf-8")} if os.path.exists(path) else set()
    keys = ("source", "age_h", "page", "url", "text_head", "eng", "gain_4h", "gain_1h", "new_hit", "id")
    with open(path, "a", encoding="utf-8") as f:
        for h in pub["hits"]:
            if h.get("new_hit") and h["url"] not in have:
                f.write(json.dumps({"at": pub["at"], **{k: h.get(k) for k in keys}}, ensure_ascii=False) + "\n")


def same_story(a, b):
    both = a & b
    return len(both) >= 3 and len(both) / max(1, min(len(a), len(b))) >= 0.5


def outlet(page):
    """'IGN', '@IGN' -> 'ign'; 'The Verge', '@TheVerge' -> 'theverge'; subs stay per sub."""
    return re.sub(r"[^a-z0-9/]", "", page.lower())


def merge(docs):
    groups = []
    hits = [h for d in docs if d for h in d.get("hits", [])]
    for h in hits:
        h.setdefault("source", "fb")
        h["x_bar"] = round(h["gain_4h"] / BAR[h["source"]], 1)
    for h in sorted(hits, key=lambda h: -h["x_bar"]):
        w = words(h.get("story")) | words(h.get("text_head"))
        for g in groups:
            if any(same_story(w, o) for o in g["words"]) or same_post(h, g["posts"]):
                if same_post(h, g["posts"]):
                    break
                g["posts"].append(h)
                g["words"].append(w)
                break
        else:
            groups.append({"words": [w], "posts": [h]})
    out = []
    for g in groups:
        top = g["posts"][0]
        out.append({"story": top.get("story") or top["text_head"], "sources": sorted({p["source"] for p in g["posts"]}),
                    "outlets": len({outlet(p["page"]) for p in g["posts"]}), "x_bar": top["x_bar"], "posts": g["posts"]})
    out.sort(key=lambda g: (-g["outlets"], -g["x_bar"]))
    return out


def main():
    health = []
    docs = [load("velocity-latest.json", health), load("social-velocity.json", health)]
    if os.path.exists(os.path.join(ROOT, "fb-public.json")):   # Dec 22: hourly no-login page read (fb_public.py)
        pub = load("fb-public.json", health)
        docs.append(pub)
        log_new(pub)
    stories = merge(docs)
    json.dump({"at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "health": health, "stories": stories},
              open(os.path.join(ROOT, "velocity-all.json"), "w"), ensure_ascii=False, indent=1)
    for h in health:
        print("HEALTH", h)
    for i, g in enumerate(stories, 1):
        print(f"{i}. [{'+'.join(g['sources'])}] {g['x_bar']}x bar  {g['story'][:110]}")
        for p in g["posts"]:
            print(f"     {p['source']:<6} {p['page']:<24} +{p['gain_4h']}/4h  {p['url']}")
    print(len(stories), "stories at velocity")


if __name__ == "__main__":
    main()
