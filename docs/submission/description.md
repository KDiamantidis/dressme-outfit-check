# dressme — Outfit Check

**Track:** Specialized AI Agents · **Built during:** Agent Stack 48

## One line

Not "rate my outfit". dressme tells you if your outfit fits **this venue tonight**.

## Short description (for the form, under 255 characters)

An AI stylist agent that studies a real venue's Google Maps photos and reviews, the hourly weather and
your own wardrobe, then tells you if your outfit fits that place tonight, with one clear change.

## Long description

Style rules are not global. The same black jeans, white sneakers and grey hoodie are perfect in a rock bar
in Trondheim and too relaxed for a bouzoukia club in Thessaloniki. Outfit apps give one generic score.
They do not know where you are going.

dressme is a specialized agent for one question: *does my outfit fit the place I am going tonight?*

You give the venue, the city, the hours you will be out, and a photo or a few words about your outfit.
The agent then does the research a well-dressed local friend would do, live on the page:

1. **Finds the venue** on Google Maps and looks at up to ten of its photos. Only photos that show guests
   count. It works out how that crowd dresses (formality 1–5, shoes, colours, fit) and reads reviews for
   dress-code or door mentions.
2. **Checks the weather for every hour** you are out (Open-Meteo) and plans for the coldest one, usually
   the walk home.
3. **Reads your outfit** from the photo (worn or laid flat) or your words.
4. **Searches your wardrobe** and picks the **one change** with the biggest effect, plus alternatives,
   all from clothes you own, with photos.

The result is a venue-fit score, a verdict, the one change, alternatives, an hourly weather strip, the
evidence it used and an honest confidence level. You can ask follow-ups: *"What if I wear the boots?"*

Around the answer, built from the research it already did (no extra AI calls):

- **Why this score:** your formality and the crowd's on one 1–5 scale, the style of each, and whether
  you are ready for the coldest hour.
- **At the door:** what guest reviews say about the dress code or door policy, with "check with the venue".
- **Bring tonight:** a small checklist from the hourly forecast (coat, hat and gloves, umbrella), with times.
- **Under the hood:** research steps, venue photos looked at, reviews read, Gemini calls, time, cache.
- **Share card:** save the result as a clean image (venue, score, verdict, the one change). It never
  contains a photo of you.
- **Occasion (optional):** date, birthday, after work, club night or dinner shapes the advice (not the score).
- **Same outfit, two rooms:** two checks side by side. It can also be installed on a phone like an app.

### How we are different

We looked at outfit raters, occasion stylists, wardrobe planners and try-on apps (see `docs/COMPETITION.md`).
They are good at what they do: rating a look, organising a closet, trying clothes on. What we did not find
in any of them:

| | Outfit raters | Wardrobe planners | dressme |
|---|---|---|---|
| Knows the real place you are going | No (an occasion menu at most) | No | **Yes:** that venue's photos and reviews |
| Weather for the hours you are out | No | Today's weather in some | **Every hour of the night, coldest hour marked** |
| Uses your own clothes | Some | Yes | **Yes:** one change, with photos |
| Shows its evidence and how sure it is | A reason, no confidence | No | **Yes:** evidence list and a confidence level |

### Why it can be trusted

- **The score follows the evidence.** Code sets a score band from the formality gap between your outfit
  and this crowd; the model cannot score above it.
- **Honest confidence.** Few guests in the photos, summer pictures, or a place found in another city: it
  says so and confidence drops (high becomes medium). With too few photos it falls back to general knowledge, marked low confidence.
- **One change, really one.** Guardrails split "wear the coat and swap the shoes" and keep alternatives
  different from the main change.
- **Tested.** 543 automated tests (including contract tests on recorded Google Places and Open-Meteo
  responses, 20 parallel visitors, DST and midnight nights) and an evaluation of 8 scenarios (casual vs dressy venue,
  flat-lay photo, −14 °C night, rain, summer photos, no guests in photos) that checks properties of each answer.

### Technology

Google Gemini (two models: a fast one for vision, a main one for reasoning, with tools it can call for extra searches and a
structured answer schema, each with a fallback chain), Google Places API (New), Open-Meteo, FastAPI with
Server-Sent Events for the live research steps, SQLite cache (a venue's crowd profile is cached for 7 days,
so a cached check usually needs 2 Gemini calls), vanilla HTML/CSS/JS. Runs in one small Docker image (306 MB,
5.5 s cold start). A **demo replay** mode plays recorded real runs with their recorded step timing (long waits shortened) and no AI calls.

### Business value

**Who needs it.** Travellers, people new to a city, and anyone going somewhere for the first time: a club
abroad, a date, a work dinner. The question "what do people wear there?" today means asking a friend or
scrolling a venue's photos by hand. dressme does that research in about 5 seconds for a venue it has already studied (15 to 60 seconds when the AI service is busy).

**How it makes money (next steps, not built yet):**
1. **The missing piece.** When nothing in your wardrobe closes the gap, dressme already knows exactly
   what is missing ("dark, dressier shoes, for VOG CLUB, tonight, it is 7°"). That is a very high-intent
   moment for a retail partner link, shown *after* your own clothes, never instead of them.
2. **B2B "dress code" layer.** Venue crowd profiles (built from public photos, stored only as our own
   short text) can be sold as an API to city guides, hotel concierge apps, event and ticketing platforms:
   "what people wear here" is information no listing has today.
3. **Premium for regulars:** your own full wardrobe, saved venues, trip packing for several nights.

**Why it can be cheap.** The expensive part (studying a venue's photos) runs once and is cached for
7 days. After that a check needs one fast vision call (your outfit) and usually one reasoning call.
Daily caps per visitor and in total keep the cost bounded.

### Privacy

The agent is instructed to look only at clothing, never to judge faces, bodies, age or gender. Google photos and reviews are
never stored, only our own short text profile. Your outfit photo stays in memory during the research step and is
then dropped.

### Links

- Live demo: [BoxLite URL — to add]
- Recorded demo (no AI calls): [BoxLite URL]/?demo=1
- Code: [GitHub URL — to add]
- Video: [to add]
