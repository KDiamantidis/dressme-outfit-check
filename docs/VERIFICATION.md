# Verification

What we checked to be sure the app does what we say, and the result. Run on 12 Dec 2026, before the
real Gemini runs. Gemini was mocked everywhere: the tests block any real Gemini call. Open-Meteo was
called for real 4 times and Google Places 5 times, out of a budget of 10.

**Summary: 536 automated tests pass, 86 browser checks pass on desktop and phone, axe finds 0
accessibility violations, the Docker image is clean, and the dependency audit finds no known
vulnerabilities.** Every problem found along the way was fixed, and each fix is listed below.

| # | Area | How | Result |
|---|---|---|---|
| A1 | End-to-end in the browser | Playwright (Chromium) on the real page, desktop 1280 and phone 390. The server answers were mocked with recorded event streams. Script: `.playwright-mcp/qa/e2e.js` (built from fixtures, not committed) | **86 / 86 pass, 0 page errors** |
| A2 | Contract tests | Real Places (New) and Open-Meteo responses recorded as fixtures (`tests/fixtures/contract/`), run through our parsers; tests in `tests/test_contract.py` | **23 pass** |
| A3 | Answer validation (fuzz) | 300 random broken answers on the server (`tests/test_answer_fuzz.py`), 9 broken payloads in the browser | **Pass** (2 UI bugs found and fixed) |
| A4 | Time and dates | `tests/test_concurrency_and_time.py` | **Pass** |
| A5 | Concurrency and limits | 20 parallel visitors through the real ASGI app, mocked agent | **Pass, no locked database, no double counting** |
| A6 | Docker as production | Built the image and ran it with env vars only (no `.env`) and `TZ=UTC` | **Pass** |
| A7 | Security | Secret scan (repo and full git history), upload probes, XSS review and tests, error leaks, CORS, `pip-audit` | **Pass** (1 fix: friendly 422) |
| A8 | Accessibility and browsers | axe-core 4.10 (WCAG 2.1 A/AA + best practice) on 8 screens | **0 violations** after 1 fix; only Chromium is available here |
| A9 | Independent claims check | A fresh reviewer compared the docs, video script and slides with the code | **18 findings, all fixed** in the app or the docs |

## A1. End-to-end flows (what the user sees)

Each line was checked on both desktop and phone.

- **Try Work-Work** (these buttons were removed later; see the last section): fills venue, city, outfit, 23:00–03:00 and the Men wardrobe. The result shows the verdict, the score (84), and "Bring tonight" with a warm winter coat and a hat and gloves. The breakdown's weather row says "no outer layer". The formality scale shows you and the crowd at the same step. "Under the hood" shows the numbers. The page offers a "Next: same outfit at…" button.
- **Try VOG CLUB:** switches to the Women wardrobe, and the rail shows women's pieces. "At the door" shows the review lines plus "check with the venue". The checklist includes an umbrella with a time. The checklist can be ticked.
- **Same outfit, two rooms:** after two checks, both venues are shown side by side (now opt-in: "Compare with another place", see the last section).
- **Share card:** "Save as image" downloads `dressme-vog-club-thessaloniki.png`. We looked at the image: it has no photo of the user, and it was also checked with long names and an item without a photo.
- **Follow-up chat:** the reply is shown with "New venue fit: 82 / 100".
- **Men/Women switch by hand:** the rail reloads.
- **Photo outfit (flat-lay):** a preview appears, and the result says fit cannot be judged from a flat-lay.
- **Few guests in the venue photos:** low confidence.
- **Error states:**
  - Venue not found: clear message.
  - Weather failed: the result is shown without the hour strip.
  - AI limit: "Live checks are paused" plus "Watch a recorded run instead".
  - Daily limit: limit message.
  - Bad image: message next to the form.
  - Server 500: friendly text, with no "Internal Server Error" or traceback.
  - Error event: a "Try again" button.
  - Connection cut mid-stream: "closed before the answer arrived".
- **Demo replay (`?demo=1`):** the banner is shown and the recorded runs are listed.
- No sideways scrolling on either size.

## A2. Contract tests

- **Recorded responses:**
  - Places Text Search: VOG CLUB (Greek venue), Work-Work and Søstrene Karlsen (Norwegian ø), an empty result (`{}`).
  - Place Details: Dentro sto Bar.
  - Open-Meteo forecast: Trondheim (Europe/Oslo) and Thessaloniki (Europe/Athens).
  - Open-Meteo geocoder: "Tromsø" and an empty result.
- **What we removed from the fixtures:** review texts were replaced with made-up texts in the same language, and author names, photos and Maps links were removed, as the Google terms require and for privacy. The structure is unchanged.
- **Cases tested:**
  - Each of 9 fields missing (reviews, photos, rating, location and others).
  - Empty photo list, and reviews without text.
  - Places without an id are skipped.
  - Greek and Norwegian letters survive.
  - Forecast with null values and short arrays.
  - Forecast missing its `hourly` block.
  - A night past midnight on real data (23, 00, 01, 02, 03).
- **Known limit:** if Places ever returned a place with no location, the venue would get 0,0, so the weather would be wrong. Places (New) always returns a location for Text Search, so this is not handled further.

## A3. Fuzzing the model's answer

- **Server:** 300 random mutations, using wrong types, null, empty strings, huge numbers, HTML and 3,000-character strings, plus missing and extra fields. Each one either fails validation, which becomes a clear "answer in the wrong format" error that is never shown raw, or is cleaned:
  - score between 0 and 100
  - only real wardrobe ids
  - at most 3 alternatives
  - a valid confidence level
- **Browser:** 9 broken result payloads:
  - no answer
  - every field null
  - null alternatives
  - numbers and objects as evidence
  - every top-level block null
  - hourly rows that are null
  - score 9999
  - HTML in Places and crowd text
  - HTML in the verdict

  Before the fix, 3 of them showed "part of it could not be shown" and 1 threw an uncaught error in the chat setup. **Fixed:** the page now keeps only well-formed parts (strings, lists of strings, real objects) and always shows a result. No page shows `null`, `undefined`, `[object Object]`, `NaN` or raw JSON. No HTML from the model or Places is ever rendered (all text goes in with `textContent`).

## A4. Time and dates

- Nights past midnight, New Year's Eve, 28 Feb in a leap year and in a normal year.
- **DST:** on the night clocks go back, the hour 02:00 appears twice, and both copies are kept. On the night clocks go forward, 02:00 is missing and nothing breaks.
- **Server in UTC (BoxLite):**
  - The form accepts "tonight" for a venue ahead of UTC (Athens is already on the 13th) and for one behind it (New York is still on the 11th).
  - 2 days ago is refused.
  - A test fails if any code uses the server's local clock.
- **More than 16 days ahead:** accepted, with the note "no weather", and no forecast call is made.
- **Day 16:** the part of the night we have is shown, with a note.

## A5. Concurrency and limits

- **20 visitors × 4 checks at the same moment:** each visitor gets exactly 3 checks (the limit) and 1 refusal. The global count is 60, and 60 request-log rows have outcome "ok".
- **One visitor firing 20 checks at once:** exactly 3 pass and 17 are refused, and the count stays at 3, so there is no double counting.
- **Global cap of 10 with 20 visitors:** exactly 10 pass. The refused visitors get their own count back.
- **Every check failing on our side:** all counts are refunded to 0.
- **20 threads × 5 Gemini calls while the first model returns 429:** it is remembered as exhausted after the first wave and all 100 calls go to the fallback, with no errors.
- **20 threads writing SQLite in parallel:** no "database is locked" errors and exact counts.

## A6. Docker as production

- **Build:** 307 MB image.
- **Contents of `/srv`:**
  - What is there: the app, the static files, the data and the scripts.
  - What is not: `.env`, SQLite files, tests, `.git`, eval results or QA files.
  - No API-key patterns found.
  - The developer's own wardrobe photos are not included.
- **Run:** with env vars only, `TZ=UTC` and a 512 MB memory limit.
  - Cold start to a healthy `/api/health`: **3.6 s**.
  - Memory: **71 MB** after a check.
  - Runs as user 10001, and the database is at `/data/dressme.sqlite3`.
- **Endpoints:**
  - The page, `/sw.js` (`text/javascript`), the manifest (`application/manifest+json`), the icons and a demo replay (14 steps) all work.
  - A mocked check inside the container streams start, step, result, done in 127 ms and writes the request log with a UTC time.
  - Past date: 400 with a clear message.

## A7. Security

- **Secrets:** a full `git log -p` scan for Google keys (`AIza…`), private keys and key assignments found nothing. No `.env`, SQLite, `.pem` or `.key` file was ever committed. `.env.example` has empty values.
- **Uploads:**
  - 9 MB file: 413 "under 8 MB".
  - SVG with a script, a GIF disguised as JPG, a `../../etc/passwd.jpg` name, a text file: all get a clear 400.
  - Uploads are decoded with Pillow and re-encoded as JPEG in memory. The file name is never used.
- **Path tricks:**
  - `/static/..%2f..` and `/wardrobes/photos/..%2f..`: 404.
  - A replay id like `../../app/config`: "no recorded demo".
  - A chat session id like `../../x`: "expired".
- **XSS:** all model, Places and user text is inserted with `textContent`. The single `innerHTML` holds static markup only. Tested with `<script>` and `<img onerror>` in the verdict, crowd and review lines: nothing runs.
- **Error leaks:** no tracebacks in the container log or the responses. **Fixed:** malformed requests used to return FastAPI's parser details (422). They now return a short message.
- **CORS:** there is no CORS middleware, so the API answers only its own page. Other sites get no `Access-Control-Allow-Origin`, and a preflight returns 405.
- **Rate limits:**
  - Visitor IPs are stored only as a salted hash.
  - `X-Forwarded-For` can only be trusted from the proxy's own position (`TRUSTED_PROXY_HOPS`), so a visitor can't fake it.
  - Follow-up chat counts against the caps.
- **Dependencies:** `pip-audit` on the exact installed versions (local venv and Docker image) found **no known vulnerabilities**.

## A8. Accessibility and browsers

- **axe-core 4.10.2** checked these screens:
  - start, result + chat, and form error, on desktop and phone (6 screens)
  - the quota notice
  - demo mode
- First run: 1 serious rule, "scrollable region must have keyboard access", on the wardrobe rail (desktop) and the alternatives row (phone). **Fixed:** the rail, the alternatives and the hours strip can now be focused and scrolled with the keyboard, and they have labels. Second run: **0 violations on all 8 screens**.
- Already in place: skip link, labels on every field, live region for the research steps, visible focus rings, reduced-motion support and press feedback.
- **Browsers:** only Chromium is installed on this machine. Firefox and WebKit were not downloaded, to save memory and disk on a 16 GB laptop. Edge, Chrome, Brave and Opera use Chromium. The page uses only standard features (fetch streams, canvas, CSS grid), and the share card checks that `navigator.share` exists before offering it. **Suggested quick manual check:** open the live URL once in Safari on an iPhone.

## A9. Independent claims check (fresh reviewer)

A reviewer that had not written the code read the README, DEPLOY.md, the description, the video script, the slides and the page copy, and checked each claim against the code. Fixes:

- **App changed to match the claim:**
  - Summer-looking venue photos now **lower** confidence from high to medium (tested).
  - The outfit photo is now dropped **even when a check fails**, not only after success (tested).
- **Docs corrected:**
  - `TRUSTED_PROXY_HOPS`: code default 0, while the Docker image sets 1.
  - Google data is "never written to disk". The old wording said "only during the request".
  - Replays are "recorded step timing, long waits shortened", not "real timing".
  - "Up to 3 alternatives", not "2–3".
  - The weather wording now matches what the strip shows.
  - Wardrobe source paths.
  - A Gemini-calls table row for cached venues with few guests.
  - "Instructed to look only at clothing".
  - "Research orchestrated in code, Gemini can call tools for extra searches", not just "function calling".
  - The request log mentions the AI-call count and the error type.
  - The test count and the seconds per check are now [brackets] that get filled after the real runs.
  - Video: "may update the score" and "page footer".
- **Open until Phase 3:** the demo replays for Work-Work and VOG CLUB don't exist yet (only an old Dentro sto Bar run). They will be recorded with real Gemini after 09:00, once all features are final.

## How to re-run

```bash
pytest -q                                   # 536 tests, about 35 s, no keys needed
python scripts/run_evals.py                 # offline evaluation (stub answers)
docker build -t dressme . && docker run --rm -p 8000:8000 -e TZ=UTC dressme   # then open /?demo=1
```

## After the declutter and My wardrobe (Sat 12 Dec, evening)

| Check | How | Result |
|---|---|---|
| Automated tests | `pytest -q` (Gemini mocked; 9 new tests for My wardrobe) | **554 pass** |
| Every screen, phone 390 and desktop 1280 | Playwright: start, research steps, result (Why? open), compare, chat, share card, sample and My wardrobe (upload, camera input, rename, retype, remove, reload), About, the limit / quota / error / no-recording notices, empty-form error | 0 page errors, no sideways scroll, Cormorant Garamond loaded on `/`, `/about`, `/?demo=1` |
| My wardrobe with the real fast model | 3 real photos through `POST /api/wardrobe/item`, hard budget of 3 fast and 0 main calls | 3 / 3 right (`evals/results/own_wardrobe_real.md`); nothing written to disk |
| Accessibility (axe) | not run again after these changes | the earlier "0 violations" applies to the previous page only |

## After "Getting there" (Sat 12 Dec, evening)

| Check | How | Result |
|---|---|---|
| Automated tests | `pytest -q` (Gemini mocked; 21 new in `tests/test_travel.py`: very close venue, long walk, taxi, public transport at night, no trip given, start in another city, queue in reviews, no forecast, rounding, no location in the brief or the logs, API form fields) | **575 pass** |
| One real check with a trip | `record_replay.py "Work-Work" Trondheim --travel walk --from Bakklandet`: 1 Places search (crowd profile cached), 1 fast + 1 main call, + 1 main call for the follow-up | "≈ 11 min outside walking home at 03:00, feels like −12°C → bring the coat"; the model's one change was the coat "for the cold walk". The recording holds no starting point |
| Form and result, phone 390 and desktop 1280 | Playwright: Getting there section, *Use my location* with a mocked position, second tap clears the chosen way, the trip line and Bring tonight on the result | 0 page errors, no sideways scroll; the browser sent 63.42796 for 63.428234 (rounded), nothing in localStorage |
| Accessibility (axe) | not run again | — |

## After the form changes for real users (Sat 12 Dec, evening)

| Check | How | Result |
|---|---|---|
| Automated tests | `pytest -q` (Gemini, Google and Open-Meteo mocked): city suggestions (fields, de-duplication, cache, min 2 letters), venue suggestions (15 km bias, origin, session token, key never in the answer, bad token dropped, far places only when nothing near), daily cap per visitor (cached answers not counted), burst limit per minute, soft failure, place id + city point reach the check, Place Details by id with the session token (no text search), fallback to the text search, no city lookup when the city was picked, occasion in free text (cut at 120, hint from the words), page markup (4 comboboxes, no demo buttons, compare hidden) | **587 pass** |
| Real venue suggestions | 5 real Places Autocomplete requests through `/api/suggest/venue` (cap 10): Blå (Oslo), Ypovryhio (Thessaloniki), Work-Work (Trondheim, twice), OSCAR (Thessaloniki) | All 200. The first run showed far places (London, Canada) for "Work-Work": the bias is only a bias. Fixed with `origin` + distance (places within 60 km first); the 5th call returned only Work-Work, Munkegata. Ypovryhio came back in Kavala (151 km): now shown only with "151 km away" |
| Place Details with a session token | mocked only (no real check was run, to save Gemini and Places calls) | request shape checked in `tests/test_place_pick.py` |
| Browser, desktop 1280 and phone 390 | Playwright on a local server: type city (real Open-Meteo), ArrowDown + Enter, venue opens and gets focus, venue list (mocked), pick by click and by tap, occasion idea fills the field, the form sends city_lat/lng, place_id, place_session and the occasion; `/?demo=1` starts filled, plays Work-Work, no comparison until the button, Compare → Thessaloniki → VOG CLUB from the recordings with 0 Google calls | 0 page errors, no sideways scroll; summary "Your outfit fits Work-Work better. For VOG CLUB, swap your grey hoodie for your dark striped button-up shirt." |
| Accessibility (axe) | not run again | — |

## Later round: looks, many pieces, About you, nearby places (12 Dec 2026, night)

- 650 automated tests pass (Gemini and Google mocked). New: `tests/test_looks.py` (looks rules, picked pieces, up to 4 photos in one call, About you never logged, the mixed sample wardrobe), `tests/test_nearby.py` (Nearby Search request, 10 per place / 20 in all, one fast call, cache per area and type, medium confidence and the Why? line, fallback to general knowledge).
- A one-off guard run showed no test reaches the real Places Nearby Search.
- Playwright walkthrough (`scripts/screenshots.mjs`) on desktop 1280 and phone 390 against a temporary local server: all steps ran, 0 page errors. Looked at: the 24-hour pickers and the "next day" note, About you, the checkmarks and the Tonight's outfit row, the photo thumbnails, the 3 looks with fit badges, and the looks scrolling sideways on a phone.
- Not checked this round: axe accessibility scan, a real Gemini or Google run of the new features.

