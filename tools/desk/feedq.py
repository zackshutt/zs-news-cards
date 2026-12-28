# feedq: queue the standouts from Voyager's FB home-feed read (fbfeed.py) for the desk breakdowns + storydesk (Dec 6, 2026).
# Runs INSIDE the desk container (uses the desk's repo clone + push):
#   docker exec -i -w /desk desk python3 - < ~/webdesk-src/feedq.py
# Input /desk/fbfeed.json (copied by fbfeed.sh), images already in /desk/fbimg/<id>.jpg.
# Standout = image post with a post link (ads have none), not Zack's own, eng >= max(1000, 4x the feed median). Top 10 per read.
# Output: rows appended to scan/inspo/queue.jsonl (page "<author> (feed)", ratio vs feed median, so storydesk's
# ratio>=1.5 filter picks them up) + scan/inspo/feed-latest.json (numbered list for the 4h competitor read).
import datetime, json, os, statistics, sys
sys.path.insert(0, '/desk')
import deskworker as d
d.REPO = '/desk/repo-velocity'

feed = json.load(open('/desk/fbfeed.json'))
for p in feed['posts']:
    p['author'] = (p.get('author') or '').split('\n')[0].strip()
# no post link = almost always a Sponsored ad; skip those and Zack's own posts
posts = [p for p in feed['posts'] if p.get('url') and not any(o in p['author'].lower() for o in ('zack shutt', 'meta pcs'))]
med = max(statistics.median([p['eng'] for p in posts]) if posts else 1, 1)
bar = max(1000, 4 * med)
wins = [p for p in posts if p['eng'] >= bar and p.get('has_image') and os.path.exists(f"/desk/fbimg/{p['id']}.jpg")][:10]
d.sync_repo()
Q = os.path.join(d.REPO, 'scan/inspo/queue.jsonl')
have = d.jl('scan/inspo/queue.jsonl')
ids = {r['id'] for r in have}
heads = {(r.get('text') or '')[:40] for r in have if len(r.get('text') or '') >= 20}
now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds')
new = []
for p in wins:
    p['queued'] = p['id'] not in ids and p['text'][:40] not in heads
    if p['queued']:
        new.append({'id': p['id'], 'page': f"{p.get('author') or 'unknown'} (feed)", 'platform': 'fb', 'source': 'feed',
                    'url': p['url'] or 'https://www.facebook.com/#feed', 'image_url': f"file:///desk/fbimg/{p['id']}.jpg",
                    'text': p['text'][:600], 'posted_at': '',
                    'metrics': {k: p[k] for k in ('reactions', 'comments', 'shares')}, 'eng': p['eng'],
                    'page_median': med, 'ratio': round(p['eng'] / med, 2), 'added': now})
with open(Q, 'a', encoding='utf-8') as f:
    for r in new:
        f.write(json.dumps(r, ensure_ascii=False) + '\n')
latest = {'at': feed['at'], 'seen': len(feed['posts']), 'feed_median': med, 'bar': bar,
          'standouts': [{'n': i + 1, 'id': p['id'], 'author': p.get('author'), 'eng': p['eng'], 'ratio': round(p['eng'] / med, 1),
                         'url': p['url'], 'text': p['text'][:200], 'queued': p['queued']} for i, p in enumerate(wins)]}
json.dump(latest, open(os.path.join(d.REPO, 'scan/inspo/feed-latest.json'), 'w'), ensure_ascii=False, indent=1)
ok = d.publish(f"inspo: FB feed read, {len(wins)} standouts, {len(new)} new", ['scan/inspo/queue.jsonl', 'scan/inspo/feed-latest.json'])
print('seen', len(feed['posts']), 'median', med, 'standouts', len(wins), 'queued', len(new), 'pushed', ok)
