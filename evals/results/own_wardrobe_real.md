# My wardrobe: real fast-model check (12 Dec 2026)

Three real clothing photos (the Pixabay sample photos) sent through `POST /api/wardrobe/item` on a local server,
with a hard budget of 3 fast calls and 0 main calls (`GEMINI_CALL_BUDGET="fast=3,main=0"`).

| Photo | Name | Type | Colour | Style | Formality | Warmth | Thumbnail |
|---|---|---|---|---|---|---|---|
| px-947395 (jacket on a hook) | Black faux leather biker jacket | outerwear | black | edgy, biker, casual | 2 | 3 | 7 KB |
| px-4792212 (dress on a hanger) | Black embellished dress | dress | black | elegant, party, sleeveless | 4 | 2 | 3 KB |
| px-2202191 (boots) | Brown leather boots | shoes | brown | casual, rugged, leather | 2 | 4 | 9 KB |

Call log (one attempt each, no retries):

```
2026-12-12T16:47:48+00:00	fast	gemini-3.5-flash-lite	2.3	ok
2026-12-12T16:47:50+00:00	fast	gemini-3.5-flash-lite	1.5	ok
2026-12-12T16:47:52+00:00	fast	gemini-3.5-flash-lite	1.4	ok
```

No file was written on the server (`data/wardrobe_photos/` stayed empty); the thumbnails went back to the browser.
