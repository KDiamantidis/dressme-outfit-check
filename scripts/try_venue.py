"""Try tools 1-3 from the command line.

    python scripts/try_venue.py "Blå" "Oslo"
    python scripts/try_venue.py "Blå" "Oslo" --date 2026-12-12 --start 23:00 --end 03:00 --no-cache
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.tools.venue import find_venue  # noqa: E402
from app.tools.venue_style import build_venue_style_profile  # noqa: E402
from app.tools.weather import get_weather_window, make_window  # noqa: E402


def next_saturday() -> str:
    d = date.today()
    return (d + timedelta(days=(5 - d.weekday()) % 7)).isoformat()


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("venue")
    ap.add_argument("city")
    ap.add_argument("--date", default=next_saturday(), help="YYYY-MM-DD (default: next Saturday)")
    ap.add_argument("--start", default="23:00")
    ap.add_argument("--end", default="03:00")
    ap.add_argument("--no-cache", action="store_true", help="Rebuild the venue style profile")
    args = ap.parse_args()

    print(f"Finding {args.venue}, {args.city} …")
    v = find_venue(args.venue, args.city)
    print(f"  {v.name} — {v.address}  ({v.lat:.4f}, {v.lng:.4f})")
    print(f"  types: {', '.join(v.types[:5])} | price: {v.price_level} | rating: {v.rating}")
    print(f"  {len(v.photo_names)} photos, {len(v.reviews)} reviews")
    for m in v.other_matches:
        print(f"  other match: {m.name} — {m.address}")

    print("\nBuilding the venue style profile …")
    profile = build_venue_style_profile(v.place_id, on_progress=lambda m: print("  " + m), use_cache=not args.no_cache)
    print(json.dumps(profile.model_dump(exclude={"created_at"}), indent=2, ensure_ascii=False))

    start, end = make_window(args.date, args.start, args.end)
    print(f"\nWeather {start} → {end} …")
    w = get_weather_window(v.lat, v.lng, start, end)
    if not w.available:
        print("  " + w.message)
    else:
        for h in w.hours:
            print(f"  {h.time[11:16]}  {h.temp_c:>5}°C  feels {h.feels_like_c:>5}°C  rain {h.rain_probability:>3}%  wind {h.wind_kmh} km/h")
        print(f"  Coldest (feels like): {w.min_feels_like_c}°C at {w.coldest_time}")
        print(f"  Bring: {w.bring}")
        if w.message:
            print("  Note: " + w.message)


if __name__ == "__main__":
    main()
