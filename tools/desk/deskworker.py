#!/usr/bin/env python3
"""Voyager desk worker (runs on Voyager-1; thinks with the brain on Voyager-2 and qwen in local Ollama).

Answers three kinds of work the cloud card runs drop into zackshutt/zs-news-cards, checked every 60 s:
  1. GATE   scan/gate/requests.json     -> scan/gate/results/<id>.json
     The brain scores a draft card next to our FB bangers + the best recent competitor posts.
  2. ASSET  scan/asset-requests.json    -> scan/asset-results/<id>.json + assets/req/<id>/r<round><a|b|c>.jpg
     Any non-face image (product, game moment, event/stage, scene). Brave image search plus fallbacks run at once
     (story's outlet og:image / webdesk browser grab, Steam, Wikimedia Commons; Dec 6), size/sharpness
     gate, local vision model scores it against Claude's direction, top 3 filed.
  3. INSPO  scan/inspo/queue.jsonl      -> scan/inspo/breakdowns.jsonl + scan/inspo/img/<id>.jpg
     Downloads competitor post images and has the brain say why each one works.
  4. DEBATE scan/debate/requests.json   -> scan/debate/results/<id>.json   (Dec 6, 2026)
     Slate debate: the brain AND qwen each argue AGAINST every candidate story (round 1), then judge
     Claude's rebuttals and vote keep/kill (round 2). Zack: picks must be "argued between the sparks and claude".
Priority: gate, then asset, then at most INSPO_PER_PASS inspo posts, so a card run never waits on homework.
Voyager never edits the request files; it only writes results, so cloud pushes rebase cleanly.

Source of truth is the Voyager-1 copy (~/newsdesk/desk/deskworker.py); the repo copy is a mirror.
Env (from ~/newsdesk/config.env plus the run command):
  GITHUB_TOKEN, BRAVE_API_KEY (BRAVE_OFF=1 skips it), MODEL (Ollama vision model, default qwen3.6:35b)
  BRAIN_URL (default http://10.0.10.18:8000/v1), BRAIN_KEY_FILE (default /desk/brain_key)
  OLLAMA_URL (default http://127.0.0.1:11434), DESK_DIR (default /desk), DESK_POLL_SEC (60)
Usage: deskworker.py loop | once | status      flags: --dry (no push), --fake (no network models/search; tests)
"""
import base64, datetime as dt, hashlib, io, json, os, re, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
import threading
from concurrent.futures import ThreadPoolExecutor

PHX = dt.timezone(dt.timedelta(hours=-7))
DESK = os.environ.get('DESK_DIR', '/desk')
REPO = os.path.join(DESK, 'repo')
WORK = os.path.join(DESK, 'work')
LOG = os.path.join(DESK, 'desk.log')
STATE = os.path.join(DESK, 'state.json')
BRAIN_URL = os.environ.get('BRAIN_URL', 'http://10.0.10.18:8000/v1').rstrip('/')
BRAIN_KEY_FILE = os.environ.get('BRAIN_KEY_FILE', os.path.join(DESK, 'brain_key'))
OLLAMA = os.environ.get('OLLAMA_URL', 'http://127.0.0.1:11434').rstrip('/')
VMODEL = os.environ.get('MODEL', 'qwen3.6:35b')
QWEN_URL = os.environ.get('QWEN_URL', 'http://127.0.0.1:8001/v1').rstrip('/')
DEBATE_PAR = int(os.environ.get('DEBATE_PAR', '8'))  # stories debated at once (2 model calls each)
POLL = int(os.environ.get('DESK_POLL_SEC', '60'))
INSPO_PER_PASS = int(os.environ.get('INSPO_PER_PASS', '3'))
ASSET_MIN_SCORE = float(os.environ.get('ASSET_MIN_SCORE', '4.5'))
# Parallel by default (Zack, Dec 3): the brain batches, so don't queue jobs one by one.
DESK_PAR = int(os.environ.get('DESK_PAR', '6'))      # gate/asset jobs at once
VISION_PAR = int(os.environ.get('VISION_PAR', '4'))  # qwen scoring calls at once (match OLLAMA_NUM_PARALLEL)
FETCH_PAR = int(os.environ.get('FETCH_PAR', '12'))   # image downloads at once
BRAVE_OFF = os.environ.get('BRAVE_OFF', '') == '1'   # test the fallback chain with Brave forced off
BRAVE_RETRY_SEC = int(os.environ.get('BRAVE_RETRY_SEC', '900'))  # after a 401/402/403, skip Brave this long
ASSETGRAB_WAIT = int(os.environ.get('ASSETGRAB_WAIT', '150'))   # secs to wait for the webdesk browser grab
VISION_MAX = int(os.environ.get('VISION_MAX', '20'))  # images qwen scores per round, spread across sources
GIT_LOCK = threading.RLock()
STATE_LOCK = threading.Lock()
REMOTE = 'github.com/zackshutt/zs-news-cards.git'
UA = 'Mozilla/5.0 (X11; Linux aarch64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36'
ARGS = set(a for a in sys.argv[1:] if a.startswith('--'))
DRY, FAKE = '--dry' in ARGS, '--fake' in ARGS
JUDGE_BUSY = (23 * 60 + 15, 23 * 60 + 45)  # brain belongs to the nightly judge then (Phoenix minutes)


# ---------------------------------------------------------------- plumbing
def log(msg):
    line = f"{dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%d %H:%M:%S')}Z {msg}"
    print(line, flush=True)
    try:
        with open(LOG, 'a') as f:
            f.write(line + '\n')
    except OSError:
        pass


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')


def git_env():
    # token goes in an auth header via env, never in argv, .git/config or the remote URL
    env = dict(os.environ)
    tok = env.get('GITHUB_TOKEN', '').strip()
    if tok and not env.get('DESK_REMOTE'):
        b = base64.b64encode(f'x-access-token:{tok}'.encode()).decode()
        env.update({'GIT_CONFIG_COUNT': '1',
                    'GIT_CONFIG_KEY_0': 'http.https://github.com/.extraheader',
                    'GIT_CONFIG_VALUE_0': f'AUTHORIZATION: basic {b}'})
    env['GIT_TERMINAL_PROMPT'] = '0'
    return env


def git(*a, check=True):
    r = subprocess.run(['git', *a], cwd=REPO, capture_output=True, text=True, env=git_env())
    if check and r.returncode:
        raise RuntimeError(f"git {' '.join(a[:2])} failed: {(r.stderr or r.stdout).strip()[-300:]}")
    return r.stdout.strip()


def remote_url():
    if os.environ.get('DESK_REMOTE'):  # tests: a local bare repo
        return os.environ['DESK_REMOTE']
    return f'https://{REMOTE}'


def sync_repo():
    if not os.path.isdir(os.path.join(REPO, '.git')):
        os.makedirs(DESK, exist_ok=True)
        subprocess.run(['git', 'clone', '--depth', '50', remote_url(), REPO], check=True, capture_output=True, env=git_env())
    git('remote', 'set-url', 'origin', remote_url())
    git('fetch', '--depth', '50', 'origin', 'main')
    git('checkout', '-q', '-B', 'main', 'origin/main')
    git('reset', '-q', '--hard', 'origin/main')
    git('config', 'user.name', 'Voyager desk')
    git('config', 'user.email', 'zackshutt@users.noreply.github.com')


def publish(msg, paths):
    with GIT_LOCK:
        return _publish_unlocked(msg, paths)


def _publish_unlocked(msg, paths):
    """Commit, rebase on GitHub's main, push; True only once the commit is really on GitHub."""
    git('add', '--', *paths)
    if not git('status', '--porcelain', '--', *paths):
        return True
    git('commit', '-q', '-m', msg)
    if DRY:
        log(f'publish --dry: {msg}')
        return True
    for attempt in range(4):
        try:
            git('fetch', '--depth', '50', 'origin', 'main')
            git('rebase', '-q', '--autostash', 'origin/main')
            git('push', '-q', 'origin', 'HEAD:main')
            git('fetch', '--depth', '50', 'origin', 'main')
            if git('rev-list', 'origin/main..HEAD') == '':
                log(f"pushed {git('rev-parse', '--short', 'HEAD')}: {msg}")
                return True
        except RuntimeError as e:
            log(f'publish attempt {attempt + 1} failed: {e}')
            git('rebase', '--abort', check=False)
        time.sleep(5 * (attempt + 1))
    log('publish FAILED; will redo the work next pass')
    git('reset', '-q', '--hard', 'origin/main', check=False)
    return False


def rj(rel, default):
    p = os.path.join(REPO, rel)
    try:
        return json.load(open(p, encoding='utf-8'))
    except (OSError, ValueError):
        return default


def wj(rel, obj):
    p = os.path.join(REPO, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    json.dump(obj, open(p, 'w', encoding='utf-8'), indent=1, ensure_ascii=False)


def jl(rel):
    p = os.path.join(REPO, rel)
    out = []
    if os.path.exists(p):
        for ln in open(p, encoding='utf-8'):
            if ln.strip():
                try:
                    out.append(json.loads(ln))
                except ValueError:
                    pass
    return out


def state():
    try:
        return json.load(open(STATE))
    except (OSError, ValueError):
        return {'shown': {}, 'inspo_fail': {}}


def save_state(s):
    with STATE_LOCK:
        for _ in range(5):
            try:
                return _save_state_unlocked(s)
            except RuntimeError:  # dict changed size mid-dump (another job); try again
                time.sleep(0.05)


def _save_state_unlocked(s):
    json.dump(s, open(STATE, 'w'), indent=1)


def fetch(url, timeout=30, headers=None):
    req = urllib.request.Request(url, headers={'User-Agent': UA, **(headers or {})})
    return urllib.request.urlopen(req, timeout=timeout).read()


# ---------------------------------------------------------------- images
def decode(raw):
    import cv2, numpy as np
    return cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)


def jpeg(im, maxside, q=85):
    import cv2
    h, w = im.shape[:2]
    s = min(1.0, maxside / max(h, w))
    if s < 1:
        im = cv2.resize(im, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode('.jpg', im, [cv2.IMWRITE_JPEG_QUALITY, q])
    return buf.tobytes() if ok else None


def b64_file(rel, maxside=1024):
    p = os.path.join(REPO, rel)
    if not os.path.exists(p):
        return None
    im = decode(open(p, 'rb').read())
    if im is None:
        return None
    return base64.b64encode(jpeg(im, maxside)).decode()


def sharpness(im):
    import cv2
    g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
    s = 800 / max(g.shape)
    if s < 1:
        g = cv2.resize(g, (int(g.shape[1] * s), int(g.shape[0] * s)))
    return float(cv2.Laplacian(g, cv2.CV_64F).var())


def ahash(im):
    import cv2
    g = cv2.resize(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY), (8, 8), interpolation=cv2.INTER_AREA)
    m = g.mean()
    return ''.join('1' if v > m else '0' for v in g.flatten())


def near_dup(h, seen):
    return any(sum(a != b for a, b in zip(h, s)) <= 5 for s in seen)


# ---------------------------------------------------------------- models
def parse_json(text):
    if not text:
        return None
    m = re.search(r'\{.*\}', text, re.S)
    if not m:
        return None
    for s in (m.group(0), re.sub(r',\s*([}\]])', r'\1', m.group(0))):
        try:
            return json.loads(s)
        except ValueError:
            pass
    return None


def judge_window():
    t = dt.datetime.now(PHX)
    return JUDGE_BUSY[0] <= t.hour * 60 + t.minute < JUDGE_BUSY[1]


class brain_lock:
    """One brain call at a time across Voyager-1 containers (desk, artdesk): exclusive flock on
    LOCK_DIR/brain.lock. Skips quietly when LOCK_DIR isn't mounted. artdesk calls brain() from here,
    so the lock lives inside brain() only (don't wrap callers, or they double-lock)."""
    def __enter__(self):
        self.f = None
        d = os.environ.get('LOCK_DIR', '/locks')
        if os.path.isdir(d):
            import fcntl
            slots = max(1, int(os.environ.get('BRAIN_SLOTS', '6')))
            while True:
                for i in range(slots):
                    f = open(os.path.join(d, f'brain.lock.{i}'), 'a')
                    try:
                        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        self.f = f
                        return self
                    except OSError:
                        f.close()
                time.sleep(0.5)
        return self

    def __exit__(self, *exc):
        if self.f:
            self.f.close()  # closing releases the flock
        return False


def brain(content, max_tokens=5000, fake=None):
    """content: list of OpenAI content parts (text + image_url). Returns the parsed JSON dict or None."""
    if FAKE:
        return fake
    key = open(BRAIN_KEY_FILE).read().strip()
    body = {'model': 'brain', 'messages': [{'role': 'user', 'content': content}], 'max_tokens': max_tokens,
            'temperature': 0.3, 'chat_template_kwargs': {'enable_thinking': True, 'medium_effort': True}}
    for attempt in range(3):
        try:
            req = urllib.request.Request(BRAIN_URL + '/chat/completions', data=json.dumps(body).encode(),
                                         headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + key})
            with brain_lock():
                r = json.loads(urllib.request.urlopen(req, timeout=900).read())
            out = parse_json((r['choices'][0]['message'].get('content') or '').strip())
            if out:
                return out
            log('brain: no JSON back (thinking ate the budget?), retrying bigger')
            body['max_tokens'] = int(body['max_tokens'] * 1.6)
        except Exception as e:
            log(f'brain call failed ({attempt + 1}/3): {e}')
            time.sleep(20)
    return None


def img_part(b64):
    return {'type': 'image_url', 'image_url': {'url': 'data:image/jpeg;base64,' + b64}}


def vision(prompt, b64, fake=None):
    """Local Ollama vision model (fast, on Voyager-1). Returns parsed JSON or None."""
    if FAKE:
        return fake
    body = {'model': VMODEL, 'stream': False, 'format': 'json', 'think': False,
            'options': {'temperature': 0.2, 'num_ctx': 8192},
            'messages': [{'role': 'user', 'content': prompt, 'images': [b64]}]}
    try:
        req = urllib.request.Request(OLLAMA + '/api/chat', data=json.dumps(body).encode(),
                                     headers={'Content-Type': 'application/json'})
        r = json.loads(urllib.request.urlopen(req, timeout=300).read())
        return parse_json(r.get('message', {}).get('content', ''))
    except Exception as e:
        log(f'vision call failed: {e}')
        return None


_BRAVE_DOWN = {'until': 0.0, 'why': ''}  # Dec 6: a dead key (402 credit exhausted etc.) skips Brave for a while


def brave_images(q, count=24):
    if FAKE:
        d = os.environ.get('FAKE_IMG_DIR', '')
        return [{'img': 'file://' + os.path.join(d, f), 'page': 'fake://' + f, 'title': f, 'src': 'brave'}
                for f in sorted(os.listdir(d))] if d else []
    if BRAVE_OFF:
        return []
    if time.time() < _BRAVE_DOWN['until']:
        return []
    key = os.environ.get('BRAVE_API_KEY', '').strip()
    if not key:
        log('no BRAVE_API_KEY')
        return []
    url = 'https://api.search.brave.com/res/v1/images/search?' + urllib.parse.urlencode(
        {'q': q, 'count': count, 'safesearch': 'strict', 'spellcheck': 0})
    try:
        r = json.loads(fetch(url, headers={'Accept': 'application/json', 'X-Subscription-Token': key}))
    except urllib.error.HTTPError as e:
        code = ''
        try:
            code = (json.loads(e.read()).get('error') or {}).get('code') or ''
        except Exception:
            pass
        if e.code in (401, 402, 403):  # bad key / no credit: stop hammering it, the fallbacks carry the request
            _BRAVE_DOWN.update(until=time.time() + BRAVE_RETRY_SEC, why=f'{e.code} {code}')
        log(f'brave search failed for {q!r}: HTTP {e.code} {code}'.rstrip())
        return []
    except Exception as e:
        log(f'brave search failed for {q!r}: {e}')
        return []
    out = []
    for x in r.get('results', []):
        img = (x.get('properties') or {}).get('url') or (x.get('thumbnail') or {}).get('src')
        if img:
            out.append({'img': img, 'page': x.get('url') or x.get('source') or '', 'title': x.get('title', ''),
                        'src': 'brave'})
    return out


# ---------------------------------------------------------------- fallback image sources (Dec 6, 2026)
# Brave died with 402 CREDIT_EXHAUSTED on Dec 6 and every asset request came back "searched 0".
# Now every request also asks these, all at once; every image still goes through the same gate + qwen vision.
#   commons: Wikimedia Commons search (no key)        steam: Steam store screenshots / hero art (game-ish kinds)
#   outlet:  the story's own article og:image / twitter:image (request field source_url)
#   browser: same page through the logged-in webdesk Chrome when the outlet blocks us, and any facebook.com
#            post (fbgrab.py, run by ~/webdesk-src/assetgrab.sh from cron each minute)
WIKI_UA = 'VoyagerNewsDesk/1.0 (news card image search; https://www.mediawiki.org/wiki/API:Etiquette)'


def _short(s, words=6):
    s = re.sub(r'\([^)]*\)', ' ', s or '')
    return ' '.join(re.sub(r'[^\w\s:&.\'-]', ' ', s).split()[:words])


def _commons_terms(terms):
    """Commons search ANDs every word, so long subjects find nothing: also try the first 4, 3 and 2 words."""
    out = []
    for t in terms:
        w = t.split()
        for n in (len(w), 4, 3, 2):
            s = ' '.join(w[:n])
            if n <= len(w) and len(s) > 3 and s not in out:
                out.append(s)
    return out


def commons_images(terms, per=20, want=24):
    out, seen = [], set()
    for q in _commons_terms(terms):
        if len(out) >= want:
            break
        url = 'https://commons.wikimedia.org/w/api.php?' + urllib.parse.urlencode({
            'action': 'query', 'format': 'json', 'generator': 'search', 'gsrsearch': f'{q} filetype:bitmap',
            'gsrnamespace': 6, 'gsrlimit': per, 'prop': 'imageinfo', 'iiprop': 'url|size|mime', 'iiurlwidth': 1920})
        try:
            r = json.loads(fetch(url, 20, headers={'User-Agent': WIKI_UA}))
        except Exception as e:
            log(f'commons search failed for {q!r}: {e}')
            continue
        pages = sorted((r.get('query') or {}).get('pages', {}).values(), key=lambda p: p.get('index', 99))
        for p in pages:
            ii = (p.get('imageinfo') or [{}])[0]
            if ii.get('mime') not in ('image/jpeg', 'image/png', 'image/webp') or min(ii.get('width', 0), ii.get('height', 0)) < 700:
                continue
            if p.get('title') in seen:
                continue
            seen.add(p.get('title'))
            out.append({'img': ii.get('thumburl') or ii.get('url'), 'page': ii.get('descriptionurl', ''),
                        'title': p.get('title', ''), 'src': 'commons'})
    return out


def steam_images(terms, apps_max=2):
    apps, out = [], []
    for t in terms:
        try:
            r = json.loads(fetch('https://store.steampowered.com/api/storesearch/?' + urllib.parse.urlencode(
                {'term': t, 'l': 'english', 'cc': 'US'}), 20))
        except Exception as e:
            log(f'steam search failed for {t!r}: {e}')
            continue
        tw = set(re.findall(r'[a-z0-9]+', t.lower()))
        for it in r.get('items', [])[:3]:
            nw = set(re.findall(r'[a-z0-9]+', it.get('name', '').lower())) - {'the', 'of', 'and', 'edition'}
            if nw and len(nw & tw) / len(nw) >= 0.5 and it['id'] not in [a[0] for a in apps]:
                apps.append((it['id'], it.get('name', '')))
    for aid, name in apps[:apps_max]:
        try:
            d = json.loads(fetch(f'https://store.steampowered.com/api/appdetails?appids={aid}&cc=us&l=english', 20))
            d = (d.get(str(aid)) or {}).get('data') or {}
        except Exception as e:
            log(f'steam appdetails failed for {aid}: {e}')
            continue
        page = f'https://store.steampowered.com/app/{aid}/'
        out.append({'img': f'https://shared.steamstatic.com/store_item_assets/steam/apps/{aid}/library_hero.jpg',
                    'page': page, 'title': f'{name} hero art', 'src': 'steam'})
        for s in (d.get('screenshots') or [])[:10]:
            if s.get('path_full'):
                out.append({'img': s['path_full'].split('?')[0], 'page': page, 'title': f'{name} screenshot', 'src': 'steam'})
    return out


_META_IMG = re.compile(r'<meta\b[^>]*>', re.I)


def page_meta_images(html, base):
    found = []
    for tag in _META_IMG.findall(html):
        k = re.search(r'(?:property|name)\s*=\s*["\']([^"\']+)["\']', tag, re.I)
        v = re.search(r'content\s*=\s*["\']([^"\']+)["\']', tag, re.I)
        if k and v and k.group(1).lower() in ('og:image', 'og:image:url', 'og:image:secure_url', 'twitter:image', 'twitter:image:src'):
            u = urllib.parse.urljoin(base, v.group(1).replace('&amp;', '&').strip())
            if u.startswith('http') and u not in found:
                found.append(u)
    return found


_JUNK_IMG = re.compile(r'logo|avatar|icon|sprite|author|headshot|profile|badge|placeholder|pixel|ads?[/_.-]|\.svg|\.gif', re.I)


def page_body_images(html, base, n=8):
    """The article's own in-body images (outlets often run several screenshots): largest srcset entry, else src."""
    out = []
    for tag in re.findall(r'<img\b[^>]*>', html, re.I):
        best, bw = '', 0
        ss = re.search(r'\bsrcset\s*=\s*["\']([^"\']+)["\']', tag, re.I)
        if ss:
            for part in ss.group(1).split(','):
                p = part.strip().split()
                if len(p) == 2 and p[1].endswith('w') and p[1][:-1].isdigit() and int(p[1][:-1]) > bw:
                    best, bw = p[0], int(p[1][:-1])
        if not best:
            m = re.search(r'\b(?:data-src|src)\s*=\s*["\']([^"\']+)["\']', tag, re.I)
            wm = re.search(r'\bwidth\s*=\s*["\']?(\d+)', tag, re.I)
            if not m or (wm and int(wm.group(1)) < 600):
                continue
            best = m.group(1)
        elif bw < 800:
            continue
        u = urllib.parse.urljoin(base, best.replace('&amp;', '&'))
        if u.startswith('http') and not _JUNK_IMG.search(u) and u not in out:
            out.append(u)
        if len(out) >= n:
            break
    return out


def browser_grab(url):
    """Hand the page to the logged-in webdesk Chrome (fbgrab.py via ~/webdesk-src/assetgrab.sh, cron each minute).
    Waits up to ASSETGRAB_WAIT seconds for <desk>/assetgrab/out/<key>.jpg."""
    key = 'ar-' + hashlib.sha1(url.encode()).hexdigest()[:12]
    todo, out = os.path.join(DESK, 'assetgrab', 'todo'), os.path.join(DESK, 'assetgrab', 'out')
    os.makedirs(todo, exist_ok=True)
    os.makedirs(out, exist_ok=True)
    jpg, fail = os.path.join(out, key + '.jpg'), os.path.join(out, key + '.fail')
    if not os.path.exists(jpg):
        if os.path.exists(fail):
            os.remove(fail)
        json.dump({'id': key, 'url': url, 'text': ''}, open(os.path.join(todo, key + '.json'), 'w'))
        t_end = time.time() + ASSETGRAB_WAIT
        while time.time() < t_end and not os.path.exists(jpg) and not os.path.exists(fail):
            time.sleep(3)
    if os.path.exists(jpg):
        return [{'img': 'file://' + jpg, 'page': url, 'title': 'webdesk grab', 'src': 'browser'}]
    why = open(fail).read().strip()[:120] if os.path.exists(fail) else f'no answer in {ASSETGRAB_WAIT}s'
    log(f'browser grab got nothing for {url[:90]}: {why}')
    return []


def outlet_images(url):
    if not url or not url.startswith('http'):
        return []
    if 'facebook.com' in url or 'fb.watch' in url:
        return browser_grab(url)  # FB pages need the logged-in browser (fbgrab path)
    try:
        html = fetch(url, 25, headers={'Accept': 'text/html,application/xhtml+xml', 'Accept-Language': 'en-US,en;q=0.9'})
        text = html[:1500000].decode('utf-8', 'replace')
        meta = page_meta_images(text, url)[:3]
        body = [u for u in page_body_images(text, url) if u not in meta]
    except Exception as e:
        log(f'outlet fetch failed for {url[:90]}: {e}; asking webdesk')
        return browser_grab(url)
    if not meta and not body:
        return browser_grab(url)
    return ([{'img': u, 'page': url, 'title': 'outlet og:image', 'src': 'outlet'} for u in meta] +
            [{'img': u, 'page': url, 'title': 'outlet article image', 'src': 'outlet'} for u in body])


def gather_images(req, queries):
    """All image sources at once (thread pool). Returns (results in source order, {source: count})."""
    if FAKE and not os.environ.get('FAKE_SOURCES'):
        res = [x for q in queries for x in brave_images(q)]
        return res, {'brave': len(res)}
    subj = _short(req.get('subject', ''))
    terms = list(dict.fromkeys([subj] + [_short(q) for q in queries if q]))[:3]
    url = req.get('source_url') or req.get('story_url') or req.get('url') or ''
    jobs = [('outlet', lambda: outlet_images(url))] if url else []
    jobs += [('brave', (lambda q=q: brave_images(q))) for q in queries]
    gamey = req.get('kind') in ('game', 'screenshot') or req.get('steam') or re.search(
        r'\b(game|gameplay|steam|dlc|season|trailer)\b', f"{req.get('subject', '')} {req.get('direction', '')}", re.I)
    if gamey:
        jobs.append(('steam', lambda: steam_images([subj] + [_short(q, 5) for q in queries][:2])))
    jobs.append(('commons', lambda: commons_images(terms)))
    with ThreadPoolExecutor(max_workers=len(jobs)) as ex:
        futs = [(name, ex.submit(fn)) for name, fn in jobs]
        got = {}
        for name, f in futs:
            try:
                got.setdefault(name, []).extend(f.result() or [])
            except Exception as e:
                log(f'{name} source failed: {e!r}')
    order = ['outlet', 'browser', 'brave', 'steam', 'commons']
    flat = [x for name in ('outlet', 'brave', 'steam', 'commons') for x in got.get(name, [])]
    flat.sort(key=lambda x: order.index(x.get('src', 'brave')))
    counts = {}
    for x in flat:
        counts[x['src']] = counts.get(x['src'], 0) + 1
    if _BRAVE_DOWN['why'] and time.time() < _BRAVE_DOWN['until']:
        counts['brave_down'] = _BRAVE_DOWN['why']
    return flat, counts


def spread(items, n):
    """Round-robin across sources so one source can't take every vision slot."""
    by = {}
    for g in items:
        by.setdefault(g.get('src', '?'), []).append(g)
    out, lists = [], list(by.values())
    while len(out) < n and any(lists):
        for l in lists:
            if l and len(out) < n:
                out.append(l.pop(0))
    return out


# ---------------------------------------------------------------- 1. gate
GATE_RUBRIC = """You are the last check before a news card goes out on the Zack Shutt Facebook page (tech and gaming news for gamers and PC builders; the audience reacts, shares and argues).
The FIRST image is the DRAFT. The next images are REFERENCES that already won big: our own bangers and the best recent competitor posts, each with its numbers.
Judge the draft at phone size, the way a person scrolling Facebook sees it for half a second. Be tough: most drafts are not bangers. A 9 or 10 means it is as strong as the best reference.

Draft details:
{details}

Zack's own design corrections (these win over everything):
{lessons}

Score each check (Dec 4, 2026 recalibration: a backtest of 169 cards showed the story decides earnings; the old take and reaction_bait checks scored 2 on nearly every card, so they are gone):
 story (0-4): will the STORY pull, judged from the story line and headline, not the design. +1 tribal (gamers vs a company or person they love or hate), +1 direct stakes (it hits the viewer's own PC, console, games, data or money), +1 a winning kind (villain quote, PSA or fix, company vs gamers, gamer win, leak, or a new chapter of a running saga like SSD-eating drivers, Altman and RAM, Discord, GTA 6), +1 none of the losers (industry or business news, a price or data card with no villain, nostalgia, a random absurd one-off, politics).
 subject: a known face, the real screenshot, or the hardware, big enough to read in half a second but leaving room for the receipts (about half the photo area). Game key art or a meme filling the whole frame = 0.
 receipt: 1 or 2 readable receipt clips that prove the story (2). None when the scene needed proof, or clips too small or cluttered to read = 0 or 1.
 headline: the famous name or a quote in the first words, with the villain or the stakes; readable at phone size.
 punch: next to the references it has the same contrast, saturation and scroll-stop; not quieter, busier or more homemade.
score = the sum of the five checks (max 12) scaled to 0-10 (sum / 12 * 10), rounded to one decimal; then move it by at most 1 point either way for your overall gut read.

Reply with ONLY this JSON:
{{"checks": {{"story": [0-4, "why"], "subject": [0-2, "why"], "receipt": [0-2, "why"], "headline": [0-2, "why"], "punch": [0-2, "why"]}},
 "score": 0.0, "verdict": "banger" | "maybe" | "miss",
 "one_line": "the single biggest reason it will or won't pop",
 "fixes": ["up to 3 concrete changes, most important first, e.g. 'put the driver changelog line in a second receipt clip'; if story is 2 or less, the first fix is 'pick a stronger story', since design can't save it"],
 "closest_reference": "which reference it is most like and whether it is weaker or stronger"}}"""


def lessons_brief(limit=2500):
    p = os.path.join(REPO, 'docs', 'design-lessons.md')
    if not os.path.exists(p):
        return '(none)'
    txt = open(p, encoding='utf-8').read().split('## Nightly judge')[0]
    zack = [ln.strip() for ln in txt.splitlines() if ln.startswith('- 20') and 'Zack' in ln]
    out = '\n'.join(z[:400] for z in zack)
    return out[:limit] or '(none)'


def references(platform, n_own=4, n_inspo=3):
    refs = []
    for b in rj('scan/bangers.json', {}).get(platform, [])[:n_own]:
        f = b.get('file')
        b64 = f and b64_file(f, 768)
        if b64:
            refs.append((b64, f"OUR BANGER: {b.get('metric')}; {b.get('why')}"))
    bd = {x['id']: x for x in jl('scan/inspo/breakdowns.jsonl') if x.get('image')}
    q = [r for r in jl('scan/inspo/queue.jsonl') if r['id'] in bd and r.get('platform') == platform]
    q.sort(key=lambda r: (r.get('ratio') or 0, r.get('eng') or 0), reverse=True)
    for r in q[:n_inspo]:
        b64 = b64_file(bd[r['id']]['image'], 768)
        if b64:
            why = (bd[r['id']].get('breakdown') or {}).get('why_it_works', '')
            refs.append((b64, f"COMPETITOR {r['page']}: {r['eng']} engagements, {r.get('ratio')}x its page median; {why}"))
    return refs


def do_gate(req, st):
    t0 = time.time()
    b64 = b64_file(req['card'], 1024)
    res = {'id': req['id'], 'card': req['card'], 'round': req.get('round', 1), 'mode': req.get('mode'), 'at': now()}
    if not b64:
        res.update(score=None, verdict='error', one_line=f"card {req['card']} not found in the repo")
    else:
        details = '\n'.join(f'{k}: {req[k]}' for k in ('platform', 'headline', 'take', 'story', 'bg_source', 'lane') if req.get(k))
        refs = references(req.get('platform', 'fb'))
        content = [{'type': 'text', 'text': GATE_RUBRIC.format(details=details, lessons=lessons_brief())},
                   {'type': 'text', 'text': 'DRAFT:'}, img_part(b64)]
        for rb, label in refs:
            content += [{'type': 'text', 'text': 'REFERENCE: ' + label}, img_part(rb)]
        out = brain(content, fake={'checks': {k: [1, 'fake'] for k in ('story', 'subject', 'receipt', 'headline', 'punch')},
                                   'score': 5.0, 'verdict': 'maybe', 'one_line': 'fake', 'fixes': ['fake fix'], 'closest_reference': 'fake'})
        if not out:
            res.update(score=None, verdict='error', one_line='brain gave no answer')
        else:
            try:
                checks = out.get('checks') or {}
                raw = sum(float(v[0] if isinstance(v, list) else v) for v in checks.values())
                base = round(raw / 12 * 10, 1) if checks else None
                s = float(out.get('score', base))
                if base is not None:
                    s = max(base - 1, min(base + 1, s))  # keep the gut read within a point of the checks
                out['score'] = round(max(0.0, min(10.0, s)), 1)
            except Exception:
                pass
            res.update(out)
            res['refs'] = len(refs)
    res['secs'] = round(time.time() - t0, 1)
    wj(f"scan/gate/results/{req['id']}.json", res)
    ok = publish(f"gate {req['id']}: {res.get('score')} {res.get('verdict')}", [f"scan/gate/results/{req['id']}.json"])
    log(f"GATE {req['id']} {req['card']} -> {res.get('score')} {res.get('verdict')} ({res['secs']}s)")
    return ok


# ---------------------------------------------------------------- 2. asset
ASSET_PROMPT = """You are a photo editor picking the background image for a viral tech/gaming news card (4:5 Facebook card, the image fills the frame behind a headline).
Wanted: {kind} - {subject}
Direction: {direction}
Avoid: {avoid}
{feedback}
Score this image. Reply with ONLY JSON:
{{"match": 0-10 (how exactly it matches the subject AND the direction; wrong subject = 0),
 "scroll_stop": 0-10 (would it stop a gamer's thumb at phone size: one big clear subject, contrast, drama),
 "clean": 0-10 (no watermarks, no baked-in text or UI overlays, not a collage, not blurry, not a tiny subject),
 "has_people": true/false,
 "note": "one short line: what it shows and the main flaw"}}"""


def queries_for(req):
    if req.get('queries'):
        return req['queries'][:3]
    s = req['subject']
    extra = {'product': 'official press photo', 'game': 'screenshot', 'event': 'stage photo',
             'scene': 'photo', 'screenshot': 'screenshot'}.get(req.get('kind'), '')
    return [f'{s} {extra}'.strip()]


def do_asset(req, st):
    t0 = time.time()
    rid, rnd = req['id'], req.get('round', 1)
    shown = st['shown'].setdefault(rid, {'urls': [], 'hashes': []})
    res = rj(f'scan/asset-results/{rid}.json', {'id': rid, 'subject': req['subject'], 'rounds': []})
    results, seen = [], set(shown['urls'])
    found, counts = gather_images(req, queries_for(req))
    for x in found:
        if x['img'] not in seen:
            seen.add(x['img'])
            results.append(x)
    results = spread(results, 60)
    os.makedirs(WORK, exist_ok=True)
    gated = []
    def _load(x):
        try:
            raw = open(x['img'][7:], 'rb').read() if x['img'].startswith('file://') else fetch(x['img'], 25)
            return decode(raw)
        except Exception:
            return None
    with ThreadPoolExecutor(max_workers=max(1, FETCH_PAR)) as _ex:
        _ims = list(_ex.map(_load, results))
    for x, im in zip(results, _ims):
        if im is None:
            continue
        h, w = im.shape[:2]
        floor = 600 if x.get('src') in ('outlet', 'browser') else (700 if req.get('kind') == 'screenshot' else 900)
        if min(h, w) < floor or sharpness(im) < 60:  # the story's own outlet image gets a lower size bar
            continue
        hsh = ahash(im)
        if near_dup(hsh, shown['hashes'] + [g['hash'] for g in gated]):
            continue
        gated.append({**x, 'im': im, 'hash': hsh, 'w': w, 'h': h})
    fb = f"Feedback on the last round (fix this): {req['feedback']}" if req.get('feedback') else ''
    like = ''
    if req.get('like'):
        like = ' The look to match is a competitor post that did well; aim for the same kind of image.'
    prompt = ASSET_PROMPT.format(kind=req.get('kind'), subject=req['subject'], direction=req['direction'] + like,
                                 avoid=req.get('avoid') or 'watermarks, text overlays, collages', feedback=fb)
    scored = []
    _vin = spread(gated, VISION_MAX)
    _vfake = {'match': 7, 'scroll_stop': 6, 'clean': 8, 'has_people': False, 'note': 'fake'}
    with ThreadPoolExecutor(max_workers=max(1, VISION_PAR)) as _ex:
        _vs = list(_ex.map(lambda g: vision(prompt, base64.b64encode(jpeg(g['im'], 1024)).decode(), fake=_vfake), _vin))
    for g, v in zip(_vin, _vs):
        if not v:
            continue
        try:
            sc = round(0.5 * float(v['match']) + 0.3 * float(v['scroll_stop']) + 0.2 * float(v['clean']), 2)
        except Exception:
            continue
        if float(v.get('match', 0)) < 3:
            sc = min(sc, 3.0)
        scored.append((sc, v, g))
    scored.sort(key=lambda t: t[0], reverse=True)
    cands, files = [], []
    for i, (sc, v, g) in enumerate([s for s in scored if s[0] >= ASSET_MIN_SCORE][:3]):
        rel = f"assets/req/{rid}/r{rnd}{'abc'[i]}.jpg"
        os.makedirs(os.path.join(REPO, os.path.dirname(rel)), exist_ok=True)
        open(os.path.join(REPO, rel), 'wb').write(jpeg(g['im'], 2400, 92))
        files.append(rel)
        cands.append({'file': rel, 'score': sc, 'match': v.get('match'), 'scroll_stop': v.get('scroll_stop'),
                      'clean': v.get('clean'), 'has_people': v.get('has_people'), 'note': v.get('note'),
                      'source': g['page'], 'url': g['img'], 'via': g.get('src', 'brave'), 'size': f"{g['w']}x{g['h']}"})
    for g in gated:
        shown['urls'].append(g['img'])
    shown['hashes'] += [g['hash'] for _, _, g in scored[:3]]
    shown['urls'] = shown['urls'][-400:]
    res['rounds'] = [r for r in res['rounds'] if r.get('round') != rnd] + [{
        'round': rnd, 'searched': len(results), 'sources': counts, 'passed_gate': len(gated), 'scored': len(scored),
        'best_score': scored[0][0] if scored else None, 'secs': round(time.time() - t0, 1),
        'direction': req['direction'], 'candidates': cands}]
    res.update(round=rnd, status='answered' if cands else 'nothing-good', at=now())
    wj(f'scan/asset-results/{rid}.json', res)
    ok = publish(f"asset request {rid} r{rnd}: {len(cands)} candidates", [f'scan/asset-results/{rid}.json', *files])
    if ok:
        save_state(st)
    log(f"ASSET {rid} r{rnd} {req['subject']!r}: searched {len(results)} {counts}, gate {len(gated)}, scored {len(scored)}, "
        f"filed {len(cands)} via {[c['via'] for c in cands]}")
    return ok


# ---------------------------------------------------------------- 3. inspo
INSPO_PROMPT = """This post did well on a competitor's {platform} page ({page}: {eng} engagements, {ratio} its page's normal).
Post text: {text}
Break down WHY the image works, as a designer who makes viral tech/gaming news cards would. Be specific and visual.
Reply with ONLY JSON:
{{"subject": "what the eye lands on first", "subject_type": "face|logo|hardware|game-scene|screenshot|meme|text-only|other",
 "face_person": "name if a recognizable person, else empty", "subject_fill": "rough % of the frame the subject fills",
 "layout": "where the headline, subject and any clips sit", "text_on_image": "the words on the image, short",
 "headline_style": "e.g. quote, number, villain, question, 'wait what'", "hook_type": "why someone stops: outrage, flex, nostalgia, money, drama, humor, curiosity",
 "colors": "the palette and contrast", "receipt": "any screenshot/clip used as proof, or none",
 "why_it_works": "2 sentences", "steal_this": "ONE concrete move a ZS card could copy tomorrow",
 "avoid": "anything that works for them but would hurt a ZS card, or empty"}}"""


def do_inspo(row, st):
    rid = row['id']
    rel = f'scan/inspo/img/{rid}.jpg'
    if not row.get('image_url'):
        bd = {'id': rid, 'at': now(), 'error': 'no image_url'}
    else:
        try:
            raw = open(row['image_url'][7:], 'rb').read() if row['image_url'].startswith('file://') else fetch(row['image_url'], 30)
            im = decode(raw)
            assert im is not None
        except Exception as e:
            n = st['inspo_fail'].get(rid, 0) + 1
            st['inspo_fail'][rid] = n
            save_state(st)
            if n < 3:
                log(f'INSPO {rid} image fetch failed ({n}/3): {e}')
                return False
            im = None
        if im is None:
            bd = {'id': rid, 'at': now(), 'error': 'image would not download (expired CDN link?)'}
        else:
            os.makedirs(os.path.join(REPO, 'scan/inspo/img'), exist_ok=True)
            open(os.path.join(REPO, rel), 'wb').write(jpeg(im, 640, 80))  # phone-size reference copy
            prompt = INSPO_PROMPT.format(platform=row.get('platform'), page=row.get('page'), eng=row.get('eng'),
                                         ratio=f"{row['ratio']}x" if row.get('ratio') else 'well above',
                                         text=(row.get('text') or '')[:400])
            out = brain([{'type': 'text', 'text': prompt}, img_part(base64.b64encode(jpeg(im, 1024)).decode())],
                        max_tokens=4000, fake={'subject': 'fake', 'why_it_works': 'fake', 'steal_this': 'fake'})
            bd = {'id': rid, 'at': now(), 'image': rel, 'breakdown': out or {}, 'error': '' if out else 'brain gave no answer'}
    p = os.path.join(REPO, 'scan/inspo/breakdowns.jsonl')
    with open(p, 'a', encoding='utf-8') as f:
        f.write(json.dumps(bd, ensure_ascii=False) + '\n')
    paths = ['scan/inspo/breakdowns.jsonl'] + ([rel] if bd.get('image') else [])
    ok = publish(f"inspo breakdown {rid} ({row.get('page')})", paths)
    log(f"INSPO {rid} {row.get('page')}: {'ok' if not bd.get('error') else bd['error']}")
    return ok


# ---------------------------------------------------------------- 4. debate (Dec 6, 2026)
DEBATE_R1 = """You are the {who} on the Zack Shutt news desk (Facebook page + X for gamers and PC builders; Facebook pays per engagement, so a dud card costs real money and a slot).
Claude wants to put this story on tomorrow's slate. Your job is to ARGUE AGAINST IT as hard as honesty allows. Find the strongest real reason it will flop, mislead, or embarrass Zack. Don't invent problems: if the case against is weak, say so and give a low kill score.

What wins (binding rules, short): {rules}
Today's dials from the daily review: {dials}

Candidate #{n}:
{story}

Attack it on: is the load-bearing fact solid (sources, single-source, stale recirc, already old)? Will a gamer scrolling stop and react, or is it niche / business news / a one-off? Is the take on the crowd's side (check the top comments)? Has it been done to death in the last days? Is the slot right? Any legal, politics or mean-to-a-private-person risk? Is there a stronger angle Claude missed?

Reply with ONLY JSON:
{{"against": "the single strongest case against, one sentence, concrete",
 "other_risks": ["up to 2 more, short"],
 "kill": 0-10 (10 = definitely drop it, 0 = no real case against),
 "better_angle": "a stronger headline/take angle if you see one, else empty"}}"""

DEBATE_R2 = """You are the {who} on the Zack Shutt news desk. Last round you and another model argued against this candidate. Claude has answered. Judge Claude's rebuttal honestly: did it actually answer the strongest objection, or dodge it? Vote.

Candidate #{n}:
{story}

Objections raised:
{objections}

Claude's rebuttal:
{rebuttal}

Reply with ONLY JSON:
{{"verdict": "keep" | "kill",
 "survive": 0-10 (10 = objection fully answered and this is a strong pick),
 "why": "one sentence",
 "case_against_one_line": "the best remaining case against, max 15 words"}}"""


def qwen_text(prompt, fake=None, max_tokens=900):
    """Local qwen (vLLM :8001, OpenAI API, 16 seqs). Falls back to the Ollama shim. Returns parsed JSON or None."""
    if FAKE:
        return fake
    body = {'model': 'qwen', 'messages': [{'role': 'user', 'content': prompt}], 'max_tokens': max_tokens,
            'temperature': 0.3, 'chat_template_kwargs': {'enable_thinking': False}}
    try:
        req = urllib.request.Request(QWEN_URL + '/chat/completions', data=json.dumps(body).encode(),
                                     headers={'Content-Type': 'application/json'})
        r = json.loads(urllib.request.urlopen(req, timeout=300).read())
        out = parse_json((r['choices'][0]['message'].get('content') or '').strip())
        if out:
            return out
    except Exception as e:
        log(f'qwen call failed: {e}')
    try:
        b2 = {'model': VMODEL, 'stream': False, 'format': 'json', 'think': False,
              'options': {'temperature': 0.3, 'num_ctx': 8192}, 'messages': [{'role': 'user', 'content': prompt}]}
        req = urllib.request.Request(OLLAMA + '/api/chat', data=json.dumps(b2).encode(), headers={'Content-Type': 'application/json'})
        r = json.loads(urllib.request.urlopen(req, timeout=300).read())
        return parse_json(r.get('message', {}).get('content', ''))
    except Exception as e:
        log(f'qwen shim call failed: {e}')
        return None


def rules_brief(limit=2200):
    p = os.path.join(REPO, 'docs', 'fb-rules.md')
    return open(p, encoding='utf-8').read()[:limit] if os.path.exists(p) else '(none)'


def story_text(c):
    keys = ('platform', 'slot', 'headline', 'story', 'take', 'crowd', 'top_comments', 'sources', 'demand',
            'saga', 'claude_case_for', 'notes')
    return '\n'.join(f"{k}: {json.dumps(c[k], ensure_ascii=False) if isinstance(c[k], (list, dict)) else c[k]}"
                     for k in keys if c.get(k) not in (None, '', []))


def debate_one(c, rnd, rules, dials, prev):
    n, st = c.get('n'), story_text(c)
    if rnd == 1:
        fake = {'against': 'fake', 'other_risks': [], 'kill': 3, 'better_angle': ''}
        pb = DEBATE_R1.format(who='prosecutor (senior editor, brain)', rules=rules, dials=dials, n=n, story=st)
        pq = DEBATE_R1.format(who='second prosecutor (fast desk reader, qwen)', rules=rules, dials=dials, n=n, story=st)
    else:
        p1 = prev.get(str(n), {})
        obj = '\n'.join(f"- {w}: {(p1.get(w) or {}).get('against', '')} (kill {(p1.get(w) or {}).get('kill')})" for w in ('brain', 'qwen'))
        fake = {'verdict': 'keep', 'survive': 7, 'why': 'fake', 'case_against_one_line': 'fake'}
        pb = DEBATE_R2.format(who='senior editor (brain)', n=n, story=st, objections=obj, rebuttal=c.get('rebuttal', '(none)'))
        pq = DEBATE_R2.format(who='fast desk reader (qwen)', n=n, story=st, objections=obj, rebuttal=c.get('rebuttal', '(none)'))
    with ThreadPoolExecutor(max_workers=2) as ex:
        fb = ex.submit(brain, [{'type': 'text', 'text': pb}], 3000, fake)
        fq = ex.submit(qwen_text, pq, fake)
        return str(n), {'brain': fb.result(), 'qwen': fq.result()}


def do_debate(req, st):
    t0, rnd = time.time(), req.get('round', 1)
    path = f"scan/debate/results/{req['id']}.json"
    res = rj(path, {'id': req['id'], 'rounds': {}})
    prev = res.get('rounds', {}).get('1', {})
    rules, dials = rules_brief(), (req.get('dials') or '(none)')[:1500]
    out = {}
    with ThreadPoolExecutor(max_workers=max(1, DEBATE_PAR)) as ex:
        for k, v in ex.map(lambda c: debate_one(c, rnd, rules, dials, prev), req.get('candidates', [])):
            out[k] = v
    if rnd >= 2:  # tally: survives only if neither Spark votes kill with conviction
        for k, v in out.items():
            votes = [x for x in (v.get('brain'), v.get('qwen')) if x]
            sc = [float(x.get('survive', 0)) for x in votes if str(x.get('survive', '')).replace('.', '', 1).isdigit()]
            v['survive_avg'] = round(sum(sc) / len(sc), 1) if sc else None
            v['kills'] = sum(1 for x in votes if x.get('verdict') == 'kill')
    res['rounds'][str(rnd)] = out
    res.update(round=rnd, at=now(), secs=round(time.time() - t0, 1))
    wj(path, res)
    ok = publish(f"debate {req['id']} r{rnd}: {len(out)} candidates", [path])
    log(f"DEBATE {req['id']} r{rnd}: {len(out)} candidates ({res['secs']}s)")
    return ok


# ---------------------------------------------------------------- loop
def pending():
    gates = [r for r in rj('scan/gate/requests.json', {'requests': []}).get('requests', [])
             if r.get('status') == 'open' and rj(f"scan/gate/results/{r['id']}.json", {}).get('round', 0) < r.get('round', 1)]
    assets = [r for r in rj('scan/asset-requests.json', {'requests': []}).get('requests', [])
              if r.get('status') == 'open' and rj(f"scan/asset-results/{r['id']}.json", {}).get('round', 0) < r.get('round', 1)]
    done = {b['id'] for b in jl('scan/inspo/breakdowns.jsonl')}
    inspo = [r for r in jl('scan/inspo/queue.jsonl') if r['id'] not in done]
    inspo = [x for x in map(fb_image, inspo) if x]
    return gates, assets, inspo


FBIMG = os.path.join(DESK, 'fbimg')  # Dec 6, 2026: Voyager's webdesk grabs FB post images here (~/webdesk-src/fbgrab.sh)


def fb_image(r):
    """FB posts queued without an image link: use the copy fbgrab saved, or wait for it (up to 6 h, then error as before)."""
    if r.get('image_url') or 'facebook.com' not in (r.get('url') or ''):
        return r
    g = os.path.join(FBIMG, r['id'] + '.jpg')
    if os.path.exists(g):
        return {**r, 'image_url': 'file://' + g}
    try:
        age = time.time() - dt.datetime.fromisoformat(r.get('added') or '').timestamp()
    except ValueError:
        age = 1e9
    return None if age < 6 * 3600 else r


def pending_debates():
    return [r for r in rj('scan/debate/requests.json', {'requests': []}).get('requests', [])
            if r.get('status') == 'open' and rj(f"scan/debate/results/{r['id']}.json", {}).get('round', 0) < r.get('round', 1)]


def once():
    sync_repo()
    st = state()
    gates, assets, inspo = pending()
    busy = judge_window() and not FAKE
    if gates and busy:
        log('gate waiting: nightly judge has the brain')
    debates = pending_debates()
    jobs = ([] if busy else [(do_gate, r) for r in gates] + [(do_debate, r) for r in debates]) + [(do_asset, r) for r in assets]
    if jobs:
        with ThreadPoolExecutor(max_workers=max(1, DESK_PAR)) as ex:
            futs = [ex.submit(fn, r, st) for fn, r in jobs]  # gates submitted first
            for f in futs:
                try:
                    f.result()
                except Exception as e:
                    log(f'job failed: {e!r}')
    if not busy:
        for r in inspo[:INSPO_PER_PASS]:
            sync_repo()
            if pending()[0]:  # a gate came in meanwhile: it goes first
                break
            do_inspo(r, st)
    return len(gates) + len(assets) + len(inspo) + len(debates)


def status():
    sync_repo()
    g, a, i = pending()
    print(f'open gates {len(g)}, open asset rounds {len(a)}, inspo posts waiting {len(i)}, open debates {len(pending_debates())}')
    if os.path.exists(LOG):
        print(''.join(open(LOG).readlines()[-10:]))


def loop():
    log(f'desk up: poll {POLL}s, vision {VMODEL}, brain {BRAIN_URL}')
    while True:
        n = 0
        try:
            n = once()
        except Exception as e:
            log(f'pass failed: {e!r}')
        time.sleep(5 if n else POLL)


if __name__ == '__main__':
    cmd = next((a for a in sys.argv[1:] if not a.startswith('--')), 'once')
    {'loop': loop, 'once': once, 'status': status}[cmd]()
