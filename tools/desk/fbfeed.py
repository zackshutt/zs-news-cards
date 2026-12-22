# fbfeed: read Zack's own Facebook home feed (logged in as the Zack Shutt page) in Voyager-1's webdesk `web` Chrome,
# like a person scrolling (Dec 6, 2026, Zack: "the default feed ... will show content relevant to what im posting").
# READ-ONLY: no clicks, no typing, no likes/follows/comments. Runs INSIDE the webdesk container:
#   docker exec -i webdesk python3 - < ~/webdesk-src/fbfeed.py
# Writes /data/fbgrab/feed.json (every image or video post seen: author, url, text, counts) and saves the image of each
# post with 300+ engagements to /data/fbgrab/feed/<id>.jpg (FB image links expire, so grab while the page is open).
# Dec 21: each post also gets `age_h` + `posted_at` and `author_url`. FB draws the visible "5 hours ago" as an SVG with no
# readable text, but hovering it (no click) shows the full date in a tooltip and fills in the post's permalink.
# No tooltip = age_h null, never guessed.
import asyncio, datetime, hashlib, json, os, re, time
from playwright.async_api import async_playwright

CDP = 'http://127.0.0.1:9221'
OUT = '/data/fbgrab'
LOG = '/data/logs/actions.jsonl'
SCROLLS = int(os.environ.get('FEED_SCROLLS', '60'))
MIN_SAVE = 300
HOVER_BUDGET_S = 100  # total time allowed for timestamp hovers in one read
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
    // photo link first: a hover fills in the timestamp's /posts/ link later, which must not change the post's key mid-scroll
    let url = links.find(h => /\/photos\/|photo\.php|\/photo\/\?fbid/.test(h)) || '';
    const perma = links.find(h => /\/posts\/|story_fbid|pfbid/.test(h)) || '';
    const nameA = nameEl ? (nameEl.closest('a[href]') || nameEl.querySelector('a[href]')) : null;
    if (url && !/fbid=/.test(url)) url = url.split('?')[0];
    else if (url) url = url.split('&__')[0];
    const text = msg ? msg.innerText.slice(0, 400) : ((img && img.alt) || '');
    out.push({ url, perma, pos: a.getAttribute('aria-posinset'), author_href: nameA ? nameA.href : '',
      author: nameEl ? nameEl.innerText.trim().split('\n')[0].trim().slice(0, 80) : '', text,
      image_src: src, kind: img ? 'image' : 'video',
      reactions: counts.length ? counts[0] : 0,
      comments: lab(/post, ([\d.,]+[KM]?) comments?/i), shares: lab(/post, ([\d.,]+[KM]?) shares?/i) });
  }
  return out;
}"""


# the timestamp link of one post: an svg-only link that is not an ad's outbound link
TIME_BOX = r"""pos => {
  const a = document.querySelector(`div[aria-posinset="${pos}"]`); if (!a) return null;
  const c = [...a.querySelectorAll('a[href]')].find(x => x.querySelector('svg use') && !x.innerText.trim()
    && /^https:\/\/www\.facebook\.com\//.test(x.href)); if (!c) return null;
  const b = c.getBoundingClientRect();
  return b.width < 30 ? null : { x: b.x + Math.min(b.width, 60) / 2, y: b.y + b.height / 2, vh: innerHeight, href: c.href };
}"""
TIPS = "() => [...document.querySelectorAll('[role=tooltip]')].map(e => e.innerText)"
DATE = re.compile(r'([A-Z][a-z]+ \d{1,2}, \d{4}) at (\d{1,2}:\d\d) ([AP]M)')


def clean_url(h):
    """Drop the tracking query; keep only the ids a link cannot work without."""
    base, _, q = (h or '').partition('?')
    keep = [kv for kv in q.split('&') if re.match(r'(id|story_fbid)=', kv)] if base.endswith('.php') else []
    return base + ('?' + '&'.join(keep) if keep else '')


def parse_tip(tip, offset_min):
    """'Monday, December 21, 2026 at 7:16 PM' in the browser's timezone -> aware UTC datetime, or None."""
    m = DATE.search(re.sub(r'\s+', ' ', tip or ''))
    if not m:
        return None
    t = datetime.datetime.strptime(' '.join(m.groups()), '%B %d, %Y %I:%M %p')
    return (t + datetime.timedelta(minutes=offset_min)).replace(tzinfo=datetime.timezone.utc)


async def hover_time(page, pos, offset_min):
    """Hover one post's timestamp (never click). Returns (posted datetime or None, permalink or '', px scrolled back, tried)."""
    back = 0
    b = await page.evaluate(TIME_BOX, pos)
    if b and b['y'] < 75 and b['y'] > -1200:  # scrolled just past it: go back up a little, like a person would
        back = 300 - b['y']
        await page.mouse.move(640, 500)
        await page.mouse.wheel(0, -back)
        await page.wait_for_timeout(500)
        b = await page.evaluate(TIME_BOX, pos)
    if not b or b['y'] < 75 or b['y'] > b['vh'] - 15:
        return None, '', back, False
    if await page.evaluate(TIPS):  # an old tooltip still showing would be read as this post's date
        await page.mouse.move(5, 400)
        await page.wait_for_timeout(600)
        if await page.evaluate(TIPS):
            return None, '', back, False
    await page.mouse.move(b['x'], b['y'], steps=3)
    when, href = None, ''
    for _ in range(6):
        await page.wait_for_timeout(200)
        tips = await page.evaluate(TIPS)
        when = next((w for w in (parse_tip(t, offset_min) for t in tips) if w), None)
        if when:
            nb = await page.evaluate(TIME_BOX, pos)
            href = nb['href'] if nb else ''
            break
    await page.mouse.move(5, 400)
    await page.wait_for_timeout(150)
    return when, href, back, True


def log(**kw):
    with open(LOG, 'a') as f:
        f.write(json.dumps({'at': datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds'),
                            'tool': 'fbfeed', 'profile': 'web', **kw}) + '\n')


async def main():
    os.makedirs(OUT + '/feed', exist_ok=True)
    got, times, permas, tries, spent = {}, {}, {}, {}, 0.0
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
            offset_min = await page.evaluate('() => new Date().getTimezoneOffset()')
            for i in range(SCROLLS):
                rows, back = await page.evaluate(GRAB), 0
                for p in rows:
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
                    p['key'] = key
                    if p['perma'] and key not in permas:
                        permas[key] = clean_url(p['perma'])
                for p in rows:
                    key = p['key']
                    if key in times or tries.get(key, 0) >= 2 or spent > HOVER_BUDGET_S:
                        continue
                    t0 = time.time()
                    try:
                        when, href, b, tried = await hover_time(page, p['pos'], offset_min)
                        back += b
                        tries[key] = tries.get(key, 0) + (1 if tried else 0)
                        if when:
                            times[key] = when
                            if re.search(r'/posts/|story_fbid|pfbid', href):
                                permas[key] = clean_url(href)
                    except Exception as e:
                        tries[key] = tries.get(key, 0) + 1
                        print('hover fail', repr(e)[:80])
                    spent += time.time() - t0
                await page.mouse.move(640, 500)
                await page.mouse.wheel(0, 1000 + back)
                await page.wait_for_timeout(2000)
        finally:
            await page.close()
    now = datetime.datetime.now(datetime.timezone.utc)
    rows = sorted(got.values(), key=lambda p: -p['eng'])
    for p in rows:
        key = p.pop('key', None)
        for k in ('image_src', 'pos', 'perma'):
            p.pop(k, None)
        p['url'] = p['url'] or permas.get(key, '')  # video posts have no photo link; ads never show a post link
        p['author_url'] = clean_url(p.pop('author_href', ''))
        when = times.get(key)
        age = (now - when).total_seconds() / 3600 if when else None
        p['age_h'] = round(max(age, 0), 2) if age is not None and age > -0.25 else None
        p['posted_at'] = when.isoformat(timespec='seconds') if p['age_h'] is not None else None
        p['has_image'] = os.path.exists(f"{OUT}/feed/{p['id']}.jpg")
    json.dump({'at': now.isoformat(timespec='seconds'), 'posts': rows},
              open(OUT + '/feed.json', 'w'), ensure_ascii=False, indent=1)
    print(sum(p['age_h'] is not None for p in rows), 'of', len(rows), 'with a posted time;', sum(bool(p['url']) for p in rows),
          'with a post link;', round(spent), 's hovering')
    print(len(rows), 'image posts;', sum(p['has_image'] for p in rows), 'images saved; top', [p['eng'] for p in rows[:5]])

asyncio.run(main())
