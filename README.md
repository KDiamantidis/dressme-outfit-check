# dressme — Outfit Check

**Not "rate my outfit". dressme tells you if your outfit fits *this* venue tonight.**

A venue-aware AI stylist agent. Tell it where you are going, when, and what you plan to wear.
It studies what guests really wear at that place (from its Google Maps photos and reviews), the weather
for every hour you are out, and your own wardrobe. Then it gives you **one** clear change, with honest confidence.

Built for **Agent Stack 48** (lablab.ai), track *Specialized AI Agents*.

---

## What it does

You give:
- **Where:** venue name + city (for example "Blå, Oslo")
- **When:** date, start time and end time (for example Saturday 23:00–03:00)
- **Your outfit:** a photo (you wearing it, or the clothes laid out flat) or a short text

The agent researches and answers with one result card:

1. **Venue fit:** a score from 0 to 100, with short reasons. The score measures how well your outfit matches what people actually wear at *this* venue.
2. **Weather:** every hour while you are out (the coldest hour is marked, with the rain chance per hour), and what to bring ("feels like −11°C at 03:00 → winter coat").
3. **Changes:** one clear main change, plus up to 3 alternatives from **your own wardrobe**, with photos.
4. **Evidence + confidence:** what the answer is based on ("1 of 10 venue photos showed guests", "2 reviews mention the door") and a confidence level (high / medium / low).

Then you can ask follow-up questions in the same chat: *"What if I wear the black boots?"*

Around the answer, built only from the research above (**no extra AI calls**, all in `static/app.js`):

- **Why this score:** your outfit and the crowd on one 1–5 formality scale, both styles, and whether you are ready for the coldest hour.
- **At the door:** dress-code or door-policy lines from the guest reviews, with "check with the venue".
- **Bring tonight:** a checklist from the hourly forecast (coat, hat and gloves, umbrella, windproof layer), with times.
- **Under the hood:** research steps, venue photos looked at, reviews read, Gemini calls, time, cached or fresh.
- **Share card:** "Save as image" draws a 1080×1350 card in the browser (venue, score, verdict, the one change). Nothing is uploaded and it never contains a photo of you.
- **Same outfit, two rooms:** after two checks, both side by side.
- **Occasion (optional):** night out, date, birthday, after work, club night or dinner. It adds one line to the brief the model already gets (for example "a dinner: the top half and the shoes matter most"); the score stays the fit with the crowd.
- **Install as an app:** web app manifest + a network-first service worker (never serves old code when online; API calls are never cached).

## Screenshots

| Live research steps | Result card | Follow-up chat |
|---|---|---|
| ![steps](docs/screenshots/03-live-steps.png) | ![card](docs/screenshots/05-result-card.png) | ![chat](docs/screenshots/06-chat.png) |

| Same outfit, two rooms | Why this score | Share card |
|---|---|---|
| ![compare](docs/screenshots/14-compare.png) | ![why](docs/screenshots/10-why-this-score.png) | ![share](docs/screenshots/15-share-card.png) |

All screenshots come from the recorded real runs (12 Dec 2026), played back with no AI calls.

More in [docs/screenshots](docs/screenshots) (including phone width).

## Try it without a key: demo replay

Open the page with **`?demo=1`** (or click *Watch a recorded run* when the AI limit is reached).
It plays back **recorded real runs** (`data/replays/*.json`) with their recorded step timing (long model waits are shortened to a few seconds), and makes
**no** Gemini or Google calls. The page says clearly "Demo replay" on the banner and on the result.
Record a new one with a real key: `python scripts/record_replay.py "Work-Work" Trondheim --id work-work-men --text "black jeans, white sneakers, grey hoodie" --ask "What if I wear the boots?"`.

## Demo wardrobes

**Demo wardrobes use free photos from Pixabay.** Pick **Men** or **Women** above the wardrobe; the
wardrobe search uses the one you pick.

| Wardrobe | Pieces | From casual to dressy |
|---|---|---|
| Men (`data/wardrobes/men/`) | 27 | tees, jeans, sneakers, hiking boots … blazer, dress shirt, oxfords, watch |
| Women (`data/wardrobes/women/`) | 36 | tees, jeans, sneakers, shearling boots … wool coat, heeled boots, heels, pearl earrings |

- `scripts/fetch_pixabay.py` downloads each photo **once** (max 600 px, stored in the repo, no hotlinking),
  caches searches for 24 h and keeps the request rate low. 109 photos were downloaded in total; 47 were kept (some pieces appear in both wardrobes and share a photo). Two items (a navy wool overcoat for men, a black silk blouse for women) have no photo: no clean one was found, so they show as a color swatch.
- Every item's fields (name, type, color, style, formality 1–5, warmth 1–5) were **written by hand** after
  looking at the photo. No AI was used. Photos with a person's face or more than one garment were skipped.
- Author and Pixabay page for every photo: [data/wardrobes/CREDITS.md](data/wardrobes/CREDITS.md).
- Your own clothes: `python scripts/import_wardrobe.py` builds `data/wardrobe.json` from your photos
  (wardrobe `mine`, e.g. `scripts/try_agent.py ... --wardrobe mine`).

![Wardrobe](docs/screenshots/08-wardrobe-women.png)

## Demo venues

Picked with `scripts/pick_venues.py` (5 popular venues per search, ranked by how many photos show guests
and, with `--dressy`, how dressed-up they are; one fast-model call per search):

| City | Venue | Crowd (from its photos) | Photos with guests |
|---|---|---|---|
| Trondheim | **Work-Work** (casual) | formality 2: t-shirts, sweaters, jeans, sneakers | 5 of 10 |
| Thessaloniki | **VOG CLUB** (dressier) | formality 3: dark tones, blazers, fitted trousers (smart casual) | 7 of 10 |
| Thessaloniki | Dentro sto Bar (extra, casual) | formality 2 | 6 of 10 |
| Oslo | Blå (extra: too few guests, uses the baseline) | — | 1 of 10 |

Same outfit, two venues: the agent compares it with what *that* crowd wears.

### Seasons

Google Maps photos have no dates: a December check may be compared with summer photos. So the crowd
profile takes **formality and style** from the photos (how polished or casual, fit, colors, shoe type) and
leaves out seasonal pieces (shorts, sandals, summer dresses outdoors). **Warmth comes only from the
weather forecast.** If the photos look like summer, the evidence says so.

## Why it is different

Most "rate my outfit" apps use one global idea of style. But style norms change **by country and by venue**:
the same outfit can be perfect in a Trondheim rock bar and wrong in a Thessaloniki cocktail club.

We do **not** hard-code rules per country. The agent **looks at real photos of the specific venue**
(from Google Maps), works out what its crowd wears (clothing only), reads reviews for dress-code or door
mentions, and compares your outfit with that. If the photos show too few guests, it falls back to general
knowledge and says so clearly with **low confidence**.

We compared dressme with outfit raters, occasion stylists, wardrobe planners and try-on apps
([docs/COMPETITION.md](docs/COMPETITION.md)). We found none that studies the real venue you are going to,
plans for every hour of your night, and shows its evidence and confidence.

You see the research happen live: *"Finding the venue…", "10 venue photos checked — 6 show people",
"Crowd here: relaxed indie, sneakers", "Checking weather 23:00–03:00…"*.

## Architecture

```mermaid
flowchart LR
    U[Browser<br/>static HTML/CSS/JS] -- "POST /api/check (form + photo)" --> API[FastAPI]
    API -- "SSE: steps + timing + result" --> U
    API --> R["1. Research, in parallel (asyncio)"]
    R --> T1[find_venue] --> P[(Google Places API New)]
    R --> T4[analyze_outfit]
    R --> T2[build_venue_style_profile]
    R --> T3[get_weather_window] --> OM[(Open-Meteo)]
    R --> T6[baseline_style<br/>only if few guests in photos]
    T2 --> PH[(Place Photos)]
    T2 & T4 & T6 --> GF[GEMINI_MODEL_FAST<br/>vision / perception<br/>structured JSON]
    T2 <--> DB[(SQLite<br/>profile cache 7 days,<br/>rate limits, request log)]
    R -- "all findings in one message" --> A["2. Agent: GEMINI_MODEL<br/>tools + answer schema<br/>max 3 calls"]
    A --> T5[search_wardrobe] --> W[(data/wardrobes: men / women)]
    A -- "final answer JSON" --> API
```

How one check works:
1. The browser sends the form to `POST /api/check`. The server checks the photo (max 8 MB, images only), shrinks it, and checks the daily limit per IP.
2. **Research, in parallel, in code** (asyncio). `find_venue` and `analyze_outfit` start together. As soon as the venue is known, `build_venue_style_profile` and `get_weather_window` run together. `baseline_style` runs only when the venue photos show fewer than 3 guests (or the venue is not found; then the weather uses the city's coordinates). Perception uses the **fast model** (`GEMINI_MODEL_FAST`).
3. Every step is shown on the page as it happens, with its time (Server-Sent Events).
   When those are done, the **wardrobe is searched in code** for the usual gaps (outer layer if the coldest hour is cold, shoes and the top or bottom at the crowd's formality).
4. **The agent** (`GEMINI_MODEL`) gets all findings in **one** message, plus the system prompt (`style_guide.md` included). Each request carries both the tools it may still use (`search_wardrobe`, `baseline_style`) **and** the final-answer JSON schema, so the model decides: answer now, or search for something else first. Normal case: **1 call**. Hard cap: 3 calls; the last one must answer.
5. **Guardrails in code** (`app/answer.py`) check the answer against the facts: exactly one main change (a second one becomes an alternative), alternatives never repeat it, unknown wardrobe ids are removed, the one change's photo must be the piece its text names (else no photo), wardrobe ids never appear in the text, the score must sit in the band set by the formality gap (outfit vs crowd), confidence is capped by the real evidence, and the evidence list starts with lines built from the facts ("7 of 10 venue photos show guests' clothing"). The page shows the total time and how many Gemini calls were used.
6. Follow-up questions go to `POST /api/chat` in the same session (1–2 main-model calls each).

### Gemini calls per check

| | Fast model (perception) | Main model (reasoning) |
|---|---|---|
| Venue already cached (normal demo case) | 1 (outfit) | 1, max 3 |
| Venue cached, but few guests in its photos | 1, or 2 if the baseline is not cached yet | 1, max 3 |
| New venue | 2 (venue photos + reviews, outfit) | 1, max 3 |
| New venue, few guests in photos | 3 (+ baseline, cached per city and venue type) | 1, max 3 |
| Follow-up question | 0 | 1–2 |
| Wardrobe import | 1 per new photo | 0 |

## Tools

| Tool | What it does | Data source |
|---|---|---|
| `find_venue(name, city)` | Finds the place: id, address, lat/lng, types, price level, rating, up to 5 reviews, photo references. Reports other matches. | Google Places API (New) Text Search, with FieldMask |
| `build_venue_style_profile(place_id)` | Downloads up to 10 venue photos (all that Places gives), asks Gemini which ones show guests and what they wear (formality 1–5, tops, bottoms, shoes, outerwear, colors, vibe), and scans reviews for dress code / door policy. Cached for 7 days. | Place Photos (New) + Gemini vision |
| `get_weather_window(lat, lng, start, end)` | Hourly weather in your time window: coldest "feels like" moment, rain chance, wind, and a "what to bring" hint. Clear message if the date is more than 16 days ahead. | Open-Meteo (free, no key) |
| `analyze_outfit(photo or text)` | Lists your garments (type, color, style, formality 1–5). Detects if the photo is **worn** (then it also comments on fit and proportions) or a **flat lay** (then it says fit cannot be judged). | Gemini vision |
| `search_wardrobe(needs)` | Finds items in your wardrobe that fix the gaps ("darker, more formal shoes", "warm outer layer"). Simple, explainable scoring. | `data/wardrobes/men.json`, `women.json` (or your own `data/wardrobe.json`) |
| `baseline_style(city, venue_type)` | Fallback when fewer than 3 venue photos show guests: typical style for this venue type in this city. Always **low confidence**. Cached. | Gemini |

Every tool is a plain Python function with typed (pydantic) input and output, and has unit tests that run without the LLM or the network.

## Run it locally

Needs Python 3.11 or newer.

```powershell
git clone <this repo>
cd dressme-outfit-check
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
copy .env.example .env          # then fill in your keys
uvicorn app.main:app --reload
```

Open http://localhost:8000.

Useful scripts:

```powershell
python scripts/try_venue.py "Blå" "Oslo"                    # tools 1-3: venue, crowd profile, weather
python scripts/try_agent.py "Blå" "Oslo" --text "grey hoodie, jeans, white sneakers" --ask "what about the black boots?"
python scripts/prewarm.py                                   # fill the cache for the demo venues
python scripts/pick_venues.py "cocktail bar" Trondheim     # rank venues by guests in their photos
python scripts/run_evals.py                                 # offline evaluation, 8 scenarios (no key needed)
python scripts/run_evals.py --mode real --max-calls 10      # the same against the real model
python scripts/record_replay.py "VOG CLUB Thessaloniki" Thessaloniki --id vog-women --wardrobe women --text "..."
node scripts/screenshots.mjs                                # screenshots from the demo replay (no AI calls)
python scripts/import_wardrobe.py                           # build wardrobe.json from your photos
pytest -q                                                   # run the tests (no keys or network needed)
```

### Your own wardrobe

1. Put 15–25 photos in `data/wardrobe_photos/`, one garment per photo.
2. Run `python scripts/import_wardrobe.py`. Gemini describes each photo once (name, type, color, style, formality, warmth), and small thumbnails are made.
   Use `--model gemini-3.1-flash-lite` to run it on a separate model (its own quota).
3. Fix anything by hand in `data/wardrobe.json`. A re-run keeps your edits and only adds new photos (`--force` redoes everything, `--prune` removes items whose photo is gone).

## Environment variables

| Name | Needed | What it is |
|---|---|---|
| `GEMINI_API_KEY` | yes | Google AI Studio key |
| `GEMINI_MODEL` | yes | Main model: agent reasoning and the final answer. A stable Gemini Flash model. Never hard-coded. |
| `GEMINI_MODEL_FAST` | no (falls back to `GEMINI_MODEL`) | Fast model for perception: venue photos + reviews, outfit, wardrobe import, baseline. For example `gemini-3.5-flash-lite`. Has its own quota. |
| `GEMINI_MODEL_FALLBACKS` | no | Comma list of main models to try in order when one is out of quota (429), e.g. `gemini-3.8-flash,gemini-3.6-flash,gemini-3.5-flash-lite`. |
| `GEMINI_MODEL_FAST_FALLBACKS` | no | The same for the fast model, e.g. `gemini-3.5-flash-lite,gemini-3.1-flash-lite`. |
| `GOOGLE_PLACES_API_KEY` | yes | Google Maps Platform key with *Places API (New)* enabled |
| `MAX_REQUESTS_PER_IP_PER_DAY` | no (default 10) | Outfit checks per visitor per day |
| `MAX_CHECKS_PER_DAY` | no (default 300) | Outfit checks per day for **all** visitors together (protects the Gemini quota). When reached, the page offers the recorded demo |
| `TRUSTED_PROXY_HOPS` | no (code default 0; the Docker image sets 1) | How many proxies sit in front of the app. The visitor IP is taken from that position in `X-Forwarded-For`, counted from the right, so visitors cannot fake it. `0` = no proxy |
| `GEMINI_THINKING_LEVEL` | no (default `low`) | Gemini thinking level for agent calls (`minimal`, `low`, `medium`, `high`). Empty = model default. Low keeps checks fast. |
| `DB_PATH` | no | Where the SQLite file lives (default `data/dressme.sqlite3`) |

Put them in `.env` locally. `.env` is never committed; `.env.example` shows the names.

## Limits and cost control

- **Per-IP daily limit** (default 10 checks), stored in SQLite as a salted hash, never as a raw IP. Friendly message when reached.
- **Global daily cap** (`MAX_CHECKS_PER_DAY`, default 300) so a busy day cannot use up the whole quota.
- **Max 3 main-model calls and 8 tool calls** per check, **2** main-model calls per follow-up, **10** follow-ups per session.
- Two models with **separate quotas**: perception on the fast model, reasoning on the main model.
- **Fallback chains:** when a model is out of quota (HTTP 429), the next model in its chain is used. Out-of-quota models are remembered in SQLite (per-minute limits for about a minute, daily limits until the daily reset at midnight Pacific time), so no request is wasted on them. `/api/health` lists them.
- Uploads: **max 8 MB**, images only; every photo is shrunk to 1024 px before it goes to Gemini. Venue photos are fetched at 800 px.
- Places requests use **FieldMask** so only the needed fields are requested and billed.
- The venue style profile is **cached for 7 days** per venue, so popular venues cost almost nothing after the first check. `scripts/prewarm.py` fills it before a demo.
- Timeouts and retries on every outside call. If one tool fails, the agent continues and says what is missing.
- Places returns at most 10 photos per venue, so the crowd profile uses up to 10 photos.

## Answer quality

`python scripts/run_evals.py` runs 8 scenarios with real cached crowd profiles (casual outfit at VOG CLUB,
the same outfit at Work-Work, a dressy outfit at a casual bar, a flat-lay photo, a venue with 1 of 10 people
photos, a −14 °C night, rain, summer venue photos). Each answer is checked for properties: one main change,
alternatives that differ from it, a score inside the evidence band, confidence no higher than the evidence,
no fit comments on a flat-lay photo, kind words. It checks the model's raw answer (to measure the prompt)
and the final answer after the guardrails (must always pass). Results go to `evals/results/`.

## Privacy

- The agent looks **only at clothing**. Prompts tell Gemini never to identify, describe or judge people, faces, bodies, age, gender or ethnicity.
- **Google photos and review texts are never written to disk.** They are kept only in the server's memory (a small recent-venues list), never on disk. We cache only our own derived text profile (for example "smart casual, dark colors, sneakers").
- Your outfit photo is kept in memory only during the research step, then dropped (also when the check fails). It is never stored.
- The request log has no images and no IP addresses: time, venue, city, duration, number of tool calls, outcome, and the number of AI calls or the error type.
- The page shows **"Venue data from Google Maps"** whenever Places data is used.

## Credits

- Venue data and photos: Google Maps Platform (Places API New). Shown live, never stored.
- Weather: [Open-Meteo](https://open-meteo.com/) (CC BY 4.0).
- Demo wardrobe photos: [Pixabay](https://pixabay.com/) contributors, listed one by one in [data/wardrobes/CREDITS.md](data/wardrobes/CREDITS.md).
- Flat-lay test photo: Ylanite on Pixabay, see [data/demo_outfits/README.md](data/demo_outfits/README.md).
- Fonts: Cormorant Garamond and Jost, SIL Open Font License, self-hosted in `static/fonts/` (see its LICENSE.md).
- AI: Google Gemini.

## License

Copyright © 2026 Konstantinos Diamantidis. **All rights reserved.** The source is public so the judges can
read it; it is not licensed for reuse. Third-party photos, fonts and data keep their own licences (see Credits).

## Deploy

See [DEPLOY.md](DEPLOY.md) for the Docker image and step-by-step BoxLite Cloud instructions (with idle-stop / wake-on-access on, to save credits).

## Project layout

```
app/
  main.py          FastAPI app: page, /api/check, /api/chat (SSE), /api/wardrobe, /api/health
  agent.py         agent loop, tool declarations, follow-ups
  answer.py        answer schema + guardrails (one change, score band, confidence cap, evidence)
  prompts.py       system prompt and nudges
  sessions.py      in-memory check sessions
  validation.py    form checks (dates, times, text limits)
  replays.py       demo replay of recorded real runs
  tools/           venue, venue_style, weather, outfit, wardrobe, baseline
  llm.py           Gemini client: structured output, retries
  http.py          httpx client: timeouts, retries
  db.py            SQLite: profile cache, rate limits, request log
  images.py        upload checks and resizing
static/            index.html, style.css, app.js (no build step)
data/              wardrobes/ (men, women + CREDITS.md), replays/, demo_venues.json
evals/             8 scenarios, stub answers, results
docs/              PROGRESS, VERIFICATION (what we tested), COMPETITION (market research), submission/
scripts/           try_venue, try_agent, prewarm, import_wardrobe, run_evals, record_replay
style_guide.md     general taste rules loaded into the system prompt (no country rules)
tests/             pytest, all external calls mocked
```

## Built during Agent Stack 48

All code in this repository was written during the Agent Stack 48 hackathon (lablab.ai), from an empty
folder, by a solo developer working with an AI coding assistant. The git history shows the work milestone
by milestone:

1. Project skeleton, FastAPI app, static page, health endpoint
2. Venue, venue style profile and weather tools + CLI, with mocked-HTTP tests
3. Outfit analysis, the Gemini function-calling agent loop and the structured final answer
4. Live SSE progress, the result card and follow-up chat
5. Wardrobe import from real photos, alternatives with item photos, baseline fallback
6. Cache prewarming for the demo venues
7. Slim Docker image and BoxLite deploy guide
8. Demo wardrobes from Pixabay (men and women)
9. Robustness: input checks, safe photo decoding, wrong-city warning, timeouts and fallbacks
10. Answer quality: guardrails in code and an offline evaluation with 8 scenarios
11. Demo replay of recorded real runs
12. Editorial UI redesign

Stack: Python, FastAPI, Google Gemini (`google-genai`, function calling + structured output + vision),
Google Places API (New), Open-Meteo, SQLite, vanilla HTML/CSS/JS.
