# velocity (Dec 13, 2026): which competitor FB posts are TAKING OFF right now, not just big.
# Zack Dec 13: "we should just take the top 2 competitor pulls when they achieve velocity and create our own and auto post to fb".
# Third step of the Voyager competitor FB read (fbpages.sh, after pagesq.py). Runs INSIDE the desk container:
#   docker exec -i -w /desk desk python3 - < ~/webdesk-src/velocity.py
# Test anywhere (no models, no git):  python3 velocity.py --test <prev pages-latest.json> <cur pages-latest.json> [fbfeed.json feed_tags.json]
#
# VELOCITY = engagement a post GAINED between two reads (about 4 h apart, 8 h overnight), scaled to a 4 h window,
# measured against that page's normal post (median eng). A post is AT VELOCITY when both hold:
#   gain_4h >= 500           (real crowd heat, so a tiny page's +60 doesn't count)
#   vel_x   >= 3.0           (gain_4h / page median: it earned 3 normal posts' worth in 4 h)
# A post that wasn't on the page at the last read (new since then) counts its whole eng as gain over the gap.
# Backtest on Dec 10-13 reads (12 read pairs): ~1-4 hits per read; catches Manni Perez win (+7.6K), the Game Awards
# speech (+7.9K), Microsoft statement (+4.3K), DRAM shortage (+2.1K), Samsung/SK hynix/Micron (+549, 26x), Keanu/Cyberpunk
# (+1.3K); skips big-but-dead posts (Wccftech 27K builder post +2, Fable 7.3K +1) and tiny-page noise (Kotaku +275 on median 3).
#
# Input: /desk/fbpages.json (fbpages.py: every post read per page under "all", standouts under "standouts"),
# scan/inspo/pages-latest.json (pagesq.py, qwen tags for standouts). Snapshots: /desk/velocity/snap-<UTC>.json (14 days).
# First run without a snapshot falls back to the previous pages-latest.json in git (standouts only).
# Output: scan/inspo/velocity-latest.json + one line per hit in scan/inspo/velocity-log.jsonl, pushed via deskworker.publish.
# Dec 21: rows carry `source`: "fb" (listed page) or "feed" (page discovered in Zack's home feed, or a home-feed post itself).
# Feed posts (/desk/fbfeed.json, lane tags from feedauthors.py) have no earlier read, so their speed is lifetime:
# gain_4h = eng / max(age_h, 1) * 4; hit = age known and <= 24 h, gain_4h >= 1000, qwen says in lane. vel_x is null.
# Unknown age is never a hit; the biggest in-lane ones go to `feed_watch`.
# The cloud "Competitor velocity lane" task reads velocity-latest.json at :33 and builds + posts our own card for the top 2.
import base64, datetime, glob, json, os, re, subprocess, sys, urllib.request
from concurrent.futures import ThreadPoolExecutor

MIN_GAIN_4H = 500
MIN_VEL_X = 3.0
MIN_GAP_H, MAX_GAP_H = 2.0, 12.0   # prev read must be this far back (a re-run 10 min later measures nothing)
# Dec 23: hourly reads of the hot pages. The 4 h bar above still runs against the read nearest 4 h back; on top of it, a post
# is ALSO at velocity when it jumps inside about one hour ("fast": true), which catches it 1-3 h sooner.
TARGET_GAP_H = 4.0
FAST_MIN_GAP_H, FAST_MAX_GAP_H = 0.75, 2.0
FAST_MIN_GAIN_1H = 400
FAST_MIN_X_1H = 1.0                # one hour's gain vs the page's median post
KEEP_DAYS = 14
FEED_MIN_GAIN_4H = 1000
FEED_MAX_AGE_H = 24
FEED_STALE_H = 1.5   # an older fbfeed.json means the feed read failed: ignore it
PHX = datetime.timezone(datetime.timedelta(hours=-7))


def key_of(page, url, text):
    return url or f"{page}|{(text or '')[:40]}"


def head(text):
    return re.sub(r'\s+', ' ', (text or '')[:40]).strip()


def snap_from_run(run):
    """Every post we saw this read, per page: url, text head, eng, page median."""
    pages = {}
    for p in run['pages']:
        posts = p.get('all')
        basis = 'all'
        if posts is None:  # old fbpages.py or a pages-latest.json: standouts only
            basis = 'standouts'
            posts = [{'url': s['url'], 't': (s.get('text') or s.get('text_head') or '')[:60], 'eng': s['eng']}
                     for s in p.get('standouts', [])]
        pages[p['name']] = {'median': p.get('median_eng'), 'posts_read': p.get('posts_read', 0), 'basis': basis,
                            'discovered': bool(p.get('discovered')),
                            'login_wall': p.get('login_wall'), 'error': p.get('error'),
                            'posts': [{'url': x['url'], 'h': head(x.get('t', '')), 'eng': x['eng']} for x in posts]}
    return {'at': run['at'], 'pages': pages}


def pick_prev(snaps, cur, lo, hi, target):
    """Per page, the snapshot nearest `target` hours back inside [lo, hi]. Per page because hourly reads cover only the hot ones."""
    t1 = datetime.datetime.fromisoformat(cur['at'])
    pages = {}
    for s in snaps:
        gap = (t1 - datetime.datetime.fromisoformat(s['at'])).total_seconds() / 3600
        if not lo <= gap <= hi:
            continue
        for name, p in s['pages'].items():
            if not p.get('posts') or p.get('login_wall') or p.get('error'):
                continue
            if name not in pages or abs(gap - target) < abs(pages[name]['gap_h'] - target):
                pages[name] = {**p, 'gap_h': gap}
    return {'at': min((s['at'] for s in snaps if lo <= (t1 - datetime.datetime.fromisoformat(s['at'])).total_seconds() / 3600 <= hi),
                      key=lambda a: abs((t1 - datetime.datetime.fromisoformat(a)).total_seconds() / 3600 - target)),
            'pages': pages} if pages else None


def add_fast(rows, prev, cur):
    """Mark rows that jumped inside the last hour or so, on top of the 4 h bar."""
    if not prev:
        return rows
    by = {(r['page'], r['url']): r for r in rows}
    for f in compare(prev, cur)[1]:
        gap = f['gap_h']
        g1 = f['gain'] / max(gap, 1)
        r = by.get((f['page'], f['url']))
        if r is None:   # page has no 4 h read to compare with: the hourly one is all we have
            r = by[(f['page'], f['url'])] = {**f, 'hit': False}
            rows.append(r)
        r['gain_1h'] = round(g1)
        r['fast'] = g1 >= FAST_MIN_GAIN_1H and g1 >= FAST_MIN_X_1H * max(f['page_median'] or 0, 1)
        if r['fast']:
            r['hit'] = True
            r['gain_4h'] = max(r['gain_4h'], f['gain_4h'])
            r['vel_x'] = max(r['vel_x'], f['vel_x'])
    rows.sort(key=lambda r: -r['gain_4h'])
    return rows


def compare(prev, cur):
    """Velocity rows for every post in cur that we can measure, hits flagged."""
    t0 = datetime.datetime.fromisoformat(prev['at'])
    t1 = datetime.datetime.fromisoformat(cur['at'])
    hours = (t1 - t0).total_seconds() / 3600
    rows = []
    for name, p in cur['pages'].items():
        q = prev['pages'].get(name)
        if not q or p.get('login_wall') or p.get('error') or not p['posts']:
            continue
        gap = q.get('gap_h', hours)
        med = max(p.get('median') or 0, 1)
        by_url = {x['url']: x for x in q['posts']}
        by_head = {x['h']: x for x in q['posts'] if len(x['h']) >= 20}
        for x in p['posts']:
            old = by_url.get(x['url']) or (by_head.get(x['h']) if len(x['h']) >= 20 else None)
            if old:
                gain, new = x['eng'] - old['eng'], False
            elif q['basis'] == 'all':
                # not on the page last read = posted since then: all of its eng came inside the gap
                gain, new = x['eng'], True
            else:
                # fallback basis (prev standouts only): an unmatched post may just have crossed the standout bar,
                # so only count it as new when it is a standout now and big for its page
                if x['eng'] < 2.5 * med:
                    continue
                gain, new = x['eng'], True
            gain_4h = gain * 4 / max(gap, 1)
            vel_x = gain_4h / med
            rows.append({'source': 'feed' if p.get('discovered') else 'fb', 'page': name, 'url': x['url'], 'text_head': x['h'], 'eng': x['eng'],
                         'prev_eng': None if new else old['eng'], 'new_since_last_read': new, 'gain': gain,
                         'gain_4h': round(gain_4h), 'page_median': p.get('median'), 'vel_x': round(vel_x, 1), 'gap_h': round(gap, 2),
                         'hit': gain_4h >= MIN_GAIN_4H and vel_x >= MIN_VEL_X})
    rows.sort(key=lambda r: -r['gain_4h'])
    return hours, rows


def feed_rows(feed, tags, page_rows, at, gap_h):
    """(rows for feed posts with a known age, watch rows for in-lane posts of unknown age). Skips posts a page read measured."""
    if not feed or abs((at - datetime.datetime.fromisoformat(feed['at'])).total_seconds()) > FEED_STALE_H * 3600:
        return [], []
    generic = lambda h: len(h) < 20 or h.startswith('May be ')   # FB's alt text, not the post's own words
    urls = {r['url'] for r in page_rows}
    heads = {r['text_head'] for r in page_rows if not generic(r['text_head'])}
    rows, watch = [], []
    for p in feed['posts']:
        a = (p.get('author') or '').split('\n')[0].strip()
        h = head(p.get('text'))
        if not p.get('url') or any(o in a.lower() for o in ('zack shutt', 'meta pcs')):
            continue
        if p['url'] in urls or (h in heads and not generic(h)):
            continue
        urls.add(p['url'])
        if not generic(h):
            heads.add(h)
        lane = bool((tags.get(p['id']) or {}).get('post_in_lane'))
        age = p.get('age_h')
        r = {'source': 'feed', 'page': a, 'url': p['url'], 'text_head': h, 'eng': p['eng'], 'prev_eng': None,
             'new_since_last_read': None if age is None or gap_h is None else age <= gap_h, 'gain': p['eng'],
             'gain_4h': None if age is None else round(p['eng'] / max(age, 1) * 4), 'page_median': None, 'vel_x': None,
             'age_h': age, 'author_url': p.get('author_url'), 'in_lane': lane, 'id': p['id'], 'hit': False}
        if age is None:
            if lane:
                watch.append(r)
            continue
        r['hit'] = lane and age <= FEED_MAX_AGE_H and r['gain_4h'] >= FEED_MIN_GAIN_4H
        rows.append(r)
    rows.sort(key=lambda r: -r['gain_4h'])
    watch.sort(key=lambda r: -r['eng'])
    return rows, watch[:10]


QWEN = os.environ.get('QWEN_URL', 'http://10.0.10.186:8001/v1/chat/completions')
PROMPT = """You pick stories for Zack Shutt's Facebook news cards. His lane: PC hardware and parts prices, PC/console gaming
news, big tech companies (Nvidia, AMD, Intel, Microsoft, Sony, Valve, AI companies) doing something people argue about.
A competitor page ({page}) posted this and it is taking off right now (+{gain} engagement in about {span}).
Post text: {text}
Today is {today}. GTA 6 is out on PS5 and Xbox (released November 2026). Your knowledge is older than these posts; never
reject a story because it conflicts with what you remember.
Be strict: most posts are NOT card-worthy. Say true only if all three hold: (1) it is in his lane above, (2) it is real
news or a real event, not a meme, ad, giveaway, trailer/poster drop, movie/TV/anime/celebrity/comics news or career advice,
(3) his audience would pick a side in the comments. Also flag politics (elections, politicians, culture-war speeches,
boycotts, protests), deaths, crime and gossip. Reply with JSON only:
{{"card_worthy": true/false, "reason": "<12 words max>", "tags": ["2-4 short topic tags"], "story": "<one line: what the story is>", "sensitive": "none" | "politics" | "death" | "crime" | "gossip"}}"""


def qwen(row, text, img):
    msg = [{'type': 'text', 'text': PROMPT.format(
        today=datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=-7))).strftime('%B %-d, %Y'), page=row['page'], gain=row['gain'],
        span='4 hours' if row.get('age_h') is None else f"{max(row['age_h'], 1):.0f} hours", text=(text or row['text_head'])[:500])}]
    if img and os.path.exists(img):
        msg.append({'type': 'image_url', 'image_url': {'url': 'data:image/jpeg;base64,' + base64.b64encode(open(img, 'rb').read()).decode()}})
    body = {'model': 'qwen', 'messages': [{'role': 'user', 'content': msg}], 'max_tokens': 300, 'temperature': 0.2,
            'chat_template_kwargs': {'enable_thinking': False}}
    try:
        req = urllib.request.Request(QWEN, json.dumps(body).encode(), {'Content-Type': 'application/json'})
        out = json.load(urllib.request.urlopen(req, timeout=120))['choices'][0]['message']['content']
        j = json.loads(re.search(r'\{.*\}', out, re.S).group(0))
        return {'qwen_card_worthy': bool(j.get('card_worthy')), 'qwen_reason': str(j.get('reason', ''))[:160],
                'tags': [str(t) for t in j.get('tags', [])][:4], 'story': str(j.get('story', ''))[:200],
                'sensitive': str(j.get('sensitive', 'none'))[:20]}
    except Exception as e:
        return {'qwen_card_worthy': None, 'qwen_reason': f'qwen error: {repr(e)[:80]}', 'tags': [], 'story': '',
                'sensitive': None}


def report(prev, cur, hours, rows, frows=(), watch=(), feed=None):
    hits = sorted([r for r in [*rows, *frows] if r['hit']], key=lambda r: -r['gain_4h'])
    ok = [p for p in cur['pages'].values() if p['posts_read']]
    at = datetime.datetime.fromisoformat(cur['at'])
    return {'at': cur['at'], 'at_phoenix': at.astimezone(PHX).strftime('%Y-%m-%d %H:%M MST'), 'prev_at': prev['at'] if prev else None,
            'hours_between_reads': round(hours, 1) if hours else None,
            'bar': {'min_gain_4h': MIN_GAIN_4H, 'min_vel_x': MIN_VEL_X,
                    'meaning': 'gain_4h = engagement gained since the last read, scaled to 4 h; vel_x = gain_4h / page median',
                    'feed_min_gain_4h': FEED_MIN_GAIN_4H, 'feed_max_age_h': FEED_MAX_AGE_H,
                    'feed_meaning': 'home-feed posts (age_h set, vel_x null): gain_4h = eng / max(age_h, 1) * 4'},
            'basis': sorted({p['basis'] for p in prev['pages'].values()}) if prev else [],
            'sources': {'listed_pages_read': sum(not p.get('discovered') for p in ok),
                        'discovered_pages_read': sum(bool(p.get('discovered')) for p in ok),
                        'feed_posts_seen': len(feed['posts']) if feed else 0,
                        'feed_posts_with_age': sum(p.get('age_h') is not None for p in feed['posts']) if feed else 0,
                        'feed_read_at': feed['at'] if feed else None},
            'measured': len(rows), 'hits': hits, 'new_hits': sum(bool(r.get('new_hit')) for r in hits),
            'fast_bar': {'min_gain_1h': FAST_MIN_GAIN_1H, 'min_x_1h': FAST_MIN_X_1H,
                         'meaning': 'fast: gained this much inside about one hour. new_hit: first read that lists this post as a hit in 24 h'},
            'near_misses': [r for r in rows if not r['hit']][:5],
            'feed_watch': list(watch),
            'feed_watch_note': 'in-lane home-feed posts whose posted time is unknown: big, but speed not measured, so not hits',
            'by': 'Voyager-1 desk (~/webdesk-src/velocity.py, after fbpages + pagesq)'}


def test(prev_file, cur_file, feed_file=None, tags_file=None):
    prev = snap_from_run(json.load(open(prev_file)))
    cur = snap_from_run(json.load(open(cur_file)))
    hours, rows = compare(prev, cur)
    feed = json.load(open(feed_file)) if feed_file else None
    tags = json.load(open(tags_file))['posts'] if tags_file else {}
    frows, watch = feed_rows(feed, tags, rows, datetime.datetime.fromisoformat(cur['at']), hours)
    out = report(prev, cur, hours, rows, frows, watch, feed)
    print(out['at_phoenix'], f"{out['hours_between_reads']}h", 'measured', out['measured'], 'hits', len(out['hits']))
    for r in out['hits']:
        print(f"  HIT [{r['source']}] {r['page']:<13} +{r['gain']:<5} gain_4h {r['gain_4h']:<5} vel_x {str(r['vel_x']):<6} new={r['new_since_last_read']} {r['text_head']}")
    return out


def main():
    sys.path.insert(0, '/desk')
    import deskworker as d
    d.REPO = '/desk/repo-velocity'
    run = json.load(open('/desk/fbpages.json'))
    d.sync_repo()
    latest = json.load(open(os.path.join(d.REPO, 'scan/inspo/pages-latest.json')))
    tags = {s['url']: s for p in latest['pages'] for s in p['standouts']}
    texts = {s['url']: (s.get('text') or '') for p in run['pages'] for s in p.get('standouts', [])}
    cur = snap_from_run(run)
    sd = '/desk/velocity'
    os.makedirs(sd, exist_ok=True)
    t1 = datetime.datetime.fromisoformat(cur['at'])
    snaps = []
    for f in sorted(glob.glob(sd + '/snap-*.json'), reverse=True)[:40]:
        s = json.load(open(f))
        if 0 < (t1 - datetime.datetime.fromisoformat(s['at'])).total_seconds() / 3600 <= MAX_GAP_H:
            snaps.append(s)
    prev = pick_prev(snaps, cur, MIN_GAP_H, MAX_GAP_H, TARGET_GAP_H)
    fast_prev = pick_prev(snaps, cur, FAST_MIN_GAP_H, FAST_MAX_GAP_H, 1.0)
    if prev is None:  # first run: previous pages-latest.json in git
        try:
            revs = subprocess.run(['git', '-C', d.REPO, 'log', '-3', '--format=%h', '--', 'scan/inspo/pages-latest.json'],
                                  capture_output=True, text=True).stdout.split()
            for rv in revs[1:]:
                old = json.loads(subprocess.run(['git', '-C', d.REPO, 'show', f'{rv}:scan/inspo/pages-latest.json'],
                                                capture_output=True, text=True).stdout)
                gap = (t1 - datetime.datetime.fromisoformat(old['at'])).total_seconds() / 3600
                if MIN_GAP_H <= gap <= MAX_GAP_H:
                    prev = snap_from_run(old)
                    break
        except Exception as e:
            print('git fallback failed', repr(e)[:120])
    json.dump(cur, open(f"{sd}/snap-{t1.strftime('%Y%m%dT%H%M%SZ')}.json", 'w'), ensure_ascii=False)
    for f in glob.glob(sd + '/snap-*.json'):
        if os.path.getmtime(f) < t1.timestamp() - KEEP_DAYS * 86400:
            os.remove(f)
    hours, rows = compare(prev, cur) if prev else (None, [])
    rows = add_fast(rows, fast_prev, cur)
    if prev is None:
        print('no earlier read 2-12 h back: pages not measured this time (snapshot saved), feed posts only')
    feed, frows, watch = None, [], []
    try:  # a feed problem must never cost us the page hits
        feed = json.load(open('/desk/fbfeed.json'))
        ft = json.load(open('/desk/feed_tags.json'))
        frows, watch = feed_rows(feed, ft['posts'] if ft['at'] == feed['at'] else {}, rows, t1, hours)
        texts.update({p['url']: p.get('text') or '' for p in feed['posts'] if p.get('url')})
    except Exception as e:
        print('feed skipped', repr(e)[:160])
    hits = [r for r in [*rows, *frows] if r['hit']]
    lately = set()   # posts already listed as hits in the last 24 h (photo links are stable; pfbid ones rotate, so text too)
    try:
        for l in open(os.path.join(d.REPO, 'scan/inspo/velocity-log.jsonl'), encoding='utf-8'):
            o = json.loads(l)
            if (t1 - datetime.datetime.fromisoformat(o['at'])).total_seconds() < 86400:
                lately |= {o['url'], (o['page'], o['text_head'])}
    except (OSError, ValueError) as e:
        print('hit history unreadable', repr(e)[:80])
    for r in hits:
        r['new_hit'] = r['url'] not in lately and (len(r['text_head']) < 20 or (r['page'], r['text_head']) not in lately)
    import hashlib
    for r in hits:  # standouts already carry pagesq's qwen tags; add the sensitive flag + tag the rest, all in parallel
        r['id'] = r.get('id') or hashlib.sha1(r['url'].encode()).hexdigest()[:10]  # feed rows bring their own feed-<id>
        r['image_local'] = f"file:///desk/fbimg/{r['id']}.jpg" if os.path.exists(f"/desk/fbimg/{r['id']}.jpg") else None
    with ThreadPoolExecutor(16) as ex:
        res = list(ex.map(lambda r: qwen(r, texts.get(r['url']), f"/desk/fbimg/{r['id']}.jpg"), hits))
    for r, q in zip(hits, res):
        t = tags.get(r['url'])
        if t and t.get('qwen_card_worthy') is not None:  # keep pagesq's card call (same prompt family), add sensitive
            q.update({k: t[k] for k in ('qwen_card_worthy', 'qwen_reason', 'tags', 'story') if t.get(k) not in (None, '')})
        r.update(q)
    out = report(prev, cur, hours, rows, frows, watch, feed)
    json.dump(out, open(os.path.join(d.REPO, 'scan/inspo/velocity-latest.json'), 'w'), ensure_ascii=False, indent=1)
    with open(os.path.join(d.REPO, 'scan/inspo/velocity-log.jsonl'), 'a', encoding='utf-8') as f:
        for r in hits:
            f.write(json.dumps({'at': cur['at'], **{k: r.get(k) for k in (
                'source', 'new_hit', 'fast', 'gain_1h', 'age_h', 'page', 'url', 'text_head', 'eng', 'gain', 'gain_4h', 'vel_x', 'new_since_last_read',
                'qwen_card_worthy', 'sensitive', 'story')}}, ensure_ascii=False) + '\n')
    ok = d.publish(f"inspo: velocity, {len(hits)} at velocity of {len(rows)} page posts + {len(frows)} feed posts",
                   ['scan/inspo/velocity-latest.json', 'scan/inspo/velocity-log.jsonl'])
    print('velocity: measured', len(rows), 'hits', len(hits), f'gap {hours or 0:.1f}h', 'pushed', ok, '| sources', out['sources'], 'feed_watch', len(watch))
    for r in hits:
        print(f"  HIT [{r['source']}] {r['page']} +{r['gain']} gain_4h {r['gain_4h']} vel_x {r['vel_x']} cw={r.get('qwen_card_worthy')} "
              f"sens={r.get('sensitive')} {r['text_head']}")


if __name__ == '__main__':
    if len(sys.argv) in (4, 6) and sys.argv[1] == '--test':
        test(*sys.argv[2:])
    else:
        main()
