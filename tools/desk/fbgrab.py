# fbgrab: Voyager grabs the image of a competitor FB post (Dec 6, 2026).
# The cloud competitor read can't copy Facebook image links (its browser tool hides the long numbers in them),
# so it queues the post link only. This runs INSIDE the webdesk container (logged-in `web` Chrome, CDP :9221):
#   docker exec -i webdesk python3 - < ~/webdesk-src/fbgrab.py
# Reads /data/fbgrab/todo.json [{id,url,text}], opens each post read-only, saves the post's largest image to
# (posts with no permalink, url = page#img-..., are found by scrolling the page for the post's text)
# /data/fbgrab/<id>.jpg. No clicks, no typing. Each visit is logged to /data/logs/actions.jsonl.
import asyncio, datetime, json, os
from playwright.async_api import async_playwright

CDP = 'http://127.0.0.1:9221'
OUT = os.environ.get('FBGRAB_OUT', '/data/fbgrab')  # assetgrab.sh (Dec 6) reuses this with /data/assetgrab
PREFER_OG = os.environ.get('FBGRAB_PREFER_OG') == '1'  # news articles: the og:image is the hero, ads are bigger
LOG = '/data/logs/actions.jsonl'
PAR = 4
BIGGEST = """() => {
  const scope = document.querySelector('[role=dialog]') || document.querySelector('[role=main]') || document;
  const imgs = [...scope.querySelectorAll('img')].filter(i => i.naturalWidth >= 400);
  imgs.sort((a, b) => b.naturalWidth * b.naturalHeight - a.naturalWidth * a.naturalHeight);
  if (imgs.length) return imgs[0].currentSrc || imgs[0].src;
  const m = document.querySelector('meta[property="og:image"]');
  return m ? m.content : '';
}"""


IN_POST = """(needle) => {
  const a = [...document.querySelectorAll('div[aria-posinset]')].find(x => x.innerText.includes(needle));
  if (!a) return '';
  const imgs = [...a.querySelectorAll('img')].filter(i => i.naturalWidth >= 400);
  imgs.sort((x, y) => y.naturalWidth * y.naturalHeight - x.naturalWidth * x.naturalHeight);
  return imgs.length ? (imgs[0].currentSrc || imgs[0].src) : '';
}"""


def log(**kw):
    with open(LOG, 'a') as f:
        f.write(json.dumps({'at': datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds'),
                            'tool': 'fbgrab', 'profile': 'web', **kw}) + '\n')


async def one(ctx, it):
    page = await ctx.new_page()
    try:
        await page.goto(it['url'].split('#')[0], wait_until='domcontentloaded', timeout=45000)
        await page.wait_for_timeout(5000)
        if '/login' in page.url or 'checkpoint' in page.url:
            return it['id'], 'login wall'
        if '#img-' in it['url'] and await page.evaluate("() => !!document.querySelector('a[href*=\"/login\"]')"):
            open(os.path.join(OUT, 'no_login.txt'), 'a').write(it['id'] + '\n')  # fbgrab.sh doesn't count this try
            return it['id'], 'needs FB sign-in in webdesk (post has no permalink)'
        if '#img-' in it['url']:  # no permalink: find the post on the page by its text
            needle = (it.get('text') or '').split('\n')[0].replace('… See more', '').strip()[:40]
            if len(needle) < 12:
                return it['id'], 'no permalink and too little text to find the post'
            src = ''
            for _ in range(20):
                src = await page.evaluate(IN_POST, needle)
                if src:
                    break
                await page.mouse.wheel(0, 1600)
                await page.wait_for_timeout(1800)
        else:
            src = ''
            if PREFER_OG:
                src = await page.evaluate("() => { const m = document.querySelector('meta[property=\"og:image\"], meta[name=\"twitter:image\"]'); return m ? m.content : ''; }")
            src = src or await page.evaluate(BIGGEST)
        if not src:
            return it['id'], 'no image on page'
        r = await page.request.get(src, timeout=30000)
        body = await r.body()
        if not r.ok or len(body) < 5000:
            return it['id'], f'image http {r.status}, {len(body)} bytes'
        tmp = os.path.join(OUT, it['id'] + '.part')
        open(tmp, 'wb').write(body)
        os.replace(tmp, os.path.join(OUT, it['id'] + '.jpg'))
        return it['id'], f'ok {len(body)} bytes'
    except Exception as e:
        return it['id'], f'error {e!r}'[:200]
    finally:
        log(action='read', url=it['url'].split('?')[0])
        await page.close()


async def main():
    todo = json.load(open(os.path.join(OUT, 'todo.json')))
    async with async_playwright() as pw:
        b = await pw.chromium.connect_over_cdp(CDP)  # never b.close(): that would close the shared Chrome
        ctx = b.contexts[0]
        sem = asyncio.Semaphore(PAR)

        async def go(it):
            async with sem:
                return await one(ctx, it)
        for rid, msg in await asyncio.gather(*[go(i) for i in todo]):
            print(datetime.datetime.now().strftime('%m-%d %H:%M'), rid, msg, flush=True)

asyncio.run(main())
