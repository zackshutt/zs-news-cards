#!/usr/bin/env python3
"""Nightly card stats export for the Voyager card judge (cloud side).

The scheduled cloud task runs tools/judge/pull_composio.py in COMPOSIO_REMOTE_WORKBENCH,
copies the printed BEGIN_JUDGE_DATA ... END_JUDGE_DATA block into a file, then runs:

    python3 tools/judge/export.py block.txt

It checks the md5, joins every card to scan/pending-log.jsonl (lane, layout, vars, slug) and to
the card image in the repo root, updates scan/judge/cards.jsonl (one row per post, kept forever,
newest metrics win) and writes scan/judge/stats/<Phoenix date>.json for Voyager to grade.
Stdlib only. Exit 1 on a bad block (nothing written)."""
import datetime as dt, glob, hashlib, json, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PHX = dt.timezone(dt.timedelta(hours=-7))
KEEP_VARS = ('hit_score', 'archetype', 'tribal', 'subject_type', 'bg_source', 'bg_type', 'face_req', 'clips',
             'headline_style', 'take', 'take_type', 'emoji', 'slot', 'x_image1', 'x_format', 'banger_check',
             'design_status', 'hook', 'variable_tested', 'post_hour_phx', 'tag_pill')


def parse_block(text):
    m = re.search(r'BEGIN_JUDGE_DATA\r?\n(.*?)\r?\nEND_JUDGE_DATA md5=([0-9a-f]{32})', text, re.S)
    if not m:
        sys.exit('export: no BEGIN_JUDGE_DATA/END_JUDGE_DATA block found')
    body, want = m.group(1).replace('\r\n', '\n'), m.group(2)
    got = hashlib.md5(body.encode()).hexdigest()
    if got != want:
        sys.exit(f'export: md5 mismatch (block {got}, expected {want}); copy the block again exactly')
    lines = body.split('\n')
    base = json.loads(lines[0])
    rows = []
    for ln in lines[1:]:
        f = ln.split('|')
        if f[0] == 'fb':
            rows.append({'platform': 'fb', 'id': f[1], 'posted_at': f[2] + 'Z', 'reactions': int(f[3]),
                         'comments': int(f[4]), 'shares': int(f[5]), 'views': int(f[6]), 'text': '|'.join(f[7:])})
        elif f[0] == 'x':
            rows.append({'platform': 'x', 'id': f[1], 'posted_at': f[2] + 'Z', 'likes': int(f[3]), 'reposts': int(f[4]),
                         'replies': int(f[5]), 'quotes': int(f[6]), 'bookmarks': int(f[7]), 'impressions': int(f[8]),
                         'n_media': int(f[9]), 'media_url': f[10] or None, 'text': '|'.join(f[11:])})
        else:
            sys.exit(f'export: bad line {ln[:60]!r}')
    return base, rows


def load_jsonl(path):
    out = []
    if os.path.exists(path):
        for ln in open(path, encoding='utf-8'):
            ln = ln.strip()
            if ln:
                try:
                    out.append(json.loads(ln))
                except ValueError:
                    pass
    return out


def norm(t):
    return re.sub(r'[^a-z0-9]', '', (t or '').lower())[:40]


def ver(path):
    m = re.search(r'-v(\d+)', os.path.basename(path))
    return int(m.group(1)) if m else 1


def find_image(date, slug, platform):
    if not slug:
        return None
    pats = ['-fb.png'] if platform == 'fb' else ['-xr.jpg', '-xr.png', '-x2.png', '-x.png']
    for suf in pats:
        hits = [p for p in glob.glob(os.path.join(ROOT, f'{date}-*{slug}*{suf}')) + glob.glob(os.path.join(ROOT, f'{date}-{slug}*{suf}'))
                if '-scan' not in p and '-quote' not in p]
        if hits:
            hits = sorted(set(hits))
            hits.sort(key=lambda p: (ver(p), os.path.getmtime(p)))
            return os.path.basename(hits[-1])
    return None


def guess_slug(text, date_phx, platform):
    """Cards Zack or a chat session posted outside the logged scan: match a repo PNG by date and caption words."""
    words = set(re.findall(r'[a-z0-9]+', (text or '').lower()))
    d0 = dt.date.fromisoformat(date_phx)
    best = (0.0, None, None)
    for d in (d0, d0 - dt.timedelta(days=1)):
        for p in glob.glob(os.path.join(ROOT, f'{d.isoformat()}-*.png')) + glob.glob(os.path.join(ROOT, f'{d.isoformat()}-*.jpg')):
            name = os.path.basename(p)[11:]
            slug = re.sub(r'(-v\d+\w*)?-(fb|x|x1|x2|xr|xr-quote)(-scan)?\.(png|jpg)$', '', name)
            slug = re.sub(r'-(tall|scan)$', '', slug)
            toks = [t for t in slug.split('-') if len(t) >= 3 and t not in ('lab', 'zs', 'take')]
            if not toks:
                continue
            score = sum(1 for t in toks if t in words) / len(toks)
            if score > best[0]:
                best = (score, slug, d.isoformat())
    return (best[1], best[2]) if best[0] >= 0.5 else (None, None)


def bg_class(v):
    src = str(v.get('bg_source') or '').lower()
    st = str(v.get('subject_type') or '').lower()
    if 'face-req' in src or v.get('face_req'):
        return 'face-req'
    if 'face-lib' in src or 'faces.py' in src or 'library' in src or st.startswith('face'):
        return 'face-lib'
    if st == 'logo' or 'logo' in src:
        return 'logo'
    if st == 'hardware':
        return 'hardware'
    if st in ('scene', 'meme', 'key-art'):
        return 'scene'
    return 'unknown' if not (src or st) else 'other'


def main():
    if len(sys.argv) != 2:
        sys.exit('usage: export.py <file with the BEGIN_JUDGE_DATA block>')
    base, rows = parse_block(open(sys.argv[1], encoding='utf-8').read())
    pulled = dt.datetime.strptime(base['pulled_at'], '%Y-%m-%dT%H:%MZ').replace(tzinfo=dt.timezone.utc)
    log = load_jsonl(os.path.join(ROOT, 'scan', 'pending-log.jsonl'))
    by_id = {str(r.get('id')): r for r in log}
    by_text = {(r.get('platform'), norm(r.get('text'))): r for r in log if r.get('text')}
    jdir = os.path.join(ROOT, 'scan', 'judge')
    os.makedirs(os.path.join(jdir, 'stats'), exist_ok=True)
    cpath = os.path.join(jdir, 'cards.jsonl')
    cards = {c['key']: c for c in load_jsonl(cpath)}
    out = []
    for r in rows:
        key = f"{r['platform']}:{r['id']}"
        c = cards.get(key, {'key': key, 'platform': r['platform'], 'id': r['id']})
        posted = dt.datetime.strptime(r['posted_at'], '%Y-%m-%dT%H:%MZ').replace(tzinfo=dt.timezone.utc)
        age = round((pulled - posted).total_seconds() / 3600, 1)
        lg = by_id.get(r['id']) or by_text.get((r['platform'], norm(r['text'])))
        if lg:
            v = lg.get('vars') or {}
            c.update({'slug': lg.get('slug'), 'lane': lg.get('lane'), 'layout': lg.get('layout'),
                      'posted_by': lg.get('posted_by'), 'test': lg.get('test'), 'caption_q': lg.get('caption_q'),
                      'log_date': lg.get('date'), 'vars': {k: v[k] for k in KEEP_VARS if k in v}})
        c['posted_at'] = r['posted_at']
        c['date_phx'] = posted.astimezone(PHX).strftime('%Y-%m-%d')
        if not c.get('slug'):
            g, gd = guess_slug(r['text'], c['date_phx'], r['platform'])
            if g:
                c.update({'slug': g, 'log_date': gd, 'slug_guess': True})
        v = c.get('vars') or {}
        c['bg_class'] = bg_class(v)
        c['posted_at'] = r['posted_at']
        c['date_phx'] = posted.astimezone(PHX).strftime('%Y-%m-%d')
        c['text'] = r['text']
        img = find_image(c.get('log_date') or c['date_phx'], c.get('slug'), r['platform'])
        if not img and not c.get('slug_guess'):
            g, gd = guess_slug(r['text'], c['date_phx'], r['platform'])
            img = find_image(gd, g, r['platform']) if g else None
        c['image'] = img or c.get('image')
        if r['platform'] == 'x':
            c['media_url'] = r.get('media_url')
        if r['platform'] == 'fb':
            eng = r['reactions'] + r['comments'] + r['shares']
            m = {k: r[k] for k in ('reactions', 'comments', 'shares', 'views')}
            m['eng'] = eng
            b = base.get('fb_eng_med14') or 0
            m['ratio'] = round(eng / b, 2) if b else None
            bv = base.get('fb_views_med14') or 0
            m['views_ratio'] = round(r['views'] / bv, 2) if bv else None
            m['hit'] = r['reactions'] >= 1000 or r['shares'] >= 100
        else:
            m = {k: r[k] for k in ('likes', 'reposts', 'replies', 'quotes', 'bookmarks', 'impressions')}
            b = base.get('x_likes_med7') or 0
            m['ratio'] = round(r['likes'] / b, 2) if b else None
        m['age_h'] = age
        m['at'] = base['pulled_at']
        c['metrics'] = m
        snaps = [s for s in c.get('snapshots', []) if s.get('at') != m['at']] + [m]
        c['snapshots'] = snaps[-6:]
        cards[key] = c
        out.append(c)
    with open(cpath, 'w', encoding='utf-8') as f:
        for c in sorted(cards.values(), key=lambda c: c.get('posted_at', '')):
            f.write(json.dumps(c, ensure_ascii=False, separators=(',', ':')) + '\n')
    day = pulled.astimezone(PHX).strftime('%Y-%m-%d')
    spath = os.path.join(jdir, 'stats', f'{day}.json')
    json.dump({'date': day, 'base': base, 'cards': out}, open(spath, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    joined = sum(1 for c in out if c.get('slug'))
    imgs = sum(1 for c in out if c.get('image') or c.get('media_url'))
    print(f'export: {len(out)} cards ({sum(1 for c in out if c["platform"] == "fb")} fb, '
          f'{sum(1 for c in out if c["platform"] == "x")} x), {joined} joined to the log, {imgs} with an image; '
          f'wrote scan/judge/stats/{day}.json and scan/judge/cards.jsonl ({len(cards)} rows)')


if __name__ == '__main__':
    main()
