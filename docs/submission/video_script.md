# Video script (2:52, AI voice-over)

The screen part is recorded by `scripts/record_video.mjs` from `/?demo=1` (a recorded real run, played back).
Each scene below is one clip in `docs/submission/video/` (`scene-01-hero.mp4` … `scene-10-closing.mp4`; scene 03 is About you and scene 04 is When + Getting there, in the order of the form),
and `full-silent.mp4` is all of them in one take with exactly these timings.
The voice-over text with the same markers is in `docs/submission/video/voiceover.txt`.

Voice: calm, warm, not salesy. About 140 words per minute. Short sentences.

| # | Time | Screen | Voice-over |
|---|------|--------|------------|
| 1 | 0:00–0:09 | Hero: "Does your outfit fit the place you are going *tonight?*" The cursor moves slowly across. | "A black hoodie, black jeans, white sneakers. Is that right for tonight? It depends on where you are going." |
| 2 | 0:09–0:24 | The form. Type "Trond", pick **Trondheim**. Type "Work", pick **Work-Work** with its street. | "dressme is a stylist agent that any fashion, wardrobe or try-on app can plug in. It starts with the place. I pick the city, then the venue: Work-Work, in Trondheim." |
| 3 | 0:24–0:32 | **About you**: tap **Menswear** and an age range. | "A few words about me. This stays in my browser, and it only tunes the advice." |
| 4 | 0:32–0:46 | **When**: from 23:00 until 03:00 **Getting there**: from Bakklandet, **Walk**. | "I'm out from eleven until three. I walk there from Bakklandet. So the walk home matters too, in the cold, at three in the morning." |
| 5 | 0:46–1:02 | Tap three pieces in the sample wardrobe: black graphic hoodie, black jeans, white canvas sneakers (checkmarks). They appear under **Tonight's outfit**. Scroll to **Check my outfit**. | "Now my outfit. I tap three pieces in my wardrobe. Each piece has a photo and real details: material, sleeves, length, fit. I can also add photos, or just describe it." |
| 6 | 1:02–1:24 | Click **Check my outfit**. Research steps appear one by one with their times: venue found, crowd "casual retro arcade, relaxed", coldest moment −11°C feels-like, 11 minutes outside walking home, 15 options in the wardrobe. | "Now the agent does real research. It finds the venue. It looks at photos of guests and reads reviews, to see how people really dress there. It checks the weather for every hour I'm out. Then it compares my outfit with the crowd." |
| 7 | 1:24–2:00 | The result: **72**, "Great casual vibe — just add a warm coat and sturdy boots for the freezing walk", "2 looks for tonight". **Look 1 · Best fit** (74): **The one change** cream puffer jacket, keep the hoodie and jeans, black leather boots; one reason under each piece; **Also works** with small % (72%, 60%). Open **Other combinations**: three more at 70. Then **Look 2** (74), "Cozy knit look". | "Seventy-two. The vibe is right, but the walk is cold. Then two looks for tonight, each with a fit score. Look one keeps the hoodie and jeans. The one change: a warm puffer jacket, plus boots for the icy street. Every piece says why. Also works: two other coats, with their scores. Other combinations show more ways to wear it, never below sixty. Look two is a cozy knit look." |
| 8 | 2:00–2:14 | **Tonight's weather**, hour by hour, −11° all night, the coldest hour marked. The trip line: "≈ 11 min outside walking home at 03:00, feels like −11°C → bring the coat." Click **Why?**: "Based on 4 photos of guests at Work-Work and tonight's forecast", and the reasons. | "The weather, hour by hour. Eleven minutes walking home at three, feeling like minus eleven. So: bring the coat. And Why? shows the reasons, in plain words." |
| 9 | 2:14–2:42 | **Compare with another place**: type "Thess", pick **Thessaloniki**, type "VOG", pick **VOG CLUB Thessaloniki**. Compare: the steps run again. "Which place fits your outfit better? Your outfit fits Work-Work better. For VOG CLUB, swap your black graphic hoodie for your black V-neck sweater." Side by side: **72** (Better fit) and **40**. | "What if I go somewhere else? I compare with VOG CLUB in Thessaloniki. Same outfit, one more check. Seventy-two against forty. At VOG CLUB the crowd dresses up, so the one change there is a black V-neck sweater instead of the hoodie." |
| 10 | 2:42–2:52 | Back to the top: the hero. | "dressme. A stylist agent any fashion app can plug in. Does it fit tonight?" |

Notes
- Numbers in the voice-over (72, 74, 40, −11°C, 11 minutes) come from the real runs recorded on Sun 13 Dec 2026, 09:05–09:40 Oslo (`work-work-walk` and, for the compare, `vog-club-men-picked`: the same three pieces), shown on screen. If a replay is re-recorded, check them against the screen before recording the voice.
- This run has no close tie between two pieces, so no "why this one" line shows; the VOG CLUB womenswear recording has one ("Long sleeves: …").
- In `?demo=1` a small "Demo" badge says it is a recorded run, which is honest. The tapped pieces and the About you choices are the ones of the recorded run.
- The page footer shows the credits (venue info, weather, sample photos) once on screen at the end of scene 9 and in scene 10.
- To record again: start the app, then `PLAYWRIGHT_PATH=<playwright folder> node scripts/record_video.mjs http://localhost:8000 work-work-walk`. Needs ffmpeg for MP4 (otherwise one WebM).
- Cover image: `docs/submission/cover.png` (1600×900).
