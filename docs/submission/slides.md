# Slides (8)

Style: ivory background, near-black text, Cormorant Garamond headings, Jost text, one image per slide, lots of space.

## 1. dressme — Outfit Check
Does your outfit fit the place you are going tonight?
*Image: the hero still life.* · Agent Stack 48 · Specialized AI Agents

## 2. The problem
- Style is local: the same outfit is right in one bar and wrong in the next.
- Outfit apps rate clothes with one global taste. They do not know where you are going.
- People guess, or ask a friend who has been there.

## 3. Which place fits your outfit better?
Same outfit, two venues, compared on request ("Compare with another place" under the result):
*"Your outfit fits Work-Work better. For VOG CLUB, swap your black graphic hoodie for your black V-neck sweater."*
- **Work-Work, Trondheim** (casual crowd): your outfit 72 (black graphic hoodie, black jeans, white sneakers, tapped in the wardrobe); look 1 (74, estimated) — the vibe fits, add the cream puffer jacket and boots: ≈ 11 min outside walking home at 03:00, feels like −11°C.
- **VOG CLUB, Thessaloniki** (dressier crowd): your outfit 40; look 1 (74, estimated) — one change: the black V-neck sweater instead of the hoodie, with brown Chelsea boots. Look 2 (74): "Refined contrast: light blue sweater + charcoal chinos".

## 4. How it decides
1. Venue photos and reviews on Google Maps → how this crowd dresses; too few guests → similar places nearby
2. Weather for every hour out, and minutes outside on the way → coat or no coat
3. Your outfit: tapped pieces, up to 10 photos, words → the formality gap
4. Your wardrobe → pieces ranked in code, top 3 per type → up to 3 complete looks
You pick the city, then the venue, from suggestions as you type, and the hours with 24-hour pickers. The occasion can be in your own words; About you (style, age range) is optional and stays in your browser. Shown live, step by step. The result: your fit badge (red → yellow → green), the verdict, up to 3 looks with an intention, an estimated fit badge and one reason per piece, the weather with a bring-tonight checklist, and one "Based on …" line with a Why? toggle.

## 5. Built to be trusted
- Architecture: research tools run in parallel, orchestrated in code → one Gemini reasoning call (it may call tools for extra searches) with a strict answer schema → guardrails in code
- Score band set by the evidence; confidence capped by the evidence; looks checked in code: real pieces only, no duplicates, clearly different, none under 60, look 1 never below your score
- 8-scenario evaluation + 661 tests; recorded demo replay with no AI calls
- A live check takes from a few seconds to about 3 minutes when the AI models are busy. To see the full flow instantly, open /?demo=1 (recorded real runs).
- Privacy: instructed to look at clothing only; Google data and your photos never written to disk; your wardrobe stays in your browser
*Diagram: the mermaid chart from the README.*

## 6. How we are different
We found no app that does all of this: the real venue, the weather for the whole night and your trip, with your own wardrobe.
| | Outfit raters | Wardrobe planners | dressme |
|---|---|---|---|
| The real venue | occasion menu at most | no | that venue's photos + reviews |
| Weather for your hours | no | today, in some | every hour, coldest marked |
| Your own clothes | some | yes | add them by photo; one change, with its photo |
| What the advice is based on | a reason | no | one line, plain reasons on request |
*Facts only, from our research in `docs/COMPETITION.md`; no product named on the slide.*

## 7. Business value
A plug-in stylist agent for any app that dresses people.
- **Plug in:** any fashion, wardrobe or try-on app can add venue-aware advice through our API: one request, the same one this app uses
- **They have the clothes, we add the place:** shops, wardrobe apps and try-on apps know the pieces; the agent says if they fit tonight's venue, weather and trip
- **Missing piece:** when your wardrobe cannot close the gap, the agent knows exactly what is missing, where and when: a shop partner's moment (after your own clothes, never instead)
- **Cheap to run:** venue research is cached 7 days; a check is then usually 1 vision + 1 reasoning call

## 8. Try it
Live: https://8000-d-445a71514a325a6667564871.proxy.boxlite.ai · Recorded demo for judges (no key): https://8000-d-445a71514a325a6667564871.proxy.boxlite.ai/?demo=1 · Code: https://github.com/KDiamantidis/dressme-outfit-check
Not "rate my outfit". Does it fit **this** place tonight?
