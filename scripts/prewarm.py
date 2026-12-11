"""Fill the venue style cache for the demo venues, so the live demo is fast.

    python scripts/prewarm.py                      # venues from data/demo_venues.json
    python scripts/prewarm.py "Blå|Oslo" "Some Bar|Trondheim"
    python scripts/prewarm.py --force              # rebuild even if cached

The cache keeps only our derived text profile (7 days). Run it again on demo day.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import DATA_DIR  # noqa: E402
from app.tools.baseline import baseline_style  # noqa: E402
from app.tools.venue import find_venue  # noqa: E402
from app.tools.venue_style import build_venue_style_profile  # noqa: E402

DEMO_FILE = DATA_DIR / "demo_venues.json"


def load_demo_venues(args: list[str]) -> list[tuple[str, str]]:
    if args:
        out = []
        for a in args:
            name, _, city = a.partition("|")
            if not city:
                raise SystemExit(f"Use the form 'Venue|City', got: {a}")
            out.append((name.strip(), city.strip()))
        return out
    data = json.loads(DEMO_FILE.read_text(encoding="utf-8"))
    return [(v["venue"], v["city"]) for v in data["venues"]]


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("venues", nargs="*", help="'Venue|City' pairs (default: data/demo_venues.json)")
    ap.add_argument("--force", action="store_true", help="Rebuild profiles even if cached")
    args = ap.parse_args()

    ok = 0
    venues = load_demo_venues(args.venues)
    for name, city in venues:
        t0 = time.time()
        print(f"\n== {name}, {city}")
        try:
            v = find_venue(name, city)
            print(f"   found: {v.name} — {v.address} ({len(v.photo_names)} photos)")
            p = build_venue_style_profile(v.place_id, use_cache=not args.force, on_progress=lambda m: print("   " + m))
            state = "from cache" if p.from_cache else "new"
            print(f"   profile ({state}): {p.photos_with_people}/{p.photos_used} photos with people, confidence {p.confidence}")
            if p.crowd:
                print(f"   crowd: {p.crowd.vibe} — {p.crowd.summary}")
            if p.needs_baseline:
                vtype = (v.primary_type or (v.types[0] if v.types else "bar")).replace("_", " ")
                b = baseline_style(city, vtype)
                print(f"   (few people in photos) baseline for {vtype} in {city}: {b.crowd.vibe}")
            ok += 1
        except Exception as exc:  # keep going with the next venue
            print(f"   FAILED: {exc}")
        print(f"   {time.time() - t0:.1f}s")
    print(f"\nDone: {ok} of {len(venues)} venues ready.")


if __name__ == "__main__":
    main()
