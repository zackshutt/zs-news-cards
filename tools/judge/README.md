# Nightly card judge

Each night Voyager's brain (Nemotron on Voyager-2) grades the news cards against how they did on Facebook and X and writes what it learned into `docs/design-lessons.md` (its own section at the end, marked observations, not rules).

| Time (Phoenix) | Where | What |
|---|---|---|
| 10:07 pm | Cloud scheduled task "Nightly card stats for Voyager judge" | Runs `pull_composio.py` in the Composio workbench (FB page + @ZackShutt numbers), copies the printed block to a file, runs `export.py <file>`, commits `scan/judge/stats/<date>.json` + `scan/judge/cards.jsonl`. |
| 11:20 pm | Voyager-1 cron, `facefinder:latest` container | `cardjudge.py` pulls the repo, shows every 20h+ card it hasn't judged to the brain with its numbers vs the page median, compares photo sources (face-req, face-lib, logo, hardware, scene), writes `scan/judge/reports/<date>.md/.json`, updates `scan/judge/judged.json` and the Nightly judge section of `docs/design-lessons.md`, pushes. |

Why the split: platform analytics stay in the cloud (Composio OAuth); Voyager only ever sees numbers through the repo. Nothing posts anywhere.

Files
- `scan/judge/cards.jsonl`: one row per card post, kept forever; newest metrics win, last 6 snapshots kept. Joined to `scan/pending-log.jsonl` by id (or caption), and to the card PNG in the repo root by date + slug (guessed from the caption when the post was never logged; `slug_guess: true`).
- `bg_class`: photo source from the logged vars (`face-req` if `vars.bg_source` says face-req or `vars.face_req` is set, `face-lib` for a face library shot, then logo / hardware / scene). When vars were never logged the judge uses the brain's read of the image (`face (source not logged)`).
- Ratios: FB = (reactions + comments + shares) / 14-day median card engagement; X = likes / 7-day median card likes. FB hit = 1K+ reactions or 100+ shares.

On the box (source of truth is the Voyager-1 copy, this is a mirror): `~/newsdesk/judge/cardjudge.py`, `~/newsdesk/judge/brain_key` (copied from Voyager-2 `~/brain/api_key`, chmod 600), clone in `~/newsdesk/judge/repo`, log `~/newsdesk/judge/cardjudge.log`.

Manual run on Voyager-1: `sg docker -c "docker run --rm --network host --user $(id -u):$(id -g) -e HOME=/judge -v $HOME/newsdesk/judge:/judge --env-file $HOME/newsdesk/config.env facefinder:latest python /judge/cardjudge.py"` (add `--dry` to skip the push, `--force` to re-judge today).
