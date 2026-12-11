# Build: dressme Outfit Check — venue-aware AI stylist agent

You are building a hackathon project from scratch in this empty folder. I am a solo developer.
Hackathon: Agent Stack 48 (lablab), Track "Specialized AI Agents". Submission closes Sunday 13 Dec 2026, 16:00 Oslo time.
All code must be written now, during the hackathon. Commit often with clear messages so the history shows the work.
Git identity: `git config user.email "kociama@cs.duth.gr"` and `git config user.name "Konstantinos Diamantidis"`.
My laptop: Windows, 16 GB RAM, no GPU. Use simple English in all UI text and the README.

## 1. What the product does

The user gives:
- where they are going: venue name + city (e.g. "Blå, Oslo"),
- when: date, start time, end time (e.g. Saturday 23:00–03:00),
- their outfit: a photo (or a short text description).

The agent researches, then answers:
1. **Venue fit**: how well the outfit matches what people actually wear at THIS venue (score 0–100 + short reasons).
2. **Weather**: the coldest/wettest moment between start and end time, and what to bring (e.g. "4°C at 03:00 with rain → bring a jacket").
3. **Changes**: one clear main change, plus 2–3 alternatives from the user's wardrobe.
4. **Evidence + confidence**: what it based the answer on (e.g. "6 of 14 venue photos showed people", "2 reviews mention a dress code") and a confidence level (high/medium/low).

Key idea (this is what makes us different from simple "rate my outfit" apps): style norms change by country and by venue. We do not hard-code rules per country. The agent looks at real photos of the specific venue and learns what its crowd wears. The same outfit can get a different answer in Trondheim and in Thessaloniki.

## 2. Stack (do not change without asking me)

| Part | Choice |
|---|---|
| Language | Python 3.11+ |
| Backend | FastAPI + uvicorn |
| LLM + vision | Google Gemini via the `google-genai` SDK. Model name from env var `GEMINI_MODEL` (I will set a stable Flash model; never hard-code a preview model). Use structured JSON output (response schema) for every analysis step. |
| Venue data | Google Places API (New): Text Search (New) + Place Photos (New). REST with `httpx`. Use FieldMask headers and request only the fields we need. |
| Weather | Open-Meteo forecast API (free, no key), hourly: temperature_2m, apparent_temperature, precipitation_probability, precipitation, wind_speed_10m; `timezone=auto`. |
| Storage | SQLite (venue style profile cache, request log, rate limits) |
| Frontend | One static page (HTML + CSS + vanilla JS) served by FastAPI. No React, no build step. |
| Deploy | Docker image, later deployed on BoxLite Cloud (I have small credits; the image must be small and the app light). |

No GPU, no model training, no local models. All heavy work is done by Gemini through the API.

Env vars (read from `.env` locally; NEVER commit `.env`; add `.env.example` with empty values):
`GEMINI_API_KEY`, `GEMINI_MODEL`, `GOOGLE_PLACES_API_KEY`, `MAX_REQUESTS_PER_IP_PER_DAY` (default 10).

## 3. Agent design

Implement a real agent loop with Gemini function calling (max 8 tool calls per request, then it must answer).
The system prompt describes the normal plan, but the model decides the order and can skip steps (e.g. no photo → skip outfit vision; no venue found → fallback).

Tools (each is a plain Python function with typed input/output, unit-testable without the LLM):

1. `find_venue(name, city)` → place_id, display name, address, lat/lng, types, price level, rating, up to 5 reviews, photo references. If several matches, pick the best and report the others.
2. `build_venue_style_profile(place_id)` →
   - check SQLite cache first (cache our own derived text profile only, 7-day expiry, keyed by place_id);
   - otherwise download up to 15 venue photos (maxWidthPx ~800), send them to Gemini in one or a few calls, and ask it to:
     - mark which photos show people and their clothes (ignore food, empty rooms, logos),
     - describe ONLY clothing: formality 1–5, typical tops/bottoms/shoes/outerwear, colors, overall vibe;
   - also scan reviews for dress code / door policy mentions;
   - return a structured profile with `photos_used`, `photos_with_people`, `confidence`.
   - Privacy: never identify, describe or store faces or people. Do not store Google photos or reviews on disk; keep only our derived profile text.
3. `get_weather_window(lat, lng, start, end)` → hourly rows in the window, min temp, min "feels like", max rain probability, max wind, and a short "what to bring" hint. Open-Meteo only forecasts ~16 days ahead: handle dates outside that range with a clear message.
4. `analyze_outfit(image or text)` → structured list of garments (type, color, style, formality 1–5) + overall formality.
   Accept BOTH kinds of photo: (a) a person wearing the outfit (e.g. mirror selfie) and (b) the garments laid out flat with no person. Detect which kind it is. For (a) also comment on fit and proportions; for (b) say that fit cannot be judged.
5. `search_wardrobe(needs)` → items from `data/wardrobe.json` that fix the gaps (e.g. "darker, more formal shoes", "warm outer layer").
6. `baseline_style(city, venue_type)` → fallback when fewer than 3 venue photos show people: ask Gemini for typical norms for this venue type in this city/country and mark confidence = low.

Final answer: structured JSON (`verdict`, `fit_score`, `reasons[]`, `main_change`, `alternatives[]` with wardrobe item ids, `weather` block, `evidence[]`, `confidence`), which the UI renders as a result card. Then the user can ask follow-up questions in the same chat ("what if I wear the black boots?").

Taste: create `style_guide.md` with clear, general rules (color harmony, proportions, fit, shoes, matching formality to venue, layering for cold nights). Load it into the system prompt. Keep it short and practical. It must NOT contain country rules; country/venue taste comes from the venue photos.

## 4. Live progress in the UI

Stream agent steps to the page with Server-Sent Events, e.g.:
"Finding the venue…", "Looking at 14 venue photos — 6 show people…", "Crowd here: casual, dark colors, sneakers…", "Checking weather 23:00–03:00…", "Comparing with your outfit…".
Judges must SEE that this is an agent doing research, not a chatbot guessing.

## 5. Wardrobe (my real clothes)

The demo wardrobe is MY real clothes. I will put 15–25 photos (one garment per photo) in `data/wardrobe_photos/`.
Write `scripts/import_wardrobe.py`: for each photo, ask Gemini for a structured item (id, name, type, color, style, formality 1–5, warmth 1–5) and write `data/wardrobe.json` (keep the image path). It must be re-runnable and let me fix items by hand afterwards.
Until my photos are ready, use a small placeholder `wardrobe.json` (~10 items) so development is not blocked.
Show the wardrobe with thumbnails in a small side panel; alternatives in the result card show the item photos.

## 6. Safety, limits, cost

- Rate limit per IP (`MAX_REQUESTS_PER_IP_PER_DAY`) using SQLite; friendly message when reached.
- Max upload 8 MB, images only; resize before sending to Gemini.
- Timeouts and retries on all external calls; if one tool fails, the agent continues and says what is missing.
- Log each request (no images, no personal data) for debugging.
- Show "Venue data from Google Maps" attribution in the UI when Places data is used.

## 7. Page design

Fashion-house look, not tech/NASA: ivory background (#F3EEE6), near-black text, Bodoni Moda (headings) + Jost (body) from Google Fonts, thin lines, lots of white space, one result card. Mobile friendly. Brand: "dressme — Outfit Check". Inputs: venue + city, date, start/end time, photo upload (or text), then chat below.

## 8. Deliverables and order of work

Work in this order. After each milestone: run it, show me how to test it, commit, and wait for my OK.

1. Project skeleton, `.gitignore`, `.env.example`, FastAPI app with the static page, health endpoint.
2. Tools 1–3 (venue, venue style profile, weather) + a CLI script `scripts/try_venue.py "Blå" "Oslo"` that prints the profile and weather. Unit tests with mocked HTTP.
3. Tool 4 (outfit analysis) + the agent loop + final JSON answer.
4. UI with SSE progress and the result card; follow-up chat.
5. Wardrobe + alternatives; fallback baseline.
6. `scripts/prewarm.py` to fill the cache for the demo venues (I will give you 2–3 venues: one in Trondheim, one in Thessaloniki).
7. Dockerfile (slim image), and step-by-step BoxLite deploy instructions for me (keep idle-stop / wake-on-access ON to save credits). Do not create any BoxLite box yourself without asking me.
8. README in simple English: what it does, why it is different, architecture diagram (text/mermaid), tools, how to run locally, env vars, limits, privacy notes, and a section "Built during Agent Stack 48".

Ask me before adding any new paid service, new dependency that is heavy, or changing the stack. If something is unclear, ask a short question instead of guessing.
