# velocity (Dec 13, 2026): which competitor FB posts are TAKING OFF right now, not just big.
# Zack Dec 13: "we should just take the top 2 competitor pulls when they achieve velocity and create our own and auto post to fb".
# Third step of the Voyager competitor FB read (fbpages.sh, after pagesq.py). Runs INSIDE the desk container:
#   docker exec -i -w /desk desk python3 - < ~/webdesk-src/velocity.py
# Test anywhere (no models, no git):  python3 velocity.py --test <prev pages-latest.json> <cur pages-latest.json>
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
# The cloud "Competitor velocity lane" task reads velocity-latest.json at :33 and builds + posts our own card for the top 2.
import base64, datetime, glob, json, os, re, subprocess, sys, urllib.request
from concurrent.futures import ThreadPoolExecutor

MIN_GAIN_4H = 500
MIN_VEL_X = 3.0
MIN_GAP_H, MAX_GAP_H = 2.0, 12.0   # prev read must be this far back (a re-run 10 min later measures nothing)
KEEP_DAYS = 14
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
                            'login_wall': p.get('login_wall'), 'error': p.get('error'),
                            'posts': [{'url': x['url'], 'h': head(x.get('t', '')), 'eng': x['eng']} for x in posts]}
    return {'at': run['at'], 'pages': pages}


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
            gain_4h = gain * 4 / max(hours, 1)
            vel_x = gain_4h / med
            rows.append({'page': name, 'url': x['url'], 'text_head': x['h'], 'eng': x['eng'],
                         'prev_eng': None if new else old['eng'], 'new_since_last_read': new, 'gain': gain,
                         'gain_4h': round(gain_4h), 'page_median': p.get('median'), 'vel_x': round(vel_x, 1),
                         'hit': gain_4h >= MIN_GAIN_4H and vel_x >= MIN_VEL_X})
    rows.sort(key=lambda r: -r['gain_4h'])
    return hours, rows


QWEN = os.environ.get('QWEN_URL', 'http://10.0.10.186:8001/v1/chat/completions')
PROMPT = """You pick stories for Zack Shutt's Facebook news cards. His lane: PC hardware and parts prices, PC/console gaming
news, big tech companies (Nvidia, AMD, Intel, Microsoft, Sony, Valve, AI companies) doing something people argue about.
A competitor page ({page}) posted this and it is taking off right now (+{gain} engagement in about 4 hours).
Post text: {text}
Be strict: most posts are NOT card-worthy. Say true only if all three hold: (1) it is in his lane above, (2) it is real
news or a real event, not a meme, ad, giveaway, trailer/poster drop, movie/TV/anime/celebrity/comics news or career advice,
(3) his audience would pick a side in the comments. Also flag politics (elections, politicians, culture-war speeches,
boycotts, protests), deaths, crime and gossip. Reply with JSON only:
{{"card_worthy": true/false, "reason": "<12 words max>", "tags": ["2-4 short topic tags"], "story": "<one line: what the story is>", "sensitive": "none" | "politics" | "death" | "crime" | "gossip"}}"""


def qwen(row, text, img):
    msg = [{'type': 'text', 'text': PROMPT.format(page=row['page'], gain=row['gain'], text=(text or row['text_head'])[:500])}]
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


def report(prev, cur, hours, rows):
    hits = [r for r in rows if r['hit']]
    at = datetime.datetime.fromisoformat(cur['at'])
    return {'at': cur['at'], 'at_phoenix': at.astimezone(PHX).strftime('%Y-%m-%d %H:%M MST'), 'prev_at': prev['at'],
            'hours_between_reads': round(hours, 1),
            'bar': {'min_gain_4h': MIN_GAIN_4H, 'min_vel_x': MIN_VEL_X,
                    'meaning': 'gain_4h = engagement gained since the last read, scaled to 4 h; vel_x = gain_4h / page median'},
            'basis': sorted({p['basis'] for p in prev['pages'].values()}),
            'measured': len(rows), 'hits': hits,
            'near_misses': [r for r in rows if not r['hit']][:5],
            'by': 'Voyager-1 desk (~/webdesk-src/velocity.py, after fbpages + pagesq)'}


def test(prev_file, cur_file):
    prev = snap_from_run(json.load(open(prev_file)))
    cur = snap_from_run(json.load(open(cur_file)))
    hours, rows = compare(prev, cur)
    out = report(prev, cur, hours, rows)
    print(out['at_phoenix'], f"{out['hours_between_reads']}h", 'measured', out['measured'], 'hits', len(out['hits']))
    for r in out['hits']:
        print(f"  HIT {r['page']:<13} +{r['gain']:<5} gain_4h {r['gain_4h']:<5} vel_x {r['vel_x']:<6} new={r['new_since_last_read']} {r['text_head']}")
    return out


def main():
    sys.path.insert(0, '/desk')
    import deskworker as d
    run = json.load(open('/desk/fbpages.json'))
    d.sync_repo()
    latest = json.load(open(os.path.join(d.REPO, 'scan/inspo/pages-latest.json')))
    tags = {s['url']: s for p in latest['pages'] for s in p['standouts']}
    texts = {s['url']: (s.get('text') or '') for p in run['pages'] for s in p.get('standouts', [])}
    cur = snap_from_run(run)
    sd = '/desk/velocity'
    os.makedirs(sd, exist_ok=True)
    t1 = datetime.datetime.fromisoformat(cur['at'])
    prev = None
    for f in sorted(glob.glob(sd + '/snap-*.json'), reverse=True):
        s = json.load(open(f))
        gap = (t1 - datetime.datetime.fromisoformat(s['at'])).total_seconds() / 3600
        if MIN_GAP_H <= gap <= MAX_GAP_H:
            prev = s
            break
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
    if prev is None:
        print('no earlier read 2-12 h back, nothing to compare (snapshot saved)')
        return
    hours, rows = compare(prev, cur)
    hits = [r for r in rows if r['hit']]
    import hashlib
    for r in hits:  # standouts already carry pagesq's qwen tags; add the sensitive flag + tag the rest, all in parallel
        r['id'] = hashlib.sha1(r['url'].encode()).hexdigest()[:10]
        r['image_local'] = f"file:///desk/fbimg/{r['id']}.jpg" if os.path.exists(f"/desk/fbimg/{r['id']}.jpg") else None
    with ThreadPoolExecutor(16) as ex:
        res = list(ex.map(lambda r: qwen(r, texts.get(r['url']), f"/desk/fbimg/{r['id']}.jpg"), hits))
    for r, q in zip(hits, res):
        t = tags.get(r['url'])
        if t and t.get('qwen_card_worthy') is not None:  # keep pagesq's card call (same prompt family), add sensitive
            q.update({k: t[k] for k in ('qwen_card_worthy', 'qwen_reason', 'tags', 'story') if t.get(k) not in (None, '')})
        r.update(q)
    out = report(prev, cur, hours, rows)
    json.dump(out, open(os.path.join(d.REPO, 'scan/inspo/velocity-latest.json'), 'w'), ensure_ascii=False, indent=1)
    with open(os.path.join(d.REPO, 'scan/inspo/velocity-log.jsonl'), 'a', encoding='utf-8') as f:
        for r in hits:
            f.write(json.dumps({'at': cur['at'], **{k: r.get(k) for k in (
                'page', 'url', 'text_head', 'eng', 'gain', 'gain_4h', 'vel_x', 'new_since_last_read',
                'qwen_card_worthy', 'sensitive', 'story')}}, ensure_ascii=False) + '\n')
    ok = d.publish(f"inspo: velocity, {len(hits)} at velocity of {len(rows)} measured ({hours:.1f}h gap)",
                   ['scan/inspo/velocity-latest.json', 'scan/inspo/velocity-log.jsonl'])
    print('velocity: measured', len(rows), 'hits', len(hits), f'gap {hours:.1f}h', 'pushed', ok)
    for r in hits:
        print(f"  HIT {r['page']} +{r['gain']} gain_4h {r['gain_4h']} vel_x {r['vel_x']} cw={r.get('qwen_card_worthy')} "
              f"sens={r.get('sensitive')} {r['text_head']}")


if __name__ == '__main__':
    if len(sys.argv) == 4 and sys.argv[1] == '--test':
        test(sys.argv[2], sys.argv[3])
    else:
        main()
