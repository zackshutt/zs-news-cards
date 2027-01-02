# social_velocity (Dec 21, 2026): Reddit + X posts TAKING OFF right now, the cloud half of the velocity read.
# Zack Dec 21: "and are you looking at reddit and x too". Voyager can't read either one (Reddit 403s, X is API only),
# so this runs through Zack's own Composio reddit + twitter connections. Read-only, never posts.
# HOW: paste this whole file into ONE Composio COMPOSIO_REMOTE_WORKBENCH cell. The cell's last value is one JSON object.
# Save it as scan/inspo/social-velocity.json, then: python3 tools/desk/velocity_merge.py
# No snapshot needed: both give a post's real age, so gain_4h = score / age * 4 (age floored at 1 h).
#   Reddit hit: under 14 h old, 1,000+ upvotes per 4 h, and 3x that sub's normal hot post.
#   X hit: under 14 h old, 1,000+ likes+reposts+replies+quotes per 4 h.
# X reads are paid per post: 1 search x 50 posts a run. Don't raise X_MAX without asking Zack.
# PAID REDDIT BACKUP (Zack's OK Jan 1 2027, with a monthly cap): a sub is read free first. Only when Reddit refuses it, the
# same list comes from ScrapeCreators, paid per call; the biggest Reddit hits also get their top comments that way.
# The cap is RD_RUN_CALLS a run: 34 x 21 runs a day x 31 days = about 22,100 calls, inside the cap. RD_MONTH_CALLS is the second stop.
# Adding runs or raising either number needs Zack. Turn it off: RD_RUN_CALLS = 0.
import datetime as dt, json, statistics, threading, time, urllib.request
from concurrent.futures import ThreadPoolExecutor

SUBS = ["pcmasterrace", "pcgaming", "gaming", "Games", "hardware", "nvidia", "Amd", "intel", "buildapc", "Steam", "PS5",
        "xbox", "NintendoSwitch", "Windows11", "technology", "linux_gaming", "SteamDeck", "GamingLeaksAndRumours",
        "LinusTechTips", "gadgets", "GTA6", "retrogaming", "GTA", "FortNiteBR", "Minecraft"]
SV_X = True  # the hourly fast lane sets this to False: X reads cost money
RD_RUN_CALLS, RD_MONTH_CALLS, RD_COMMENTS = 34, 25000, 8
X_MAX = 50
# Big accounts in his lane. A broad keyword search was tested Dec 21: 3 of 50 posts moving vs 22 of 50 here, mostly giveaways.
XQ = ['(from:Dexerto OR from:videocardz OR from:Wario64 OR from:NikTek OR from:IGN OR from:pcgamer OR from:tomshardware '
      'OR from:Pirat_Nation OR from:GameSpot OR from:TheVerge OR from:Kotaku OR from:XboxEra OR from:InsiderGaming '
      'OR from:GeoffKeighley OR from:WindowsLatest OR from:HardwareUnboxed) -is:retweet -is:reply']
MAX_AGE_H, MIN_GAIN_4H, MIN_VEL_X = 14, 1000, 3.0
sv_errors = []
sv_lock, sv_paid, sv_free_ok = threading.Lock(), [0], []
SV_COUNT = "/mnt/files/sv_reddit_paid.json"
sv_month = dt.datetime.now(dt.timezone(dt.timedelta(hours=-7))).strftime("%Y-%m")


def sv_used():
    """Paid calls so far this month: the higher of the repo's count and this sandbox's own."""
    n = []
    try:
        u = "https://raw.githubusercontent.com/zackshutt/zs-news-cards/main/scan/inspo/social-velocity.json"
        n.append(json.load(urllib.request.urlopen(u, timeout=20)).get("reddit_paid", {}).get("month", {}).get(sv_month, 0))
    except Exception as e:
        sv_errors.append(f"paid count: {repr(e)[:80]}")
    try:
        n.append(json.load(open(SV_COUNT)).get(sv_month, 0))
    except (OSError, ValueError):
        pass
    return max(n or [0])


sv_before = sv_used()
sv_left = max(0, min(RD_RUN_CALLS, RD_MONTH_CALLS - sv_before))


def sv_pay(slug, args, who):
    """One paid call, never retried. None = capped or failed."""
    with sv_lock:
        if sv_paid[0] >= sv_left:
            sv_errors.append(f"{who}: paid cap hit")
            return None
        sv_paid[0] += 1
    res, err = run_composio_tool(slug, args)
    d = (res or {}).get("data") or {}
    if err or "items" not in d:
        sv_errors.append(f"{who}: paid read failed, {str(err or 'no items')[:80]}")
        return None
    return d["items"] or []


def sv_comments(x):
    got = sv_pay("SCRAPECREATORS_LIST_REDDIT_POST_COMMENTS", {"url": x["url"]}, "comments " + x["id"]) or []
    got = [c for c in got if c.get("body") and c.get("author") != "AutoModerator" and not c.get("stickied")
           and c["body"] not in ("[deleted]", "[removed]")]
    got.sort(key=lambda c: -(c.get("score") or c.get("ups") or 0))
    x["top_comments"] = [{"text": c["body"][:240], "score": c.get("score") or c.get("ups") or 0} for c in got[:4]]


def sv_reddit(sub):
    res, err = run_composio_tool("REDDIT_GET_R_TOP", {"subreddit": sub, "t": "day", "limit": 25})
    if err:
        posts = sv_pay("SCRAPECREATORS_LIST_REDDIT_SUBREDDIT_POSTS", {"subreddit": sub, "sort": "top", "timeframe": "day"}, f"r/{sub}")
        if posts is None:
            return []
    else:
        sv_free_ok.append(sub)
        d = (res or {}).get("data", {})
        d = d.get("data") if isinstance(d.get("data"), dict) else d
        posts = [c["data"] for c in d.get("children") or [] if c.get("kind") == "t3"]
    posts = [p for p in posts if not p.get("over_18") and not p.get("stickied")]
    rows = []
    for p in posts:
        age = max((time.time() - p["created_utc"]) / 3600, 1)
        rows.append({"source": "reddit", "page": f"r/{sub}", "id": "rd-" + p["id"], "text_head": p["title"][:200],
                     "url": "https://www.reddit.com" + (p.get("permalink") or f"/r/{sub}/comments/{p['id']}/"),
                     "link": p.get("url_overridden_by_dest") or p.get("url") or "",
                     "eng": p["score"], "comments": p["num_comments"], "age_h": round(age, 1),
                     "gain_4h": round(p["score"] / age * 4)})
    med = max(statistics.median([x["gain_4h"] for x in rows]), 1) if rows else 1
    for x in rows:
        x["page_median"] = round(med)
        x["vel_x"] = round(x["gain_4h"] / med, 1)
        x["hit"] = x["age_h"] <= MAX_AGE_H and x["gain_4h"] >= MIN_GAIN_4H and x["vel_x"] >= MIN_VEL_X
    return rows


def sv_x(q):
    start = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=MAX_AGE_H)).strftime("%Y-%m-%dT%H:%M:%SZ")
    res, err = run_composio_tool("TWITTER_RECENT_SEARCH", {
        "query": q, "max_results": X_MAX, "sort_order": "relevancy", "start_time": start,
        "tweet_fields": ["created_at", "public_metrics", "note_tweet"], "expansions": ["author_id"],
        "user_fields": ["public_metrics"]})
    if err:
        sv_errors.append(f"x: {str(err)[:120]}")
        return []
    d = (res or {}).get("data", {})
    users = {u["id"]: u for u in (d.get("includes") or {}).get("users", [])}
    rows = []
    for t in d.get("data") or []:
        m, u = t["public_metrics"], users.get(t.get("author_id"), {})
        eng = m["like_count"] + m["retweet_count"] + m["reply_count"] + m.get("quote_count", 0)
        at = dt.datetime.fromisoformat(t["created_at"].replace("Z", "+00:00"))
        age = max((dt.datetime.now(dt.timezone.utc) - at).total_seconds() / 3600, 1)
        g = round(eng / age * 4)
        rows.append({"source": "x", "page": "@" + (u.get("username") or "?"), "id": "x-" + t["id"],
                     "text_head": ((t.get("note_tweet") or {}).get("text") or t["text"])[:200],
                     "url": f"https://x.com/{u.get('username')}/status/{t['id']}", "link": "", "eng": eng,
                     "comments": m["reply_count"], "age_h": round(age, 1), "gain_4h": g, "page_median": None,
                     "vel_x": None, "followers": (u.get("public_metrics") or {}).get("followers_count"),
                     "hit": g >= MIN_GAIN_4H})
    return rows


with ThreadPoolExecutor(12) as ex:
    sv_rd = [x for o in ex.map(sv_reddit, SUBS) for x in o]
    sv_tw = list({x["id"]: x for o in ex.map(sv_x, XQ if SV_X else []) for x in o}.values())
sv_rd.sort(key=lambda x: -x["gain_4h"])
with ThreadPoolExecutor(8) as ex:
    list(ex.map(sv_comments, [x for x in sv_rd if x["hit"]][:min(RD_COMMENTS, sv_left - sv_paid[0])]))
sv_total = {sv_month: sv_before + sv_paid[0]}
try:
    json.dump(sv_total, open(SV_COUNT, "w"))
except OSError:
    pass
sv_out = {"at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
          "measured": {"reddit": len(sv_rd), "x": len(sv_tw)}, "errors": sv_errors[:10],
          "bar": {"max_age_h": MAX_AGE_H, "min_gain_4h": MIN_GAIN_4H, "min_vel_x_reddit": MIN_VEL_X},
          "reddit_paid": {"calls": sv_paid[0], "free_subs": len(sv_free_ok), "month": sv_total},
          "hits": []}
for sv_rows in (sv_rd, sv_tw):
    sv_rows.sort(key=lambda x: -x["gain_4h"])
    sv_out["hits"] += [{k: v for k, v in x.items() if k != "hit"} for x in sv_rows if x["hit"]][:12]
output = json.dumps(sv_out, ensure_ascii=False)
output
