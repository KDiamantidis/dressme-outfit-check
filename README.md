# dressme — Outfit Check

**Not "rate my outfit". dressme tells you if your outfit fits *this* venue tonight.**

A venue-aware AI stylist agent. Tell it where you are going, when, and what you plan to wear.
It studies what guests really wear at that place (from its Google Maps photos and reviews), the weather
for every hour you are out, how long you will be outside on the way there and home, and your wardrobe (your own clothes from photos, or a sample one). Then it gives you **one** clear change.

**A plug-in AI stylist agent: any fashion, wardrobe or try-on app can add venue-aware advice through our API.**
We found no app that researches the real venue, the weather for the whole night and your trip, with your own wardrobe.
The app on this page is one front end for the agent; the same check is a simple HTTP endpoint (see *[Use it in your app](#use-it-in-your-app-the-check-api)*).

**Live:** https://8000-d-316449364f4175344a444a6a.proxy.boxlite.ai · **Recorded demo (no AI calls):** https://8000-d-316449364f4175344a444a6a.proxy.boxlite.ai/?demo=1 · **Code:** https://github.com/KDiamantidis/dressme-outfit-check

A live check takes from a few seconds to about 3 minutes when the AI models are busy. To see the full flow instantly, open `/?demo=1` (recorded real runs).

Built for **Agent Stack 48** (lablab.ai), track *Specialized AI Agents*.

---

## What it does

You give:
- **Where:** the city first, then the venue, each picked from suggestions as you type (for example Oslo, then Blå)
- **When:** date, start time and end time with our own pickers: always 24-hour (00–23 : 00/15/30/45) and English, whatever the phone's language. A night can cross midnight (23:00 → 03:00).
- **About you (optional, saved only in your browser):** style (Menswear / Womenswear / Both) picks the sample wardrobe; an age range (18–24, 25–34, 35–44, 45+) tunes the advice. Sent with a check, never stored or logged on the server, never guessed from photos. It comes right after *When*, so the wardrobe panel and its suggestions follow the chosen style before you pick your outfit.
- **Your outfit, in any mix:** tap pieces in the wardrobe panel (a checkmark, and a removable *Tonight's outfit* row above the form), up to 10 photos (worn or laid flat, so shoes, bags and jewellery fit too), and/or a short text. All photos and words go into **one** fast analysis call; tapped pieces need none (they are already known).
- **Your wardrobe:** add your own clothes by photo (upload, or the phone camera), or use a sample wardrobe (82 menswear and 90 womenswear pieces, each photo labelled by hand with type, colour, formality, warmth, material, sleeves, length and fit; several close pieces on purpose, e.g. six black dresses)
- **Occasion (optional):** in your own words, for example *"my friend's birthday at a cocktail bar"*, or tap an idea (Night out, Date, Birthday, After work, Club night, Dinner) to fill the field
- **Getting there (optional):** where you are coming from (*Use my location*, or an address or area picked from suggestions) and how: walk, taxi or car, public transport

The agent researches live on the page and answers with one short result card, only what helps you decide:

1. **Your outfit's fit badge and a verdict:** the score (how well what you wear matches what people actually wear at *this* venue) in a small circle whose ring goes from red (0) through yellow (50) to green (100).
2. **Up to 3 complete looks.** Look 1 is the best fit, built around **the one change**; looks 2–3 are other good ways to dress for the same place, each with a plain intention (*"Elegant and taller: black dress + black heels"*). Each look has its own fit badge (labelled *estimated* once, quietly) and the full outfit piece by piece with photos: keep or new (top and bottom or a dress, shoes, outerwear only when the trip or the weather needs it, at most one accessory), one short reason per piece (*"Black heels: make you look taller and fit the dressy crowd here."*). When close pieces compete (three black dresses), one plain line says why this one won (*"Long sleeves: warmer for the walk home at −8°C"*), and **Also works** shows the others with their own small %. Under each look, **Other combinations** (folded, up to 3) swaps one or two pieces for the next-best ones, each with its %, so you see the range of options. Those extra % come from code, from the same ranking (formality for this crowd, warmth for the night and the trip, colour with what you keep, details, age range if given): the look's score minus 1.5 points per ranking point lost, never above the look and never under 60. Still one reasoning call per check. Code checks every look: real pieces only, no duplicates, scores 0–100, look 1 never below your score and the same as your score when the only change is for the cold, looks clearly different from each other and from what you wear. A look under 60 is never shown: fewer looks instead.
3. **Tonight's weather:** feels-like temperature for every hour you are out (the coldest hour is marked, rain chance per hour) and a **Bring tonight** checklist ("A warm winter coat — feels like −11° at 03:00"). With a trip, one line for the time outside: *"≈ 11 min outside walking home at 03:00, feels like −11°C → bring the coat."* A taxi door to door, or a venue round the corner, needs no coat, even on a cold night.
4. **What it is based on,** in one line: *"Based on 7 photos of guests at VOG CLUB Thessaloniki and tonight's forecast."* A **Why?** toggle opens at most 3 plain reasons (a door note from the reviews first, if there is one).

Then you can ask follow-up questions in the same chat: *"What if I wear the black boots?"*

Also on the page, with **no extra AI calls** (all in `static/app.js`):

- **Share card:** "Save as image" draws a 1080×1350 card in the browser (venue, score, verdict, the one change, the coldest hour). Nothing is uploaded and it never contains a photo of you.
- **Compare with another place** (opt-in, never automatic): a button under the result asks for a second venue (the same city and venue picker), runs **one** more check and shows both side by side under the title *"Which place fits your outfit better?"*, with one line on top: *"Your outfit fits Work-Work better. For VOG CLUB, swap your grey hoodie for your dark striped button-up shirt."*
- **Occasion (optional):** free text, sent as the visitor's own words in the **same single reasoning call** (no extra AI call). When the words name a known kind of night (birthday, date, after work, dinner, club), one short hint goes with them (for example "a dinner: the top half and the shoes matter most"); the score stays the fit with the crowd.
- **How it works** (`/about`): the four research steps, the numbers of your last check (time, research steps, venue photos and reviews looked at, AI calls, cached or fresh), privacy and sources.
- **Install as an app:** web app manifest + a network-first service worker (never serves old code when online; API calls are never cached).

The page keeps credits to one footer line: *Venue info: Google Maps · Weather: Open-Meteo · Sample photos: Pixabay*.

## Screenshots

| Live research steps | Result card | Follow-up chat |
|---|---|---|
| ![steps](docs/screenshots/03-live-steps.png) | ![card](docs/screenshots/05-result-card.png) | ![chat](docs/screenshots/06-chat.png) |

| City, then venue, with suggestions | Which place fits your outfit better? | My wardrobe |
|---|---|---|
| ![venue suggestions](docs/screenshots/21-venue-suggestions.png) | ![compare](docs/screenshots/14-compare.png) | ![mine](docs/screenshots/17-my-wardrobe.png) |

| Share card | Occasion in your words |
|---|---|
| ![share](docs/screenshots/15-share-card.png) | ![occasion](docs/screenshots/22-occasion.png) |

| Getting there (form) | The walk home (phone) |
|---|---|
| ![trip](docs/screenshots/18-getting-there.png) | ![walk home](docs/screenshots/19-mobile-trip.png) |

| Up to 3 looks | Looks on a phone | 24-hour time pickers |
|---|---|---|
| ![looks](docs/screenshots/27-looks.png) | ![looks on a phone](docs/screenshots/30-mobile-looks.png) | ![time](docs/screenshots/24-time-picker.png) |

| Tonight's outfit (tapped pieces) | Photos and words | About you |
|---|---|---|
| ![tonight](docs/screenshots/26-tonight-outfit.png) | ![wear](docs/screenshots/28-what-you-wear.png) | ![about you](docs/screenshots/25-about-you.png) |

Screenshots of checks come from the recorded real runs (13 Dec 2026), played back with no AI calls. The "My wardrobe"
screenshot uses the descriptions from a real run on three photos ([evals/results/own_wardrobe_real.md](evals/results/own_wardrobe_real.md)).

More in [docs/screenshots](docs/screenshots) (phone width, the "Based on" line with its reasons, the About page, the city list, the compare form).
The venue list in `21-venue-suggestions` is a mocked answer in the shape of a real one, so taking screenshots makes no Places call.

## Try it without a key: demo replay

**For judges: open `/?demo=1`** (live: https://8000-d-316449364f4175344a444a6a.proxy.boxlite.ai/?demo=1, or locally `http://localhost:8000/?demo=1`). The main page has no demo buttons; the replay
lives only at this link (and behind *Watch a recorded run* when the AI limit is reached). The form starts filled with the
first recording (Work-Work, Trondheim, walking from Bakklandet), so **Check my outfit** plays it. Then **Compare with another
place** → Thessaloniki → VOG CLUB plays the second recording side by side. In demo replay the city and venue suggestions come
from the recordings, so nothing calls Google.
It plays back **recorded real runs** (`data/replays/*.json`; the Work-Work one walks from Bakklandet, 0.7 km away) with their recorded step timing (long model waits are shortened to a few seconds), and makes
**no** Gemini or Google calls. A small **Demo** badge next to the score says so.
The six recordings were made on Sun 13 Dec 2026 (09:05–09:40 Oslo) with the final code, so their looks are the agent's own, checked in code, with "Other combinations", "Also works" and "why this one" computed in code as in a live check. When two places are compared, the demo plays the recording of the same outfit (the same tapped pieces or the same words): Work-Work walking (72) against VOG CLUB (40) with the same three pieces. An older recording without looks would get them built in code (`app/replays.py` → `outfit_plan.looks_for_replay`, `"suggested_by": "code"`).
Record a new one with a real key: `python scripts/record_replay.py "Work-Work" Trondheim --id work-work-walk --title "Work-Work, Trondheim" --pick top-black-graphic-hoodie,bottom-black-jeans,shoes-white-canvas-sneakers --style menswear --travel walk --from Bakklandet --ask "What if I wear the black leather boots instead?"` (`--from` takes an area name, never a home address).

## Where: city first, then the venue

1. **City.** Type 2 letters: suggestions from Open-Meteo's free geocoder (name, region, country), 300 ms after you stop typing. Pick one; its point is kept for the weather and the venue search.
2. **Venue.** Opens once a city is picked. Suggestions from **Google Places Autocomplete (New)**, biased to that city (a 15 km circle), with a **session token** per search. Each row shows the name and a short address, so you can be sure it is the right place. Google also returns each place's distance from the city: places within 60 km come first, and far ones only show when nothing near matches (marked "151 km away").
3. **Picked a venue:** the check uses its place id directly (Place Details, with the same session token, which closes the session), so there is **no text search**. Typed a name without picking: the text search runs, as before.

- Keyboard and touch: arrow keys move through the list, Enter picks, Escape closes, a tap picks. ARIA combobox + listbox, so screen readers announce the options. Fonts are 17 px, so phones do not zoom in.
- **The Places key stays on the server:** the browser calls `GET /api/suggest/venue`, our server calls Google. City suggestions go through `GET /api/suggest/city`.
- **Limits:** 40 suggestion requests a minute per visitor (both fields), and for venues `MAX_AUTOCOMPLETE_PER_IP_PER_DAY` (default 150) per visitor and `MAX_AUTOCOMPLETE_PER_DAY` (default 3000) for everyone. Answers are cached for 10 minutes, and a cached answer does not count. At a limit, the list stops and the page says to type the full name; the check still works.
- If the city is not in the geocoder (or it is down), the city is used as typed, the venue field opens without suggestions, and the text search runs.

## Getting there (optional)

A taxi door to door at −10 °C needs no coat; a 20-minute walk home at 03:00 does. So the form has two optional questions:

- **Where are you coming from?** *Use my location* (the browser asks for permission), or type: full addresses, areas and places are suggested (Places Autocomplete New, biased to the venue's city, nearest first, through our server like the venue field). The picked place's point comes from Place Details asking for the `location` field only. If nothing is picked, or Google fails, the typed words go to Open-Meteo's free geocoder (the match nearest the venue wins). Starting-point suggestions are sent as POST (never in a URL or access log), not cached, and count against the same caps as venue suggestions.
- **How are you getting there?** Walk / Taxi or car / Public transport. Tap a chosen one again to clear it.

All in code (`app/tools/travel.py`), **no extra Gemini call** (a picked address costs one cheap Place Details call):

| | Minutes outside, each way |
|---|---|
| Walk | straight-line distance (haversine) at 5 km/h × 1.3 for the streets |
| Taxi or car | 2 (door to car, car to door) |
| Public transport | 7 walking to and from the stop + the wait (5 min, 10 min from 22:00 to 06:00); walking if that is quicker |
| Queue | if the venue's reviews mention a queue or a line outside: ≈ 15 min more on arrival, and the line says so |

The way there is counted at the start time, the way home at the end time, each with the feels-like temperature of that hour.
That decides the coat: 5 minutes or less outside needs none, even when it is cold; up to 15 minutes needs one step lighter;
longer needs the full coat for the temperature. The coat search in the wardrobe follows it, and the agent gets the minutes and
temperatures (never a location) in the same single reasoning call. If the way home is the hard part, it says so.

- Nothing given: nothing changes (the coat follows the coldest hour, as before).
- No way chosen: walking is assumed up to 2 km; further away, the research steps ask you to pick one.
- A starting point more than 50 km away (another city): the trip is not counted, and the research steps say so.
- **Privacy:** the browser rounds the location to a ~200 m grid before sending it, and the server rounds again. It is used once
  for the distance, then dropped from the check: never stored, never logged, never sent to the AI, never kept in your browser.
  An area name you type goes only to the Open-Meteo geocoder.

## Wardrobes: your own, or a sample

Above the wardrobe you choose **My wardrobe** or **Sample wardrobe**. Which sample (men's, women's or both mixed) follows the style in **About you**; with no style set it is the mixed one. Tap any piece, mine or sample, to wear it tonight.

### My wardrobe

- **Upload photos** (several at once) or **Take a photo** (opens the phone camera, `capture="environment"`). One piece per photo.
- The browser shrinks each photo, then `POST /api/wardrobe/item` describes it with **one fast-model call**
  (`app/tools/garment.py`: name, type, colour, style, formality 1–5, warmth 1–5) and sends back the piece with a 320 px thumbnail.
- Each piece shows as a card: change its name or type, or remove it.
- **10 pieces per visitor per day** (the same rate limiter as the checks), plus a global daily cap. Files that are not images do not count; a failed AI call is given back.
- **Name vs photo:** if you rename or retype a piece so it clearly disagrees with what the photo analysis saw (another kind of garment, or another main colour: a black hoodie called "White t-shirt"), the card says *"The photo looks like a black cotton hoodie. Keep your name?"* with **Keep** / **Undo**. Close ones never warn (top ↔ outerwear, navy ↔ blue, black ↔ charcoal). The rule is in `static/conflict.js`; what the photo showed is kept with the piece in your browser.
- **Privacy:** your pieces and their photos are kept **only in your browser** (localStorage). A check sends the pieces *without* photos; they live in that check's in-memory session (1 hour). The server never writes the upload to disk: it is read in memory and dropped after the call.
- If My wardrobe is empty, the check uses the sample wardrobe you picked and says so in one line.
- The guardrails accept only ids from the wardrobe of that check, so the one change is always a piece you added.

### Sample wardrobes

**Sample wardrobes use free photos from Pixabay.**

| Wardrobe | Pieces | From casual to dressy |
|---|---|---|
| Men (`data/wardrobes/men/`) | 82 | tees, hoodies, knits, jeans in four shades, sneakers … check and dotted shirts, suit jackets, black, grey, navy and camel overcoats, puffers, oxfords, loafers, ties |
| Women (`data/wardrobes/women/`) | 90 | tees, knits, jeans, sneakers … six black dresses (lace, long-sleeve lace, beaded, satin, shift, printed), red, coloured and evening dresses, skirts, wool coats, puffers, ankle boots, heels |
| Both (`set=both`) | the two together, each piece once | |

- `scripts/fetch_pixabay.py` downloads each photo **once** (max 600 px, stored in the repo, no hotlinking),
  caches searches for 24 h and keeps the request rate low. 125 photos are used (some pieces appear in both wardrobes and share a photo; some are crops of one piece from a shop shelf or flat lay, faces left out, any brand name blurred; 12 plain pieces are colour variants of another photo, e.g. a black version of a red shift dress, noted in the credits). Every piece has a photo.
- Every item's fields (name, type, color, style, formality 1–5, warmth 1–5, and the details material, sleeves, length, fit) were **written by hand** after
  looking at the photo. No AI was used. Photos with a person's face or more than one garment were skipped.
- Author and Pixabay page for every photo: [data/wardrobes/CREDITS.md](data/wardrobes/CREDITS.md).
- For developers: `python scripts/import_wardrobe.py` builds `data/wardrobe.json` from a folder of photos
  (wardrobe `mine` in `scripts/try_agent.py ... --wardrobe mine`), with the same analyser as the page.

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
knowledge, keeps its confidence low, and says so: *"Based on what people usually wear at places like …"*.

We compared dressme with outfit raters, occasion stylists, wardrobe planners and try-on apps
([docs/COMPETITION.md](docs/COMPETITION.md)). We found no app that researches the real venue, the weather for
the whole night and your trip, with your own wardrobe. Those apps are good at other things (organising a closet,
trying clothes on), which is why dressme is built to plug into them rather than replace them.

You see the research happen live: *"Finding the venue…", "10 venue photos checked — 6 show people",
"Crowd here: relaxed indie, sneakers", "Checking weather 23:00–03:00…"*.

## Use it in your app: the check API

dressme's agent is meant to be built into apps that already dress people: fashion shops, wardrobe apps,
virtual try-on apps. They have the clothes; the agent adds *"does this fit the place you are going tonight?"*.
The page in this repo uses exactly the same endpoint, so there is nothing extra to run.

**`POST /api/check`** · `multipart/form-data` · answers with Server-Sent Events (`text/event-stream`).
Call it from your server (the app sets no CORS headers).

| Field | Required | What |
|---|---|---|
| `venue`, `city` | yes | Venue name (max 120 characters) and city (max 80) |
| `date`, `start`, `end` | yes | `YYYY-MM-DD`, `HH:MM`, `HH:MM` (24-hour; `end` before `start` means after midnight). Weather covers the next 16 days |
| `outfit_text` | one of these three | The outfit in words (max 1000 characters) |
| `photo` | one of these three | Outfit photos, repeat the field: up to 10, JPG/PNG/WebP (no HEIC yet), max 8 MB each. All go into one fast vision call |
| `picked` | one of these three | JSON list of wardrobe piece ids worn tonight (max 8): no AI needed for them |
| `wardrobe`, `my_items` | no | `men`, `women` or `both` (sample wardrobes), or `mine` with `my_items`: a JSON list of your pieces, up to 60, e.g. `{"id": "my-a1b2c3", "type": "shoes", "name": "Black loafers", "color": "black", "style": "leather", "formality": 4, "warmth": 2}` (`type`: top, bottom, dress, shoes, outerwear, accessory; formality and warmth 1–5) |
| `style`, `age` | no | `menswear` / `womenswear` / `both`; `18-24` / `25-34` / `35-44` / `45+`. Never stored or logged |
| `occasion` | no | Free text, max 120 characters |
| `travel_mode`, `origin_text` or `origin_lat` + `origin_lng` | no | `walk` / `taxi` / `transit` and a starting point: an address or area, or a point (rounded to ~200 m, used once, never stored) |
| `place_id` | no | A Google place id, to skip the text search |

```bash
curl -N https://<your-host>/api/check \
  -F venue=Work-Work -F city=Trondheim -F date=2026-12-13 -F start=23:00 -F end=03:00 \
  -F wardrobe=men -F style=menswear -F travel_mode=walk -F origin_text=Bakklandet \
  -F 'picked=["top-black-graphic-hoodie","bottom-black-jeans","shoes-white-canvas-sneakers"]'
```

The stream is one JSON object per `data:` line: `start`, then `step` events (the live research), then one
`result`, then `done`. A failure is an `error` event. Shortened from the real run recorded on 13 Dec 2026
(`data/replays/work-work-walk.json`):

```json
{"type": "step", "tool": "find_venue", "text": "Found Work-Work — Munkegata 58, 7011 Trondheim, Norway"}
{"type": "result", "data": {
  "session_id": "63967494f61147449d866574c72b4735",
  "answer": {
    "fit_score": 72,
    "verdict": "Great casual vibe — just add a warm coat and sturdy boots for the freezing walk",
    "main_change": {"change": "Add your cream puffer jacket for the 11-minute walk in sub-zero weather",
                    "wardrobe_item_id": "outer-cream-puffer"},
    "weather": {"summary": "-7°C, feels like -11°C at 23:00, dry",
                "bring": "Feels like -11°C for your 11-minute walk: bring a warm coat, scarf, and winter boots."},
    "evidence": ["4 of 10 venue photos show guests' clothing.", "Formality: your outfit 1/5, this crowd 2/5."],
    "confidence": "medium"
  },
  "looks": [{"intention": "Warm and stylish: current outfit + cream puffer + black boots", "score": 74,
             "pieces": [{"slot": "outerwear", "keep": false, "main": true, "item_id": "outer-cream-puffer",
                         "why": "Essential warmth for the 11-minute walk in feels-like -11°C weather."}]}],
  "weather": {"hours": [{"time": "2026-12-13T23:00", "temp_c": -7.1, "feels_like_c": -11.3, "rain_probability": 0}]},
  "travel": {"mode": "walk", "there": {"at": "23:00", "minutes": 11, "feels_like_c": -11.3}}
}}
```

`session_id` lets you ask follow-ups: `POST /api/chat` with JSON `{"session_id": "...", "message": "What if I wear the boots?"}` (same SSE stream, max 500 characters, 10 per check, kept for 1 hour).

**Errors** are JSON with an HTTP status: `{"error": "Please give the venue name and the city.", "code": "input"}`
(400 input, 413 photo too big, 429 `limit` or `quota` when a daily cap is reached).

**Limits** (the same as on the page): 10 checks per IP a day and 300 in all (`MAX_REQUESTS_PER_IP_PER_DAY`,
`MAX_CHECKS_PER_DAY`). A live check takes from a few seconds to about 3 minutes when the AI models are busy. To see the full flow instantly, open `/?demo=1` (recorded real runs). There are no
API keys or accounts yet: for a partner this would be the next step, not something built today.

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
    R --> T7[plan_travel<br/>in code, optional] --> GEO[(Open-Meteo geocoder)]
    T2 --> PH[(Place Photos)]
    T2 & T4 & T6 --> GF[GEMINI_MODEL_FAST<br/>vision / perception<br/>structured JSON]
    T2 <--> DB[(SQLite<br/>profile cache 7 days,<br/>rate limits, request log)]
    R -- "all findings in one message" --> A["2. Agent: GEMINI_MODEL<br/>tools + answer schema<br/>max 3 calls"]
    A --> T5[search_wardrobe] --> W[(your pieces from the browser,<br/>or data/wardrobes: men / women)]
    A -- "final answer JSON" --> API
```

How one check works:
1. The browser sends the form to `POST /api/check`. The server checks the photo (max 8 MB, images only), shrinks it, and checks the daily limit per IP.
2. **Research, in parallel, in code** (asyncio). `find_venue` and `analyze_outfit` start together. As soon as the venue is known, `build_venue_style_profile` and `get_weather_window` run together. `nearby_crowd_profile`, then `baseline_style` if needed, run only when the venue photos show fewer than 3 guests (or the venue is not found; then the weather uses the city's coordinates). Perception uses the **fast model** (`GEMINI_MODEL_FAST`).
3. Every step is shown on the page as it happens, with its time (Server-Sent Events).
   If a trip was given, the **minutes outside** on the way there and home are worked out in code, with the feels-like temperature at those times (see *Getting there*).
   When those are done, the **wardrobe is searched in code** for the usual gaps (outer layer if the coldest hour is cold, or, with a trip, if the time outside needs one; shoes, the top or bottom at the crowd's formality, and accessories). Similar pieces are **ranked in code** (`app/outfit_plan.py`), in this order of weight: (a) formality closest to the crowd, (b) warmth against the night (trip minutes and coldest hour), (c) colour and style with the pieces you keep (neutrals go with anything, two strong colours clash, the crowd's colours count), (d) details (wool or long sleeves on a cold night, never shorts or sandals). Only the **top 3 per type** go to the model, each with its reason.
   **Photo and words:** with both a photo and a description, the same fast-model call lists the garments as the photo shows them and compares them with the words. On a clear mismatch (checked again in code) the result says one line: *"Your photo looks like a black hoodie, not a white t-shirt. I used the photo."*
4. **The agent** (`GEMINI_MODEL`) gets all findings in **one** message, plus the system prompt (`style_guide.md` included). Each request carries both the tools it may still use (`search_wardrobe`, `baseline_style`) **and** the final-answer JSON schema, so the model decides: answer now, or search for something else first. Normal case: **1 call**. Hard cap: 3 calls; the last one must answer.
5. **Guardrails in code** (`app/answer.py`, `app/outfit_plan.py`) check the answer against the facts: the full outfit uses real ids of the right type, includes the one change, has outerwear only when needed, at most one accessory, a dress instead of top and bottom, and fills any slot the model left out with what you wear; the suggested score is never below your score; exactly one main change (a second one becomes an alternative), alternatives never repeat it, unknown wardrobe ids are removed, the one change's photo must be the piece its text names (else no photo), wardrobe ids never appear in the text, the score must sit in the band set by the formality gap (outfit vs crowd), confidence is capped by the real evidence, and the evidence list starts with lines built from the facts ("7 of 10 venue photos show guests' clothing"). The page shows one "Based on …" line built from the same facts; `/about` shows the total time and how many Gemini calls were used.
6. Follow-up questions go to `POST /api/chat` in the same session (1–2 main-model calls each).

### Gemini calls per check

| | Fast model (perception) | Main model (reasoning) |
|---|---|---|
| Venue already cached (normal demo case) | 1 (outfit: all photos and words together; 0 when you only tapped pieces) | 1, max 3 |
| Venue cached, but few guests in its photos | 1, or 2 if the nearby places (or the baseline) are not cached yet | 1, max 3 |
| New venue | 2 (venue photos + reviews, outfit) | 1, max 3 |
| New venue, few guests in photos | 3 (+ nearby places, cached per area and type; + baseline only if that fails) | 1, max 3 |
| Follow-up question | 0 | 1–2 |
| Adding a piece to My wardrobe | 1 per photo | 0 |

## Tools

| Tool | What it does | Data source |
|---|---|---|
| `find_venue(name, city)` | Finds the place: id, address, lat/lng, types, price level, rating, up to 5 reviews, photo references. Reports other matches. When the venue was picked from the suggestions, the place id is looked up directly instead (no text search). | Google Places API (New): Place Details by id, or Text Search; both with FieldMask |
| `build_venue_style_profile(place_id)` | Downloads up to 10 venue photos (all that Places gives), asks Gemini which ones show guests and what they wear (formality 1–5, tops, bottoms, shoes, outerwear, colors, vibe), and scans reviews for dress code / door policy. Cached for 7 days. | Place Photos (New) + Gemini vision |
| `get_weather_window(lat, lng, start, end)` | Hourly weather in your time window: coldest "feels like" moment, rain chance, wind, and a "what to bring" hint. Clear message if the date is more than 16 days ahead. | Open-Meteo (free, no key) |
| `analyze_outfit(photos and/or text)` | Lists your garments (type, color, style, formality 1–5). Detects if the photo is **worn** (then it also comments on fit and proportions) or a **flat lay** (then it says fit cannot be judged). | Gemini vision |
| `search_wardrobe(needs)` | Finds items in your wardrobe that fix the gaps ("darker, more formal shoes", "warm outer layer"). Simple, explainable scoring. | Your pieces (sent from your browser with the check) or `data/wardrobes/men`, `women` |
| `plan_travel(mode, origin, venue, start, end)` | Optional. Minutes outside on the way there and home, the feels-like temperature then, and the coat that needs (none for a few minutes). A queue in the reviews adds time. Plain code, not offered to the model. | Place Details, `location` only (picked address), or the Open-Meteo geocoder (typed area) |
| `nearby_crowd_profile(venue)` | Fallback when fewer than 3 venue photos show guests: 2–3 places of the same primary type within ~2 km (one Places Nearby Search, most reviewed first), their photos (max 10 per place, 20 in all) in **one** fast-model call. **Medium confidence**, one line in "Why?": *"Few photos of guests here, so I looked at 2 similar places nearby: X and Y."* Cached per ~1 km area and type for 7 days. | Places Nearby Search + Place Photos + Gemini vision |
| `baseline_style(city, venue_type)` | Last fallback, when the nearby places do not help either: typical style for this venue type in this city. Always **low confidence**. Cached. | Gemini |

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
python scripts/import_wardrobe.py                           # build wardrobe.json from a folder of photos
node scripts/render_docs.mjs                                # cover.png + slide PNGs (then build_slides.py --pdf)
pytest -q                                                   # run the tests (no keys or network needed)
```

### A wardrobe from a folder (developers)

On the page, use **My wardrobe**. For scripts and evals you can also build `data/wardrobe.json` from a folder:

1. Put 15–25 photos in `data/wardrobe_photos/`, one garment per photo.
2. Run `python scripts/import_wardrobe.py`. Gemini describes each photo once (name, type, color, style, formality, warmth), and small thumbnails are made.
   Use `--model gemini-3.1-flash-lite` to run it on a separate model (its own quota).
3. Fix anything by hand in `data/wardrobe.json`. A re-run keeps your edits and only adds new photos (`--force` redoes everything, `--prune` removes items whose photo is gone).

## Environment variables

| Name | Needed | What it is |
|---|---|---|
| `GEMINI_API_KEY` | yes | Google AI Studio key |
| `GEMINI_MODEL` | yes | Main model: agent reasoning and the final answer. A stable Gemini Flash model. Never hard-coded. |
| `GEMINI_MODEL_FAST` | no (falls back to `GEMINI_MODEL`) | Fast model for perception: venue photos + reviews, outfit, My wardrobe photos, baseline. For example `gemini-3.5-flash-lite`. Has its own quota. |
| `GEMINI_MODEL_FALLBACKS` | no | Comma list of main models to try in order when one is out of quota (429), e.g. `gemini-3.8-flash,gemini-3.6-flash,gemini-3.5-flash-lite`. |
| `GEMINI_MODEL_FAST_FALLBACKS` | no | The same for the fast model, e.g. `gemini-3.5-flash-lite,gemini-3.1-flash-lite`. |
| `GOOGLE_PLACES_API_KEY` | yes | Google Maps Platform key with *Places API (New)* enabled |
| `MAX_REQUESTS_PER_IP_PER_DAY` | no (default 10) | Outfit checks per visitor per day |
| `MAX_AUTOCOMPLETE_PER_IP_PER_DAY` | no (default 150) | Venue suggestions (Places Autocomplete) per visitor per day. Cached answers do not count |
| `MAX_AUTOCOMPLETE_PER_DAY` | no (default 3000) | Venue suggestions for all visitors together per day |
| `MAX_CHECKS_PER_DAY` | no (default 300) | Outfit checks per day for **all** visitors together (protects the Gemini quota). When reached, the page offers the recorded demo |
| `TRUSTED_PROXY_HOPS` | no (code default 0; the Docker image sets 1) | How many proxies sit in front of the app. The visitor IP is taken from that position in `X-Forwarded-For`, counted from the right, so visitors cannot fake it. `0` = no proxy |
| `GEMINI_THINKING_LEVEL` | no (default `low`) | Gemini thinking level for agent calls (`minimal`, `low`, `medium`, `high`). Empty = model default. Low keeps checks fast. |
| `DB_PATH` | no | Where the SQLite file lives (default `data/dressme.sqlite3`) |

Put them in `.env` locally. `.env` is never committed; `.env.example` shows the names.

## Limits and cost control

- **Per-IP daily limit** (default 10 checks), stored in SQLite as a salted hash, never as a raw IP. Friendly message when reached.
- **Global daily cap** (`MAX_CHECKS_PER_DAY`, default 300) so a busy day cannot use up the whole quota.
- **My wardrobe:** 10 new pieces per visitor per day (one fast call each), with its own global daily cap.
- **Max 3 main-model calls and 8 tool calls** per check, **2** main-model calls per follow-up, **10** follow-ups per session.
- Two models with **separate quotas**: perception on the fast model, reasoning on the main model.
- **Fallback chains:** when a model is out of quota (HTTP 429), the next model in its chain is used. Out-of-quota models are remembered in SQLite (per-minute limits for about a minute, daily limits until the daily reset at midnight Pacific time), so no request is wasted on them. `/api/health` lists them.
- Uploads: **max 8 MB**, images only; every photo is shrunk to 1024 px before it goes to Gemini. Venue photos are fetched at 800 px.
- Places requests use **FieldMask** so only the needed fields are requested and billed.
- **Venue suggestions** go through our server (the key never reaches the browser), with session tokens, a 10-minute cache, 40 requests a minute per visitor and daily caps (see *Where*). A venue picked from the list skips the text search.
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
- **Getting there:** your location (shared, or the point of a picked address) is rounded to about 200 m before use (a shared location already in the browser), used once for the distance, then dropped. It is never stored, logged or sent to the AI; the AI gets only minutes and temperatures.
- **My wardrobe** lives in your browser. Photos of your clothes are read once in memory and never stored on the server; checks send your pieces without photos, and they stay only in that check's session.
- The request log has no images and no IP addresses: time, venue, city, duration, number of tool calls, outcome, and the number of AI calls or the error type.
- The page footer credits Google Maps, Open-Meteo and Pixabay in one line; full sources are on `/about`.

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
  main.py          FastAPI app: page, /about, /api/check, /api/chat (SSE), /api/suggest/city, /api/suggest/venue, /api/wardrobe, /api/wardrobe/item, /api/health
  agent.py         agent loop, tool declarations, follow-ups
  answer.py        answer schema + guardrails (one change, score band, confidence cap, evidence)
  outfit_plan.py   ranks similar wardrobe pieces (top 3 per type), checks up to 3 looks and their scores, adds other combinations, "why this one" and "Also works" with their %
  prompts.py       system prompt and nudges
  sessions.py      in-memory check sessions
  validation.py    form checks (dates, times, text limits)
  replays.py       demo replay of recorded real runs
  tools/           venue, venue_style, weather, outfit, wardrobe, garment (one clothing photo), baseline, travel (the trip), suggest (city and venue suggestions)
  llm.py           Gemini client: structured output, retries
  http.py          httpx client: timeouts, retries
  db.py            SQLite: profile cache, rate limits, request log
  images.py        upload checks and resizing
static/            index.html, about.html, style.css, app.js, conflict.js, about.js (no build step)
data/              wardrobes/ (men, women + CREDITS.md), replays/, demo_venues.json
evals/             8 scenarios, stub answers, results
docs/              PROGRESS, VERIFICATION (what we tested), COMPETITION (market research), submission/
scripts/           try_venue, try_agent, prewarm, import_wardrobe, run_evals, record_replay, screenshots, render_docs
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
13. Decluttered page (only what helps you decide), How it works on `/about`, and My wardrobe from your own photos
14. Getting there: minutes outside on the way there and home decide the coat (in code, no extra AI call)
15. Form for real users: city then venue with suggestions (Places Autocomplete through our server), occasion in your own words, comparison only on request

Stack: Python, FastAPI, Google Gemini (`google-genai`, function calling + structured output + vision),
Google Places API (New), Open-Meteo, SQLite, vanilla HTML/CSS/JS.
