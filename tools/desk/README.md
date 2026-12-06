# Voyager desk: pre-post gate, any-image requests, competitor breakdowns

Zack, Dec 2, 2026: "how proactive can we be to only put out bangers on fb using the spark and claude to work together back and forth to get most of the work done".

Cloud Claude directs and judges; Voyager does the downloading and the grinding. Everything goes through this repo, no open ports. One worker on Voyager-1 (`deskworker.py`, container `desk`) checks GitHub every 60 s and answers, in this order:

| Queue (cloud writes) | Cloud tool | Voyager answers | What Voyager does |
|---|---|---|---|
| `scan/gate/requests.json` | `tools/gate.py` | `scan/gate/results/<id>.json` | Brain (Nemotron VL, Voyager-2) scores the draft card next to our FB bangers + the top recent competitor posts: five checks (story 0-4; subject, receipt, headline, punch 0-2; Dec 4 recalibration), score 0-10, verdict, up to 3 fixes. About 1 to 2 min. |
| `scan/asset-requests.json` | `tools/assetreq.py` | `scan/asset-results/<id>.json` + `assets/req/<id>/r<round><a/b/c>.jpg` | Any non-face image: Brave image search plus the fallback chain below (all sources at once), size/sharpness gate, near-duplicate check, local qwen vision scores match / scroll-stop / clean, top 3 filed (each says `via` which source). Each later round skips what it already showed. |
| `scan/debate/requests.json` | `tools/debate.py` | `scan/debate/results/<id>.json` | SLATE DEBATE (Dec 6, 2026). Round 1: brain + qwen each make the strongest honest case AGAINST every candidate story (kill 0-10, better angle), all candidates in parallel. Round 2: Claude rebuts, both vote keep/kill + survive 0-10 + one-line case against. About 2-5 min a round. |
| `scan/inspo/queue.jsonl` | `tools/inspo.py` | `scan/inspo/breakdowns.jsonl` + `scan/inspo/img/<id>.jpg` | Downloads each competitor post image, keeps a 640px reference copy, brain says why it works and the one move to steal. Max 3 per pass, never while a gate is waiting. |

**Dec 4, 2026:** every FB card follows `docs/fb-rules.md` (binding; score STORY DEMAND before building). The gate checks the story too.

Faces stay on `tools/facereq.py` (facefinder container, unchanged).

## Asset image sources (Dec 6, 2026)
Brave went dark Dec 6 (HTTP 402 `CREDIT_EXHAUSTED`: the prepaid Brave Search credit ran out; the key is fine) and every asset request came back `searched 0`. Now `do_asset` asks every source at once in a thread pool, and every image still goes through the same size/sharpness gate and qwen vision score:
1. **outlet**: the request's `source_url` (`assetreq.py ask --url ...`, pass the story link!). The desk fetches the page and takes `og:image` / `twitter:image` (size floor 600 px instead of 900, it's the story's own image).
2. **browser**: if the outlet blocks the desk, has no og:image, or the link is a facebook.com post, the desk drops `~/newsdesk/desk/assetgrab/todo/<id>.json`; Voyager-1 cron (every minute) `~/webdesk-src/assetgrab.sh` runs `fbgrab.py` in the webdesk `web` Chrome (read-only visit, og:image first, else the biggest image) and leaves `assetgrab/out/<id>.jpg` or `<id>.fail`. The desk waits up to `ASSETGRAB_WAIT` (150 s). Log `~/webdesk/assetgrab/assetgrab.log`.
3. **brave**: Brave image search for each query. On 401/402/403 it's skipped for `BRAVE_RETRY_SEC` (15 min) so a dead key doesn't slow anything. `BRAVE_OFF=1` turns it off (testing).
4. **steam**: game-ish requests (kind game/screenshot, or game words in the subject): Steam store search -> up to 2 matching apps -> library hero + 1920x1080 screenshots.
5. **commons**: Wikimedia Commons search (no key; long subjects are shortened to 4/3/2 words because Commons ANDs every word).
Qwen scores up to `VISION_MAX` (20) images per round, picked round-robin across sources. The round in `scan/asset-results/<id>.json` has `sources` (count per source, plus `brave_down` with the reason when Brave is out).
Brave out of credit: top up the prepaid balance at https://api-dashboard.search.brave.com (Billing). Same key keeps working, no restart. Facefinder uses the same key and has no fallback, so face requests stay dark until then.

## The loop, per card (hourly scan)
1. Pick the story; check `python3 tools/inspo.py top --days 7` for what's winning right now.
2. Photo: face -> `facereq.py`; anything else you can't get from official sources -> `assetreq.py ask ... [--like scan/inspo/img/<id>.jpg]`. Keep working, then `wait`, judge on the built card, `more` with feedback (max 3 rounds), `done --pick`.
3. Build, layout scan, QC, banger check as usual.
4. `python3 tools/gate.py ask --card <png> --headline ... --take ... --story ... --bg-source ...` then `gate.py wait <id>`. It prints what to do for the current mode in `scan/gate/config.json`:
   - `shadow` (start): log the score in the pitch and `vars.gate`; nothing blocked.
   - `enforce`: below the bar -> apply the fixes, rebuild, ask again (max 2 reworks), then skip the story.
   - `hold`: below the bar -> pitch it to Zack as held, with the fixes.
   If `wait` times out, don't block the run; say so in the pitch.
5. After a week of shadow scores, `python3 tools/gate.py calib` lines gate scores up against real results (`scan/judge/cards.jsonl`) to set the bar.

## Competitor watch (daily)
**Scheduled 4h run, Dec 6 2026 update (Zack's asks): follow `tools/desk/competitor-read-v2.md` step by step; where it differs from the scheduled prompt, it wins. Short version: inspo_fb.js leaves image_url empty on purpose (Voyager grabs images), never read FB image links, and end your reply with the numbered feed list from `scan/inspo/feed-latest.json`.**

Pages are in `scan/inspo/pages.json` (Zack's list). FB pages are read in Zack's Chrome like a person scrolling, never scraped; X accounts through the X API. Log a post only if it is clearly beating its page's normal numbers (aim for 3x+ the page median, at least 24 h old), by its post link. The cloud never downloads the images; Voyager does.
- Image grab (Dec 6, 2026): the cloud's browser tool hides the long numbers in every FB image link, so `inspo_fb.js` leaves `image_url` empty and queues the post link only. Voyager-1 cron `*/5` runs `~/webdesk-src/fbgrab.sh` (mirror: `tools/desk/fbgrab.sh` + `fbgrab.py`): for each FB row with no image_url and no breakdown, the webdesk `web` Chrome opens the post read-only (no clicks/typing, logged in `~/webdesk/logs/actions.jsonl`), saves the largest image to `~/newsdesk/desk/fbimg/<id>.jpg` (3 tries per post, files kept 7 days). The desk uses that file for the breakdown and waits up to 6 h for it before erroring out. Log: `~/webdesk/fbgrab/fbgrab.log`.
- Feed read (Dec 6, 2026, Zack: the Zack Shutt page's own feed shows what's relevant to what he posts): Voyager-1 cron `5 5,9,13,17,21` (Phoenix) runs `~/webdesk-src/fbfeed.sh`: `fbfeed.py` scrolls the webdesk `web` Chrome's FB home feed ~100 s read-only, saves images of posts with 300+ engagements, then `feedq.py` (in the desk container) queues standouts (has a post link, not Zack's own, eng >= max(1000, 4x feed median), top 10) as page "<author> (feed)" with ratio vs the feed median, and writes `scan/inspo/feed-latest.json` (numbered list the 4h competitor read reports). Storydesk picks the rows up through its queue.jsonl ratio filter. Log `~/webdesk/fbgrab/fbfeed.log`. Images in `scan/inspo/img/` are reference only: never put one on a ZS card.

## On the box (Voyager-1; the box copy is the source of truth, this is a mirror)
- `~/newsdesk/desk/deskworker.py`, clone in `~/newsdesk/desk/repo`, log `~/newsdesk/desk/desk.log`, state `~/newsdesk/desk/state.json`, brain key `~/newsdesk/desk/brain_key` (copy of Voyager-2 `~/brain/api_key`, chmod 600).
- Container `desk` from the `facefinder:latest` image (has git, cv2, Ollama access on the host network):
  `sg docker -c "docker run -d --name desk --restart unless-stopped --network host --user $(id -u):$(id -g) -e HOME=/desk -e BRAIN_SLOTS=6 -e DESK_PAR=6 -e VISION_PAR=4 -v $HOME/newsdesk/desk:/desk -v $HOME/newsdesk/locks:/locks --env-file $HOME/newsdesk/config.env facefinder:latest python /desk/deskworker.py loop"`
  Parallel (Dec 3): brain vLLM runs at max-num-seqs 6, so `brain()` takes one of BRAIN_SLOTS flock slots (`/locks/brain.lock.0..5`, shared with artdesk), DESK_PAR gate/asset jobs run at once, VISION_PAR qwen scoring calls at once (match OLLAMA_NUM_PARALLEL=4). Git pushes and state saves are serialized inside the worker. The GitHub token goes in an auth header from the env (`git_env()`), never in .git/config or the remote URL.
- Status: `... python /desk/deskworker.py status`; log: `tail -n 30 ~/newsdesk/desk/desk.log`.
- The brain is shared: the nightly judge holds it 11:15 to 11:45 pm Phoenix, so the desk pauses gate and inspo work then.
- Test without models: `deskworker.py once --fake --dry` (with `DESK_REMOTE` set to a local bare repo and `FAKE_IMG_DIR` to a folder of jpgs).
