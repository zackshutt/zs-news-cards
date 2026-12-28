# pagesq (Dec 8, 2026): second half of the Voyager competitor FB read (fbpages.sh). Runs INSIDE the desk container:
#   docker exec -i -w /desk desk python3 - < ~/webdesk-src/pagesq.py
# Input /desk/fbpages.json (fbpages.py output, copied by fbpages.sh), images in /desk/fbimg/<id>.jpg.
# 1. V1 qwen (vision, :8001) tags every standout in parallel: card_worthy yes/no + reason, topic tags, story one-liner.
# 2. Dedupes against scan/inspo/queue.jsonl by id/url AND the first 30 chars of text (pfbid links rotate), and queues the
#    new ones with inspo.py's own row_from (same ids/fields as `inspo.py add-fb`), so the desk breakdowns + fbgrab keep working.
# 3. Writes scan/inspo/pages-latest.json, commits + pushes through deskworker.publish (token in an auth header, never .git/config).
import base64, datetime, json, os, re, sys, urllib.request
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, '/desk')
import deskworker as d
d.REPO = '/desk/repo-velocity'

QWEN = os.environ.get('QWEN_URL', 'http://10.0.10.186:8001/v1/chat/completions')
PAR = 16
run = json.load(open('/desk/fbpages.json'))
d.sync_repo()
sys.path.insert(0, os.path.join(d.REPO, 'tools'))
import inspo  # noqa: E402  (row_from only; its add_rows uses the cloud's git)

PROMPT = """You pick stories for Zack Shutt's Facebook news cards. His lane: PC hardware and parts prices, PC/console gaming
news, big tech companies (Nvidia, AMD, Intel, Microsoft, Sony, Valve, AI companies) doing something people argue about.
A competitor page ({page}) posted this and it is beating that page's normal engagement {mult}x.
Post text: {text}
Today is {today}. GTA 6 is out on PS5 and Xbox (released November 2026). Your knowledge is older than these posts; never
reject a story because it conflicts with what you remember.
Be strict: most posts are NOT card-worthy. Say true only if all three hold: (1) it is in his lane above, (2) it is real
news or a real event, not a meme, ad, giveaway, trailer/poster drop, movie/TV/anime/celebrity/comics news or career advice,
(3) his audience would pick a side in the comments. Reply with JSON only:
{{"card_worthy": true/false, "reason": "<12 words max>", "tags": ["2-4 short topic tags"], "story": "<one line: what the story is>"}}"""


def qwen(s, page):
    msg = [{'type': 'text', 'text': PROMPT.format(today=datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=-7))).strftime('%B %-d, %Y'), page=page, mult=s['multiple_vs_median'], text=s['text'][:500])}]
    img = f"/desk/fbimg/{s['id']}.jpg"
    if os.path.exists(img):
        msg.append({'type': 'image_url', 'image_url': {'url': 'data:image/jpeg;base64,' + base64.b64encode(open(img, 'rb').read()).decode()}})
    body = {'model': 'qwen', 'messages': [{'role': 'user', 'content': msg}], 'max_tokens': 300, 'temperature': 0.2,
            'chat_template_kwargs': {'enable_thinking': False}}
    try:
        req = urllib.request.Request(QWEN, json.dumps(body).encode(), {'Content-Type': 'application/json'})
        out = json.load(urllib.request.urlopen(req, timeout=120))['choices'][0]['message']['content']
        j = json.loads(re.search(r'\{.*\}', out, re.S).group(0))
        return {'qwen_card_worthy': bool(j.get('card_worthy')), 'qwen_reason': str(j.get('reason', ''))[:160],
                'tags': [str(t) for t in j.get('tags', [])][:4], 'story': str(j.get('story', ''))[:200]}
    except Exception as e:
        return {'qwen_card_worthy': None, 'qwen_reason': f'qwen error: {repr(e)[:80]}', 'tags': [], 'story': ''}


jobs = []
for p in run['pages']:
    med = max(p.get('median_eng') or 0, 1)
    for s in p['standouts']:
        s['eng'] = (s.get('reactions') or 0) + (s.get('comments') or 0) + (s.get('shares') or 0)
        s['multiple_vs_median'] = round(s['eng'] / med, 2)
        jobs.append((s, p['name']))
with ThreadPoolExecutor(PAR) as ex:
    for (s, _), q in zip(jobs, ex.map(lambda j: qwen(*j), jobs)):
        s.update(q)

Q = os.path.join(d.REPO, 'scan/inspo/queue.jsonl')
have = d.jl('scan/inspo/queue.jsonl')
ids = {r['id'] for r in have}
urls = {r.get('url') for r in have}
heads = {(r.get('text') or '')[:30] for r in have if len(r.get('text') or '') >= 20}
new = []
for p in run['pages']:
    # same gate as `inspo.py add-fb`: under 5 image posts is too few to know what's above normal
    if p['posts_read'] < 5:
        for s in p['standouts']:
            s['queued'] = False
        continue
    med = max(p.get('median_eng') or 0, 1)
    for s in p['standouts']:
        dup = s['id'] in ids or s['url'] in urls or (len(s['text']) >= 20 and s['text'][:30] in heads)
        s['queued'] = not dup
        if dup:
            continue
        row = inspo.row_from({**s, 'page': p['name'], 'platform': 'fb', 'page_median': med})
        row.update(source='pages', qwen={k: s[k] for k in ('qwen_card_worthy', 'qwen_reason', 'tags', 'story')})
        new.append(row)
        ids.add(row['id']); urls.add(row['url']); heads.add(s['text'][:30])
with open(Q, 'a', encoding='utf-8') as f:
    for r in new:
        f.write(json.dumps(r, ensure_ascii=False) + '\n')

at = datetime.datetime.fromisoformat(run['at'])
latest = {
    'at': run['at'], 'at_phoenix': at.astimezone(datetime.timezone(datetime.timedelta(hours=-7))).strftime('%Y-%m-%d %H:%M MST'),
    'by': 'Voyager-1 webdesk (~/webdesk-src/fbpages.sh)',
    'note': 'card_worthy is null: tools/inspo_fb.js has no card-worthy flag of its own; qwen_card_worthy is V1 qwen\'s call.',
    'pages': [{'name': p['name'], 'url': p['url'], 'discovered': bool(p.get('discovered')), 'posts_read': p['posts_read'], 'median_eng': p['median_eng'],
               'login_wall': p['login_wall'], 'error': p['error'],
               'standouts': [{'url': s['url'], 'text_head': s['text'][:120], 'eng': s['eng'],
                              'multiple_vs_median': s['multiple_vs_median'], 'card_worthy': None,
                              'qwen_card_worthy': s['qwen_card_worthy'], 'qwen_reason': s['qwen_reason'], 'tags': s['tags'],
                              'story': s['story'], 'queued': s['queued'],
                              'image_url_local_if_any': f"file:///desk/fbimg/{s['id']}.jpg" if os.path.exists(f"/desk/fbimg/{s['id']}.jpg") else None}
                             for s in p['standouts']]} for p in run['pages']],
    'totals': {'pages': len(run['pages']), 'pages_read': sum(1 for p in run['pages'] if p['posts_read']),
               'posts_read': sum(p['posts_read'] for p in run['pages']), 'standouts': len(jobs), 'newly_queued': len(new),
               'qwen_card_worthy': sum(1 for s, _ in jobs if s['qwen_card_worthy']),
               'login_wall': any(p['login_wall'] for p in run['pages'])},
    'newly_queued': [{'id': r['id'], 'page': r['page'], 'url': r['url'], 'eng': r['eng'], 'ratio': r['ratio'],
                      'qwen_card_worthy': r['qwen']['qwen_card_worthy'], 'story': r['qwen']['story']} for r in new]}
for p in latest['pages']:
    p['read_at'] = run['at']
if os.environ.get('READ_MODE') == 'hot':  # Dec 23: the hourly read covers ~10 pages; keep the last read of the others
    try:
        old = json.load(open(os.path.join(d.REPO, 'scan/inspo/pages-latest.json')))
        got = {p['name'] for p in latest['pages']}
        latest['pages'] += [{**p, 'read_at': p.get('read_at', old['at'])} for p in old['pages'] if p['name'] not in got]
        latest['read_mode'] = 'hot'
    except (OSError, ValueError, KeyError) as e:
        print('old pages-latest not merged', repr(e)[:80])
json.dump(latest, open(os.path.join(d.REPO, 'scan/inspo/pages-latest.json'), 'w'), ensure_ascii=False, indent=1)
t = latest['totals']
ok = d.publish(f"inspo: Voyager competitor FB read, {t['pages_read']} pages, {t['standouts']} standouts, {len(new)} new",
               ['scan/inspo/queue.jsonl', 'scan/inspo/pages-latest.json'])
print('pages read', t['pages_read'], 'posts', t['posts_read'], 'standouts', t['standouts'], 'queued', len(new),
      'qwen card-worthy', t['qwen_card_worthy'], 'login wall', t['login_wall'], 'pushed', ok)
