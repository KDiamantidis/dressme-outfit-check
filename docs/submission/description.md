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

### Why it can be trusted

- **The score follows the evidence.** Code sets a score band from the formality gap between your outfit
  and this crowd; the model cannot score above it.
- **Honest confidence.** Few guests in the photos, summer pictures, or a place found in another city: it
  says so and confidence drops. With too few photos it falls back to general knowledge, marked low confidence.
- **One change, really one.** Guardrails split "wear the coat and swap the shoes" and keep alternatives
  different from the main change.
- **Tested.** 180+ unit tests and an evaluation of 8 scenarios (casual vs dressy venue, flat-lay photo,
  −14 °C night, rain, summer photos, no guests in photos) that checks properties of every answer.

### Technology

Google Gemini (two models: a fast one for vision, a main one for reasoning with function calling and a
structured answer schema, each with a fallback chain), Google Places API (New), Open-Meteo, FastAPI with
Server-Sent Events for the live research steps, SQLite cache (a venue's crowd profile is cached for 7 days,
so a cached check needs 2 Gemini calls), vanilla HTML/CSS/JS. Runs in one small Docker image (306 MB,
5.5 s cold start). A **demo replay** mode plays recorded real runs with their real timing and no AI calls.

### Business value

- **For people:** less doubt before a night out, especially when travelling or going somewhere new.
- **For fashion retail:** the missing item is a perfect, high-intent moment ("you need warm, dressier
  shoes for VOG CLUB tonight"): a natural place for partner recommendations, next to the user's own clothes.
- **For venues and city guides:** a "what people wear here" layer that no listing has today.
- **Low cost per check:** cached venues need one vision call and one reasoning call.

### Privacy

The agent looks only at clothing, never at faces, bodies, age or gender. Google photos and reviews are
never stored, only our own short text profile. Your outfit photo stays in memory during the check and is
then dropped.

### Links

- Live demo: [BoxLite URL — to add]
- Recorded demo (no AI calls): [BoxLite URL]/?demo=1
- Code: [GitHub URL — to add]
- Video: [to add]
