#!/bin/bash
# fbfeed (Dec 6, 2026): Voyager-1 reads Zack's FB home feed (webdesk, read-only), saves standout images, and the desk
# queues them (feedq.py), then feedauthors.py tags lane + discovers pages (Dec 21). Cron 3 min before each 4h competitor read. Source: ~/webdesk-src/fbfeed.sh, fbfeed.py, feedq.py.
set -u
W=$HOME/webdesk/fbgrab
D=$HOME/newsdesk/desk
mkdir -p "$W/feed" "$D/fbimg"
exec 8>"$W/.feedlock"; flock -n 8 || exit 0
echo "== $(date -u +%FT%TZ)" >> "$W/fbfeed.log"
sg docker -c "docker exec -i webdesk python3 -" < "$HOME/webdesk-src/fbfeed.py" >> "$W/fbfeed.log" 2>&1
[ -s "$W/feed.json" ] || exit 0
cp -n "$W"/feed/*.jpg "$D/fbimg/" 2>/dev/null
cp "$W/feed.json" "$D/fbfeed.json"
find "$W/feed" -name '*.jpg' -mtime +3 -delete
sg docker -c "docker exec -i -w /desk desk python3 -" < "$HOME/webdesk-src/feedq.py" >> "$W/fbfeed.log" 2>&1
# Dec 21: qwen tags feed posts + authors in/out of lane -> /desk/feed_tags.json, /desk/feed_authors.json (fbpages.sh, velocity.py)
sg docker -c "docker exec -i -w /desk desk python3 -" < "$HOME/webdesk-src/feedauthors.py" >> "$W/fbfeed.log" 2>&1
exit 0
