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
*"Your outfit fits Work-Work better. For VOG CLUB, swap your grey hoodie for your dark striped button-up shirt."*
- **Work-Work, Trondheim** (casual crowd): 74, suggested outfit ~74 — style fits, add the warm coat: ≈ 11 min outside walking home at 03:00, feels like −12°C (a coat does not change the fit).
- **VOG CLUB, Thessaloniki** (dressier crowd): 40, suggested outfit ~65 (estimated) — one change: swap the grey hoodie for the dark striped button-up shirt.

## 4. How it decides
1. Venue photos and reviews on Google Maps → how this crowd dresses (guests only, clothing only)
2. Weather for every hour you are out, and your minutes outside on the way there and home → the coat, or no coat
3. Your outfit (photo or words) → the formality gap
4. Your wardrobe (your own clothes added by photo, or a sample) → similar pieces ranked in code, top 3 per type to the AI → the full outfit, with the ONE change highlighted
You pick the city, then the venue, from suggestions as you type (Google Places Autocomplete near that city, through our server); a picked venue skips the text search. The occasion can be in your own words. Shown live, step by step. The result shows only what helps you decide: your score and the suggested outfit's estimated score, verdict, the full outfit piece by piece (keep / change, the one change highlighted, "Also works"), the weather with a bring-tonight checklist, and one "Based on …" line with a Why? toggle.

## 5. Built to be trusted
- Architecture: research tools run in parallel, orchestrated in code → one Gemini reasoning call (it may call tools for extra searches) with a strict answer schema → guardrails in code
- Score band set by the evidence; confidence capped by the evidence; only pieces from this check's wardrobe; the suggested score never below yours
- 8-scenario evaluation + 624 tests; recorded demo replay with no AI calls
- A check takes usually 5–30 seconds, up to about a minute when the AI is busy
- Privacy: instructed to look at clothing only; Google data and your photos never written to disk; your wardrobe stays in your browser
*Diagram: the mermaid chart from the README.*

## 6. How we are different
| | Outfit raters | Wardrobe planners | dressme |
|---|---|---|---|
| The real venue | occasion menu at most | no | that venue's photos + reviews |
| Weather for your hours | no | today, in some | every hour, coldest marked |
| Your own clothes | some | yes | add them by photo; one change, with its photo |
| What the advice is based on | a reason | no | one line, plain reasons on request |
*Facts only, from our research in `docs/COMPETITION.md`; no product named on the slide.*

## 7. Business value
- **Who:** travellers, people new to a city, first visits (clubs abroad, dates, work dinners)
- **Missing piece:** when your wardrobe cannot close the gap, the agent knows exactly what is missing, where and when: a high-intent moment for a retail partner (after your own clothes, never instead)
- **B2B:** "what people wear here" as an API for city guides, hotel concierge and ticketing apps
- **Cheap to run:** venue research is cached 7 days; a check is then usually 1 vision + 1 reasoning call

## 8. Try it
Live: [URL] · Recorded demo for judges (no key): [URL]/?demo=1 · Code: [GitHub URL]
Not "rate my outfit". Does it fit **this** place tonight?
