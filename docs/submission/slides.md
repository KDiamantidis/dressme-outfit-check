# Slides (7)

Style: ivory background, near-black text, Bodoni Moda headings, Jost text, one image per slide, lots of space.

## 1. dressme — Outfit Check
Does your outfit fit the place you are going tonight?
*Image: the hero still life.* · Agent Stack 48 · Specialized AI Agents

## 2. The problem
- Style is local: the same outfit is right in one bar and wrong in the next.
- Outfit apps rate clothes with one global taste. They do not know where you are going.
- People guess, or ask a friend who has been there.

## 3. The agent
Same outfit, two venues:
- **Work-Work, Trondheim** (casual crowd): [score] — style fits, bring a warm coat for [−X°] at [02:00].
- **VOG CLUB, Thessaloniki** (dressier crowd): [score] — one change: [change].
*Image: the two result cards side by side.*

## 4. How it decides
1. Venue photos and reviews on Google Maps → how this crowd dresses (guests only, clothing only)
2. Weather for every hour you are out → the coldest moment
3. Your outfit (photo or words) → the formality gap
4. Your wardrobe → the ONE change, plus alternatives
Shown live, step by step.

## 5. Built to be trusted
- Architecture: research tools in parallel → one Gemini reasoning call with tools and a strict answer schema → guardrails in code
- Score band set by the evidence; confidence capped by the evidence
- 8-scenario evaluation + 180+ tests; recorded demo replay with no AI calls
- Privacy: clothing only, no faces; Google data never stored
*Diagram: the mermaid chart from the README.*

## 6. Business value
- Travellers and nights out: less doubt, better first impressions
- Retail: the "missing piece" is a high-intent moment for partner recommendations
- Venues and city guides: a "what people wear here" layer
- Cheap: a cached venue costs 2 Gemini calls per check

## 7. Try it
Live: [URL] · Recorded demo: [URL]/?demo=1 · Code: [GitHub URL]
Not "rate my outfit". Does it fit **this** place tonight?
