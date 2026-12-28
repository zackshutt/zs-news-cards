# How we post on X (playbook, Dec 3, 2026)

**Watermark (Zack, Dec 27, 2026):** his photo or signature always carries the full name "Zack Shutt", never just "Zack". newscard.py and qcard.py specs: always set "script_name": "Zack Shutt" (in newscard.py also change the script span font-size from 62px to 50px, in qcard.py from 64px to 50px portrait / 44px square, if the copy you extracted still has the old sizes). Hand-built cards: write the full name too, 50px script under a 148px photo, 36px under a 104px photo. Check at full size that it is not cut off and does not cover the bubble text.

> **X RULES v2 (Dec 26 2026) comes first and wins over everything below it.** Zack asked for a "full recalibration of our Twitter strategy based on what's worked in last 60 days". The Dec 15 "text takes are the default, no image posts" rule is retired.

## X RULES v2 (Dec 26 2026, from all 340 posts Oct 27 to Dec 25)

| Type | Posts | Median views | Over 10K | Over 50K |
|---|---|---|---|---|
| Video | 174 | 6.2K | 55 | 8 |
| Image | 116 | 3.6K | 32 | 12 |
| Text or quote | 50 | 2.5K | 8 | 2 |
| Text or quote since Dec 15 | 21 | 1.6K | 0 | 0 |

X is hit-driven: the top 10 posts are 44% of all views. Chase hits, never fill slots. No minimum per day. Max 6 a day counting the 3 videos.

**What we post besides video:** at most one PC hardware image post a day (a second only for a big same-day break). Every one needs Zack's tap.

**FOUR CHECKS, all yes or it doesn't go out:**
1. YOUR PC. Hardware, drivers, Windows, Steam or Discord that a normal PC gamer has at home right now. GPU and RAM image posts passed 10K 16 of 33 times; the same topics as text 2 of 10.
2. RECEIPT. A quote, number, forum post, filing or GitHub page on the image with the key words highlighted.
3. DO OR SIDE. Something to check, fix or get free, or a clear side to cheer. Check-your-PC images passed 10K 6 of 11 times; famous-quote images 4 of 7.
4. NO-JOKE TEST. Cut the last line. If it isn't worth sharing without it, kill it.

**Copy these:** Nvidia driver writing to your SSD (137K, 1,580 bookmarks), AMD driver same bug (69K), RAM makers "hawks flying in formation" (140K), Lisa Su "data center first" (111K), Altman on RAM (106K), INT8 DLSS mod for RTX 20/30 (85K), Memory Integrity (56K), Gabe "gates of Hell" (578K).

**Build:** two 1080x1080 images. Image 1 = logo, product or the receipt itself, no headline. Image 2 = the square card: hero, highlighted receipt, headline, Zack's take row. Text = what happened, the detail that matters, what to do about it, then one short plain line. Normal capitalization. Under 280 characters, or longer with a short bullet list when there are real steps or numbers (posts of 290+ characters had the best median, 8.7K, n=29). No link, hashtag or em dash in the main post. Tools and mods still get the FIND-IT REPLY.

**Don't post:**
- Jokes quoting news accounts (Dexerto, IGN, Polymarket and the like): 20 posts, 1.8K median; the 15 since Dec 6 never passed 5K.
- GTA 6 as text or image: 3.7K median vs 25K as video. GTA stays video.
- Console news: 12 posts, none over 5K.
- Lowercase auto-written takes: 7 posts, none over 5K.
- Batches of mirrored FB cards: ten on Dec 3, 1.9K median.
- Basic tips his followers already know.
- Invented opinions, memories or facts about Zack. His own posts (Outdoor Boys 201K, own your local PC 69K) work because they're his. Clean up what he sends; never make one up.

**Unproven, worth a test when a real one shows up:** the one-image real-life dilemma with "What would you do?" (Hogwarts 5090, 505K, n=1).

**Caveat:** reach fell on everything after Dec 15, video included (median 9.1K to 4.5K), so format isn't the whole story. T14 runs to Jan 9: keep if a third or more of the new image posts pass 10K, n of 8 or more.


**Read first (Dec 6, 2026):** zackshutt/voyager `library/INPUTS.md` section 4 (X): the writing pack and `library/comments/latest.md` X rows (which of Zack's takes drew replies and what the replies argued). Run `python3 library/search.py <topic> --comments` before writing a take.

This playbook is based on Zack's last 32 X posts, about 230 recent posts from Pirat_Nation, Dexerto, videocardz, Wario64, NikTek and unusual_whales, media sizes for 100 image posts, and current web reporting on X's ranking. Voyager's two models ran it through 5 rounds: both derived rules, critiqued each other, drafted captions, judged the drafts, and picked formats.

Zack's numbers come from public metrics as of Dec 3. Competitor numbers cover Nov 30 to Dec 3. The samples are small, so treat these rules as strong defaults rather than laws, and re-check them monthly with `gate.py calib` and the judge stats.

## The default post (use this unless a rule below says otherwise)

- **Two images, both 1:1 (1080x1080).**
  - Image 1 is the clean subject with no text: a face, the product, the scene, or a tight receipt.
  - **Image 1 must never repeat the card's photo** (Zack caught this Dec 2). Order of preference: (a) the receipt (patent figure, the app running, the FPS overlay naming the right GPU, the sticker), (b) the brand or game logo on its color (Twitch, Intel, GTA VI, Blizzard), (c) a second distinct visual (key art, the product from another angle). This is what Dexerto and Pirat do: Voyager broke down 12 of their top 2-image posts (Dec 3) and every pair was two different visuals, usually face or scene plus the brand logo (Clancy + Twitch logo, Gabe + Steam logo, GTA VI logo + characters, wide Shrek frame + zoomed proof). Check that a receipt really matches the facts before using it (a 'GTX 1060' FPS shot that says 1650 is out). Get receipts with tools/assetreq.py (always pass `--url <story link>`); logos with tools/imgsource.py logo.
  - Image 2 is the square headline card with Zack's take.
  - **Safe margin on image 2:** keep all card text and the take row inside the middle 945px of the width (about 68px clear on each side). In a 2-image post X crops each image to about 7:8, which cuts the sides. Build the card at 945x945 and center it on a 1080x1080 canvas over a blurred fill, or lay it out with 68px side padding. Single-image posts show the full square and don't need it.
- **The caption is 250 to 280 characters in 3 to 5 short blocks** separated by blank lines:
  - Line 1 is the hook, with the famous name in the first three words.
  - The middle is 1 or 2 fact lines.
  - Zack's take is the last line.
- **No link, no hashtags, no emoji.** Normal capitalization, no em dashes.
- **Post at the same time as the FB card.** Never post within 45 minutes of an X video.

## The rules, with the evidence

1. **Use two 1:1 images.**
   - Dexerto posts 2 images in 28 of 32 posts, both 1:1, for a median of 3,934 likes.
   - Pirat_Nation's 2x 1:1 posts have a median of 1,516 likes. When the first image is 4:5 or 3:4 instead, the median drops to 719 to 879.
   - Across both accounts, posts whose first image is 1:1 have a median of 2,502 likes (n=41), against 825 when the first image is 4:5 (n=10).
   - On X, a 2-image post shows each image cropped to about 7:8, so a 1:1 image loses almost nothing, while 4:5 and 2:3 images lose the top and bottom.
   - Zack's own 2:3 pairs have a median of 159 likes, against 164 for his 1:1 pairs. That gap is too small to matter on its own, but it points the same way.
2. **Image 1 is the scroll-stopper and carries no words.** Image 2 is the card.
   - Both models agreed: the visual has to come before the text.
   - Pirat_Nation and Dexerto lead with the raw photo or screenshot. This is from what we usually see on those accounts; this pull didn't check image contents, only sizes.
   - Keep the take card second as Zack's signature. It is what sets his posts apart from the aggregators.
3. **Hook = name + what they did + the stake, in the first line.**
   - Top hooks: "Discord's new Auto Clips listens for laughing in voice chat and saves the clip on its own." got 1,073 likes and 651 bookmarks. "A modder posted GTA 6 multiplayer running on an unofficial PC port." got 810. "A Hisense TV owner decrypted his own set's traffic." got 390.
   - Bottom hooks are soft openers and neutral trivia: "A survey of 1,500 Steam users..." got 39, "Denny's posted a tribute..." got 32, the Kutaragi quote got 55, and Lenovo preinstalling ChatGPT got 54.
   - Both models put this down as the biggest lever after topic.
   - The first line should be 80 to 110 characters. The medians are Pirat 106, Dexerto 94 and Zack 90.
4. **Topic beats format.** Anti-consumer moves, privacy, free tools, hardware bugs, GTA 6 and platform drama win.
   - Zack's 2-image cards ranged from 263 likes (Fortnite on Linux) and 259 (Steam handing data to Denuvo) down to about 50 (Lenovo, Gigabyte RGB, Kutaragi). The format was identical; only the topic differed.
   - The FB gate's tribal and anti-consumer rules apply to X as-is.
5. **Stay under 280 characters. Do not use the long 400 to 700 character "Pirat" format.**
   - Pirat's median is actually 277 characters and Dexerto's is 194. Zack's top 10 posts are all 264 to 280.
   - Anything over 280 hides behind "Show more", which cuts what people see in the feed.
   - The long format from the Nov 18 rule is retired. It was based on one 599-character outlier.
6. **Use 3 to 5 blocks with blank lines between them.**
   - Seven blocks is fine for a big story. GTA 6 multiplayer had 7 lines and got 810 likes.
   - Dexerto's median is 3 lines and Pirat's is 5.
   - Nemotron overruled qwen's "exactly 3 to 5" with that 7-line, 810-like post.
7. **Zack's take goes last, in his own words.** It should never be the opener.
   - Top posts end on the punch, for example "You don't need Nitro to end up in one."
   - The same take sits on card 2, so the caption and the card agree.
8. **No link in the post. Optional: a source link as Zack's own first reply.**
   - Every account that links had low numbers: videocardz links 100% of posts for a median of 119 likes, and Wario64 links 98% for 89.
   - Every account that doesn't link had high numbers: Pirat at 0% links has a median of 923, and Dexerto at 3% has 4,532.
   - Zack's one post with a link got 322 likes, which is n=1.
   - In July 2026 Musk said X no longer throttles link posts ([adtechradar](https://adtechradar.com/2026/07/28/x-throttling-posts-with-links/), [kompozy](https://kompozy.io/news/x-algorithm-link-penalty-posting-signals), [ppc.land](https://ppc.land/x-drops-year-old-link-penalty-musk-tells-zuckerberg-on-platform/)). Even so, a link pulls people off X before they like or reply, and the accounts that win don't use links.
   - Use the go.zackshutt.com link in a self-reply only when we want the clicks.
9. **No emoji or hashtags on news posts.**
   - None of Zack's top news posts use emoji. His only emoji post was a holiday greeting.
   - The FB card's reaction emoji stays on the image, not in the X text.
10. **Video beats cards. When a story has a clip, post the clip.**
    - Zack's 9:16 videos have a median of 214 likes, his top 3 posts are all videos (1,073, 810 and 575), and his best card got 263.
    - On the same GTA 6 online story, the video got 810 likes and the 2-image card got 120.
    - Cards are for stories with no clip, or for stories coming between videos.
11. **The signals to aim for are replies, bookmarks, reposts, and time spent reading.**
    - X's ranking weights replies and reposts well above likes, and rewards dwell time ([Buffer](https://buffer.com/resources/twitter-timeline-algorithm/), [SocialPilot](https://socialpilot.co/blog/twitter-algorithm), [Sprout](https://sproutsocial.com/insights/twitter-algorithm/)).
    - Bookmarks follow from PSA and free-tool posts: Discord got 651, optimizerDuck 537, Steam/Denuvo 71.
    - Premium accounts get a ranking boost ([Buffer, 18M posts](https://buffer.com/resources/x-premium-review/)). Keep Premium on.
    - A take people can argue with gets replies.

## When to use something else

- **One image** (1:1, or up to 4:5 for a single photo):
  - Use it when the subject image is so strong that splitting it would weaken it, or when the photo is too soft to show at full size. In that second case, post the card alone.
  - Pirat's single images do fine: a median of 1,175 to 1,547 likes, n=3.
- **Four images:** only for galleries such as leaks or before/after sets. They show as small 2x2 squares. It's rare.
- **Text only:** only for a breaking-news one-liner when no image exists yet, in the unusual_whales style ("BREAKING: ..."). Add the card in a reply once it's built.
- **Native video:** whenever a clip exists. A 9:16 video is Zack's best format. 16:9 works for gameplay; one Dexerto 16:9 clip got 74K likes.

## Timing

- **Post on X at the same time as the FB slot.** X decays fast, and Facebook is forgiving on timing.
- **Breaking stories go to X within about an hour.** If that window has passed, post on Facebook only.
- **Never post within 45 minutes of an X video.**

## How the models did

| Round | What it did | Result |
|---|---|---|
| A | Each model derived rules from the data | Nemotron won: accurate numbers. qwen misread one data row. |
| B | Each critiqued the other's rules | Nemotron won: caught qwen's rigid "exactly 3 to 5 lines" and "never 1 image". qwen's one good catch was "video beats cards". |
| C/D | Each drafted captions, then judged both sets | Split: each judge picked its own drafts. Nemotron's opened with an opinion and invented facts; qwen's were factual but dry. The rules above take Nemotron's stakes and qwen's name-first facts. |
| E | Formats and sizes | Both models: two 1:1 images by default, and switch Shrek to a single image. |

## Tomorrow's 10 (Dec 3)

**Format:**
- **Cards 1 to 9:** keep the built pair as it is, 01..09 `-x1.jpg` then `-x2.png`, both 1080x1080. No rebuild is needed.
- **Card 10, Shrek:** a single image, posting only the card (`10_shrek5-ai-x2.png`). Both models said single image but picked the frame. I'm overruling that and choosing the card instead, because the frame is soft and showing it full-width makes that worse.

**Builder tips to apply if there's time:**
- 08: add the 6 to 10 FPS receipt.
- 07: give the printer more contrast.
- 09: make the map inset bigger.

**Captions** (all 250 to 280 characters or under, no link, take last):

**01 Twitch** (228)
Twitch CEO Dan Clancy is stepping down after almost four years running the platform.

Amazon hasn't named a replacement yet, and Clancy stays on until it does.

He's been CEO since March 2023.

Whoever's next, fix the ads first.

**02 Blizzard** (261)
Blizzard just gave StarCraft, Diablo and Warcraft classics their own dedicated team.

Holly Longdale, the exec credited with pulling WoW out of its rough years, is leaving WoW to lead it.

Heroes of the Storm is in too.

Keep the battle pass guys away from it.

**03 MindsEye** (259)
MindsEye's studio is suing a YouTuber for about $200 million, he says.

CyberBoi says Build A Rocket Boy claims he was paid to sabotage the game. He denies it.

The court listing shows no damages figure, and nothing has been proven.

MindsEye reviewed itself.

**04 Nova Lake** (256)
Intel's next flagship reportedly packs 52 cores and 288MB of cache.

The leaked Core Ultra 9 4990X runs at 175W and is aimed straight at AMD's X3D chips.

It needs a new LGA 1954 socket. Intel hasn't confirmed any of it.

New socket again? Of course it is.

**05 Mac apps** (242)
Apple's Mac apps now run right on Windows, for free.

A new GitHub project called WSM runs macOS quietly in the background and gives each Mac app its own window on your taskbar.

Not every app works yet.

Apple's lawyers are already typing...

**06 Sony** (268)
Sony filed a patent for a system that spots you about to rage quit and quietly makes the game easier.

It can weaken the enemy and cut your damage taken, then put the difficulty back.

It's an application, not granted, not on PS5.

Let me throw my controller in peace.

**07 Xerox** (255)
Xerox is swapping support stickers on some UK printers after the QR codes started pointing to an adult website.

The domain on the sticker expired and now hosts adult content.

Xerox says its systems weren't compromised.

IT is never living this one down.

**08 GTA 6 on a 1060** (258)
GTA 6 just booted on a 10 year old GTX 1060.

Modders got it running through a fork of the unofficial PC port, at 6 to 10 FPS with shadows and reflections ripped out.

Take-Two is still sending takedowns on these ports.

A 1060 has no business running GTA 6.

**09 Half-Life 3** (255)
Half-Life 3 maps Valve scrapped around 2011 have allegedly leaked.

They came from a Valve cut-content Discord and were reportedly rebuilt in Alyx's tools.

Valve hasn't confirmed them, and some players call them fake.

Valve, just count to three already.

**10 Shrek 5** (238)
Shrek 5 fans say Dragon's hand turns into a foot in the new teaser, and they're blaming AI.

Animators say it's classic squash and stretch, the same trick as Elsa's braid.

DreamWorks hasn't responded.

Shrek 2 looked better 22 years ago.

## Volume and topic (Dec 4 review)
Don't mirror every FB card to X. The Dec 3 batch (10 news cards, 2-image format) did a median 1.5K impressions vs 9.7K for the week before. Post 3-4 X image posts a day max: the strongest hardware/PC story plus PSA, tool or "here's how to fix it" posts, which earn the bookmarks X rewards. Skip X for non-PC one-offs (Xerox, Shrek, Twitch exec news).
- RETIRED Dec 26 2026, see X RULES v2 at the top. Was: TEXT TAKES ARE THE DEFAULT (Zack OK'd Dec 15 2026, dropping the image exception; 28d images 3.3K median n=28 vs text takes ~7K n=5, and the best non-video post of Dec 13 was a text take): the 3 non-video X posts a day are Zack-voice text takes or QRTs (one flat claim plus his reaction, lowercase, no image). No image posts on X, PSA/tool and exec-quote receipts included: write the PSA as a text take. FB-to-X promotions also go out as a text take. Never a GTA image or a news-card mirror. The two-image format sections above are kept for history and for when Zack asks for an image post himself.
- FIND-IT REPLY (Zack Dec 20 2026 10:34am, msg cmsg_01JhYixg2uPGv5xjQo7JUW7MXaVQD5htn1q2CWkDRagULK: "how do people find it if we dont mention it in at least follow up reply"): any X text take about a tool, fix, mod, download, extension, setting or app people can go get gets a self-reply right after it (TWITTER_CREATION_OF_A_POST with reply_in_reply_to_tweet_id = the take id) that names the thing and links it: the primary page first (GitHub repo, official download or support page), else the go.zackshutt.com link. Lowercase, one or two lines, no hashtag or emoji, add one honest caveat if the source has one (workaround, beta, Windows only). The main take still has no link. Log it as its own pending-log line (platform x, posted_by "findit", reply_to <id>); it does not count toward the X 6/day cap (replies never do). Why: the Dec 20 Nvidia 210 MHz text take named a free tool but never said what it was called or where to get it.

## Crowd side + cadence (Dec 4, 2026 night)
- Every take sides with the most popular public sentiment in the top replies/comments (Zack's rule). Lift the angle, never 5+ words in a row from another account.
- Cadence: the 9:17pm night batch marks its 3-4 best X fits "FB + X"; Zack's number reply posts both at the same slot. The breaking scan may add one more when it auto-posts. Takes desk text posts/QRTs are on top of that.

## Video schedule (standing, Zack Dec 7 2026: "build those into posting plans")
Pulled from perf/posts.jsonl, Nov 23-Dec 6 weekdays (Tue Dec 1: 7:17, 11:13, 3:45; Wed Dec 2: 7:17, 11:22, 3:42). Same video goes to FB and X within ~2 min.
- 3 videos a day, Phoenix: **7:17am**, **midday ~10:42am** (drifts 10:40-12:40; plan for 10:42 and leave 11:00-12:45 light), **3:42pm**. Some days add a 7:30pm or 10pm one.
- FB: no card within 45 min of a video. So 6:32-8:02am, 9:57-11:27am and 2:57-4:27pm are blocked for cards. Current slots 6:25, 8:05, 9:55 already fit.
- X: no post within 45 min of a video, AND the 3 X videos count toward the X cap of 6/day. That leaves 3 non-video X posts a day (image posts + takes + QRTs + promotions combined).
- If videos aren't scheduled through the page API, assume these times anyway.
