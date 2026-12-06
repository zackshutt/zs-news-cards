#!/bin/bash
# fbgrab (Dec 6, 2026): competitor FB posts queued without an image link -> webdesk opens the post and saves
# the image -> ~/newsdesk/desk/fbimg/<id>.jpg, which the desk (/desk/fbimg) uses for the inspo breakdown.
# Cron */5 on Voyager-1. Source: ~/webdesk-src/fbgrab.sh + fbgrab.py.
set -u
Q=$HOME/newsdesk/desk/repo/scan/inspo
D=$HOME/newsdesk/desk/fbimg
W=$HOME/webdesk/fbgrab
mkdir -p "$D" "$W"
exec 9>"$W/.lock"; flock -n 9 || exit 0
find "$D" -name '*.jpg' -mtime +7 -delete
n=$(python3 - "$Q" "$D" "$W" <<'PY'
import json, os, sys
q, d, w = sys.argv[1:]
def jl(p):
    try:
        return [json.loads(l) for l in open(p) if l.strip()]
    except FileNotFoundError:
        return []
done = {b.get('id') for b in jl(q + '/breakdowns.jsonl')}
tries = json.load(open(w + '/tries.json')) if os.path.exists(w + '/tries.json') else {}
todo = [{'id': r['id'], 'url': r['url'], 'text': (r.get('text') or '')[:200]} for r in jl(q + '/queue.jsonl')
        if not r.get('image_url') and 'facebook.com' in (r.get('url') or '') and r['id'] not in done
        and not os.path.exists(f"{d}/{r['id']}.jpg") and tries.get(r['id'], 0) < 3][:8]
for t in todo:
    tries[t['id']] = tries.get(t['id'], 0) + 1
json.dump(tries, open(w + '/tries.json', 'w'))
json.dump(todo, open(w + '/todo.json', 'w'))
print(len(todo))
PY
)
[ "$n" = "0" ] && exit 0
sg docker -c "docker exec -i webdesk python3 -" < "$HOME/webdesk-src/fbgrab.py" >> "$W/fbgrab.log" 2>&1
python3 - "$W" <<'PY'
import json, os, sys
w = sys.argv[1]; f = w + '/no_login.txt'
if os.path.exists(f):
    t = json.load(open(w + '/tries.json'))
    for i in set(open(f).read().split()):
        t[i] = max(0, t.get(i, 1) - 1)
    json.dump(t, open(w + '/tries.json', 'w')); os.remove(f)
PY
for f in "$W"/*.jpg; do [ -e "$f" ] && mv "$f" "$D/"; done
exit 0
