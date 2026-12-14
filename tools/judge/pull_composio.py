# Paste into COMPOSIO_REMOTE_WORKBENCH as one cell (about 60 to 120 s). Pulls the Zack Shutt FB page
# posts (16 days, 4-day windows split until < 25) with reactions/comments/shares + post_media_view,
# and @ZackShutt media posts (7 days) with public_metrics. Prints a compact block between
# BEGIN_JUDGE_DATA / END_JUDGE_DATA md5=... : copy it exactly into a file (fields are | separated) for tools/judge/export.py.
import json, datetime as dt, contextlib, io
from concurrent.futures import ThreadPoolExecutor
PAGE = '656551117547269'; ACCT = 'zack shutt page'; DAYS = 16
FIELDS = ('id,created_time,status_type,message,full_picture,permalink_url,'
          'reactions.summary(true).limit(0),comments.summary(true).limit(0),shares')
now = dt.datetime.now(dt.timezone.utc)
def fbwin(a, b):
    r, e = run_composio_tool('FACEBOOK_GET_PAGE_POSTS', {'page_id': PAGE, 'fields': FIELDS, 'limit': 25,
                             'since': int(a.timestamp()), 'until': int(b.timestamp())}, account=ACCT)
    if e: return [('err', str(e)[:200])]
    rows = (r.get('data') or {}).get('data') or []
    if len(rows) >= 25 and (b - a) > dt.timedelta(hours=3):
        m = a + (b - a) / 2
        return fbwin(a, m) + fbwin(m, b)
    return rows
wins = []; t = now - dt.timedelta(days=DAYS)
while t < now:
    wins.append((t, min(t + dt.timedelta(days=4), now))); t += dt.timedelta(days=4)
errs = []; posts = {}
with contextlib.redirect_stdout(io.StringIO()):
    with ThreadPoolExecutor(4) as ex:
        results = list(ex.map(lambda w: fbwin(*w), wins))
for res in results:
    for p in res:
        if isinstance(p, tuple): errs.append(p[1]); continue
        posts[p['id']] = p
import time
def views(pid):
    # Retries: on Dec 13 every insights call failed silently and all views exported as 0.
    for attempt in range(3):
        r, e = run_composio_tool('FACEBOOK_GET_POST_INSIGHTS', {'post_id': pid, 'metrics': 'post_media_view'}, account=ACCT)
        if not e:
            try:
                d = r['data']; d = d.get('data', d)
                for m in (d if isinstance(d, list) else [d]):
                    if m.get('name') == 'post_media_view':
                        v = m.get('values') or []
                        if v and v[-1].get('value') is not None:
                            return pid, v[-1].get('value')
            except Exception:
                pass
        time.sleep(2 * (attempt + 1))
    return pid, None
fb = []
photo_ids = [p['id'] for p in posts.values() if p.get('status_type') == 'added_photos']
with contextlib.redirect_stdout(io.StringIO()):
    with ThreadPoolExecutor(16) as ex:
        vmap = dict(ex.map(views, photo_ids))
view_fail = sum(1 for v in vmap.values() if v is None)
if view_fail: errs.append(f'fb views: {view_fail}/{len(vmap)} insights calls failed')
for p in posts.values():
    fb.append({'id': p['id'], 'created_time': p.get('created_time'), 'status_type': p.get('status_type'),
               'message': (p.get('message') or '')[:300], 'full_picture': p.get('full_picture'),
               'permalink_url': p.get('permalink_url'),
               'reactions': ((p.get('reactions') or {}).get('summary') or {}).get('total_count', 0),
               'comments': ((p.get('comments') or {}).get('summary') or {}).get('total_count', 0),
               'shares': (p.get('shares') or {}).get('count', 0),
               'views': vmap.get(p['id'])})
with contextlib.redirect_stdout(io.StringIO()):
    xr, xe = run_composio_tool('TWITTER_RECENT_SEARCH', {'query': 'from:ZackShutt -is:retweet -is:reply has:media',
        'max_results': 100, 'tweet_fields': ['created_at', 'public_metrics', 'attachments'],
        'expansions': ['attachments.media_keys'], 'media_fields': ['type', 'url']})
x = []
if xe: errs.append('x: ' + str(xe)[:200])
else:
    d = xr.get('data') or {}
    media = {m['media_key']: m for m in (d.get('includes') or {}).get('media', [])}
    for tw in d.get('data') or []:
        ms = [media.get(k, {}) for k in (tw.get('attachments') or {}).get('media_keys', [])]
        pm = tw.get('public_metrics') or {}
        x.append({'id': tw['id'], 'created_at': tw.get('created_at'), 'text': tw.get('text', '')[:300],
                  'media': [{'type': m.get('type'), 'url': m.get('url')} for m in ms],
                  'likes': pm.get('like_count'), 'reposts': pm.get('retweet_count'), 'replies': pm.get('reply_count'),
                  'quotes': pm.get('quote_count'), 'bookmarks': pm.get('bookmark_count'), 'impressions': pm.get('impression_count')})
# ---- compact block for the cloud session to copy (md5-checked by tools/judge/export.py) ----
import hashlib, statistics, re
def clean(t, n=70):
    t = re.sub(r'[^\x20-\x7e]', '', (t or '').replace('|', '/').replace('\n', ' '))
    return re.sub(r'\s+', ' ', t).strip()[:n].rstrip()
def age_h(ts):
    t = dt.datetime.fromisoformat(ts.replace('Z', '+00:00').replace('+0000', '+00:00'))
    return (now - t).total_seconds() / 3600
photos = [p for p in fb if p['status_type'] == 'added_photos']
eng = lambda p: p['reactions'] + p['comments'] + p['shares']
old = [p for p in photos if 48 <= age_h(p['created_time']) <= 14 * 24]
xcards = [t for t in x if any(m['type'] == 'photo' for m in t['media']) and not any(m['type'] in ('video', 'animated_gif') for m in t['media'])]
xold = [t for t in xcards if age_h(t['created_at']) >= 24]
med = lambda v: statistics.median(v) if v else None
base = {'pulled_at': now.strftime('%Y-%m-%dT%H:%MZ'), 'fb_eng_med14': med([eng(p) for p in old]), 'fb_views_med14': med([p['views'] for p in old if p['views'] is not None]),
        'fb_n14': len(old), 'x_likes_med7': med([t['likes'] or 0 for t in xold]), 'x_n7': len(xold), 'errors': len(errs), 'fb_views_missing': view_fail}
lines = [json.dumps(base, separators=(',', ':'))]
for p in sorted(photos, key=lambda p: p['created_time']):
    if age_h(p['created_time']) <= 5 * 24:
        lines.append('|'.join(['fb', p['id'], p['created_time'][:16], str(p['reactions']), str(p['comments']), str(p['shares']), str(p['views'] or 0), clean(p['message'])]))
for t in sorted(xcards, key=lambda t: t['created_at']):
    if age_h(t['created_at']) <= 5 * 24:
        img = next((m['url'] for m in t['media'] if m['type'] == 'photo' and m.get('url')), '') or ''
        lines.append('|'.join(['x', t['id'], t['created_at'][:16], str(t['likes'] or 0), str(t['reposts'] or 0), str(t['replies'] or 0),
                                str(t['quotes'] or 0), str(t['bookmarks'] or 0), str(t['impressions'] or 0), str(len(t['media'])), img, clean(t['text'])]))
body = '\n'.join(lines)
print('BEGIN_JUDGE_DATA'); print(body); print('END_JUDGE_DATA md5=' + hashlib.md5(body.encode()).hexdigest())
