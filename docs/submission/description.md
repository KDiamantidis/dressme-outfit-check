# dressme — Outfit Check

**Track:** Specialized AI Agents · **Built during:** Agent Stack 48

## One line

Not "rate my outfit". dressme tells you if your outfit fits **this venue tonight**.

A plug-in AI stylist agent: any fashion, wardrobe or try-on app can add venue-aware advice through our API.

## Short description (for the form, under 255 characters)

A plug-in AI stylist agent: it studies a real venue's photos and reviews, the hourly weather, your trip and
your wardrobe, and says if your outfit fits tonight. Any fashion app can add it via our API.

## Long description

Style rules are not global. The same black jeans, white sneakers and grey hoodie are perfect in a rock bar
in Trondheim and too relaxed for a bouzoukia club in Thessaloniki. Outfit apps give one generic score.
They do not know where you are going.

dressme is a specialized agent for one question: *does my outfit fit the place I am going tonight?*

You give the venue, the city, the hours you will be out (24-hour pickers; a night can run past midnight), a
few optional words about you, and your outfit in any mix: pieces you tap in your wardrobe, up to 10 photos (worn
or laid flat, so shoes, bags and jewellery fit too), and a few words.
Your wardrobe is your own clothes, added by photo (upload or phone camera), or a sample wardrobe (82 menswear and
90 womenswear pieces, labelled by hand, with close pieces on purpose: six black dresses). **About you** (optional, saved only in your browser): style (Menswear, Womenswear or Both) picks
the sample wardrobe, and an age range tunes the advice. It is never stored or logged on our server, and
never guessed from photos.
The agent then does the research a well-dressed local friend would do, live on the page:

1. **Finds the venue** on Google Maps and looks at up to ten of its photos. Only photos that show guests
   count. It works out how that crowd dresses (formality 1–5, shoes, colours, fit) and reads reviews for
   dress-code or door mentions. If fewer than 3 photos show guests, it looks at 2–3 similar places nearby
   (same type, within about 2 km, most reviewed first; at most 20 photos, one AI call) and says so in one
   line: *"Few photos of guests here, so I looked at 2 similar places nearby: X and Y."*
2. **Checks the weather for every hour** you are out (Open-Meteo) and plans for the coldest one, usually
   the walk home. If you say where you are coming from and how (walk, taxi or car, public transport), it
   counts your **minutes outside** on the way there and home, in code: a taxi door to door needs no coat even
   at −10 °C; 20 minutes walking home at 03:00 does.
3. **Reads your outfit**: all photos and your words in one fast AI call; pieces you tapped in the wardrobe
   are already known, so they need no AI at all. With a photo and words, the photo wins for type and
   colour, and a clear mismatch gets one line: *"Your photo looks like a black hoodie, not a white
   t-shirt. I used the photo."*
4. **Searches your wardrobe**: similar pieces are ranked in code (formality closest to the crowd, warmth
   for the night, colour with what you keep, then details, and a small nudge for the age range if you gave
   one), and only the top 3 per type go to the AI. It picks the **one change** with the biggest effect and
   up to **3 complete looks**, all from clothes you own.

The result card shows only what helps you decide: your outfit's fit badge (*40* in a ring that goes from red
at 0 through yellow to green at 100) and a one-line verdict, then up to **3 looks**: look 1 is the best fit,
built around the one change; looks 2 and 3 are other good ways to dress for the same place, each with a
plain intention (*"Elegant and taller: black dress + black heels"*). Each look shows its estimated fit badge
and the full outfit piece by piece with photos (keep or new, one short reason per piece). When close pieces
compete, one line says why this one won (*"Long sleeves: warmer for the walk home at −8°C"*) and **Also works**
shows the others with their own %. Under each look, **Other combinations** (up to 3) swap one or two pieces,
each with its %, computed in code from the same ranking, so there is still one reasoning call per check.
Nothing under 60 is ever shown: fewer looks instead. Then the weather for every hour with a **Bring tonight** checklist, and one
line on what it is based on (*"Based on 7 photos of guests at VOG CLUB Thessaloniki and tonight's forecast"*)
with a **Why?** toggle for up to 3 plain reasons. You can ask follow-ups: *"What if I wear the boots?"*

Also on the page:

- **My wardrobe:** add your clothes by photo (several at once, or the phone camera). One fast AI call per photo
  describes the piece; you can rename it, change its type or remove it (a name that clearly disagrees with
  the photo gets *"The photo looks like a black hoodie. Keep your name?"* with Keep / Undo). Up to 10 new pieces a day. Your pieces
  and their photos stay in your browser; nothing is stored on the server.
- **Share card:** save the result as a clean image (venue, score, verdict, the one change, the coldest hour). It
  never contains a photo of you.
- **Getting there (optional):** *Use my location*, or an address or area picked from suggestions, and how you travel. One line on the result:
  *"≈ 11 min outside walking home at 03:00, feels like −11°C → bring the coat."* A queue in the reviews adds time.
  No extra AI call; your location is rounded to about 200 m, used once and never stored or sent to the AI.
- **City first, then the venue,** picked from suggestions as you type: cities from Open-Meteo's free geocoder,
  venues from Google Places Autocomplete near that city, with the name and a short address so you know it is the
  right place. A picked venue is looked up by its id, with no text search. The Places key stays on our server.
- **Occasion (optional), in your own words:** *"my friend's birthday at a cocktail bar"*, or tap an idea (Date,
  Birthday, Dinner…) to fill the field. It goes into the same single reasoning call and shapes the advice, not the score.
- **Compare with another place (on request):** a button under the result asks for a second venue, runs one more
  check and shows both side by side: *"Which place fits your outfit better?"* with one line on top, e.g. *"Your
  outfit fits Work-Work better. For VOG CLUB, swap your black graphic hoodie for your black V-neck sweater."*
- It can also be installed on a phone like an app.
- **How it works** (a separate page): the research steps and the numbers of your last check (time, photos and
  reviews looked at, AI calls, cache).

### How we are different

We looked at outfit raters, occasion stylists, wardrobe planners and try-on apps (see `docs/COMPETITION.md`).
They are good at what they do: rating a look, organising a closet, trying clothes on. We found no app that
researches the real venue, the weather for the whole night and your trip, with your own wardrobe. That is why
dressme is built to plug into those apps, not to replace them:

| | Outfit raters | Wardrobe planners | dressme |
|---|---|---|---|
| Knows the real place you are going | No (an occasion menu at most) | No | **Yes:** that venue's photos and reviews |
| Weather for the hours you are out | No | Today's weather in some | **Every hour of the night, coldest hour marked** |
| Uses your own clothes | Some | Yes | **Yes:** add them by photo; one change, with its photo |
| Says what the advice is based on | A reason | No | **Yes:** one "Based on …" line, plain reasons on request |

### Why it can be trusted

- **The score follows the evidence.** Code sets a score band from the formality gap between your outfit
  and this crowd; the model cannot score above it.
- **Honest about evidence.** Few guests in the photos, summer pictures, or a place found in another city: it
  says so and its confidence drops. With too few guests it looks at similar places nearby (confidence medium);
  only if that fails too does it fall back to general knowledge (confidence low), and the page says
  *"Based on what people usually wear at places like …"*.
- **One change, really one.** Guardrails split "wear the coat and swap the shoes", keep alternatives
  different from the main change, and accept only pieces from the wardrobe of that check.
- **The looks are checked too.** Real pieces only, no duplicates, right types, the one change always in
  look 1, a coat only when the trip or the weather needs one, at most one accessory, scores 0–100, look 1
  never below your score, looks clearly different from each other, none under 60. Still ONE reasoning call
  per check.
- **Tested.** 661 automated tests (including contract tests on recorded Google Places and Open-Meteo
  responses, 20 parallel visitors, DST and midnight nights) and an evaluation of 8 scenarios (casual vs dressy venue,
  flat-lay photo, −14 °C night, rain, summer photos, no guests in photos) that checks properties of each answer.

### Technology

Google Gemini (two models: a fast one for vision, a main one for reasoning, with tools it can call for extra searches and a
structured answer schema, each with a fallback chain), Google Places API (New), Open-Meteo, FastAPI with
Server-Sent Events for the live research steps, SQLite cache (a venue's crowd profile is cached for 7 days,
so a cached check usually needs 2 Gemini calls), vanilla HTML/CSS/JS. Runs in one small Docker image (306 MB,
5.5 s cold start). A **demo replay** mode plays recorded real runs with their recorded step timing (long waits shortened) and no AI calls.

### Business value

**A plug-in AI stylist agent: any fashion, wardrobe or try-on app can add venue-aware advice through our API.**
Fashion shops, wardrobe apps and virtual try-on apps already know the clothes. What they cannot say is whether
those clothes fit the place you are going tonight. dressme's agent adds exactly that, with one request: the
check endpoint this app itself uses (`POST /api/check`, documented with a JSON example and its limits in the
README). Today it is open and capped per visitor; API keys for partners are the next step.

**Who it helps.** Travellers, people new to a city, and anyone going somewhere for the first time: a club
abroad, a date, a work dinner. The question "what do people wear there?" today means asking a friend or
scrolling a venue's photos by hand. dressme does that research for you. A live check takes from a few seconds to about 3 minutes when the AI models are busy. To see the full flow instantly, open /?demo=1 (recorded real runs).

**How it makes money (next steps, not built yet):**
1. **Per-check pricing for partner apps.** A shop, wardrobe or try-on app pays per check it runs through the API.
2. **The missing piece.** When nothing in your wardrobe closes the gap, dressme already knows exactly
   what is missing ("dark, dressier shoes, for VOG CLUB, tonight, it is 7°"). That is a very high-intent
   moment for a retail partner link, shown *after* your own clothes, never instead of them.
3. **"Dress code" layer for other apps.** Venue crowd profiles (built from public photos, stored only as our
   own short text) can also help city guides, hotel concierge apps, event and ticketing platforms: we did not
   find "what people wear here" in the listings we looked at.
4. **Premium for regulars:** your wardrobe synced across devices, saved venues, trip packing for several nights.

**Why it can be cheap.** The expensive part (studying a venue's photos) runs once and is cached for
7 days. After that a check needs one fast vision call (your outfit) and usually one reasoning call. Adding a
piece to your wardrobe is one fast call, once.
Daily caps per visitor and in total keep the cost bounded.

### Privacy

The agent is instructed to look only at clothing, never to judge faces, bodies, age or gender. Google photos and reviews are
never stored, only our own short text profile. Your outfit photo stays in memory during the research step and is
then dropped. Photos of your own clothes are read once and kept only in your browser. Your starting point is rounded to
about 200 m, used once for the distance, then dropped.

### Links

- Live demo: https://8000-d-445a71514a325a6667564871.proxy.boxlite.ai
- Recorded demo for judges (no AI calls, no key): https://8000-d-445a71514a325a6667564871.proxy.boxlite.ai/?demo=1 (the form starts filled: press
  **Check my outfit**, then **Compare with another place** → Thessaloniki → VOG CLUB)
- Code: https://github.com/KDiamantidis/dressme-outfit-check
- Video: [to add]
