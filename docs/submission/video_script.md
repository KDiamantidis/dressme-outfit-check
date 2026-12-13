# Video script (2:52, AI voice-over)

The screen part is recorded by `scripts/record_video.mjs` from `/?demo=1` (a recorded real run, played back).
Each scene below is one clip in `docs/submission/video/` (`scene-01-hero.mp4` … `scene-10-closing.mp4`),
and `full-silent.mp4` is all of them in one take with exactly these timings.
The voice-over text with the same markers is in `docs/submission/video/voiceover.txt`.

Voice: calm, warm, not salesy. About 140 words per minute. Short sentences.

| # | Time | Screen | Voice-over |
|---|------|--------|------------|
| 1 | 0:00–0:09 | Hero: "Does your outfit fit the place you are going *tonight?*" The cursor moves slowly across. | "Black jeans, a hoodie, white sneakers. Is that right for tonight? It depends on where you are going." |
| 2 | 0:09–0:24 | The form. Type "Trond", pick **Trondheim**. Type "Work", pick **Work-Work** with its street. | "Most outfit apps give you one score, the same everywhere. dressme starts with the place. I pick the city, then the exact venue. Here: Work-Work, an arcade bar in Trondheim." |
| 3 | 0:24–0:38 | **When**: from 23:00 until 03:00, "Ends at 03:00 the next day." **Getting there**: from Bakklandet, **Walk**. | "I'm out from eleven until three. I walk there from Bakklandet. So the walk home matters too, in the cold, at three in the morning." |
| 4 | 0:38–0:46 | **About you**: tap **Menswear** and an age range. | "A few words about me. This stays in my browser, and it only tunes the advice." |
| 5 | 0:46–1:02 | Tap three pieces in the sample wardrobe: black graphic hoodie, black jeans, white sneakers. They appear under **Tonight's outfit**. Scroll to **Check my outfit**. | "Now my outfit. I tap pieces in my wardrobe. Each piece has a photo and real details: material, sleeves, length, fit. I can also add photos or just describe it." |
| 6 | 1:02–1:24 | Click **Check my outfit**. Research steps appear one by one with their times. | "Now the agent does real research. It finds the venue. It looks at photos of guests and reads reviews, to see how people really dress there. It checks the weather for every hour I'm out. Then it compares my outfit with the crowd." |
| 7 | 1:24–2:00 | The result: the fit score and the verdict. **Look 1 · Best fit** with its % badge, **The one change** with its "why this one" line, **Also works** with two small % badges. Open **Other combinations**: three more with %. Then Look 2 and Look 3. | "Here is my score, and one clear sentence. Then three looks for tonight, each with a fit score. Look one keeps what fits and changes one piece. It says why this piece, and not a similar one. Also works: two more pieces, with their scores. Other combinations show more ways to wear it, never below sixty percent. Looks two and three are other good ways to dress for this place." |
| 8 | 2:00–2:14 | **Tonight's weather**, hour by hour, the coldest hour marked. The trip line: "≈ 11 min outside walking home at 03:00, feels like −12°C → bring the coat." Click **Why?**: the reasons. | "The weather, hour by hour. The walk home at three feels like minus twelve, so: bring the coat. And Why? shows the reasons, in plain words." |
| 9 | 2:14–2:42 | **Compare with another place**: type "Thess", pick **Thessaloniki**, type "VOG", pick **VOG CLUB**. Compare. "Which place fits your outfit better?" Both places side by side. | "What if I go somewhere else? I compare with VOG CLUB in Thessaloniki. Same outfit, one more check. Work-Work fits much better. At VOG CLUB the crowd dresses up, so the one change there is a dark shirt instead of the hoodie." |
| 10 | 2:42–2:52 | Back to the top: the hero. | "dressme. Not 'rate my outfit'. Does it fit the place you are going tonight?" |

Notes
- Numbers in the voice-over (scores, −12°C, 11 minutes) come from the recorded real run shown on screen. If a replay is re-recorded, check them against the screen before recording the voice.
- In `?demo=1` a small "Demo" badge says it is a recorded run, which is honest. The tapped pieces and the About you choices are the ones of the recorded run.
- The page footer shows the credits (venue info, weather, sample photos) once on screen at the end of scene 9 and in scene 10.
- To record again: start the app, then `PLAYWRIGHT_PATH=<playwright folder> node scripts/record_video.mjs http://localhost:8000 work-work-walk`. Needs ffmpeg for MP4 (otherwise one WebM).
- Cover image: `docs/submission/cover.png` (1600×900).
