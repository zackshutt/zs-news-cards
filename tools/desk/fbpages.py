# fbpages (Dec 8, 2026): the 4h competitor FB read, moved off Zack's office Chrome onto Voyager-1's webdesk `web` Chrome
# (Zack: "cant voyager do that?"). Runs INSIDE the webdesk container:
#   docker exec -i webdesk python3 - < ~/webdesk-src/fbpages.py
# Input (copied in by fbpages.sh): /data/fbgrab/pages_in.json (pages from scan/inspo/pages.json that have an fb link)
# and /data/fbgrab/inspo_fb.js (the repo's tools/inspo_fb.js, run as-is on each page so the numbers match the old
# Chrome run; the one change: it also returns the standout's image src so the image is saved while the page is open).
# READ-ONLY: goto + scroll only. No clicks, no typing, no likes/follows/comments. One tab, pages one after another,
# a few seconds apart. Every page visit is logged to /data/logs/actions.jsonl.
# Output: /data/fbgrab/pages_out.json and /data/fbgrab/pages/<id>.jpg (id = inspo.py's sha1(url)[:10]).
import asyncio, datetime, hashlib, json, os, random, re, time
from playwright.async_api import async_playwright

CDP = 'http://127.0.0.1:9221'
OUT = '/data/fbgrab'
LOG = '/data/logs/actions.jsonl'
# Dec 21: discovered pages (from the home feed) come after the listed ones and only start inside this many seconds, so the
# run ends before the :33 cloud read. Each is capped at DISC_TIMEOUT_S; a bad one never touches the listed pages.
DISC_START_BY_S = 780
DISC_TIMEOUT_S = 75
SRC = open(OUT + '/inspo_fb.js').read()
# take the async IIFE out of inspo_fb.js (it is written for the cloud's javascript_tool) and return its image src too
IIFE = SRC[SRC.index('(async () =>'):SRC.rindex('})();') + 4]
IIFE = IIFE.replace("image_url: ''", "image_url: (img.currentSrc || img.src)")
# Dec 13: also return EVERY post read (url, text head, eng) so velocity.py can measure engagement gained between reads
IIFE = IIFE.replace("posts: wins })", "posts: wins, all: all.map(p => ({ url: p.url, t: (p.text || '').slice(0, 60), eng: p.eng })) })")
assert 'all: all.map' in IIFE, 'inspo_fb.js changed shape; velocity needs the all-posts list'
JS = 'async () => ' + IIFE


def log(**kw):
    with open(LOG, 'a') as f:
        f.write(json.dumps({'at': datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds'),
                            'tool': 'fbpages', 'profile': 'web', **kw}) + '\n')


def decode(s):
    return json.loads(s.replace('~E~', '=').replace('~A~', '&').replace('~Q~', '?'))


async def read_page(page, p):
    r = {'name': p['name'], 'url': p['fb'], 'posts_read': 0, 'median_eng': None, 'top_eng': [], 'standouts': [],
         'login_wall': False, 'error': None}
    await page.goto(p['fb'], wait_until='domcontentloaded', timeout=45000)
    log(action='read', url=p['fb'])
    await page.bring_to_front()  # FB leaves posts empty in a background tab
    await page.wait_for_timeout(5000)
    wall = await page.evaluate("""() => !!document.querySelector('form[action*="login"], input[name="pass"]')
        || (!!document.querySelector('a[href*="/login"]') && !document.querySelector('div[aria-posinset]'))""")
    if wall:
        r['login_wall'] = True
        return r
    if 'checkpoint' in page.url or await page.evaluate("() => !!document.querySelector('iframe[src*=captcha]')"):
        r['error'] = 'checkpoint/captcha shown, skipped'
        return r
    d = decode(await page.evaluate(JS))
    r.update(posts_read=d['n'], median_eng=d['median'], top_eng=d['top_eng'])
    r['all'] = d.get('all', [])
    os.makedirs(OUT + '/pages', exist_ok=True)
    for s in d['posts']:
        src = s.pop('image_url', '') or ''
        s['id'] = hashlib.sha1(s['url'].encode()).hexdigest()[:10]
        s['has_image'] = os.path.exists(f"{OUT}/pages/{s['id']}.jpg")
        if src and not s['has_image']:
            try:
                g = await page.request.get(src, timeout=20000)
                body = await g.body()
                if g.ok and len(body) > 5000:
                    open(f"{OUT}/pages/{s['id']}.jpg", 'wb').write(body)
                    s['has_image'] = True
            except Exception as e:
                print('image fail', s['id'], repr(e)[:80])
        r['standouts'].append(s)
    return r


async def main():
    pages = json.load(open(OUT + '/pages_in.json'))
    res, t0 = [], time.time()
    async with async_playwright() as pw:
        b = await pw.chromium.connect_over_cdp(CDP)  # never b.close(): that would close the shared Chrome
        page = await b.contexts[0].new_page()
        try:
            for i, p in enumerate(pages):
                if p.get('discovered') and time.time() - t0 > DISC_START_BY_S:
                    print(f"out of time, {len(pages) - i} discovered pages not read")
                    break
                try:
                    r = await (asyncio.wait_for(read_page(page, p), DISC_TIMEOUT_S) if p.get('discovered') else read_page(page, p))
                except Exception as e:
                    r = {'name': p['name'], 'url': p['fb'], 'posts_read': 0, 'median_eng': None, 'standouts': [],
                         'login_wall': False, 'error': repr(e)[:200]}
                if p.get('discovered'):
                    r['discovered'] = True
                res.append(r)
                print(f"{r['name']}: {r['posts_read']} posts, median {r['median_eng']}, {len(r['standouts'])} standouts"
                      + (' LOGIN WALL' if r['login_wall'] else '') + (f" ERR {r['error']}" if r['error'] else ''), flush=True)
                if i == 1 and all(x['login_wall'] for x in res):
                    print('login wall on the first pages, stopping (not logging in)')
                    for q in pages[i + 1:]:
                        res.append({'name': q['name'], 'url': q['fb'], 'posts_read': 0, 'median_eng': None,
                                    'standouts': [], 'login_wall': True, 'error': 'not read: login wall on earlier pages'})
                    break
                await page.wait_for_timeout(random.randint(3000, 7000))
        finally:
            await page.close()
    json.dump({'at': datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds'), 'pages': res},
              open(OUT + '/pages_out.json', 'w'), ensure_ascii=False, indent=1)

asyncio.run(main())
