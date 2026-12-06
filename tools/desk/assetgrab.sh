#!/bin/bash
# assetgrab (Dec 6, 2026): the desk's asset requests hand pages it can't read itself (outlet blocked us, or a
# facebook.com post) to the logged-in webdesk Chrome. The desk drops ~/newsdesk/desk/assetgrab/todo/<id>.json
# ({id,url,text}); this runs fbgrab.py inside webdesk (read-only page visit, og:image first, else the biggest
# image) and leaves ~/newsdesk/desk/assetgrab/out/<id>.jpg, or <id>.fail with the reason. The desk waits for
# either (ASSETGRAB_WAIT, 150 s). Cron every minute on Voyager-1. Source: ~/webdesk-src/assetgrab.sh.
set -u
T=$HOME/newsdesk/desk/assetgrab/todo
O=$HOME/newsdesk/desk/assetgrab/out
W=$HOME/webdesk/assetgrab
mkdir -p "$T" "$O" "$W"
exec 9>"$W/.lock"; flock -n 9 || exit 0
find "$O" -type f -mtime +3 -delete
find "$T" -name '*.json' -mmin +30 -delete
ls "$T"/*.json >/dev/null 2>&1 || exit 0
python3 - "$T" "$W" <<'PY'
import glob, json, os, sys
t, w = sys.argv[1:]
todo = []
for f in sorted(glob.glob(t + '/*.json'), key=os.path.getmtime)[:8]:
    try:
        todo.append(json.load(open(f)))
    except Exception:
        pass
    os.remove(f)
json.dump(todo, open(w + '/todo.json', 'w'))
PY
sg docker -c "docker exec -i -e FBGRAB_OUT=/data/assetgrab -e FBGRAB_PREFER_OG=1 webdesk python3 -" \
  < "$HOME/webdesk-src/fbgrab.py" > "$W/last.out" 2>&1
cat "$W/last.out" >> "$W/assetgrab.log"
for f in "$W"/*.jpg; do [ -e "$f" ] && mv "$f" "$O/"; done
# every todo id without a jpg gets a .fail carrying fbgrab's reason, so the desk stops waiting
python3 - "$W" "$O" <<'PY'
import json, os, sys
w, o = sys.argv[1:]
why = {}
for ln in open(w + '/last.out', errors='replace'):
    p = ln.split(None, 3)
    if len(p) >= 4:
        why[p[2]] = p[3].strip()
for it in json.load(open(w + '/todo.json')):
    if not os.path.exists(f"{o}/{it['id']}.jpg"):
        open(f"{o}/{it['id']}.fail", 'w').write(why.get(it['id'], 'no result from webdesk'))
PY
exit 0
