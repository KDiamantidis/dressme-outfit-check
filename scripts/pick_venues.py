"""Pick demo venues: the venue whose photos show the most guests, per city.

    python scripts/pick_venues.py "cocktail bar" Trondheim Thessaloniki

For each city: Places Text Search for the venue type, take the 5 venues with the most ratings,
download their photos small (400 px), and ask the FAST model in ONE call per city which photos
show guests' clothing. Prints a ranking. Uses 1 fast-model call per city. Stores nothing.
"""

from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pydantic import BaseModel, Field  # noqa: E402

from app import http, llm  # noqa: E402
from app.images import to_jpeg  # noqa: E402
from app.tools import venue as venue_mod  # noqa: E402

FIELDS = "places.id,places.displayName,places.formattedAddress,places.userRatingCount,places.rating,places.photos,places.primaryType"


class PhotoMark(BaseModel):
    photo_id: str = Field(description="The label of the photo, e.g. 'V2-P7'")
    shows_guests: bool = Field(description="True only if the clothing of at least one guest is clearly visible")


class Marks(BaseModel):
    photos: list[PhotoMark]


SYSTEM = (
    "You check photos from venue listings. For each labelled photo, say only whether the clothing of at "
    "least one guest is clearly visible. Food, drinks, empty rooms, logos, menus, staff and performers do "
    "not count. Never identify or describe people."
)


def search(kind: str, city: str, n: int) -> list[dict]:
    resp = http.request(
        "POST", venue_mod.SEARCH_URL, headers=venue_mod._headers(FIELDS),
        json={"textQuery": f"{kind} in {city}", "maxResultCount": 20},
    )
    places = resp.json().get("places") or []
    places = [p for p in places if p.get("photos")]
    places.sort(key=lambda p: p.get("userRatingCount") or 0, reverse=True)
    return places[:n]


def screen_city(kind: str, city: str, n: int) -> list[dict]:
    places = search(kind, city, n)
    jobs = [(vi, pi, ph["name"]) for vi, p in enumerate(places, 1) for pi, ph in enumerate(p["photos"][:10], 1)]

    def fetch(job):
        vi, pi, name = job
        try:
            return vi, pi, to_jpeg(venue_mod.download_photo(name, max_width_px=400), max_side=400, quality=70)
        except Exception as exc:
            print(f"  photo V{vi}-P{pi} failed: {exc}")
            return vi, pi, None

    with ThreadPoolExecutor(max_workers=8) as pool:
        photos = [x for x in pool.map(fetch, jobs) if x[2]]

    parts: list = [f"{len(photos)} labelled photos from {len(places)} venues in {city}."]
    for vi, pi, jpeg in photos:
        parts += [f"Photo V{vi}-P{pi}:", llm.image_part(jpeg)]
    marks = llm.generate_structured(parts, Marks, system=SYSTEM, temperature=0.0, model="fast")
    guests = {m.photo_id for m in marks.photos if m.shows_guests}

    ranking = []
    for vi, p in enumerate(places, 1):
        mine = [f"V{vi}-P{pi}" for v, pi, _ in photos if v == vi]
        ranking.append({
            "venue": p["displayName"]["text"],
            "address": p.get("formattedAddress"),
            "place_id": p["id"],
            "ratings": p.get("userRatingCount"),
            "photos": len(mine),
            "photos_with_guests": sum(1 for x in mine if x in guests),
        })
    ranking.sort(key=lambda r: (r["photos_with_guests"], r["ratings"] or 0), reverse=True)
    return ranking


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("kind", help="e.g. 'cocktail bar' or 'night club'")
    ap.add_argument("cities", nargs="+")
    ap.add_argument("-n", type=int, default=5, help="Venues per city (default 5)")
    args = ap.parse_args()

    usage = llm.start_usage()
    result = {}
    for city in args.cities:
        print(f"\n== {args.kind} in {city}")
        ranking = screen_city(args.kind, city, args.n)
        for r in ranking:
            print(f"  {r['photos_with_guests']:>2}/{r['photos']} photos with guests  {r['venue']} "
                  f"({r['ratings']} ratings) — {r['address']}")
        result[city] = ranking
    print(f"\nGemini calls: fast={usage['fast']} main={usage['main']} {usage['models']}")
    print(json.dumps({c: r[0] for c, r in result.items()}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
