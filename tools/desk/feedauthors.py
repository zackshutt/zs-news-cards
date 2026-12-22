# feedauthors (Dec 21, 2026): which home-feed posts are in Zack's lane, and which pages behind them are worth reading directly.
# Zack: "see what other pages are posting too not just newspubs". Last step of fbfeed.sh. Runs INSIDE the desk container:
#   docker exec -i -w /desk desk python3 - < ~/webdesk-src/feedauthors.py
# Input /desk/fbfeed.json (fbfeed.py). V1 qwen tags every post with a post link and 300+ engagement, 16 at once.
# Output: /desk/feed_tags.json    {at, posts: {<post id>: {post_in_lane, page_in_lane, reason}}}   (velocity.py)
#         /desk/feed_authors.json {<url>: {name, url, first_seen, last_seen, times_seen, reason}}  (fbpages.sh reads the newest 8)
# Pages not seen for 7 days drop off. A failed qwen call tags nothing (null), so it never makes a hit or a page.
import base64, datetime, json, os, re, urllib.request
from concurrent.futures import ThreadPoolExecutor

QWEN = os.environ.get('QWEN_URL', 'http://10.0.10.186:8001/v1/chat/completions')
PAR, MIN_ENG, KEEP_DAYS = 16, 300, 7
AUTHORS, TAGS = '/desk/feed_authors.json', '/desk/feed_tags.json'
PROMPT = """Today is {today}. GTA 6 is out on PS5 and Xbox (released November 2026). Your knowledge is older than these posts; never
reject a story because it conflicts with what you remember.
This is one post from a Facebook home feed.
Page name: {page}
Post text: {text}
Answer two separate questions, strictly.
page_in_lane: is this a page mainly about technology, PC hardware, PC building or video games (news, tips or memes)? Judge from
its name and this post. General news, finance, entertainment, movie/TV, meme, sports and lifestyle pages, shops, brands
advertising their own product, and private people are false. A fan page for a movie, TV show or other franchise (Star Wars, The
Walking Dead) is false even when this one post is about a game. If you can't tell, false.
post_in_lane: is this post itself about PC hardware or parts prices, PC/console gaming, or a big tech or AI company (Nvidia, AMD,
Intel, Microsoft, Sony, Valve, OpenAI and similar) doing something? Ads, movies/TV, celebrities, sports and politics are false.
Reply with JSON only: {{"page_in_lane": true/false, "post_in_lane": true/false, "reason": "<10 words max>"}}"""


def qwen(p):
    t = ask(p)
    return t if t['post_in_lane'] is not None else ask(p, 0.3)  # one retry: usually broken JSON


def ask(p, temperature=0):
    msg = [{'type': 'text', 'text': PROMPT.format(
        today=datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=-7))).strftime('%B %-d, %Y'),
        page=p['author'], text=(p.get('text') or '')[:400])}]
    img = f"/desk/fbimg/{p['id']}.jpg"
    if os.path.exists(img):
        msg.append({'type': 'image_url', 'image_url': {'url': 'data:image/jpeg;base64,' + base64.b64encode(open(img, 'rb').read()).decode()}})
    body = {'model': 'qwen', 'messages': [{'role': 'user', 'content': msg}], 'max_tokens': 150, 'temperature': temperature,
            'chat_template_kwargs': {'enable_thinking': False}}
    try:
        req = urllib.request.Request(QWEN, json.dumps(body).encode(), {'Content-Type': 'application/json'})
        out = json.load(urllib.request.urlopen(req, timeout=60))['choices'][0]['message']['content']
        j = json.loads(re.search(r'\{.*\}', out, re.S).group(0))
        return {'page_in_lane': j.get('page_in_lane') is True, 'post_in_lane': j.get('post_in_lane') is True,
                'reason': str(j.get('reason', ''))[:120]}
    except Exception as e:
        return {'page_in_lane': None, 'post_in_lane': None, 'reason': f'qwen error: {repr(e)[:80]}'}


def update_authors(au, posts, tags, at):
    """Fold one feed read into the discovered-pages list. A page counts once per read."""
    seen = {}
    for p in posts:
        u = (p.get('author_url') or '').rstrip('/')
        if tags[p['id']]['page_in_lane'] and re.match(r'https://www\.facebook\.com/(profile\.php\?id=\d+|[^/?]+)$', u):  # no /groups/, /reel/...
            seen.setdefault(u, (p['author'], tags[p['id']]['reason']))
    for u, (name, why) in seen.items():
        a = au.setdefault(u, {'name': name, 'url': u, 'first_seen': at, 'last_seen': '', 'times_seen': 0})
        if a['last_seen'] != at:
            a.update(name=name, last_seen=at, times_seen=a['times_seen'] + 1, reason=why)
    cut = (datetime.datetime.fromisoformat(at) - datetime.timedelta(days=KEEP_DAYS)).isoformat(timespec='seconds')
    return {u: a for u, a in au.items() if a['last_seen'] >= cut}


def save(path, obj):
    json.dump(obj, open(path + '.tmp', 'w'), ensure_ascii=False, indent=1)
    os.replace(path + '.tmp', path)


def main():
    feed = json.load(open('/desk/fbfeed.json'))
    posts = []
    for p in feed['posts']:
        p['author'] = (p.get('author') or '').split('\n')[0].strip()
        if p.get('url') and p['eng'] >= MIN_ENG and not any(o in p['author'].lower() for o in ('zack shutt', 'meta pcs')):
            posts.append(p)
    with ThreadPoolExecutor(PAR) as ex:
        tags = dict(zip([p['id'] for p in posts], ex.map(qwen, posts)))
    save(TAGS, {'at': feed['at'], 'posts': tags})
    try:
        old = json.load(open(AUTHORS))
    except (OSError, ValueError):
        old = {}
    before = set(old)
    au = update_authors(old, posts, tags, feed['at'])
    save(AUTHORS, au)
    print('feedauthors: tagged', len(posts), 'posts in lane', sum(bool(t['post_in_lane']) for t in tags.values()),
          'errors', sum(t['post_in_lane'] is None for t in tags.values()), 'pages known', len(au), 'new', len(set(au) - before))


if __name__ == '__main__':
    main()
