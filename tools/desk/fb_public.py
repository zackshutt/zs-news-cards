# fb_public (Dec 22, 2026): hourly read of PUBLIC Facebook pages with no login, so Zack's own account is never used for it.
# HOW: paste this whole file into ONE Composio COMPOSIO_REMOTE_WORKBENCH cell (about 30 s, read-only). The cell's last value is one
# JSON object: save it as scan/inspo/fb-public.json, then: python3 tools/desk/velocity_merge.py
# Runs on ScrapeCreators through Composio, paid per call. MAX_CALLS caps a run; MONTH_CALLS is the hard monthly stop (the
# running total lives in fb-public.json `month_calls`, and the read refuses to run past it). Failed calls are never retried.
# Raise MAX_CALLS or the runs a day only where the hit log shows it catches more hits; never raise MONTH_CALLS without Zack.
# A call returns 3 posts, newest first, with exact post time and counts. The list misses some posts (the Dec 22 PlayStation one,
# for example), so the 5 logged-in reads a day stay; hits they found are re-measured here by their own link.
# HIT: under 24 h old and (1,000+ engagement per 4 h over its life with 500+ total, or 400+ gained per hour since the last read).
import concurrent.futures as cf, datetime as dt, json, re, requests

MAX_CALLS = 36
MONTH_CALLS = 90000
PER_CALL = 3
RAW = "https://raw.githubusercontent.com/zackshutt/zs-news-cards/main/"
FB = "https://www.facebook.com/"
# (name, page link, calls per run). 2 calls for the pages that post several times an hour.
# Dec 24: Apex Gaming, Gamer Things, TCMFGames (found in the home feed) replaced eTeknix, Tom's Hardware, Insider Gaming, which had
# no hits in the log; those three are still in the 5 logged-in reads. Sixteen 50 Plays returns nothing without a login.
# Dec 26 (3-day read): most in-lane 5K+ posts came from gaming fan pages only the home feed showed, up to 25 h late, so six of them
# were added. IGN and Kotaku went to 1 call: IGN's hits here were nearly all movies and TV, Kotaku had none.
# Jan 2 (one week in): Videogamemes and Gamology had no in-lane hits, swapped for GamingHero and Technology Innovation (home feed finds).
PAGES = [("IGN", "ign", 1), ("Dexerto", "Dexerto", 2), ("Wccftech", "wccftech", 2), ("Kotaku", "kotaku", 1),
         ("Meme Extreme", "memeextremeofficial", 1), ("Crippling Things", "cripplingthings", 1), ("RammCodes", "rammcodes", 1),
         ("TweakTown", "TweakTown", 1), ("VideoCardz", "VideoCardz", 1), ("UFD Tech", "UFDTech", 1), ("Apex Gaming", "apexclipz", 1),
         ("It's FOSS", "itsfoss", 1), ("PC Gamer", "pcgamermagazine", 1), ("Gamer Things", "verybestgamers", 1),
         ("TCMFGames", "TCMFGames", 1), ("The Verge", "verge", 1), ("SXVXN", "sxvxnplays", 1),
         ("Ali-A", "AliAarmy", 1), ("GameByte", "GameByte", 1),
         ("GameHero", "TopWarzoneMoments", 1), ("GamingHero", "GamingHeroFB", 1), ("Epic Warz", "EpicWarzYT", 1),
         ("Technology Innovation", "TechnologyInnovation1", 1), ("Gaming memes", "gamingmemes2020", 1), ("Hell Hub", "hellhubofficial", 1)]
MAX_AGE_H, MIN_GAIN_4H, MIN_ENG, MIN_GAIN_1H = 24, 1000, 500, 400
fp_now = dt.datetime.now(dt.timezone.utc)
fp_errors, fp_calls = [], [0]
fp_left = [MAX_CALLS]


def fp_get(path):
    try:
        return requests.get(RAW + path, timeout=20).text
    except Exception as e:
        fp_errors.append(f"{path}: {repr(e)[:80]}")
        return ""


def fp_call(slug, args, who):
    if fp_calls[0] >= fp_left[0]:
        fp_errors.append(f"call cap hit before {who}")
        return None
    fp_calls[0] += 1
    res, err = run_composio_tool(slug, args)
    d = (res or {}).get("data") or {}
    if err or not d:
        fp_errors.append(f"{who}: {str(err or 'empty')[:80]}")
        return None
    return d


def fp_row(page, x, url):
    at = dt.datetime.fromisoformat(x["creation_time"].replace("Z", "+00:00"))
    likes = x.get("reaction_count") if x.get("reaction_count") is not None else x.get("like_count")   # page list vs single post
    eng = (likes or 0) + (x.get("comment_count") or 0) + (x.get("share_count") or 0)
    text = re.sub(r"\s+", " ", x.get("text") or x.get("description") or "").strip()
    pic = x.get("image") or x.get("image_url") or ""
    tc = [c.get("text") for c in x.get("top_comments") or [] if c.get("text")][:2]
    return {"source": "public", "page": page, "id": "fp-" + str(x.get("id") or x.get("post_id") or re.sub(r"\W", "", url)[-24:]),
            "url": url, "text_head": text[:200], "text": text[:600], "image": pic, "top_comments": tc,
            "reactions": likes, "comments": x.get("comment_count"), "shares": x.get("share_count"), "eng": eng,
            "posted_at": x["creation_time"], "age_h": round(max((fp_now - at).total_seconds() / 3600, 0.1), 1)}


def fp_page(p):
    name, slug, n = p
    rows, cur = [], None
    for _ in range(n):
        d = fp_call("SCRAPECREATORS_LIST_FACEBOOK_PROFILE_POSTS", {"url": FB + slug, **({"next_cursor": cur} if cur else {})}, name)
        if not d:
            break
        rows += [fp_row(name, x, x.get("url") or FB + slug) for x in d.get("items") or [] if x.get("creation_time")]
        cur = d.get("next_cursor")
        if not cur or (rows and rows[-1]["age_h"] > MAX_AGE_H):
            break
    return rows


def fp_post(r):
    d = fp_call("SCRAPECREATORS_GET_FACEBOOK_POST", {"url": r["url"]}, "post " + r["page"])
    return [fp_row(r["page"], d, r["url"])] if d and d.get("creation_time") else []


def fp_json(t):
    try:
        return json.loads(t)
    except ValueError:
        return {}


fp_prev = fp_json(fp_get("scan/inspo/fb-public.json"))
fp_month = dt.datetime.now(dt.timezone(dt.timedelta(hours=-7))).strftime("%Y-%m")
fp_used = (fp_prev.get("month_calls") or {}).get(fp_month, 0)
fp_left[0] = max(0, min(MAX_CALLS, MONTH_CALLS - fp_used))   # 0 = the month is used up: no calls at all
fp_seen = fp_prev.get("seen") or {}
fp_gap = max((fp_now - dt.datetime.fromisoformat(fp_prev["at"])).total_seconds() / 3600, 0.5) if fp_prev.get("at") else None
# hits from the logged-in reads that this list may not show: re-measure the 5 biggest by link
fp_known = {}
for l in fp_get("scan/inspo/velocity-log.jsonl").splitlines()[-60:]:
    r = fp_json(l)
    if r.get("url") and "/photo/" in r["url"] and (fp_now - dt.datetime.fromisoformat(r["at"])).total_seconds() < 12 * 3600:
        fp_known[r["url"]] = r
fp_known = sorted(fp_known.values(), key=lambda r: -r["eng"])[:5]
with cf.ThreadPoolExecutor(10) as ex:
    a = [ex.submit(fp_page, p) for p in PAGES]
    b = [ex.submit(fp_post, r) for r in fp_known]
    fp_rows = [x for f in a + b for x in f.result()]
for x in fp_rows:
    old = fp_seen.get(x["id"])
    x["gain_4h"] = round(x["eng"] / max(x["age_h"], 1) * 4)
    x["gain_1h"] = round((x["eng"] - old) / max(fp_gap, 1)) if old is not None and fp_gap and fp_gap < 6 else None
    x["fast"] = (x["gain_1h"] or 0) >= MIN_GAIN_1H
    x["new_hit"] = x["id"] not in (fp_prev.get("hit_ids") or {})
    x["page_median"] = x["vel_x"] = None
    x["hit"] = x["age_h"] <= MAX_AGE_H and (x["fast"] or (x["gain_4h"] >= MIN_GAIN_4H and x["eng"] >= MIN_ENG))
fp_hits = sorted([x for x in {x["id"]: x for x in fp_rows}.values() if x["hit"]], key=lambda x: -max(x["gain_4h"], (x["gain_1h"] or 0) * 4))
fp_iso = fp_now.isoformat(timespec="seconds")
fp_cut = (fp_now - dt.timedelta(hours=36)).isoformat(timespec="seconds")
fp_ids = {k: v for k, v in (fp_prev.get("hit_ids") or {}).items() if v > fp_cut}
for x in fp_hits:
    fp_ids.setdefault(x["id"], fp_iso)
output = json.dumps({
    "at": fp_iso, "calls": fp_calls[0], "month_calls": {fp_month: fp_used + fp_calls[0]}, "errors": fp_errors[:12],
    "measured": {"pages": len({x["page"] for x in fp_rows}), "posts": len(fp_rows)},
    "bar": {"max_age_h": MAX_AGE_H, "min_gain_4h": MIN_GAIN_4H, "min_eng": MIN_ENG, "min_gain_1h": MIN_GAIN_1H},
    "new_hits": sum(x["new_hit"] for x in fp_hits), "hits": [{k: v for k, v in x.items() if k != "hit"} for x in fp_hits[:15]],
    "hit_ids": fp_ids, "seen": {x["id"]: x["eng"] for x in fp_rows if x["age_h"] <= 36}}, ensure_ascii=False)
output
