# Overnight progress

Started Sat 12 Dec 2026, 00:40 Oslo time. Plan: overnight run (Phase 1 quality, Phase 2 look and docs,
Phase 3 real runs after 09:00).

| # | Task | Status | What changed | What is left |
|---|------|--------|--------------|--------------|
| 0 | Read code, run tests | done | 79 tests passed at the start | — |
| 1.0 | Independent reviewer, round 1 | done | Strict judge + senior engineer review (read only). Findings fixed in 1.1–1.3 (list below) | — |
| 1.2a | Wardrobe gaps | done | Women: black beaded evening dress, rainbow midi skirt (Pixabay), black silk blouse (no photo). Men: navy wool overcoat (no photo). **9 of 20** Pixabay requests used (3 downloads, 6 searches); 1 photo rejected (visible brand label). No clean coat or blouse photo exists in the results, so those 2 items show as a color swatch | Men's dress shirt already existed (pale pink); no white one found |
| 1.1 | Robustness | done | See "Robustness" below. +95 tests | — |
| 1.2b | Answer quality + offline evaluation | done | Guardrails in code (`app/answer.py`), better prompt (`app/prompts.py`), 8 scenarios (`evals/`), runner `scripts/run_evals.py` (stub / replay / real) | Real-model run in Phase 3 |
| 1.3 | Code quality | done | `agent.py` split: `answer.py` (schemas + guardrails), `prompts.py`, `sessions.py`; asserts replaced by real errors; unused imports removed; docstrings | — |
| 2.2 | Demo replay (`?demo=1`) | done (backend + UI) | `app/replays.py`, `/api/demo/*`, recorder `scripts/record_replay.py`. Plays recorded real runs with their real step timing, no Gemini call, labelled "Demo replay" on the page and on the result | Record Work-Work and VOG CLUB runs in Phase 3 (only an old Dentro sto Bar run exists now) |
| 2.1 | UI polish (editorial) | done | New `index.html` / `style.css` / `app.js`. See "UI" below. Checked with Playwright on desktop 1280 and mobile 390 (start, result, quota, input error, demo replay): no page errors, no sideways scroll | Final screenshots after the real runs (Phase 3) |
| 2.3 | Submission drafts | done | `docs/submission/description.md`, `video_script.md` (2:45, 10 scenes), `slides.md` (7 slides) | Fill the [brackets] with real-run numbers (Phase 3) and the URLs |
| 2.4 | README + deploy readiness | done | README: demo replay, evals, new env vars, credits, "All rights reserved". DEPLOY.md: open BoxLite questions at the top, local measurements (306 MB image, **5.5 s** cold start, 62 MB RAM). Start command no longer trusts faked proxy headers | BoxLite itself: your step |
| 2.5 | Independent reviewer, round 2 | done | Fixed: replay stream is async (cannot block server threads) + max 30 demo streams; follow-up questions count against the daily caps (per IP and global); a check that fails on our side (Gemini/Google/network) is refunded; `TRUSTED_PROXY_HOPS` default 0 in code, 1 in the Docker image; page never goes blank on a partial answer; notice gets focus; demo replay shows the recorded date/venue. Optional Gemini call audit + hard budget (`GEMINI_CALL_LOG`, `GEMINI_CALL_BUDGET`) for Phase 3 | Main finding left: record Work-Work and VOG CLUB replays (Phase 3, needs Gemini) |
| 2.6 | "Same outfit, two rooms" + cover | done | After two checks, the page shows both side by side (score, verdict, crowd formality, coldest hour, confidence, the one change with its photo). After a demo venue, a **Next: Same outfit at …** button runs the other one. No extra AI calls. Cover image `docs/submission/cover.png` (1600×900, from `cover.html`). Checked with Playwright on desktop and mobile | Slide 3 / video: use the comparison after the real runs |
| 3.A | Verification (master prompt 2, part A) | done | `docs/VERIFICATION.md`. 536 tests (contract tests on recorded Places/Open-Meteo responses, 20 parallel visitors, DST/UTC, 300-case answer fuzz), 86/86 browser checks on desktop + phone (every flow and error state, 9 broken answers), axe 0 violations, Docker run with env only + TZ=UTC (3.6 s cold start, 71 MB), secret scan of all history, pip-audit clean. Fixed: 3 UI crashes on broken answers, keyboard access to scroll areas, 422 detail leak, summer confidence, photo kept after a failed check, 18 doc claims | Firefox/WebKit not installed (Chromium only) |
| 3.B | Market competition research | done | `docs/COMPETITION.md`: raters, occasion tools, wardrobe apps, try-on; reviews, gaps, ideas, weak spots. "How we are different" added to description and slides (facts only) | — |
| 3.C | Features that can help us win | done (1–6) | Built: why-this-score breakdown, at-the-door lines from reviews, bring-tonight checklist, under-the-hood stats, share card PNG (Save / Share), PWA install. All front end, 0 extra Gemini calls, so replays show them too. Tested in the browser (desktop + phone) and with axe. README, description, slides (new "How we are different" slide) and video script updated | Answer language left for later on purpose (guardrails and evidence lines are English) |
| 3.D | Independent reviewer, round 3 (new features) | done | 12 findings fixed: honest door-policy counts (hidden when the place is in another city), share card pre-drawn so Share works on iOS and never hangs, service worker revalidates every file (no stale code after a deploy) and only falls back to the page for navigation, occasion chips off in demo mode with a note, occasion line forbids invented door rules, summer line only says "confidence is lower" when it was lowered, safer checklist and breakdown on odd data, card credits only for sources used. Plus a new guardrail: wardrobe ids are removed from all text the user reads (an old recording showed "(shoes-black-boots)" in a reply). Browser: 86/86 + 15/15 occasion checks, axe 0 | — |
| 3.E | Slide deck as a real file | done | `docs/submission/slides_template.html` (8 slides, same editorial look as the app, matches slides.md) + `scripts/build_slides.py`: inlines fonts, photos and screenshots into one `slides.html`, fills scores, verdicts, one change, coldest hour, evidence, check time and test count from the recorded real runs; `--pdf` joins the rendered 1920x1080 PNGs into `slides.pdf`. Rendered and checked once with placeholders (no overflow); the final build happens after Phase 3 | — |
| 4.1 | Phase 3: fresh venue research (real) | done | Work-Work: 4/10 photos with guests, medium confidence, "casual retro arcade". VOG CLUB: 7/10, high, "smart casual live music nightlife". 2 fast calls, 6.4 s and 4.6 s. Note: this also made 22 Google Places requests (2 searches + 20 photo downloads), which goes over the 10-call Places cap of master prompt 2. Places calls paused until the user says yes | — |
| 4.2 | Phase 3: evals on the real model (5 hardest scenarios) | done | 5 of 5 final answers pass. Raw model answers broke a rule twice (two changes in one "main change"; high confidence with summer photos), both caught and fixed by the code guardrails, which is what they are for. 3.2–4.1 s per reasoning call. 5 main calls. Report: `evals/results/real.md` | — |
| 4.3 | Phase 3: 4 real recorded runs | done | Work-Work men 72, VOG CLUB women 38, VOG CLUB men 40, VOG flat-lay 68. The first VOG women run showed a coat photo next to "a dark shirt": fixed in code (photo must match the text; wardrobe search covers top and bottom) and re-recorded with the user's OK. Old Dentro recording removed |
| 4.4 | Phase 3: speed | partly | Same model: 3–4 s per reasoning call at 09:00 and 15:00 (re-recorded VOG women: 5.2 s for the whole check), but 15–60 s around 11:40 with 503/504 errors from Google. `GEMINI_THINKING_LEVEL=minimal` gave 21 s in the slow hour, so it was not the cause; kept `low` |
| 4.5 | Final screenshots, docs numbers, slide deck | done | 14 screenshots from the demo replay; README, description, slides.md and video script use the real numbers; `docs/submission/slides.html` + `slides.pdf` (8 slides) built from the recordings |

## Feature ranking (3.C)

Ranked by judge impact divided by (time + risk). Rule: no extra Gemini call, cached check stays under 15 s, optional.

| # | Feature | Impact | Cost / risk | Decision |
|---|---|---|---|---|
| 1 | "Why this score" breakdown: formality scale (you vs crowd), style, weather readiness, from facts | High (honesty, explains the score) | Low / low | Build |
| 2 | "At the door": dress-code / door-policy lines from reviews (already in the profile) | High (venue-specific, original) | Low / low (label "from reviews, check with the venue") | Build |
| 3 | What-to-bring checklist from the hourly weather, with times | Medium-high | Low / low | Build |
| 4 | Shareable result card (PNG, canvas, Download / Share) | High (video, slides, sharing story) | Medium / low | Build |
| 5 | "Under the hood" stats for judges (steps, photos, reviews, Gemini calls, time, cache) | Medium (technology score) | Low / low | Build |
| 6 | Install as an app (PWA: manifest, icons, network-first service worker) | Medium (mobile app story) | Low / low (network-first so no stale code) | Build |
| 7 | Occasion presets (date, birthday, club night, after-work, dinner) | Medium | Low: one line in the brief, recorded after the change | **Built** (05:00, tested, browser + axe checked) |
| 8 | Answer in the user's language | Medium | Medium: guardrails and evidence lines are English; risky before freeze | Later |

## Robustness (1.1)

- **Form checks** (`app/validation.py`): impossible times (25:99), same start and end, past dates
  (yesterday allowed for time zones), more than a year ahead; more than 16 days ahead is allowed with a
  clear "no weather" note. Text is cleaned (control characters, Unicode NFC) and cut; Greek and Norwegian kept.
- **Photos** (`app/images.py`): transparent PNG → white background (was black), palette PNG, CMYK,
  rotated EXIF, truncated files, decompression bombs (> 80 MP), and a clear **HEIC** message.
  HEIC decoding would need `pillow-heif` (a native ~10 MB wheel): not added; iPhones already send JPG to
  web forms, so a clear message is enough.
- **Outfit step**: no more silent failure. Unreadable photo (no garments) → clear message, no main-model
  call wasted. Gemini quota → "quota" state. If the user also wrote text, the model uses their words.
- **Wrong city**: if the Places match is more than 60 km from the city typed (Open-Meteo geocoding, only
  when the city is not in the address), the page warns and confidence drops to low.
- **Every tool**: one failed step (any exception) never crashes the check; it is shown and the agent
  continues. A crowd profile is **not cached** when most venue photos failed to download.
- **Gemini**: time limit per call (fast 45 s, main 60 s, was 90 s), 1 retry on 5xx, then the next model
  in the chain; a final non-quota failure is no longer reported as "quota".
- **Security**: rate limit uses the proxy-added X-Forwarded-For entry (`TRUSTED_PROXY_HOPS`, default 1),
  so visitors cannot fake their IP. New global cap `MAX_CHECKS_PER_DAY` (default 300). httpx URL logging
  silenced (Place Photo URLs carry the key). `.dockerignore` keeps personal wardrobe photos out of the image.
- **Errors have codes** (`input`, `limit`, `quota`, `error`) so the page can show the right state.

## Answer quality (1.2)

Guardrails in code (`app/answer.py`), applied to every answer:
- exactly one main change: "wear the coat **and** swap the shoes" is split, the second part becomes an alternative
- alternatives: real ids only, never the main item, no duplicates, max 3
- **score follows the evidence**: the formality gap (outfit vs crowd) sets a band
  (same level 75–95, one step under 50–74, two under 25–49 …). The top of the band is a hard limit;
  the model may go up to 15 below it for a clear other reason (shorts on a rainy winter night)
- confidence never above the evidence (photos with guests; wrong city or baseline → low)
- no invented weather when there is no forecast; fit notes only for worn photos
- evidence starts with lines built from facts, with numbers ("7 of 10 venue photos show guests' clothing",
  "Formality: your outfit 2/5, this crowd 3/5")

Prompt: scoring rubric, kind tone (no "ugly/sloppy/wrong"), "trust the user's own words", concrete main change.

**Offline evaluation** (`python scripts/run_evals.py`): 8 scenarios with the real cached crowd profiles:
casual at VOG CLUB, the same outfit at Work-Work, dressy outfit at Work-Work, flat-lay photo, venue with
1 of 10 people photos, freezing night (-14 °C), rain, summer venue photos. Each answer is checked twice:
RAW (the model's own answer: measures the prompt) and FINAL (after guardrails: must always pass).
Stub run (hand-written answers with 3 planted mistakes): all FINAL checks pass, the 3 mistakes are caught.
Results: `evals/results/stub.md`. It also runs in `pytest`.

## UI (2.1)

- Look: ivory #F3EEE6 and near-black, Playfair Display headings + Jost text, **self-hosted** (`static/fonts/`, OFL,
  no Google Fonts call at runtime), thin rules, lots of white space. No real brand's logo, name or layout.
- Hero: "Does your outfit fit the place you are going *tonight?*" with a still life of three wardrobe photos
  (Pixabay, already credited) and two one-click buttons: **Try: Work-Work, Trondheim** (men's wardrobe) and
  **Try: VOG CLUB, Thessaloniki** (women's). They fill the form; in demo mode they play the recording.
- Research steps appear one by one (fade + small rise, 420 ms), spinner turns into a drawn tick; a live clock.
- Result: big score with count-up and a thin gauge, verdict, venue + date line, confidence badge
  ("Low confidence" is dashed and rust), "N of M photos show guests", the crowd as a pull quote, **the one
  change** as a product card with the item photo (colour swatch when there is no photo), alternatives as
  product cards (swipe row on mobile), hourly feels-like strip with the **coldest hour inverted**, reasons,
  fit notes, evidence, credits (Google Maps, Open-Meteo, Pixabay) and the run timing.
- States: empty ("How the agent works"), loading, input errors next to the form, error with "Try again",
  quota / daily limit with "Watch a recorded run instead", demo "no recording" with the recorded venues.
- Follow-up chat with suggestion chips (recorded questions in demo mode).
- Accessibility: skip link, labels on every field, `aria-live` steps, focus rings, contrast >= 4.5:1,
  `prefers-reduced-motion` keeps only fades, hover effects only on real pointers, press feedback (scale 0.97).
- Design skills: Impeccable (rules + detector) and Emil Kowalski's animation rules were used. The "taste"
  skill was **not** used: it copies a real website's design, and the brief says not to copy a brand.
- Detector: 5 notes, all checked: the photo-preview `<img>` gets its src from JS; three "cramped padding"
  notes are padding set on inner elements; "cream palette" is the colour you asked for.

## Notes

- Gemini: no real calls before 09:00 Oslo. All tests mock Gemini (a guard in `tests/conftest.py` fails any real call).
- BoxLite: nothing created or changed.
- Commits go through a script that runs all tests first and refuses `.env`, SQLite and cache files.

## Final summary (Sat 12 Dec, after Phase 3)

### What is done
- The agent: venue research from Google Maps photos and reviews (cached 7 days), hourly weather, outfit from words or a photo, own-wardrobe search, one reasoning call with strict output, guardrails in code, follow-up chat.
- Extras with no extra AI calls: why this score, at the door, bring tonight, under the hood, share card, compare two venues, occasions, installable app, demo replay.
- Checks: 543 tests; real-model evals 5/5; end-to-end browser checks 86/86 on desktop and phone; axe 0 violations; Docker image checked (see `docs/VERIFICATION.md`).
- Submission material: README, `docs/submission/description.md`, `slides.md` + `slides.html` + `slides.pdf`, `video_script.md`, `cover.png`, `docs/COMPETITION.md`.

### Real-run results (12 Dec 2026)

| Run | Venue | Wardrobe | Score | Confidence | One change | Coldest | Time | Gemini calls (fast+main) |
|---|---|---|---|---|---|---|---|---|
| vog-club-flatlay | VOG CLUB Thessaloniki | women | 68 | high | Swap your green high-top sneakers for your black leather knee-high boots. | -2° at 01:00 | 65.5 s | 1+1 |
| vog-club-men | VOG CLUB Thessaloniki | men | 40 | high | Swap your grey hoodie for your dark striped button-up shirt. | -2° at 01:00 | 27.6 s | 1+1 |
| vog-club-women | VOG CLUB Thessaloniki | women | 38 | high | Swap your white sneakers for your black leather knee-high boots | -3° at 03:00 | 5.2 s | 1+1 |
|  ↳ follow-up | "What if I wear the black heeled ankle boots instea" | | 65 | | Swapping to your black heeled ankle boots is a great move. They instan… | | 11.5 s | |
| work-work-men | Work-Work | men | 72 | medium | Add your navy wool overcoat before heading out into the cold. | -12° at 03:00 | 76.9 s | 1+1 |
|  ↳ follow-up | "What if I wear the black leather boots instead?" | | 74 | | Swapping to your black leather lace-up boots is a fantastic choice for… | | 30.8 s | |

| Kind | Attempts | OK | Mean s | Max s | Models |
|---|---|---|---|---|---|
| fast | 9 | 7 | 2.9 | 6.1 | gemini-3.5-flash-lite |
| main | 14 | 13 | 15.9 | 59.4 | gemini-3.6-flash |

Budget used in Phase 3: 9 of 25 fast and 14 of 15 main Gemini calls (2 fast and 1 main failed with 503/504 and were retried by the app).
Google Places for master prompt 2: about 32 requests in total. The cap was 10; the prewarm's 20 photo downloads went over it unnoticed, and the user approved the 5 searches made after that.

### Known limits
- Speed depends on Gemini load: about 5 s per check when it is quiet, up to a minute when it is busy.
- Venue research needs guests in the photos; with few, the advice is general and confidence is low (shown on the page).
- Wardrobes are demo wardrobes (Pixabay photos); there is no wardrobe import yet.
- Door policy shows only when reviews mention it; dress codes change, and the page says to check with the venue.
- Free Gemini quota: the app has a daily limit per visitor and a global one; the demo replay works when it is used up.

### Your next steps, in order
1. **Deploy on BoxLite** following `DEPLOY.md` (set `GEMINI_API_KEY`, `GOOGLE_MAPS_API_KEY`, `GEMINI_MODEL`, `GEMINI_FAST_MODEL`; one replica; volume at `/data`). Open `/api/health`, then run one live check and `/?demo=1`.
2. **Fill in the URLs**: `python scripts/build_slides.py --live-url https://<your-app> --repo-url https://github.com/<you>/<repo> --seconds "5–30 s"`, render the slides again (one screenshot per slide, 1920x1080, into `docs/submission/slides/`), then `python scripts/build_slides.py --pdf`. Also replace `[URL]` in `slides.md` and the description.
3. **Record the video** with `docs/submission/video_script.md` (use the live app, or `?demo=1` if the AI quota is low).
4. **Submit on lablab** before Sun 13 Dec 16:00 Oslo: description, slides PDF, video, cover image, live link, repo link.


### UI readability fix (Sat 12 Dec, after the freeze: a fix, not a feature)
- Headings: Playfair Display (self-hosted, OFL, latin subset) instead of Bodoni Moda; weight 500 for big headings, 600 for small ones. Biggest sizes a little smaller (hero 92 → 78 px, verdict 54 → 48 px, slide titles 132 → 98 px) so lines break well.
- Text: Jost 400 instead of 300; body and sentence text at least 16 px (photo captions 14–15 px, credits 13 px). Uppercase labels: Jost 500 with letter spacing.
- Contrast on ivory: muted text #625c53 → #4d4841 (5.7 → 7.8:1), warning rust #8a3b12 → #7a3310 (6.7 → 7.9:1), placeholder #8b8479 → #6e675d (3.2 → 4.8:1). Main text stays 16:1.
- Same fonts and colours in the share card, cover (`cover.png`) and slides (`slides.html`, `slides.pdf`). Slide 4 now shows the whole research screenshot (it was cut at the left before).
- Checked with Playwright on desktop 1280 and phone 390 (start and demo results): fonts load, no page errors, no sideways scroll. All screenshots in `docs/screenshots/` taken again from the demo replay, with no API keys set: no Gemini or Google calls.

### Heading font: Cormorant Garamond (Sat 12 Dec)
- Headings in Cormorant Garamond (self-hosted, OFL, latin subset, weights 600–700): 600 for big headings, 700 for small ones, italic 600 for emphasis. Sizes about 12% larger than with Playfair, since Cormorant is smaller per px. Lining figures for scores and numbers (Cormorant's default figures are old-style).
- Body stays Jost 400, 16 px and up; contrast unchanged.
- Preload, service worker cache (v4) and `static/fonts/LICENSE.md` updated; Playfair files removed.
- Share card uses its own copy of the font with lining figures. Cover, slides (HTML, PNG, PDF) rendered again with `scripts/render_docs.mjs`.

### Declutter (Sat 12 Dec): only what helps you decide what to wear
- Main page: no "Under the hood", no "How it works", no service status, no "Built during…", no long credit lines, no helper notes. A small header link "How it works" opens the new `/about` page (how it works, the numbers of your last check, sources, photos privacy).
- Hero: headline plus two short lines and the two Try buttons.
- Demo replay: the banner is gone; a small "Demo" badge sits next to the score.
- Result card: score, one-line verdict, the one change (with photo), alternatives, the hourly weather strip with "Bring tonight". The confidence and photo-count chips, crowd quote, score breakdown, door box, fit notes and evidence list are gone.
- "What this is based on" is one line ("Based on 7 photos of guests at VOG CLUB Thessaloniki and tonight's forecast") with a "Why?" toggle: at most 3 plain reasons (a door note from reviews first, then the model's reasons without numbers or jargon).
- Footer: one line, "Venue info: Google Maps · Weather: Open-Meteo · Sample photos: Pixabay". Open-Meteo stays because its licence (CC BY 4.0) asks for credit.

### Your own wardrobe (Sat 12 Dec)
- Above the wardrobe: "My wardrobe" or "Sample wardrobe" (Men / Women).
- My wardrobe: add clothes with "Upload photos" (several at once) or "Take a photo" (`capture="environment"`, opens the phone camera). The browser shrinks each photo, `POST /api/wardrobe/item` reads it with ONE fast-model call (`app/tools/garment.py`, shared with `scripts/import_wardrobe.py`, now also knows "dress") and returns the piece with a 320 px thumbnail as a data URL. Each piece is a card: change its name or type, or remove it.
- Limits: 10 pieces per visitor per day (the existing rate limiter, key `wardrobe:<ip>`), plus a global daily cap. Refused files do not count; a failed AI call is given back.
- Privacy: pieces and photos are kept only in the browser (localStorage). A check sends the pieces WITHOUT photos; they live in that check's in-memory session (1 hour). The server never writes the upload to disk (it is read in memory, the temp file is closed at once, the bytes are dropped after the call).
- Empty "My wardrobe": the check uses the chosen sample wardrobe and says so in one line ("Your wardrobe is empty, so I used the sample men's wardrobe.").
- Guardrails unchanged: the one change and the alternatives must be real ids from the wardrobe of THIS check.
- Tests: 9 new (Gemini mocked). Real check: 3 fast calls on 3 real photos, all right (`evals/results/own_wardrobe_real.md`).

### Final pass (Sat 12 Dec, evening)
- Every screen checked with Playwright on phone and desktop (see `docs/VERIFICATION.md`). Fixes from it: hero lines shortened to two on phones, lining figures page-wide, smaller pieces in chat replies, one row per piece in My wardrobe, aligned numbers on `/about`, used pieces outlined in the rail again.
- New screenshots (`node scripts/screenshots.mjs`, no AI calls): `10-based-on`, `12-about`, `17-my-wardrobe` added; `10-why-this-score`, `12-under-the-hood` removed.
- Slides, cover and PDF rendered again (`scripts/render_docs.mjs`); slide 5 now shows "10 own pieces a day" instead of the axe count (axe was not re-run), and "5 s per check" from the quiet-load run.
- README, `description.md`, `slides.md` and `video_script.md` match the app: result card contents, "Based on" line, Demo badge, one footer credit line, `/about`, My wardrobe.

### Getting there (Sat 12 Dec, evening)
- Form: optional "Getting there": *Where are you coming from?* (*Use my location* via browser geolocation, or an area name geocoded with Open-Meteo's free geocoder, nearest match to the venue) and *How are you getting there?* (Walk / Taxi or car / Public transport; tap again to clear). Greyed out in demo replay, like the occasion.
- `app/tools/travel.py`, all in code: haversine distance; walk = distance at 5 km/h × 1.3; taxi = 2 min; public transport = 7 min to/from the stop + 5 min wait (10 at night), or walking if quicker; ≈ 15 min queue on arrival when reviews mention a queue or a line outside. The way there at the start time, home at the end time, each with that hour's feels-like.
- Coat rule: ≤ 5 min outside → no coat even when cold; ≤ 15 min → one step lighter; longer → full coat for the temperature. The wardrobe's coat search follows it; the agent gets minutes and temperatures (never a location) in the same single call, with prompt rules (warn about the way home, no coat for a taxi door to door). No extra Gemini call.
- Result: one line in the weather block ("≈ 11 min outside walking home at 03:00, feels like −12°C → bring the coat."), and Bring tonight follows the trip.
- No trip: unchanged. No way chosen: walking up to 2 km. Start > 50 km away: not counted, and the step says so.
- Privacy: rounded to a ~200 m grid in the browser and on the server, dropped from the check after the distance, never stored, logged, sent to the AI or kept in localStorage.
- New recording `work-work-walk` (real run, walking from Bakklandet) is now the Work-Work demo; the Try button fills the trip. Screenshots retaken (new: `18-getting-there`, `19-mobile-trip`), slides/cover/PDF re-rendered (slide 3 shows the trip line, slide 4 screenshot resized). README, description, slides and video script updated.
- Budget used: 1 Places search, 1 fast + 2 main Gemini calls. A temporary server on :8001 was used for the screenshots and stopped; the server already running on :8000 was not touched (it still runs the old code until restarted).

### Form for real users (Sat 12 Dec, evening)
- No demo buttons on the main page. Demo replay only at `/?demo=1` (the form starts filled with the first recording); README and `docs/submission/description.md` give judges the link.
- Occasion: free text ("What's the occasion?"), the old presets as idea chips that fill the field. Sent as the visitor's words in the same single reasoning call; a known kind of night in the words adds its one-line hint. No extra AI call.
- City first (Open-Meteo geocoder: name, region, country; min 2 letters, 300 ms), then the venue (Places Autocomplete New, biased to the city, 15 km, session tokens, name + short address; far places only when nothing near). Keyboard (arrows, Enter, Escape), tap, ARIA combobox. Picked venue → Place Details by id, no text search; typed but not picked → text search as before. The Places key stays on the server (`/api/suggest/city`, `/api/suggest/venue`); limits: 40 a minute per visitor, 150 venue lookups a day per visitor, 3000 for all, 10-minute cache.
- The comparison is opt-in: "Compare with another place" under the result → second venue (same picker) → one check → "Which place fits your outfit better?" with a one-line summary. Works in demo replay from the recordings (Work-Work walk vs VOG CLUB men).
- Tests 587 (Google, Open-Meteo and Gemini mocked). 5 real autocomplete calls (cap 10). Screenshots retaken (new: 13-compare-pick, 20-city-suggestions, 21-venue-suggestions, 22-occasion); slides (slide 3 is now the comparison), cover and PDF re-rendered; README, description, slides.md and video script updated.

### Starting point from address suggestions, honest timing (Sat 12 Dec, evening)
- "Where are you coming from?" is now a combobox like the venue field: full addresses, areas and places (Places Autocomplete New, 30 km bias around the chosen city, nearest first, far ones only when nothing near). `POST /api/suggest/start` (the letters never sit in a URL or access log), not cached, never logged, same per-minute and daily caps as venue suggestions. The pick goes with the check as a place id; at check time Place Details asks for `location` only, the point is rounded to ~200 m and dropped. Google down or nothing picked → the typed words go to the Open-Meteo geocoder as before. Shared location still wins.
- Timing: "about 5–30 seconds, depending on how busy the AI is" in slides, description and video script (the five recordings took 5, 28, 33, 65 and 77 s; noted in the script). Slides, PNGs and PDF re-rendered.
- Tests 598 (Google, Open-Meteo and Gemini mocked; new `tests/test_start_point.py`).
- Real end-to-end check (server on :8010 with call counters; :8000 belongs to another session and was not touched): Trondheim → "Work-Work" picked from suggestions → "Gamle kongeveg 4, Øysand" typed → picked "Gamle Kongeveg 4, Melhus, Norway" → Taxi → text outfit. Trip line: "≈ 2 min outside by taxi home at 03:00, feels like −12°C → no coat needed." Score 72, one change: white sneakers → black leather lace-up boots. Used 4 Places calls (2 autocomplete, venue details, start details with `location` only; venue profile cached), 1 fast + 1 main Gemini call; 41.3 s total (main model 39.8 s). The address appears nowhere in the server log.

### Last feature round: two scores and the full outfit, photo vs words (Sat 12 Dec, evening)
- Result: "Your outfit: 40/100" and "Suggested outfit: ~65/100, estimated". The suggested score is the agent's estimate (new `suggested_score` in the answer schema); code keeps it at or above the current score, caps it at the band of the new outfit's formality, and keeps it equal when only a coat changes.
- "Your suggested outfit", piece by piece with photos: keep / change per slot (top + bottom or a dress, shoes, outerwear only when the trip or the weather needs it, max 1 accessory); the one change highlighted; one line on why that piece; "Also works: N more" with thumbnails. Checked in `app/outfit_plan.py` (real ids of the right type, the one change always in, missing slots filled with what you wear, a hoodie the analysis called outerwear counts as a top).
- Similar pieces are ranked in code before the reasoning call: (a) formality closest to the crowd, (b) warmth for the night (trip + coldest hour), (c) colour/style with the pieces that surely stay, (d) details. Top 3 per type go to the model with their reasons (accessories added as a type). Still one main-model call.
- Before: `needs_for` picked the types; `search_wardrobe` scored each piece by formality gap (+3 − 1.5 per step), warmth (+2 if enough, −2 per step short), colour/keywords only when the model asked for them (the research search never did); top 3 per need to the model, ties in file order; the model picked one id for the main change and ids for the alternatives. No colour harmony, no details, no full outfit.
- Photo vs words: with both, the same fast call lists the photo's garments and flags a clear mismatch; code checks it (both pieces, different, words piece really in the words) and shows "Your photo looks like a black hoodie, not a white t-shirt. I used the photo." The main prompt now says the photo wins (before: "trust the user's text", silently).
- My wardrobe: what the analysis saw is kept with each new piece; a rename/retype that clearly conflicts (other garment kind or colour group; never top↔outerwear, navy↔blue, black↔charcoal, or an unedited piece) shows "The photo looks like a black cotton hoodie. Keep your name?" with Keep / Undo (`static/conflict.js`). Before: any name/type was saved with no check.
- Timing wording: "usually 5–30 seconds, up to about a minute when the AI is busy" (slides, description, video script).
- Demo replays predate the full outfit: built in code from the recorded answer + sample wardrobe, suggested score = code estimate (`suggested_by: "code"`), still labelled "estimated".
- 624 tests (Gemini mocked; `tests/test_outfit_plan.py`, `tests/test_photo_words.py`, conflict rule run with Node). No real Gemini or Places calls (server run with a 0 call budget). Playwright checked desktop 1280 and phone 390: no page errors, no sideways scroll. Screenshots retaken (new: 23-name-warning), slides/cover/PDF re-rendered.

### Round: looks, many pieces, About you, nearby places (Sat 12 Dec, night)
- **Time and date pickers:** our own, always 24-hour (hour 00–23, minutes 00/15/30/45) and English ("Today · Sat 12 Dec"), native selects so keyboard and touch work; a night that crosses midnight says "Ends at 03:00 the next day." Before: the native time input followed the phone's language (it showed "πμ/μμ").
- **Outfit from many pieces:** tap any number of wardrobe pieces (mine or sample, max 8): checkmark on the card and a removable "Tonight's outfit" row above the form. Up to 4 photos (worn or flat) and/or words, any mix. All photos + words go into ONE fast call; tapped pieces need no AI (`from_wardrobe`, `with_picked` in `app/tools/outfit.py`). Sample ids are taken from our own files on the server, own pieces are cleaned like My wardrobe.
- **About you** (optional, localStorage `dressme-about`): style Menswear / Womenswear / Both picks the sample wardrobe (the Men/Women switch is gone; no style = both mixed); age range 18–24 … 45+ tunes the advice (a small nudge in the ranking, a line in the one reasoning call). Never logged or written on the server, never guessed from photos.
- **Up to 3 looks:** look 1 = best fit around the one change; looks 2–3 = other good ways, each with an intention ("Bolder: light blue oxford shirt"), full outfit with photos, one reason per piece. Fit badge: number in a ring, red (0) → yellow (50) → green (100), also for "Your outfit"; "Look scores are estimated." once. Checked in code (`build_looks`): real items only, no duplicates, scores 0–100, look 1 ≥ your score, looks clearly different, none under 60 (fewer looks instead). Demo replays: looks built in code from the recordings (`looks_for_replay`), labelled estimated.
- **Sample wardrobes:** 50 pieces each (dresses black/red/coloured/evening, skirts, blouses, men's shirts, blazers, warm coats, heels, dress shoes); the navy wool overcoat now has a photo. Labelled by hand, no Gemini. Pixabay: 58 requests this round (cap ~60), all credited in `data/wardrobes/CREDITS.md`; brand names on photos blurred.
- **Few guests in the venue photos:** before general knowledge, 2–3 similar places nearby (Places Nearby Search, same primary type, 2 km, most reviewed first; max 10 photos per place, 20 in all) in ONE fast call, confidence medium, one line in Why?: "Few photos of guests here, so I looked at 2 similar places nearby: X and Y." Cached per ~1 km area and type (7 days). General knowledge stays last (low).
- Still ONE reasoning call per check. 650 tests (Gemini and Google mocked). No real Gemini or Google calls this round.
- Playwright on a temporary server (:8011, stopped after; :8000 not touched): desktop 1280 and phone 390, no page errors. Screenshots retaken (new: 24-time-picker, 25-about-you, 26-tonight-outfit, 27-looks, 28-what-you-wear, 29-wardrobe-picked, 30-mobile-looks); slides 3–5, cover and PDF re-rendered; README, description, slides.md, video script updated.

## Night 2 (Sat 12 → Sun 13 Dec), plan: NIGHT_2_PLAN.md

Started 23:56 Oslo. Rules kept: one dev server, one browser, two helper agents at most (neither started a server or browser), no BoxLite, no real Gemini or Google calls before 09:00.

| # | Task | Status | What changed |
|---|------|--------|--------------|
| 1.1 | Design research | done | `docs/DESIGN_RESEARCH.md`: luxury e-commerce, fashion magazines, AI stylist and wardrobe apps (patterns only, sources listed). Several big sites refused automated reading, so some numbers are common practice and say so |
| 1.2 | Polish | done | Looks 2–3 say "Same as in look 1." for a piece already shown (the phone result was long and repeated); sticky "Check my outfit" bar on phones while filling the form; wardrobe heading on one line; plain words in the steps ("The AI is busy: trying again…" instead of model talk). Kept: ivory, near-black, Cormorant + Jost, the same flow |
| 2.1 | Sample wardrobes | done | Men 82, women 90 pieces (was 50/50), every piece with a photo, every piece labelled by hand with material, sleeves, length and fit. Close groups on purpose: 6 black dresses, 4 overcoats, 3 puffers, 3 suit jackets, 4 jeans, 7 knits. Pixabay: **85 requests** (35 searches, 50 downloads, 11 rejected after looking), cap 120. 12 colour variants and several crops, all credited. Not found on Pixabay without faces or logos: a plain white sneaker pair, trench, parka, polo, beige chinos |
| 2.2–2.4 | Other combinations, why this one, Also works % | done | `app/outfit_plan.py` section 4 (`enrich_looks`): per look up to 3 "Other combinations" (one or two pieces swapped for the next-best ranked ones), per new piece "Also works" (similar pieces first) and a one-line "why this one" when close pieces compete ("Knee-high: warmer for a −2°C night.", "Long sleeves: warmer for the walk home at −8°C."). % = look score − 1.5 × ranking points lost, at least 2 per swap, never above the look, never under 60. Coats are now ranked by warmth first (a denim jacket no longer ties a wool coat at −12°C); no summer pieces offered on a cold night. Still ONE reasoning call. Page: "Also works" thumbnails with a small % dot, a folded "Other combinations" list under each look. Tests: `tests/test_combos.py` |
| 2.5 | Nearby venues fallback | already done (last round) | — |
| 4.1 | Docker | done | Built on the final code: 15 s, 318 MB; env vars only + `TZ=UTC`: health OK in 4.6 s; replayed check inside the container OK (3 looks, 3 combinations each); 68 MB; no `.env` in the image |
| 4.2 | DEPLOY.md | done | 20-minute numbered checklist at the top with exact env values, open questions first, the old guide below |
| — | Recorder | done | `scripts/record_replay.py`: `--pick` (tapped pieces), `--style`, `--age`, `--occasion`, up to 4 `--photo`; the demo page shows a recording's tapped pieces as Tonight's outfit |
