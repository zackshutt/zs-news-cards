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
rm -f "$W/pages_out.json"
sg docker -c "docker exec -i webdesk python3 -" < "$HOME/webdesk-src/fbpages.py"
[ -s "$W/pages_out.json" ] || { echo "no pages_out.json, nothing queued"; exit 1; }
cp -n "$W"/pages/*.jpg "$D/fbimg/" 2>/dev/null
find "$W/pages" -name '*.jpg' -mtime +3 -delete
cp "$W/pages_out.json" "$D/fbpages.json"
sg docker -c "docker exec -i -w /desk desk python3 -" < "$HOME/webdesk-src/pagesq.py"
# Dec 13: velocity (engagement gained since the last read) -> scan/inspo/velocity-latest.json for the cloud velocity lane
sg docker -c "docker exec -i -w /desk desk python3 -" < "$HOME/webdesk-src/velocity.py"
exit 0
