#!/bin/bash
# fbhot (Dec 22, 2026): the hourly hit read between the five full reads. Home feed, then the 10 hottest pages, then velocity.
# Source: ~/webdesk-src/fbhot.sh (mirror in the repo's tools/desk/). Cron 5 past the hours the full read doesn't cover.
# Skips the hour quietly (one log line, exit 0) when the box is short on memory, so it never competes with a model load.
set -u
MIN_GB=${FBHOT_MIN_GB:-4}
LOG=$HOME/webdesk/logs/fbpages.log
free_gb=$(awk '/^MemAvailable/ {print int($2/1048576)}' /proc/meminfo)
if [ "$free_gb" -lt "$MIN_GB" ]; then
  echo "$(date -u +%FT%TZ) hot read skipped: ${free_gb} GB free, needs ${MIN_GB}" >> "$LOG"
  exit 0
fi
"$HOME/webdesk-src/fbfeed.sh"
"$HOME/webdesk-src/fbpages.sh" hot >> "$LOG" 2>&1
exit 0
