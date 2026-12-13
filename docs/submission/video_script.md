# Video script (2:10, AI voice-over)

The screen part is recorded by `scripts/record_video.mjs` from `/?demo=1&blank=1` (a recorded real run, played back,
starting from an empty form) in one take: `docs/submission/video/full-silent.mp4`. The final video with the voice is
`docs/submission/video/dressme-final.mp4`. The voice-over text is in `docs/submission/video/voiceover.txt`.

**Voice first.** Each scene lasts exactly its voice block + 0.4 s (0.2 s before and after the words), so there is
no dead air; the moves in each scene are timed to the words. Pauses longer than 0.6 s inside a block are shortened
to 0.5 s (`scripts/tighten_voice.py`). Scene 03 is About you (voice file 04) and scene 04 is When + Getting there
(voice file 03), in the order of the form.

Voice: calm, warm, not salesy. About 140 words per minute. Short sentences.

| # | Time | Screen | Voice-over |
|---|------|--------|------------|
| 1 | 0:00.0–0:07.4 | Hero: "Does your outfit fit the place you are going *tonight?*" The page glides down to the empty form. | "A black hoodie, black jeans, white sneakers. Is that right for tonight? It depends on where you are going." |
| 2 | 0:07.4–0:19.9 | The empty form. The cursor runs down the wardrobe ("any … wardrobe app"), then types "Tron" letter by letter and picks **Trondheim** ("I pick the city"), types "Work" and picks **Work-Work** with its street ("Work-Work"). | "dressme is a stylist agent that any fashion, wardrobe or try-on app can plug in. It starts with the place. I pick the city, then the venue: Work-Work, in Trondheim." |
| 3 | 0:19.9–0:25.7 | **About you**: tap **Menswear** and an age range. | "A few words about me. This stays in my browser, and it only tunes the advice." |
| 4 | 0:25.7–0:35.7 | **When**: the hours step to 23:00 and 03:00. **Getting there**: type "Bakk", pick **Bakklandet**, tap **Walk**; back up, the cursor rests on 03. | "I'm out from eleven until three. I walk there from Bakklandet. So the walk home matters too, in the cold, at three in the morning." |
| 5 | 0:35.7–0:49.7 | Tap three pieces in the sample wardrobe: black graphic hoodie, black jeans, white canvas sneakers (checkmarks). The cursor rests on a piece's photo and label. They appear under **Tonight's outfit**. Then **Add photos**, **Describe it**, and **Check my outfit**. | "Now my outfit. I tap three pieces in my wardrobe. Each piece has a photo and real details: material, sleeves, length, fit. I can also add photos, or just describe it." |
| 6 | 0:49.7–1:05.4 | Click **Check my outfit**. Research steps appear one by one with their times: venue found, crowd "casual retro arcade, relaxed", coldest moment −11°C feels-like, 11 minutes outside walking home, 15 options in the wardrobe. | "Now the agent does real research. It finds the venue. It looks at photos of guests and reads reviews, to see how people really dress there. It checks the weather for every hour I'm out. Then it compares my outfit with the crowd." |
| 7 | 1:05.4–1:34.0 | The result: **72**, "Great casual vibe — just add a warm coat and sturdy boots for the freezing walk", "2 looks for tonight". **Look 1 · Best fit** (74): **The one change** cream puffer jacket, keep the hoodie and jeans, black leather boots; one reason under each piece; **Also works** with small % (72%, 60%). Open **Other combinations**: three more at 70. Then **Look 2** (74), "Cozy knit look". | "Seventy-two. The vibe is right, but the walk is cold. Then two looks for tonight, each with a fit score. Look one keeps the hoodie and jeans. The one change: a warm puffer jacket, plus boots for the icy street. Every piece says why. Also works: two other coats, with their scores. Other combinations show more ways to wear it, never below sixty. Look two is a cozy knit look." |
| 8 | 1:34.0–1:47.3 | **Tonight's weather**, hour by hour, −11° all night, the coldest hour marked. The trip line: "≈ 11 min outside walking home at 03:00, feels like −11°C → bring the coat." Click **Why?**: "Based on 4 photos of guests at Work-Work and tonight's forecast", and the reasons. | "The weather, hour by hour. Eleven minutes walking home at three, feeling like minus eleven. So: bring the coat. And Why? shows the reasons, in plain words." |
| 9 | 1:47.3–2:03.6 | **Compare with another place**: type "Thes", pick **Thessaloniki**, type "VO": **VOG CLUB Thessaloniki** shows as it is said; pick it. Compare: the steps run again. "Which place fits your outfit better? Your outfit fits Work-Work better. For VOG CLUB, swap your black graphic hoodie for your black V-neck sweater." Side by side: **72** (Better fit) and **40**. | "What if I go somewhere else? I compare with VOG CLUB in Thessaloniki. Same outfit, one more check. Seventy-two against forty. At VOG CLUB the crowd dresses up, so the one change there is a black V-neck sweater instead of the hoodie." |
| 10 | 2:03.6–2:09.7 | Back to the top: the hero. | "dressme. A stylist agent any fashion app can plug in. Does it fit tonight?" |

Notes
- Numbers in the voice-over (72, 74, 40, −11°C, 11 minutes) come from the real runs recorded on Sun 13 Dec 2026, 09:05–09:40 Oslo (`work-work-walk` and, for the compare, `vog-club-men-picked`: the same three pieces), shown on screen. If a replay is re-recorded, check them against the screen before recording the voice.
- This run has no close tie between two pieces, so no "why this one" line shows; the VOG CLUB womenswear recording has one ("Long sleeves: …").
- In `?demo=1` a small "Demo" badge says it is a recorded run, which is honest. The tapped pieces and the About you choices are the ones of the recorded run.
- The page footer shows the credits (venue info, weather, sample photos) once on screen at the end of scene 9 and in scene 10.
- Demo replay for the video: `&blank=1` starts with an empty form (and leaves Getting there open), the city, venue and starting-point suggestions come from the recorded runs (no Google calls), and `&speed=` plays a replay slower or faster (0.1–4; the recorder uses 0.13 for the research, so the steps come in while they are named, and 4 for the compare, so 72 vs 40 is on screen at "Seventy-two against forty").
- To make it again: `python scripts/tighten_voice.py`; start the app; `PLAYWRIGHT_PATH=<playwright folder> node scripts/record_video.mjs http://localhost:8000`; `python scripts/mix_voice.py` (voice at −16 LUFS); `python scripts/check_video.py` (fails on any frozen or silent stretch over 1.5 s, lists gaps over 0.6 s, writes one frame per scene). Needs ffmpeg.
- On screen the wardrobe cards show each piece's photo, name, formality and warmth; the material, sleeves, length and fit named in scene 5 are in the wardrobe data the agent reads, not printed on the card.
- Cover image: `docs/submission/cover.png` (1600×900).
