#!/bin/bash
# fbpages (Dec 8, 2026): Voyager-1 does the 4h competitor FB read that used to run in Zack's office Chrome.
# fbpages.py reads each page in scan/inspo/pages.json in the webdesk `web` Chrome (read-only, one tab, sequential),
# running tools/inspo_fb.js as-is; pagesq.py (desk container) tags standouts with V1 qwen in parallel, queues new ones
# into scan/inspo/queue.jsonl and pushes scan/inspo/pages-latest.json. Cron 13 5,9,13,17,21 (Phoenix), log
# ~/webdesk/logs/fbpages.log. velocity.py (Dec 13) then measures engagement gained since the last read. Holds the fbfeed + fbgrab locks so it never shares the web profile with them.
# Source: ~/webdesk-src/fbpages.sh, fbpages.py, pagesq.py (mirror in the repo's tools/desk/).
set -u
W=$HOME/webdesk/fbgrab
D=$HOME/newsdesk/desk
R=$D/repo
mkdir -p "$W/pages" "$D/fbimg"
exec 7>"$W/.pageslock"; flock -n 7 || { echo "$(date -u +%FT%TZ) already running"; exit 0; }
exec 8>"$W/.feedlock"; flock -w 900 8 || { echo "$(date -u +%FT%TZ) fbfeed still running after 15 min, skipped"; exit 0; }
exec 9>"$W/.lock";     flock -w 600 9 || { echo "$(date -u +%FT%TZ) fbgrab still running after 10 min, skipped"; exit 0; }
echo "== $(date -u +%FT%TZ)"
git -C "$R" show origin/main:tools/inspo_fb.js > "$W/inspo_fb.js" 2>/dev/null || cp "$R/tools/inspo_fb.js" "$W/inspo_fb.js"
git -C "$R" show origin/main:scan/inspo/pages.json 2>/dev/null | python3 -c '
import json, sys
p = json.load(sys.stdin)["pages"]
p = [x for x in p if x.get("fb") and not x.get("skip")]
p.sort(key=lambda x: not x.get("priority"))
json.dump(p, open(sys.argv[1], "w"), indent=1)
print(len(p), "pages to read")' "$W/pages_in.json" || exit 1
# Dec 21: also read pages the home feed turned up (feedauthors.py), after the listed ones. Any problem here = listed pages only.
python3 - "$W/pages_in.json" "$D/feed_authors.json" <<'PY' || echo "discovered pages skipped"
import json, os, re, sys
CAP = 8
pin, fa = sys.argv[1:]
pages = json.load(open(pin))
norm = lambda u: re.sub(r'^https?://(www\.|m\.)?', '', (u or '').lower()).rstrip('/')
have = {norm(p['fb']) for p in pages} | {p['name'].lower() for p in pages}
au = json.load(open(fa)) if os.path.exists(fa) else {}
add = []
for a in sorted(au.values(), key=lambda a: (a['last_seen'], a['times_seen']), reverse=True):
    if len(add) == CAP:
        break
    if norm(a['url']) in have or a['name'].lower() in have:
        continue
    have |= {norm(a['url']), a['name'].lower()}
    add.append({'name': a['name'], 'fb': a['url'], 'discovered': True})
json.dump(pages + add, open(pin + '.tmp', 'w'), indent=1, ensure_ascii=False)
os.replace(pin + '.tmp', pin)
print(len(add), 'discovered pages added:', ', '.join(a['name'] for a in add))
PY
# Dec 23: `fbpages.sh hot` = the hourly read. Same list, cut to the 10 pages that had the most posts at velocity in the last
# 10 days (listed or discovered); the full read at 5,9,13,17,21 still covers everyone and refreshes this ranking.
MODE=${1:-full}
if [ "$MODE" = hot ]; then
git -C "$R" show origin/main:scan/inspo/velocity-log.jsonl > "$W/vlog.jsonl" 2>/dev/null
python3 - "$W/pages_in.json" "$W/vlog.jsonl" <<'PY' || { echo "hot list failed, skipped"; exit 1; }
import datetime, json, os, sys
pin, log = sys.argv[1:]
CAP = 10
pages = json.load(open(pin))
since = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=10)
best = {}
for l in open(log, encoding='utf-8'):
    r = json.loads(l)
    if datetime.datetime.fromisoformat(r['at']) >= since:
        k = (r['page'], r['text_head'])
        best[k] = max(best.get(k, 0), min(r['eng'], 20000))
score = {}
for (page, _), e in best.items():
    score[page] = score.get(page, 0) + e
hot = sorted(pages, key=lambda p: (-score.get(p['name'], 0), not p.get('priority')))[:CAP]
json.dump(hot, open(pin + '.tmp', 'w'), indent=1, ensure_ascii=False)
os.replace(pin + '.tmp', pin)
print('hot read:', ', '.join(p['name'] for p in hot))
PY
fi
rm -f "$W/pages_out.json"
sg docker -c "docker exec -i webdesk python3 -" < "$HOME/webdesk-src/fbpages.py"
[ -s "$W/pages_out.json" ] || { echo "no pages_out.json, nothing queued"; exit 1; }
cp -n "$W"/pages/*.jpg "$D/fbimg/" 2>/dev/null
find "$W/pages" -name '*.jpg' -mtime +3 -delete
cp "$W/pages_out.json" "$D/fbpages.json"
sg docker -c "docker exec -e READ_MODE=$MODE -i -w /desk desk python3 -" < "$HOME/webdesk-src/pagesq.py"
# Dec 13: velocity (engagement gained since the last read) -> scan/inspo/velocity-latest.json for the cloud velocity lane
sg docker -c "docker exec -i -w /desk desk python3 -" < "$HOME/webdesk-src/velocity.py"
exit 0
