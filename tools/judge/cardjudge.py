#!/usr/bin/env python3
"""Voyager nightly card judge (runs on Voyager-1, thinks with the brain on Voyager-2).

Every night after the cloud task drops scan/judge/stats/<date>.json into zackshutt/zs-news-cards:
  1. pull the repo,
  2. show each new card (24h+ old) to the brain with its numbers vs the page baseline,
  3. compare photo sources (face-req vs face-lib vs logo vs hardware vs scene) over all graded cards,
  4. ask the brain for at most 3 lessons, written as observations with n,
  5. write scan/judge/reports/<date>.md/.json, add a dated entry to the "Nightly judge" section at the
     end of docs/design-lessons.md, commit and push (verified on GitHub before it says pushed).

The source of truth is the copy on Voyager-1 (~/newsdesk/judge/cardjudge.py); the repo copy is a mirror.
Stdlib only (cv2 or PIL used for resizing when present). Env:
  GITHUB_TOKEN   fine-grained, zs-news-cards Contents r/w (from ~/newsdesk/config.env)
  BRAIN_URL      default http://10.0.10.18:8000/v1
  BRAIN_KEY_FILE default /judge/brain_key
  JUDGE_DIR      default /judge   (repo clone at $JUDGE_DIR/repo, log at $JUDGE_DIR/cardjudge.log)
Flags: --dry (no push), --fake-brain (no brain calls, for tests), --date YYYY-MM-DD, --force (re-judge).
"""
import base64, datetime as dt, io, json, os, re, statistics, subprocess, sys, time, urllib.request

PHX = dt.timezone(dt.timedelta(hours=-7))
JUDGE_DIR = os.environ.get('JUDGE_DIR', '/judge')
REPO = os.path.join(JUDGE_DIR, 'repo')
LOG = os.path.join(JUDGE_DIR, 'cardjudge.log')
BRAIN_URL = os.environ.get('BRAIN_URL', 'http://10.0.10.18:8000/v1').rstrip('/')
BRAIN_KEY_FILE = os.environ.get('BRAIN_KEY_FILE', os.path.join(JUDGE_DIR, 'brain_key'))
REMOTE = 'github.com/zackshutt/zs-news-cards.git'
SECTION = '## Nightly judge (Voyager brain): observations, not rules'
SECTION_NOTE = ('Written each night by the card judge on Voyager (tools/judge/cardjudge.py) from the FB/X numbers the '
                'cloud exports to scan/judge/stats/. These are leads with n, not build rules: the drift guard still '
                'applies (nothing becomes a default without an approved A/B at n >= 6 per arm), and Zack\'s lines above win. '
                'Full reports: scan/judge/reports/.')
KEEP_ENTRIES = 10
MAX_CARDS = 12
MIN_AGE_H = 20
ARGS = set(a for a in sys.argv[1:] if a.startswith('--') and '=' not in a)
DRY, FAKE, FORCE = '--dry' in ARGS, '--fake-brain' in ARGS, '--force' in ARGS


def log(msg):
    line = f"{dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%d %H:%M:%S')}Z {msg}"
    print(line, flush=True)
    try:
        with open(LOG, 'a') as f:
            f.write(line + '\n')
    except OSError:
        pass


def git_env():
    # token goes in an auth header via env, never in argv, .git/config or the remote URL
    env = dict(os.environ)
    tok = env.get('GITHUB_TOKEN', '').strip()
    if tok and not env.get('JUDGE_REMOTE'):
        b = base64.b64encode(f'x-access-token:{tok}'.encode()).decode()
        env.update({'GIT_CONFIG_COUNT': '1',
                    'GIT_CONFIG_KEY_0': 'http.https://github.com/.extraheader',
                    'GIT_CONFIG_VALUE_0': f'AUTHORIZATION: basic {b}'})
    env['GIT_TERMINAL_PROMPT'] = '0'
    return env


def git(*a, check=True, cwd=REPO):
    r = subprocess.run(['git', *a], cwd=cwd, capture_output=True, text=True, env=git_env())
    if check and r.returncode:
        raise RuntimeError(f"git {' '.join(a[:2])} failed: {(r.stderr or r.stdout).strip()[-300:]}")
    return r.stdout.strip()


def remote_url():
    if os.environ.get('JUDGE_REMOTE'):  # tests only: a local bare repo
        return os.environ['JUDGE_REMOTE']
    return f'https://{REMOTE}'


def sync_repo():
    if not os.path.isdir(os.path.join(REPO, '.git')):
        os.makedirs(JUDGE_DIR, exist_ok=True)
        git('clone', '--depth', '50', remote_url(), REPO, cwd=JUDGE_DIR)
    git('remote', 'set-url', 'origin', remote_url())
    git('fetch', '--depth', '50', 'origin', 'main')
    git('checkout', '-B', 'main', 'origin/main')
    git('reset', '--hard', 'origin/main')
    git('config', 'user.name', 'Voyager card judge')
    git('config', 'user.email', 'zackshutt@users.noreply.github.com')


def publish(msg, paths):
    """Commit, rebase on GitHub's main, push, and only report success once the commit is on GitHub."""
    git('add', *paths)
    if not git('status', '--porcelain', *paths):
        log('publish: nothing changed')
        return True
    git('commit', '-m', msg)
    if DRY:
        log('publish: --dry, not pushing')
        return True
    for attempt in range(4):
        try:
            git('fetch', '--depth', '50', 'origin', 'main')
            git('rebase', 'origin/main')
            git('push', 'origin', 'HEAD:main')
            git('fetch', '--depth', '50', 'origin', 'main')
            if git('rev-list', 'origin/main..HEAD') == '':
                log(f"publish: pushed {git('rev-parse', '--short', 'HEAD')}")
                return True
        except RuntimeError as e:
            log(f'publish attempt {attempt + 1} failed: {e}')
            git('rebase', '--abort', check=False)
        time.sleep(5 * (attempt + 1))
    log('publish: FAILED, commit kept locally only')
    return False


def load_jsonl(path):
    out = []
    if os.path.exists(path):
        for ln in open(path, encoding='utf-8'):
            if ln.strip():
                try:
                    out.append(json.loads(ln))
                except ValueError:
                    pass
    return out


def image_b64(card):
    raw = None
    if card.get('image') and os.path.exists(os.path.join(REPO, card['image'])):
        raw = open(os.path.join(REPO, card['image']), 'rb').read()
    elif card.get('media_url', '').startswith('https://pbs.twimg.com/'):
        try:
            raw = urllib.request.urlopen(card['media_url'] + '?name=medium', timeout=30).read()
        except Exception as e:
            log(f"image fetch failed for {card['key']}: {e}")
    if not raw:
        return None
    try:
        import cv2, numpy as np
        im = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
        h, w = im.shape[:2]
        s = min(1.0, 1024 / max(h, w))
        if s < 1:
            im = cv2.resize(im, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA)
        ok, buf = cv2.imencode('.jpg', im, [cv2.IMWRITE_JPEG_QUALITY, 85])
        if ok:
            return base64.b64encode(buf.tobytes()).decode()
    except Exception:
        pass
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(raw)).convert('RGB')
        im.thumbnail((1024, 1024))
        b = io.BytesIO()
        im.save(b, 'JPEG', quality=85)
        return base64.b64encode(b.getvalue()).decode()
    except Exception:
        pass
    return base64.b64encode(raw).decode() if len(raw) < 4_000_000 else None


def brain(messages, max_tokens=6000, effort=True, think=True):
    if FAKE:
        return '{"fake": true}'
    key = open(BRAIN_KEY_FILE).read().strip()
    body = {'model': 'brain', 'messages': messages, 'max_tokens': max_tokens, 'temperature': 0.4,
            'chat_template_kwargs': {'enable_thinking': think, 'medium_effort': effort}}
    req = urllib.request.Request(BRAIN_URL + '/chat/completions', data=json.dumps(body).encode(),
                                 headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + key})
    for attempt in range(3):
        try:
            r = json.loads(urllib.request.urlopen(req, timeout=1200).read())
            content = (r['choices'][0]['message'].get('content') or '').strip()
            if content:
                return content
            log('brain: empty content (thinking used the budget?), retrying with more tokens')
            body['max_tokens'] = int(body['max_tokens'] * 1.6)
            req.data = json.dumps(body).encode()
        except Exception as e:
            log(f'brain call failed ({attempt + 1}/3): {e}')
            time.sleep(30)
    return None


def parse_json(text):
    if not text:
        return None
    m = re.search(r'\{.*\}', text, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except ValueError:
        s = re.sub(r',\s*([}\]])', r'\1', m.group(0))
        try:
            return json.loads(s)
        except ValueError:
            return None


def num(m, plat):
    if plat == 'fb':
        return (f"{m.get('reactions')} reactions, {m.get('comments')} comments, {m.get('shares')} shares, "
                f"{m.get('views')} views; engagement {m.get('eng')} = {m.get('ratio')}x the 14-day median card "
                f"(views {m.get('views_ratio')}x); hit={m.get('hit')}; age {m.get('age_h')}h")
    return (f"{m.get('likes')} likes, {m.get('reposts')} reposts, {m.get('replies')} replies, {m.get('bookmarks')} bookmarks, "
            f"{m.get('impressions')} impressions; likes = {m.get('ratio')}x the 7-day median card; age {m.get('age_h')}h")


def taste_brief():
    """Zack's design corrections + the current bangers, trimmed, as the yardstick."""
    out = []
    p = os.path.join(REPO, 'docs', 'design-lessons.md')
    if os.path.exists(p):
        txt = open(p, encoding='utf-8').read().split(SECTION)[0]
        out.append('ZACK\'S DESIGN CORRECTIONS (binding taste, excerpt):\n' + txt[:6000])
    p = os.path.join(REPO, 'scan', 'bangers.json')
    if os.path.exists(p):
        try:
            b = json.load(open(p))
            lines = [f"- FB {x.get('file')}: {x.get('metric')}: {x.get('why')}" for x in b.get('fb', [])]
            lines += [f"- X {x.get('file')}: {x.get('metric')}: {x.get('why')}" for x in b.get('x', [])]
            out.append('CURRENT BANGERS (what the top cards share):\n' + '\n'.join(lines))
        except ValueError:
            pass
    return '\n\n'.join(out)


SYSTEM = ("You are the night-shift card judge for Zack Shutt's tech and gaming news cards (Facebook 4:5 cards judged on "
          "engagement = reactions + comments + shares; X cards judged on likes). You look at a card and its real numbers "
          "and say plainly why it did what it did. Be concrete about what is in the image (subject, how much of the frame "
          "it fills, the text, contrast, any receipt clip). Tie every claim to the numbers. One card is one data point: never "
          "call something a rule. No em dashes. Answer with one JSON object only.")


def judge_card(card, base, brief):
    v = card.get('vars') or {}
    ctx = {
        'platform': card['platform'], 'posted_phx': card.get('date_phx'), 'caption_start': card.get('text'),
        'slug': card.get('slug'), 'lane': card.get('lane'), 'layout': card.get('layout'), 'posted_by': card.get('posted_by'),
        'photo_source_logged': card.get('bg_class'), 'logged_vars': v,
        'numbers': num(card['metrics'], card['platform']),
        'baseline': (f"FB 14-day median card engagement {base.get('fb_eng_med14')} (n={base.get('fb_n14')}), "
                     f"median views {base.get('fb_views_med14')}; X 7-day median card likes {base.get('x_likes_med7')} (n={base.get('x_n7')})"),
    }
    ask = (f"{brief}\n\nCARD:\n{json.dumps(ctx, ensure_ascii=False, indent=1)}\n\n"
           "Look at the card image. Return JSON with exactly these keys:\n"
           '{"subject": "face | logo | hardware | scene | meme | key-art | infographic | text", '
           '"face_person": "name if a recognizable famous face is the main subject, else null", '
           '"subject_fill": "rough share of the photo area the main subject fills, like 70%", '
           '"what_it_shows": "one line: what a scroller sees in one second", '
           '"verdict": "hit | above | flat | below | miss (from the ratio: hit = FB 1K+ reactions or 100+ shares, above >= 1.3x, flat 0.7 to 1.3x, below 0.4 to 0.7x, miss < 0.4x)", '
           '"why": "two sentences on why it got these numbers, design and story both, against the bangers", '
           '"design_points": ["2 to 4 short observations about the design that likely helped or hurt"], '
           '"one_change": "the single change most likely to have done better, or null for a hit"}')
    content = [{'type': 'text', 'text': ask}]
    img = image_b64(card)
    if img:
        content.append({'type': 'image_url', 'image_url': {'url': 'data:image/jpeg;base64,' + img}})
    else:
        content[0]['text'] += '\n\n(No image available for this card: judge from the caption and logged vars, and say so.)'
    msgs = [{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': content}]
    out = parse_json(brain(msgs, 6000))
    if not out and not FAKE:
        log(f"{card['key']}: no usable JSON, retrying once without thinking")
        out = parse_json(brain(msgs, 2500, think=False))
    if FAKE:
        out = {'subject': 'face' if 'face' in (card.get('bg_class') or '') else 'hardware', 'face_person': None,
               'subject_fill': '60%', 'what_it_shows': 'fake', 'verdict': 'flat', 'why': 'fake run',
               'design_points': ['fake'], 'one_change': None}
    if out:
        out['had_image'] = bool(img)
    return out


def source_class(card, judged):
    """Logged photo source first; when nothing was logged, the brain's read of the image."""
    bc = card.get('bg_class') or 'unknown'
    if bc not in ('unknown', 'other'):
        return bc
    s = (judged.get(card['key'], {}).get('subject') or '').lower()
    if s == 'face':
        return 'face (source not logged)'
    return s or bc


def group_table(cards, judged):
    rows = {}
    for c in cards:
        m = c.get('metrics') or {}
        if m.get('ratio') is None:
            continue
        if (c['platform'] == 'fb' and m.get('age_h', 0) < 48) or (c['platform'] == 'x' and m.get('age_h', 0) < 24):
            continue
        k = (c['platform'], source_class(c, judged))
        rows.setdefault(k, []).append(m['ratio'])
    table = []
    for (plat, cls), v in sorted(rows.items()):
        table.append({'platform': plat, 'photo_source': cls, 'n': len(v), 'median_ratio': round(statistics.median(v), 2),
                      'best': round(max(v), 2), 'worst': round(min(v), 2)})
    return table


def recent_entries(path, n=5):
    if not os.path.exists(path):
        return ''
    txt = open(path, encoding='utf-8').read()
    if SECTION not in txt:
        return ''
    ents = [l for l in txt.split(SECTION)[1].split('\n') if l.startswith('- ')]
    return '\n'.join(ents[:n])


def summarize(day, judged_now, table, cards_all, brief, prev):
    per = []
    for k, j in judged_now.items():
        c = cards_all.get(k, {})
        per.append({'card': c.get('slug') or c.get('text', '')[:40], 'platform': c.get('platform'),
                    'ratio': (c.get('metrics') or {}).get('ratio'), 'photo_source': source_class(c, {k: j}),
                    'verdict': j.get('verdict'), 'why': j.get('why'), 'one_change': j.get('one_change')})
    ask = (f"{brief}\n\nTONIGHT'S CARD REVIEWS ({day}):\n{json.dumps(per, ensure_ascii=False, indent=1)}\n\n"
           f"PHOTO SOURCE COMPARISON, all graded cards on file (ratio = engagement or likes vs the page median):\n"
           f"{json.dumps(table, ensure_ascii=False, indent=1)}\n\n"
           f"YOUR LAST ENTRIES (do not repeat them unless tonight adds evidence; say so if it does):\n{prev or '(none yet)'}\n\n"
           "Write the night's lessons for the card builders. Rules: at most 3 lessons; each names the cards behind it and its n; "
           "n is an integer count of cards behind the lesson and lead is true when n < 3; never contradict Zack's corrections; never propose a retired element "
           "(trend charts, number panels, scoreboards, splits, stamps as the main design); no em dashes; plain words. "
           "Also one line comparing face-req (Voyager's on-request photos) vs face-lib (the standing face library) vs logo "
           "cards using the table, with n, or 'not enough face-req cards yet (n=..)'. Return JSON only:\n"
           '{"headline": "one line, under 110 characters", "lessons": [{"text": "...", "cards": ["slug"], "n": 2, "lead": true}], '
           '"photo_sources": "one line", "watch_next": "one line: what to check on the next cards"}')
    out = parse_json(brain([{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': ask}], 10000))
    if FAKE:
        out = {'headline': 'fake run', 'lessons': [{'text': 'fake lesson', 'cards': [], 'n': 1}],
               'photo_sources': 'not enough face-req cards yet (n=0)', 'watch_next': 'fake'}
    return out


def nlabel(l):
    n = l.get('n')
    lead = l.get('lead') if isinstance(l.get('lead'), bool) else (not isinstance(n, int) or n < 3)
    return f"n={n if isinstance(n, int) else '?'}" + (', lead' if lead else '')


def clean(s):
    return re.sub(r'\s*[—–]\s*', ', ', str(s or '')).strip()


def write_lessons(day, summ, n_cards):
    path = os.path.join(REPO, 'docs', 'design-lessons.md')
    txt = open(path, encoding='utf-8').read() if os.path.exists(path) else '# ZS news-card design lessons\n'
    lessons = '; '.join(f"{clean(l.get('text'))} ({nlabel(l)}: {', '.join(l.get('cards') or [])})"
                        for l in (summ.get('lessons') or [])[:3])
    entry = (f"- {day} ({n_cards} cards judged): {lessons}. Photo sources: {clean(summ.get('photo_sources'))}. "
             f"Watch next: {clean(summ.get('watch_next'))}. [report](../scan/judge/reports/{day}.md)")
    if SECTION in txt:
        head, tail = txt.split(SECTION, 1)
        ents = [l for l in tail.split('\n') if l.startswith('- ') and not l.startswith(f'- {day} ')]
    else:
        head, ents = txt.rstrip('\n') + '\n\n', []
    ents = [entry] + ents[:KEEP_ENTRIES - 1]
    open(path, 'w', encoding='utf-8').write(head + SECTION + '\n\n' + SECTION_NOTE + '\n\n' + '\n'.join(ents) + '\n')
    return 'docs/design-lessons.md'


def write_report(day, base, judged_now, table, summ, cards_all):
    rdir = os.path.join(REPO, 'scan', 'judge', 'reports')
    os.makedirs(rdir, exist_ok=True)
    L = [f"# Card judge, {day}", '', f"**{clean(summ.get('headline'))}**", '',
         f"Baselines: FB median card engagement {base.get('fb_eng_med14')} (n={base.get('fb_n14')}), views {base.get('fb_views_med14')}; "
         f"X median card likes {base.get('x_likes_med7')} (n={base.get('x_n7')}). Stats pulled {base.get('pulled_at')}.", '',
         '## Lessons (observations, not rules)']
    for l in summ.get('lessons') or []:
        L.append(f"- {clean(l.get('text'))} ({nlabel(l)}: {', '.join(l.get('cards') or [])})")
    L += ['', f"Photo sources: {clean(summ.get('photo_sources'))}", '', f"Watch next: {clean(summ.get('watch_next'))}", '',
          '## Photo source comparison (all graded cards on file)', '', '| platform | photo source | n | median | best | worst |',
          '|---|---|---|---|---|---|']
    for t in table:
        L.append(f"| {t['platform']} | {t['photo_source']} | {t['n']} | {t['median_ratio']}x | {t['best']}x | {t['worst']}x |")
    L += ['', '## Cards']
    for k, j in judged_now.items():
        c = cards_all.get(k, {})
        L += ['', f"### {c.get('platform')} {c.get('date_phx')} {c.get('slug') or ''}: {j.get('verdict')}",
              f"{num(c.get('metrics') or {}, c.get('platform'))}",
              f"Image: {c.get('image') or c.get('media_url') or 'none'} | photo source: {source_class(c, {k: j})} | subject: {j.get('subject')} "
              f"{j.get('face_person') or ''} ({j.get('subject_fill')})",
              f"Shows: {clean(j.get('what_it_shows'))}", f"Why: {clean(j.get('why'))}"]
        for d in j.get('design_points') or []:
            L.append(f"- {clean(d)}")
        if j.get('one_change'):
            L.append(f"One change: {clean(j.get('one_change'))}")
    open(os.path.join(rdir, f'{day}.md'), 'w', encoding='utf-8').write('\n'.join(L) + '\n')
    json.dump({'date': day, 'base': base, 'summary': summ, 'table': table, 'cards': judged_now},
              open(os.path.join(rdir, f'{day}.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    return [f'scan/judge/reports/{day}.md', f'scan/judge/reports/{day}.json']


def main():
    t0 = time.time()
    sync_repo()
    sdir = os.path.join(REPO, 'scan', 'judge', 'stats')
    want = next((a.split('=', 1)[1] for a in sys.argv[1:] if a.startswith('--date=')), None)
    files = sorted(f for f in os.listdir(sdir) if f.endswith('.json')) if os.path.isdir(sdir) else []
    if want:
        files = [f for f in files if f == f'{want}.json']
    if not files:
        log('no stats file yet (the cloud export has not run); nothing to judge')
        return 0
    sfile = files[-1]
    stats = json.load(open(os.path.join(sdir, sfile)))
    day, base = stats['date'], stats['base']
    pulled = dt.datetime.strptime(base['pulled_at'], '%Y-%m-%dT%H:%MZ').replace(tzinfo=dt.timezone.utc)
    if not want and (dt.datetime.now(dt.timezone.utc) - pulled).total_seconds() > 30 * 3600:
        log(f'newest stats {sfile} pulled {base["pulled_at"]} is over 30h old; the cloud export probably failed. Skipping.')
        return 0
    if os.path.exists(os.path.join(REPO, 'scan', 'judge', 'reports', f'{day}.json')) and not FORCE:
        log(f'{day} already judged; skipping (use --force to redo)')
        return 0
    jpath = os.path.join(REPO, 'scan', 'judge', 'judged.json')
    judged = json.load(open(jpath)) if os.path.exists(jpath) else {}
    cards_all = {c['key']: c for c in load_jsonl(os.path.join(REPO, 'scan', 'judge', 'cards.jsonl'))}
    for c in stats['cards']:
        cards_all[c['key']] = c
    todo = [c for c in stats['cards'] if (c.get('metrics') or {}).get('age_h', 0) >= MIN_AGE_H
            and (FORCE or c['key'] not in judged)]
    todo.sort(key=lambda c: c.get('posted_at', ''), reverse=True)
    todo = todo[:MAX_CARDS]
    log(f'{sfile}: {len(stats["cards"])} cards, {len(todo)} to judge')
    brief = taste_brief()
    judged_now = {}
    for c in todo:
        t1 = time.time()
        j = judge_card(c, base, brief)
        if not j:
            log(f"{c['key']} {c.get('slug')}: brain gave no usable answer, skipped")
            continue
        j['judged'] = day
        j['ratio_at_judge'] = c['metrics'].get('ratio')
        judged[c['key']] = j
        judged_now[c['key']] = j
        log(f"{c['key']} {c.get('slug')}: {j.get('verdict')} ({c['metrics'].get('ratio')}x) in {time.time() - t1:.0f}s")
    if not judged_now:
        log('nothing judged tonight (no new 20h+ cards, or the brain was down)')
        return 0
    table = group_table(list(cards_all.values()), judged)
    prev = recent_entries(os.path.join(REPO, 'docs', 'design-lessons.md'))
    summ = summarize(day, judged_now, table, cards_all, brief, prev)
    if not summ:
        log('summary call failed; writing card reviews only')
        summ = {'headline': f'{len(judged_now)} cards judged, summary failed', 'lessons': [],
                'photo_sources': '', 'watch_next': ''}
    json.dump(judged, open(jpath, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    paths = write_report(day, base, judged_now, table, summ, cards_all) + ['scan/judge/judged.json']
    if summ.get('lessons'):
        paths.append(write_lessons(day, summ, len(judged_now)))
    ok = publish(f'Voyager card judge {day}: {len(judged_now)} cards, {clean(summ.get("headline"))[:80]}', paths)
    log(f'done in {time.time() - t0:.0f}s, pushed={ok}')
    return 0 if ok else 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as e:
        log(f'FAILED: {type(e).__name__}: {e}')
        sys.exit(1)
