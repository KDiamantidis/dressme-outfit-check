"""Run the full agent from the command line and print the progress + final JSON.

    python -u scripts/try_agent.py "Blå" "Oslo" --text "grey hoodie, light jeans, white running shoes"
    python scripts/try_agent.py "Blå" "Oslo" --photo my_outfit.jpg --date 2026-12-12
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import agent  # noqa: E402
from app.images import to_jpeg  # noqa: E402
from scripts.try_venue import next_saturday  # noqa: E402


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("venue")
    ap.add_argument("city")
    ap.add_argument("--date", default=next_saturday())
    ap.add_argument("--start", default="23:00")
    ap.add_argument("--end", default="03:00")
    ap.add_argument("--text", default="")
    ap.add_argument("--wardrobe", default="men", choices=["men", "women", "mine"])
    ap.add_argument("--photo")
    ap.add_argument("--ask", help="A follow-up question after the answer")
    args = ap.parse_args()

    img = to_jpeg(Path(args.photo).read_bytes()) if args.photo else None
    s = agent.new_session(agent.CheckRequest(args.venue, args.city, args.date, args.start, args.end, args.text, img, wardrobe=args.wardrobe))
    t0 = time.time()

    def emit(e):
        if e["type"] == "step":
            print(f"[{time.time() - t0:5.1f}s] {'  ✓ ' if e.get('done') else '… '}{e['text']}")

    payload = agent.run_check(s, emit)
    print(json.dumps(payload["answer"], indent=2, ensure_ascii=False))
    print(f"tool calls: {payload['tool_calls']}, items: {list(payload['items'])}")
    print(f"gemini calls: {payload['llm_calls']}, total {payload['timing']['total_ms'] / 1000:.1f}s")
    for t in payload["timing"]["steps"]:
        print(f"  {t['step']:<28} {t['ms'] / 1000:5.1f}s")
    if args.ask:
        out = agent.run_followup(s, args.ask, emit)
        print("\nQ:", args.ask, "\nA:", out["reply"], "| new score:", out["updated_fit_score"])
        print(f"gemini calls: {out['llm_calls']}, {out['timing']['total_ms'] / 1000:.1f}s")


if __name__ == "__main__":
    main()
