# fbfeed: read Zack's own Facebook home feed (logged in as the Zack Shutt page) in Voyager-1's webdesk `web` Chrome,
# like a person scrolling (Dec 6, 2026, Zack: "the default feed ... will show content relevant to what im posting").
# READ-ONLY: no clicks, no typing, no likes/follows/comments. Runs INSIDE the webdesk container:
#   docker exec -i webdesk python3 - < ~/webdesk-src/fbfeed.py
# Writes /data/fbgrab/feed.json (every image or video post seen: author, url, text, counts) and saves the image of each
# post with 300+ engagements to /data/fbgrab/feed/<id>.jpg (FB image links expire, so grab while the page is open).
import asyncio, datetime, hashlib, json, os
from playwright.async_api import async_playwright

CDP = 'http://127.0.0.1:9221'
OUT = '/data/fbgrab'
LOG = '/data/logs/actions.jsonl'
SCROLLS = int(os.environ.get('FEED_SCROLLS', '60'))
MIN_SAVE = 300
GRAB = r"""() => {
  const num = t => { const m = /^([\d.,]+)\s*([KM]?)$/i.exec((t || '').trim()); if (!m) return null;
    const v = parseFloat(m[1].replace(/,/g, '')); return Math.round(v * ({ K: 1e3, M: 1e6 }[m[2].toUpperCase()] || 1)); };
  const out = [];
  for (const a of document.querySelectorAll('div[aria-posinset]')) {
    const img = [...a.querySelectorAll('img')].filter(i => i.naturalWidth >= 400)
      .sort((x, y) => y.naturalWidth * y.naturalHeight - x.naturalWidth * x.naturalHeight)[0];
    const vid = a.querySelector('video');
    const src = img ? (img.currentSrc || img.src) : ((vid && vid.poster) || '');
    if (!src) continue;  // text-only posts are skipped; image and video posts (poster frame) are kept
    const labels = [...a.querySelectorAll('[aria-label]')].map(e => e.getAttribute('aria-label'));
    const lab = re => { for (const l of labels) { const m = re.exec(l); if (m) return num(m[1]); } return 0; };
    const counts = [...a.querySelectorAll('span')].map(s => s.innerText).map(num).filter(v => v !== null);
    const msg = a.querySelector('[data-ad-preview="message"], [data-ad-comet-preview="message"]');
    const nameEl = a.querySelector('[data-ad-rendering-role="profile_name"] a, h4 a, h3 a, strong a, a strong, h4, h3');
    const links = [...a.querySelectorAll('a[href]')].map(x => x.href);
    let url = links.find(h => /\/posts\/|\/photos\/|photo\.php|\/photo\/\?fbid|story_fbid|pfbid/.test(h)) || '';
    if (url && !/fbid=/.test(url)) url = url.split('?')[0];
    else if (url) url = url.split('&__')[0];
    const text = msg ? msg.innerText.slice(0, 400) : ((img && img.alt) || '');
    out.push({ url, author: nameEl ? nameEl.innerText.trim().slice(0, 80) : '', text,
      image_src: src, kind: img ? 'image' : 'video',
      reactions: counts.length ? counts[0] : 0,
      comments: lab(/post, ([\d.,]+[KM]?) comments?/i), shares: lab(/post, ([\d.,]+[KM]?) shares?/i) });
  }
  return out;
}"""


def log(**kw):
    with open(LOG, 'a') as f:
        f.write(json.dumps({'at': datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds'),
                            'tool': 'fbfeed', 'profile': 'web', **kw}) + '\n')


async def main():
    os.makedirs(OUT + '/feed', exist_ok=True)
    got = {}
    async with async_playwright() as pw:
        b = await pw.chromium.connect_over_cdp(CDP)  # never b.close(): that would close the shared Chrome
        page = await b.contexts[0].new_page()
        try:
            await page.goto('https://www.facebook.com/', wait_until='domcontentloaded', timeout=45000)
            log(action='read', url='https://www.facebook.com/ (home feed)')
            await page.bring_to_front()  # FB leaves posts empty in a background tab
            await page.wait_for_timeout(6000)
            if await page.evaluate("() => !!document.querySelector('a[href*=\"/login\"]')"):
                print('LOGGED OUT'); return
            for i in range(SCROLLS):
                for p in await page.evaluate(GRAB):
                    p['eng'] = p['reactions'] + p['comments'] + p['shares']
                    key = p['url'] or (p['author'] + '|' + p['text'][:60])
                    p['id'] = 'feed-' + hashlib.sha1(key.encode()).hexdigest()[:10]
                    if p['eng'] >= MIN_SAVE and not os.path.exists(f"{OUT}/feed/{p['id']}.jpg"):
                        try:
                            r = await page.request.get(p['image_src'], timeout=20000)
                            body = await r.body()
                            if r.ok and len(body) > 5000:
                                open(f"{OUT}/feed/{p['id']}.jpg", 'wb').write(body)
                        except Exception as e:
                            print('image fail', p['id'], repr(e)[:80])
                    if key not in got or p['eng'] > got[key]['eng']:
                        got[key] = p
                await page.mouse.move(640, 500)
                await page.mouse.wheel(0, 1000)
                await page.wait_for_timeout(2000)
        finally:
            await page.close()
    rows = sorted(got.values(), key=lambda p: -p['eng'])
    for p in rows:
        p.pop('image_src', None)
        p['has_image'] = os.path.exists(f"{OUT}/feed/{p['id']}.jpg")
    json.dump({'at': datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds'), 'posts': rows},
              open(OUT + '/feed.json', 'w'), ensure_ascii=False, indent=1)
    print(len(rows), 'image posts;', sum(p['has_image'] for p in rows), 'images saved; top', [p['eng'] for p in rows[:5]])

asyncio.run(main())
