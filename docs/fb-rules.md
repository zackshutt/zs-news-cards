# Facebook card rules (Dec 4, 2026)

From a study of every Zack Shutt FB post since Oct 14, 2026 (Voyager tagged each image and story; tags compared with real results). BINDING for the scan, the card prep and the 9pm lab. Where an older doc disagrees (including the Dec 1 recalibration on receipts and subject size), this wins. Re-check monthly.

## STORY DEMAND checklist (score before building; 0 to 7, minus 1 for a loser)
+1 tribal: gamers vs a company or person they love or hate
+1 direct stakes: it hits the viewer's own PC, console, games, data or money
+1 winning kind: villain quote, PSA/fix, company vs gamers, gamer win, leak/rumor, or a new chapter of a running saga
+1 caption has no question
+1 subject is a known face, the real screenshot, or the hardware
+1 at least one readable receipt clip
+1 headline starts with the name or a quote
-1 industry/business, price or data with no villain, or nostalgia

6 or 7 = best slots (5:45 to 8:50am). 5 = build. 4 = only if nothing better. 3 or less = don't build.
The brain's blind "how far will it spread" gut score did NOT predict results. Use the checklist.

## Running sagas (update every week; a new chapter beats a fresh one-off)
- Drivers and apps writing to your SSD (Nvidia, Razer, who's next)
- RAM prices and Sam Altman
- Discord changes (Auto Clips, the rebuild)
- GTA 6 (once a day max, not as key art). The PC-port/DMCA thread is burnt out: Nov 27 $408, then $14, $6, $3.57 (GTX 1060), $0.59 (Take-Two 14K repos, Dec 4). Skip port/DMCA chapters unless it's a real launch or Rockstar itself.

## Design
- Subject: a known face at about half the photo area, or the real screenshot, or the hardware. No game key art as the subject, no meme filling the whole frame.
- Receipts: 1 or 2 readable clips that prove it. Zero only when the scene itself is the proof.
- Headline: name or quote first, then the villain or the stakes. Number-first headlines underperform.
- Dark or mid backgrounds. No light/white cards.

## Caption
One news sentence, famous name first. NO question in the caption (it roughly halves results, even on tribal stories). Blank line, Read more link. Ask questions in the comments instead.

## Timing and volume
- Slots (Phoenix): 5:45, 6:40, 8:50, 10:05, 11:30am, 1:10, 2:30, 5:10, 7:00, 8:58pm; 45+ min from video slots.
- 5 to 8am is the strongest window; 11am to 2pm the weakest (put the weakest card there or skip it).
- 10 cards a day target. Per-card results held steady up to 7 a day; watch the weekly median as volume rises.

## Skip
Industry and business news (IPOs, earnings, AI-industry), price/data with no villain, nostalgia, random absurd one-offs, politics framing.

## Gate
The pre-post gate (tools/gate.py) now scores story 0-4 + subject, receipt, headline, punch 0-2 each (max 12, scaled to 10). Bar 8, enforce. A weak story can't pass on looks.
Grade and calibrate only on FB numbers 36h+ old. Cards bloom late: Blizzard classics team was 22K views at 10h and 576K / $77.55 at 28h; Sony rage-quit 76K at 8h, 132K at 27h. The Dec 4 recalibration used Blizzard as a flop (new rubric 4.2); it was the #2 earner of Dec 3, so recheck that test case before trusting the new rubric's low scores.
Unknown exec face = no lift: Twitch CEO card (big Dan Clancy face, gate 10) made $2.56. The face rule means faces gamers already know (Gabe, Jensen, Altman, Nadella-level).
