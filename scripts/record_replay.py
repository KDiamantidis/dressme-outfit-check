"""Record a REAL check (and follow-up questions) for the demo replay (?demo=1). Costs real Gemini calls.

    python scripts/record_replay.py "Work-Work" "Trondheim" --text "black jeans, white sneakers, grey hoodie" \\
        --wardrobe men --ask "What if I wear the black leather boots?" --id work-work-men --title "Work-Work, Trondheim"

Writes data/replays/<id>.json with every event and its real time, plus the follow-up answers.
Every Gemini call is logged to evals/results/real_calls.log.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import agent  # noqa: E402
from app.images import MAX_OUTFIT_PHOTOS, to_jpeg  # noqa: E402
from app.replays import REPLAY_DIR  # noqa: E402
from app.tools.wardrobe import picked_items  # noqa: E402
from app.validation import validate_check  # noqa: E402

CALL_LOG = ROOT / "evals" / "results" / "real_calls.log"


def oslo_now() -> datetime:
    return datetime.now(timezone.utc) + timedelta(hours=1)  # CET (December)


def recorder():
    t0 = time.perf_counter()
    events: list[dict] = [{"t": 0, "event": {"type": "start"}}]

    def emit(e: dict) -> None:
        events.append({"t": int((time.perf_counter() - t0) * 1000), "event": json.loads(json.dumps(e, default=str))})
        if e["type"] == "step":
            print(f"[{events[-1]['t'] / 1000:5.1f}s] {'  ✓ ' if e.get('done') else '… '}{e['text']}")
    return events, emit


def log_calls(what: str, payload: dict) -> None:
    CALL_LOG.parent.mkdir(parents=True, exist_ok=True)
    with CALL_LOG.open("a", encoding="utf-8") as f:
        c = payload.get("llm_calls", {})
        f.write(f"{oslo_now():%Y-%m-%d %H:%M} {what} main={c.get('main')} fast={c.get('fast')} "
                f"models={c.get('models')} {payload.get('timing', {}).get('total_ms', 0) / 1000:.1f}s\n")


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("venue")
    ap.add_argument("city")
    ap.add_argument("--id", required=True)
    ap.add_argument("--title", required=True)
    ap.add_argument("--order", type=int, default=50, help="Position in the demo list (lower first)")
    ap.add_argument("--date", default=(oslo_now()).date().isoformat())
    ap.add_argument("--start", default="23:00")
    ap.add_argument("--end", default="03:00")
    ap.add_argument("--text", default="")
    ap.add_argument("--photo", action="append", default=[], help="Outfit photo (worn or flat lay); up to 10")
    ap.add_argument("--pick", default="", help="Sample wardrobe ids tapped as tonight's outfit, comma separated")
    ap.add_argument("--style", default="", choices=["", "menswear", "womenswear", "both"], help="About you: style")
    ap.add_argument("--age", default="", choices=["", "18-24", "25-34", "35-44", "45+"], help="About you: age range")
    ap.add_argument("--occasion", default="", help="The occasion, in the visitor's words")
    ap.add_argument("--wardrobe", default="men", choices=["men", "women"])
    ap.add_argument("--ask", action="append", default=[], help="Follow-up question (repeatable)")
    ap.add_argument("--travel", default="", choices=["", "walk", "taxi", "transit"], help="How they get there")
    ap.add_argument("--from", dest="origin_text", default="",
                    help="Starting area by name (geocoded with Open-Meteo). Never pass a real home address")
    args = ap.parse_args()

    form = validate_check(args.venue, args.city, args.date, args.start, args.end, args.text)
    imgs = [to_jpeg(Path(p).read_bytes()) for p in args.photo[:MAX_OUTFIT_PHOTOS]]
    picked = picked_items(json.dumps([x.strip() for x in args.pick.split(",") if x.strip()]))
    session = agent.new_session(agent.CheckRequest(
        form.venue, form.city, form.date, form.start, form.end, form.outfit_text, images=imgs, picked=picked,
        style=args.style, age=args.age, occasion=args.occasion,
        wardrobe=args.wardrobe, notes=list(form.notes),
        travel_mode=args.travel, origin_text=args.origin_text))

    events, emit = recorder()
    payload = agent.run_check(session, emit)
    log_calls(f"replay {args.id} check", payload)
    a = payload["answer"]
    print(f"\n{a['fit_score']} / 100 ({a['confidence']}): {a['verdict']}\n  -> {a['main_change']['change']}")

    chats = []
    for q in args.ask:
        chat_events, chat_emit = recorder()
        out = agent.run_followup(session, q, chat_emit)
        log_calls(f"replay {args.id} chat", out)
        chat_events.append({"t": chat_events[-1]["t"] + 1, "event": {"type": "done"}})
        chats.append({"question": q, "events": chat_events})
        print(f"\nQ: {q}\nA: {out['reply']}")

    events.append({"t": events[-1]["t"] + 1, "event": {"type": "done"}})
    REPLAY_DIR.mkdir(parents=True, exist_ok=True)
    out_path = REPLAY_DIR / f"{args.id}.json"
    out_path.write_text(json.dumps({
        "id": args.id, "title": args.title, "order": args.order,
        "recorded_at": oslo_now().isoformat(timespec="minutes"),
        "note": "Recorded real run (real Google Maps, Open-Meteo and Gemini calls), with its real timing.",
        "request": {"venue": form.venue, "city": form.city, "date": form.date, "start": form.start, "end": form.end,
                    "outfit_text": form.outfit_text, "wardrobe": args.wardrobe, "photo": bool(imgs), "photos": len(imgs),
                    **({"picked": [{k: v for k, v in i.model_dump().items() if k in ("id", "name", "type", "color", "image")}
                                   for i in picked]} if picked else {}),
                    **({"style": args.style} if args.style else {}), **({"age": args.age} if args.age else {}),
                    **({"occasion": args.occasion} if args.occasion else {}),
                    **({"travel_mode": args.travel} if args.travel else {}),
                    **({"origin_text": args.origin_text} if args.origin_text else {})},
        "events": events, "chat": chats,
    }, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"\nsaved {out_path}  ({payload['timing']['total_ms'] / 1000:.1f}s, calls {payload['llm_calls']})")


if __name__ == "__main__":
    main()
