# Video script (target 2:45, AI voice)

Recording plan: screen capture at 1280×800 of the live app (or `?demo=1` for a perfect, repeatable run).
Voice: calm, warm, not salesy. Speak about 140 words per minute. Times are a guide.

| # | Time | Screen | Voice-over |
|---|------|--------|------------|
| 1 | 0:00–0:10 | Hero: "Does your outfit fit the place you are going *tonight?*" and the two short lines under it. | "Black jeans, white sneakers, grey hoodie. Is that right for tonight? It depends completely on *where* you are going." |
| 2 | 0:10–0:25 | Scroll to the form. Type "Trond" in **City**: the list shows Trondheim with its region and country. Pick it; **Venue** opens. Type "Work": Work-Work with its street. | "Outfit apps give you one score, the same everywhere. But an arcade bar in Trondheim and a club in Thessaloniki are different worlds. I pick the city, then the exact place, so the agent studies the right one." |
| 3 | 0:25–0:45 | Right side: click **My wardrobe**, then **Take a photo** (or **Upload photos**). A card appears: photo, name, type. Show renaming it. | "First, my clothes. I take a photo of each piece, or upload a few. The agent reads each one once, so I can fix the name or the type. They stay in my browser, not on a server." |
| 4 | 0:45–0:55 | Open `/?demo=1`: the form is already filled from the recording (Trondheim, Work-Work, 23:00–03:00, **Getting there**: Bakklandet, Walk). Click **Check my outfit**. | "Work-Work in Trondheim, at night in December. I'm walking there from Bakklandet." |
| 5 | 0:55–1:15 | Research steps appear one by one with timings. | "You see the research happen. It finds the venue on Google Maps and looks at its photos, only the ones with guests. It reads the reviews. It gets the weather for every hour I'm out, and reads my outfit. That takes about five to thirty seconds, depending on how busy the AI is." |
| 6 | 1:15–1:35 | Result: score, verdict, the one change (coat) with its photo, the hourly weather strip with the coldest hour, the line "≈ 11 min outside walking home at 03:00, feels like −12°C → bring the coat", then **Bring tonight**. | "Seventy-four out of a hundred. The style fits this crowd. The one change is about the walk: eleven minutes outside going home at three, feeling like minus twelve, so it picks a warm coat from the wardrobe. In a taxi door to door, it would say: skip the coat." |
| 7 | 1:35–1:45 | Under the result, click **Compare with another place**. In the form, type "Th" → pick **Thessaloniki**, type "VOG" → pick **VOG CLUB Thessaloniki**. Click **Compare**. | "What if I go somewhere else instead? I compare with one more place: VOG CLUB in Thessaloniki. Same outfit, one more check." |
| 8 | 1:45–2:05 | The research steps run again, then **Which place fits your outfit better?** with the line "Your outfit fits Work-Work better. For VOG CLUB, swap your grey hoodie for your dark striped button-up shirt." Both side by side: 74 (Better fit) and 40, each with its one change and photo. | "Which place fits my outfit better? Work-Work, clearly. VOG CLUB scores forty: this crowd dresses up, dark tones, blazers, fitted trousers. For VOG CLUB, the one change is to swap the hoodie for the dark striped shirt." |
| 9 | 2:05–2:15 | Scroll back up to the line **"Based on … photos of guests at Work-Work and tonight's forecast."** Click **Why?** | "One line says what this is based on. Why? opens the reasons, in plain words. With few guests in the photos, it says so." |
| 10 | 2:15–2:30 | Click **Save as image** (show the card), then the follow-up chip **"What if I wear the black leather boots instead?"** | "I can save the result as a card to share. And I can ask: what if I wear the black leather boots instead? It answers right away, without new research." |
| 11 | 2:30–2:45 | Click **How it works** in the header: the four steps and the numbers of the last check. Then back to the hero. | "Under the hood: Gemini for vision and reasoning, research in code, a strict answer schema and guardrails, Google Places and Open-Meteo. dressme. Not 'rate my outfit'. Does it fit the place you are going tonight?" |

Notes
- Timing: the five recorded real checks took 5, 28, 33, 65 and 77 seconds (12 Dec 2026). Demo replay shortens long model waits, so its clock is not the real time.
- Numbers in the voice-over come from the recorded real runs (`data/replays/`, 12 Dec 2026), so the voice matches the screen.
- The page footer shows the required credits in one line ("Venue info: Google Maps · Weather: Open-Meteo · Sample photos: Pixabay"); let it be on screen once.
- Scene 3 needs the live app (each photo is one fast AI call, max 10 a day per visitor). Do it before switching to `?demo=1`, or record it on its own.
- Scenes 4–10 use `?demo=1` (the only way to the recorded runs; the main page has no demo buttons). A small "Demo" badge next to the score, and under the comparison, says it is a recorded run, which is honest.
- Scene 2 uses the live page: city suggestions are free (Open-Meteo); each venue search is a Places Autocomplete request (cached 10 minutes, capped per visitor). In `?demo=1` both lists show only the recorded places, so scene 7 calls nothing.
- In demo replay the recorded runs used the sample men's wardrobe (Work-Work walk and VOG CLUB men), so the changes in scenes 6 and 8 come from a sample wardrobe, not from the pieces added in scene 3. The voice-over says "the wardrobe" for that reason.
- Scenes 4–6 use the recorded run `work-work-walk` (walking from Bakklandet, 0.7 km). In `?demo=1` the Getting there fields are filled from it and greyed out, like the occasion.
- Cover image: `docs/submission/cover.png` (1600×900).
