"""The stylist agent.

Two phases, designed for speed and a small Gemini quota:

1. Research (in code, in parallel with asyncio): find_venue + analyze_outfit start together;
   when the venue is known, build_venue_style_profile + get_weather_window run together;
   baseline_style runs only when the venue photos show too few guests. Each step streams
   to the page as it happens. Perception uses the FAST model.
2. Reasoning (MAIN model): the agent gets all research in ONE turn, with the tools it may
   still need (search_wardrobe, baseline_style) AND the final-answer JSON schema. It either
   calls tools or answers. At most 3 main-model calls per check (the 3rd only forces an answer).
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
from typing import Any, Callable

from google.genai import types
from pydantic import BaseModel

from app import llm, outfit_plan
from app.answer import FinalAnswer, FollowUpAnswer, clean_answer, crowd_of, nearby_line, score_guide, strip_ids
from app.errors import UserFacingError
from app.http import ExternalError, QuotaError
from app.prompts import FINAL_NUDGE, FOLLOWUP_NUDGE, system_prompt  # noqa: F401 - re-exported
from app.sessions import CheckRequest, Session, get_session, new_session  # noqa: F401 - re-exported
from app.tools import baseline as baseline_mod
from app.tools import outfit as outfit_mod
from app.tools import travel as travel_mod
from app.tools import venue as venue_mod
from app.tools import venue_style as style_mod
from app.tools import wardrobe as wardrobe_mod
from app.tools import weather as weather_mod
from app.validation import OCCASIONS, occasion_hint

log = logging.getLogger(__name__)

MAX_TOOL_CALLS = 8  # research steps + agent tool calls, per check
MAX_MAIN_CALLS = 3  # GEMINI_MODEL calls per check
MAX_FOLLOWUP_MAIN_CALLS = 2
MAX_FOLLOWUP_TOOL_CALLS = 3

Emit = Callable[[dict], None]
_count_lock = threading.Lock()  # guards per-session counters (tools run in threads)


# ---- tool declarations (only what the agent may still call) ----------------------

def _decl(name: str, description: str, properties: dict, required: list[str]) -> types.FunctionDeclaration:
    return types.FunctionDeclaration(
        name=name,
        description=description,
        parameters_json_schema={"type": "object", "properties": properties, "required": required},
    )


NEED_SCHEMA = {
    "type": "object",
    "properties": {
        "slot": {"type": "string", "enum": ["top", "bottom", "shoes", "outerwear", "accessory"]},
        "target_formality": {"type": "integer", "description": "1-5"},
        "min_warmth": {"type": "integer", "description": "1-5"},
        "colors": {"type": "array", "items": {"type": "string"}},
        "keywords": {"type": "array", "items": {"type": "string"}},
        "reason": {"type": "string"},
    },
    "required": ["slot"],
}

SEARCH_WARDROBE = _decl(
    "search_wardrobe",
    "Search the user's wardrobe for items that fix gaps. Give 1-3 needs in one call.",
    {"needs": {"type": "array", "items": NEED_SCHEMA}},
    ["needs"],
)
BASELINE = _decl(
    "baseline_style",
    "Fallback: typical dress norms for this venue type in this city/country. Low confidence.",
    {"city": {"type": "string"}, "venue_type": {"type": "string"}},
    ["city", "venue_type"],
)
WEATHER = _decl(
    "get_weather_window",
    "Hourly weather between start and end (venue local time, 'YYYY-MM-DDTHH:MM').",
    {"lat": {"type": "number"}, "lng": {"type": "number"}, "start": {"type": "string"}, "end": {"type": "string"}},
    ["lat", "lng", "start", "end"],
)
CHECK_TOOLS = [types.Tool(function_declarations=[SEARCH_WARDROBE, BASELINE])]
FOLLOWUP_TOOLS = [types.Tool(function_declarations=[SEARCH_WARDROBE, BASELINE, WEATHER])]


# ---- running one tool, with progress messages and timing -------------------------

def _hhmm(iso: str | None) -> str:
    return iso[11:16] if iso and len(iso) >= 16 else (iso or "")


def run_tool(session: Session, name: str, args: dict, emit: Emit) -> dict:
    """Run one tool, emit human progress lines (with timing), return a JSON-able result for the model."""
    t0 = time.perf_counter()

    def ms() -> int:
        return int((time.perf_counter() - t0) * 1000)

    def step(text: str, **kw) -> None:
        if kw.get("done"):
            kw["ms"] = ms()
        emit({"type": "step", "tool": name, "text": text, **kw})

    req = session.request
    with _count_lock:
        session.tool_calls += 1
    try:
        result = _run_tool(session, name, args, step, req)
        return result
    except venue_mod.VenueNotFound as exc:
        step("Could not find this venue on Google Maps — I will use general knowledge.", done=True, warn=True)
        return {"error": str(exc)}
    except QuotaError as exc:
        log.warning("tool %s: gemini out of quota: %s", name, exc)
        with _count_lock:
            session.quota_hits.append(name)
        step(f"The AI is at its usage limit, so I skipped this step ({name.replace('_', ' ')}).", done=True, warn=True)
        return {"error": f"{name} failed: AI usage limit reached"}
    except Exception as exc:  # one failed step must never crash the whole check
        log.warning("tool %s failed: %s: %s", name, type(exc).__name__, exc)
        step(f"Could not finish this step ({name.replace('_', ' ')}). I will continue without it.", done=True, warn=True)
        return {"error": f"{name} failed: {type(exc).__name__}"}
    finally:
        took = ms()
        with _count_lock:
            session.timings.append({"step": name, "ms": took})
        log.info("tool %s took %.1fs", name, took / 1000)


def _run_tool(session: Session, name: str, args: dict, step, req: CheckRequest) -> dict:
    if name == "find_venue":
        step("Finding the venue…")
        v = None
        if req.place_id:  # picked from the suggestions: look it up by id, no text search
            try:
                v = venue_mod.venue_by_id(req.place_id, req.place_session)
            except (ExternalError, venue_mod.VenueNotFound) as exc:
                log.info("place id lookup failed, falling back to text search: %s", type(exc).__name__)
        if v is None:
            v = venue_mod.find_venue(str(args.get("name") or req.venue), str(args.get("city") or req.city))
        session.facts["venue"] = {
            "name": v.name, "address": v.address, "place_id": v.place_id,
            "types": v.types[:4], "primary_type": v.primary_type, "lat": v.lat, "lng": v.lng,
        }
        step(f"Found {v.name} — {v.address or req.city}", done=True)
        mismatch = _city_mismatch(v, req.city, req.city_point)
        if mismatch:
            session.facts["venue_mismatch"] = mismatch
            step(f"Heads up: this place is about {mismatch['km']:.0f} km from {req.city}. "
                 "If it is not the right one, check the venue name.", done=True, warn=True)
        out = v.for_agent()
        if mismatch:
            out["warning"] = f"The best match is {mismatch['km']:.0f} km from {req.city}: it may be the wrong place."
        return out

    if name == "build_venue_style_profile":
        vname = session.facts.get("venue", {}).get("name", "the venue")
        step(f"Studying what people wear at {vname}…")
        p = style_mod.build_venue_style_profile(str(args["place_id"]), on_progress=step)
        session.facts["profile"] = p.model_dump(exclude={"created_at"})
        if p.from_cache:
            step(f"Using what I learned earlier: {p.photos_with_people} of {p.photos_used} venue photos show people", done=True)
        else:
            step(f"{p.photos_used} venue photos checked — {p.photos_with_people} show people", done=True)
        if p.crowd:
            shoes = ", ".join(p.crowd.shoes[:2])
            step(f"Crowd here: {p.crowd.vibe}{', ' + shoes if shoes else ''}", done=True)
        if p.reviews_mentioning_dress_code:
            step(f"{p.reviews_mentioning_dress_code} of {p.reviews_checked} reviews mention dress code or the door", done=True)
        return p.model_dump(exclude={"created_at", "place_id"})

    if name == "get_weather_window":
        start, end = str(args["start"]), str(args["end"])
        step(f"Checking weather {_hhmm(start)}–{_hhmm(end)}…")
        w = weather_mod.get_weather_window(float(args["lat"]), float(args["lng"]), start, end)
        session.facts["weather"] = w.model_dump()
        if w.available:
            step(
                f"Coldest moment: {w.min_temp_c:.0f}°C, feels like {w.min_feels_like_c:.0f}°C at {_hhmm(w.coldest_time)}"
                + (f"; rain chance up to {w.max_rain_probability}%" if (w.max_rain_probability or 0) >= 25 else ""),
                done=True,
            )
        else:
            step(w.message, done=True)
        return w.for_agent()

    if name == "analyze_outfit":
        photos, picked = req.photos(), list(req.picked)
        if picked and not photos and not req.outfit_text:  # only pieces picked from the wardrobe: no AI needed
            n = len(picked)
            step(f"Reading the {n} piece{'s' if n != 1 else ''} you picked…")
            session.facts["outfit"] = outfit_mod.from_wardrobe(picked)
            o_f = session.facts["outfit"]["overall_formality"]
            step(f"Your outfit ({n} piece{'s' if n != 1 else ''} from your wardrobe): formality {o_f}/5", done=True)
            return session.facts["outfit"]
        step("Looking at your outfit…" if len(photos) < 2 else f"Looking at your {len(photos)} outfit photos…")
        o = outfit_mod.analyze_outfit(text=req.outfit_text, images=photos)
        conflict = outfit_mod.photo_words_line(o, req.outfit_text) if photos else ""
        o.words_mismatch, o.photo_piece, o.words_piece = bool(conflict), "", ""
        session.facts["outfit"] = outfit_mod.with_picked(
            o.model_dump(exclude={"words_mismatch", "photo_piece", "words_piece"}), picked)
        kind = {"worn": "worn photo", "flat_lay": "flat-lay photo", "text": "your description"}.get(o.photo_kind, "photo")
        if len(photos) > 1:
            kind = f"{len(photos)} photos"
        if picked:
            kind += f" + {len(picked)} picked piece{'s' if len(picked) != 1 else ''}"
        step(f"Your outfit ({kind}): {o.vibe}, formality {session.facts['outfit']['overall_formality']}/5", done=True)
        if conflict:
            session.facts["photo_words"] = conflict
            req.notes.append(conflict)  # shown on the result, and tells the main model the photo won
            step(conflict, done=True, warn=True)
        return session.facts["outfit"]

    if name == "search_wardrobe":
        needs = [wardrobe_mod.Need.model_validate(n) for n in (args.get("needs") or [])][:7]
        step("Searching your wardrobe for " + (", ".join(n.slot for n in needs) or "options") + "…")
        results = wardrobe_mod.search_wardrobe(needs, items=wardrobe_items(session), facts=session.facts)
        found = sum(len(r.matches) for r in results)
        step(f"Found {found} options in your wardrobe", done=True)
        items = session.facts.setdefault("wardrobe_hits", {})
        for r in results:
            for m in r.matches:
                items[m.item.id] = m.item.model_dump()
        return {
            "results": [
                {
                    "need": r.need.model_dump(exclude_defaults=True),
                    "matches": [{"id": m.item.id, "name": m.item.name, "color": m.item.color,
                                 "formality": m.item.formality, "warmth": m.item.warmth,
                                 "score": m.score, "why": m.why} for m in r.matches],
                }
                for r in results
            ]
        }

    if name == "similar_nearby":
        v = session.facts.get("venue") or {}
        step("Few guests in the photos here: looking at similar places nearby…")
        n = style_mod.nearby_crowd_profile(venue_mod.Venue.model_validate(v), on_progress=step)
        if n is None:
            step("No similar place nearby with enough photos of guests", done=True)
            return {"found": False}
        session.facts["nearby"] = n.model_dump()
        step(f"{len(n.venues)} similar places nearby ({', '.join(n.venues)}): {n.photos_with_people} of "
             f"{n.photos_used} photos show guests — crowd: {n.crowd.vibe}", done=True)
        return {**n.model_dump(), "note": nearby_line(session.facts["nearby"])}

    if name == "baseline_style":
        city, vtype = str(args.get("city") or req.city), str(args.get("venue_type") or "bar")
        step(f"Checking typical style for a {vtype.replace('_', ' ')} in {city}…")
        b = baseline_mod.baseline_style(city, vtype)
        session.facts["baseline"] = b.model_dump()
        step(f"Typical here: {b.crowd.vibe} (general knowledge, low confidence)", done=True)
        return b.model_dump()

    return {"error": f"Unknown tool {name}"}


def wardrobe_items(session: Session) -> list[wardrobe_mod.WardrobeItem]:
    """The wardrobe of this check: the visitor's own pieces (from their browser) or a sample wardrobe."""
    if session.request.wardrobe_items is not None:
        return list(session.request.wardrobe_items)
    return wardrobe_mod.load_wardrobe(wardrobe=session.request.wardrobe)


CITY_RADIUS_KM = 60


def _city_mismatch(v: venue_mod.Venue, city: str, city_point: tuple[float, float] | None = None) -> dict | None:
    """If the place found is far from the city the user typed, say how far (None = looks right or unknown)."""
    if venue_mod.address_mentions(v.address, city):
        return None
    if city_point:  # picked from the suggestions: no lookup needed
        loc = city_point
    else:
        try:
            loc = weather_mod.geocode_city(city)
        except Exception as exc:  # the check is a nice-to-have; never block on it
            log.info("city check skipped: %s", exc)
            return None
    if not loc or (v.lat == 0 and v.lng == 0):
        return None
    km = venue_mod.distance_km(v.lat, v.lng, loc[0], loc[1])
    return {"km": round(km), "city": city, "address": v.address} if km > CITY_RADIUS_KM else None


# ---- phase 1: research in parallel ----------------------------------------------

def research(session: Session, emit: Emit) -> dict:
    """Run the fixed research steps in parallel (asyncio + threads). Returns results for the agent."""
    return asyncio.run(_research(session, emit))


async def _research(session: Session, emit: Emit) -> dict:
    req = session.request
    start, end = weather_mod.make_window(req.date, req.start_time, req.end_time)
    if req.age or req.style:
        session.facts["about"] = {"age": req.age, "style": req.style}

    def tool(name: str, args: dict):
        return asyncio.to_thread(run_tool, session, name, args, emit)

    # Outfit does not depend on anything: start it now, together with the venue search.
    outfit_task = asyncio.create_task(tool("analyze_outfit", {}))
    out: dict[str, Any] = {"venue": await tool("find_venue", {"name": req.venue, "city": req.city})}

    venue = session.facts.get("venue")
    if venue:
        profile, weather = await asyncio.gather(
            tool("build_venue_style_profile", {"place_id": venue["place_id"]}),
            tool("get_weather_window", {"lat": venue["lat"], "lng": venue["lng"], "start": start, "end": end}),
        )
        out["venue_style_profile"], out["weather"] = profile, weather
        needs_baseline = session.facts.get("profile", {}).get("needs_baseline", True)
        venue_type = venue.get("primary_type") or (venue["types"][0] if venue["types"] else "bar")
    else:
        needs_baseline, venue_type = True, "bar"
        out["weather"] = await asyncio.to_thread(_weather_by_city, session, start, end, emit)

    if needs_baseline and venue:  # first: what guests wear at 2-3 similar places nearby (photos, medium)
        out["similar_nearby"] = await tool("similar_nearby", {})
    if needs_baseline and not session.facts.get("nearby"):  # last: general knowledge (low)
        out["baseline_style"] = await tool("baseline_style", {"city": req.city, "venue_type": venue_type})

    out["outfit"] = await outfit_task
    _check_research(session)
    trip = await asyncio.to_thread(_plan_trip, session, start, end, emit)
    if trip is not None:
        out["travel"] = trip

    # Search the wardrobe for the usual gaps now (no LLM), so the agent can answer in ONE call.
    facts = session.facts
    crowd = crowd_of(facts)
    guide = score_guide(facts.get("outfit"), crowd)
    if guide:
        facts["score_guide"] = out["score_guide"] = guide
    needs = wardrobe_mod.needs_for(crowd.get("formality"), facts.get("outfit"), facts.get("weather"), facts.get("travel"))
    # Every main type the wardrobe has, so the model can build up to 3 complete looks (top 3 of each type).
    target = (guide or {}).get("crowd_formality") or crowd.get("formality")
    have = {i.type for i in wardrobe_items(session)}
    for slot in ("top", "bottom", "dress", "shoes"):
        if slot in have and all(n.slot != slot for n in needs):
            needs.append(wardrobe_mod.Need(slot=slot, target_formality=target if isinstance(target, int) else None,
                                           reason=f"{slot} for a complete look"))
    needs.append(wardrobe_mod.Need(slot="accessory", reason="at most one accessory, only if it helps"))
    out["wardrobe_options"] = await tool("search_wardrobe", {"needs": [n.model_dump(exclude_defaults=True) for n in needs]})
    return out


def _check_research(session: Session) -> None:
    """Stop early (with a clear message) when the answer would be hollow."""
    facts, req = session.facts, session.request
    outfit = facts.get("outfit")
    if (not outfit or not outfit.get("garments")) and req.picked:
        facts["outfit"] = outfit_mod.from_wardrobe(list(req.picked))  # the photo failed: the picked pieces still count
        outfit = facts["outfit"]
    if not outfit or not outfit.get("garments"):
        if "analyze_outfit" in session.quota_hits:
            raise QuotaError("fast model out of quota: no outfit analysis")
        if not req.outfit_text:
            raise UserFacingError(
                "I could not see the clothes in your photo. Please try a clearer photo of the outfit "
                "(worn, or laid out flat), or describe it in words."
            )
        facts.pop("outfit", None)  # the model reads the user's own words instead
    has_crowd = bool(crowd_of(facts))
    if not has_crowd and session.quota_hits:
        raise QuotaError("fast model out of quota: no crowd style")


def _plan_trip(session: Session, start: str, end: str, emit: Emit) -> dict | None:
    """Minutes outside on the way there and home, in code (no AI). None when no trip was given.

    The starting point is dropped from the request here, whatever happens: only the distance and
    the minutes are kept, and the agent never sees a location.
    """
    req = session.request
    origin, origin_text, mode = req.origin, req.origin_text, req.travel_mode
    origin_pid, origin_token = req.origin_place_id, req.origin_session
    req.origin, req.origin_text, req.origin_place_id, req.origin_session = None, "", "", ""
    if not (origin or origin_text or origin_pid or mode):
        return None
    t0 = time.perf_counter()
    emit({"type": "step", "tool": "travel", "text": "Counting your time outside on the way…"})
    venue = session.facts.get("venue")
    vpoint = (venue["lat"], venue["lng"]) if venue and (venue.get("lat") or venue.get("lng")) else None
    trip: travel_mod.Travel | None = None
    if origin_pid and not origin:  # picked from the address suggestions: Place Details, location only
        try:
            origin = travel_mod.place_point(origin_pid, origin_token)
        except ExternalError as exc:  # Google failed: the typed words go to the free geocoder below
            log.info("starting point lookup failed, using the geocoder: %s", type(exc).__name__)
        if origin is None and not origin_text:
            trip = travel_mod.Travel(available=False, note="I could not look up that starting point, so I did not count the trip.")
    try:
        if trip is None and origin_text and not origin:
            if not vpoint:
                trip = travel_mod.Travel(available=False, note="I could not place the venue on the map, so I did not count the trip.")
            else:
                origin = travel_mod.geocode_near(origin_text, *vpoint)
                if origin is None:
                    trip = travel_mod.Travel(available=False, note="I could not find that starting point, so I did not count the trip.")
    except ExternalError as exc:
        log.info("trip not counted: geocoder failed: %s", type(exc).__name__)
        trip = travel_mod.Travel(available=False, note="I could not look up that starting point, so I did not count the trip.")
    if trip is None:
        trip = travel_mod.plan_travel(mode=mode, origin=origin, venue=vpoint, start=start, end=end,
                                      weather=session.facts.get("weather"), queue_reviews=_queue_reviews(venue))
    session.facts["travel"] = trip.model_dump()
    ms = int((time.perf_counter() - t0) * 1000)
    session.timings.append({"step": "travel", "ms": ms})
    if trip.available:
        emit({"type": "step", "tool": "travel", "text": trip.line, "done": True, "ms": ms})
    elif trip.note:
        emit({"type": "step", "tool": "travel", "text": trip.note, "done": True, "warn": True, "ms": ms})
    return trip.for_agent()


def _queue_reviews(venue: dict | None) -> int:
    """Reviews that mention a queue outside (from the venue lookup already in memory)."""
    if not venue:
        return 0
    try:
        return travel_mod.queue_mentions([r.text for r in venue_mod.get_venue(venue["place_id"]).reviews])
    except Exception as exc:  # reviews are a bonus; never block on them
        log.info("queue check skipped: %s", type(exc).__name__)
        return 0


def _weather_by_city(session: Session, start: str, end: str, emit: Emit) -> dict:
    """Venue not found: get the city's coordinates from Open-Meteo, then the weather."""
    if session.request.city_point:
        lat, lng = session.request.city_point
        return run_tool(session, "get_weather_window", {"lat": lat, "lng": lng, "start": start, "end": end}, emit)
    try:
        loc = weather_mod.geocode_city(session.request.city)
    except ExternalError as exc:
        return {"error": f"no coordinates for the city: {exc}"}
    if not loc:
        return {"error": "city not found, no weather"}
    lat, lng, _label = loc
    return run_tool(session, "get_weather_window", {"lat": lat, "lng": lng, "start": start, "end": end}, emit)


# ---- phase 2: reasoning ----------------------------------------------------------------

def _jsonable(obj: Any) -> dict:
    data = json.loads(json.dumps(obj, default=str))
    return data if isinstance(data, dict) else {"result": data}


def _config(schema: type[BaseModel], tools: list[types.Tool], *, force_answer: bool) -> types.GenerateContentConfig:
    """Tools + answer schema in one request: the model either calls tools or answers in JSON."""
    return types.GenerateContentConfig(
        system_instruction=system_prompt(),
        tools=tools,
        tool_config=types.ToolConfig(
            function_calling_config=types.FunctionCallingConfig(mode="NONE" if force_answer else "AUTO")
        ),
        temperature=0.3,
        response_mime_type="application/json",
        response_schema=schema,
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        thinking_config=llm.thinking_config("main"),
    )


def _parse(resp: types.GenerateContentResponse, schema: type[BaseModel]) -> BaseModel | None:
    parsed = resp.parsed
    if isinstance(parsed, schema):
        return parsed
    try:
        return schema.model_validate_json(resp.text or "")
    except Exception:
        return None


class _ModelSwitch(Exception):
    """The pinned main model ran out of quota in the middle of a conversation."""


def _text(role: str, text: str) -> types.Content:
    return types.Content(role=role, parts=[types.Part.from_text(text=text)])


def _reason_once(
    base: list[types.Content],
    session: Session,
    emit: Emit,
    schema: type[BaseModel],
    tools: list[types.Tool],
    *,
    max_calls: int,
    tool_budget: int,
    nudge: str,
) -> BaseModel:
    """Main-model loop from `base`. Each call may run tools or answer; the last allowed call must answer.

    The first call may use any model in the chain. After that the conversation holds that model's
    turns (with its thinking data), so later calls are pinned to the same model. If the pinned model
    runs out of quota, _ModelSwitch is raised and the caller restarts from `base` on the next model.
    """
    contents = list(base)
    used_tools = 0
    pinned: str | None = None
    for call_no in range(1, max_calls + 1):
        force = call_no == max_calls or used_tools >= tool_budget
        send = contents + [_text("user", nudge)] if force else contents
        try:
            resp = llm.generate(send, _config(schema, tools, force_answer=force), model="main",
                                chain=[pinned] if pinned else None)
        except QuotaError as exc:
            if pinned:
                raise _ModelSwitch(pinned) from exc
            raise
        pinned = pinned or llm.last_model()
        content = resp.candidates[0].content if resp.candidates and resp.candidates[0].content else None
        calls = [p.function_call for p in (content.parts or [])] if content else []
        calls = [c for c in calls if c]

        if calls and not force:
            contents.append(content)
            parts = []
            for fc in calls:
                if used_tools >= tool_budget:
                    result = {"error": "Tool limit reached. Answer now."}
                else:
                    used_tools += 1
                    result = run_tool(session, fc.name, dict(fc.args or {}), emit)
                parts.append(types.Part(function_response=types.FunctionResponse(
                    id=fc.id, name=fc.name, response=_jsonable(result))))
            contents.append(types.Content(role="user", parts=parts))
            if call_no < max_calls:
                emit({"type": "step", "text": "Putting it all together…"})
            continue

        answer = _parse(resp, schema)
        if answer is not None:
            return answer
        log.warning("main model gave no valid answer on call %d; forcing a final answer", call_no)
        if force:
            break
    raise ExternalError("The stylist could not write a valid answer.")


def _reason(
    base: list[types.Content],
    session: Session,
    emit: Emit,
    schema: type[BaseModel],
    tools: list[types.Tool],
    *,
    max_calls: int,
    tool_budget: int,
    nudge: str,
) -> BaseModel:
    """Run the reasoning; if the model runs out of quota mid-way, start again from `base` on the next model.

    `base` holds only plain text (research findings / earlier answers), never another model's
    thinking data, so any model can take over.
    """
    try:
        return _reason_once(base, session, emit, schema, tools,
                            max_calls=max_calls, tool_budget=tool_budget, nudge=nudge)
    except _ModelSwitch as switch:
        log.warning("main model %s ran out of quota mid-check; restarting the reasoning on the next model", switch)
        emit({"type": "step", "text": "Switching to a backup AI model…"})
        remaining = max(0, MAX_TOOL_CALLS + MAX_FOLLOWUP_TOOL_CALLS - session.tool_calls)
        return _reason_once(base, session, emit, schema, tools,
                            max_calls=max_calls, tool_budget=min(tool_budget, remaining), nudge=nudge)


def user_brief(req: CheckRequest, findings: dict) -> str:
    """The one message the main model gets: the request, the user's own words and all research."""
    start, end = weather_mod.make_window(req.date, req.start_time, req.end_time)
    own_words = f"My outfit, in my words: {req.outfit_text}\n" if req.outfit_text else ""
    if own_words and not req.photos() and findings.get("outfit", {}).get("photo_kind") in ("worn", "flat_lay"):
        own_words = (f"My outfit, in my words (there is also a photo: for garment types and colours the photo "
                     f"wins): {req.outfit_text}\n")
    if req.picked:
        own_words += ("Pieces I picked from my wardrobe for tonight (in the outfit analysis with their item_id; "
                      "they are what I wear, so keep=true for them): " + ", ".join(i.name for i in req.picked) + "\n")
    about = ""
    if req.style or req.age:
        bits = [f"style {req.style}" if req.style else "", f"age range {req.age}" if req.age else ""]
        about = ("About me (I chose this; use it only to tune the advice, never mention my age or judge me by it): "
                 + ", ".join(b for b in bits if b) + ".\n")
    notes = "".join(f"Note: {n}\n" for n in req.notes)
    occasion = ""
    if req.occasion:
        hint = OCCASIONS.get(occasion_hint(req.occasion) or "")
        occasion = (
            f"Occasion, in my words: \"{req.occasion}\""
            + (f" (hint: {hint[1]})" if hint else "")
            + ". It shapes the advice only: the score is still the fit with this crowd (keep it inside score_guide), "
            "and never invent a dress code or door policy that is not in the research.\n"
        )
    return (
        f"Venue: {req.venue}\nCity: {req.city}\n"
        f"Time (venue local time): start {start}, end {end}\n{occasion}{about}{own_words}{notes}\n"
        "Research already done (JSON):\n"
        f"{json.dumps(_jsonable(findings), ensure_ascii=False)}\n\n"
        "Judge my outfit for this place and time. Search my wardrobe if a change would help, then answer."
    )


def finalize(session: Session, answer: FinalAnswer, *, total_ms: int, usage: dict) -> dict:
    """Clean the model's answer with hard facts and build the payload for the UI."""
    facts = session.facts
    hits: dict = facts.get("wardrobe_hits", {})
    all_items = {i.id: i.model_dump() for i in wardrobe_items(session)}
    adjustments = clean_answer(answer, facts, set(all_items), {i: v.get("name", "") for i, v in all_items.items()})

    picked = {i.id: i.model_dump() for i in session.request.picked}
    names = {i: v.get("name", "") for i, v in {**picked, **all_items}.items()}
    built = outfit_plan.build_looks(answer.model_dump(), facts, {**picked, **all_items}, outfit_plan.ranked_ids(facts))
    looks = built["looks"]
    for look in looks:  # ids are for the id fields only
        look["intention"] = strip_ids(look["intention"], names)
        for piece in look["pieces"]:
            piece["why"] = strip_ids(piece["why"], names)
            piece["why_pick"] = strip_ids(piece.get("why_pick", ""), names)
    adjustments += built["notes"]
    if built["notes"]:
        log.info("looks adjusted: %s", "; ".join(built["notes"]))
    pieces = [p for look in looks for p in look["pieces"]]
    used_ids = {answer.main_change.wardrobe_item_id} | {i for a in answer.alternatives for i in a.wardrobe_item_ids}
    used_ids |= outfit_plan.look_item_ids(looks)
    used_ids.discard("")
    answer_out = answer.model_dump(exclude={"looks"})
    answer_out["suggested_score"] = looks[0]["score"] if looks else -1
    return {
        "session_id": session.id,
        "answer": answer_out,
        "looks": looks,
        "outfit_plan": looks[0]["pieces"] if looks else [],
        "suggested_by": looks[0]["by"] if looks else "agent",
        "items": {i: all_items.get(i) or picked.get(i) or hits.get(i) for i in used_ids},
        "venue": facts.get("venue"),
        "profile": facts.get("profile"),
        "baseline_used": bool(facts.get("baseline")),
        "nearby": ({"venues": facts["nearby"]["venues"], "photos_used": facts["nearby"]["photos_used"],
                    "photos_with_people": facts["nearby"]["photos_with_people"], "line": nearby_line(facts["nearby"])}
                   if facts.get("nearby") else None),
        "weather": facts.get("weather"),
        "outfit": facts.get("outfit"),
        "venue_mismatch": facts.get("venue_mismatch"),
        "score_guide": facts.get("score_guide"),
        "notes": session.request.notes,
        "occasion": session.request.occasion,
        "travel": facts.get("travel"),
        "adjustments": adjustments,
        "places_used": "venue" in facts,
        "tool_calls": session.tool_calls,
        "timing": {"total_ms": total_ms, "steps": session.timings},
        "llm_calls": {"main": usage.get("main", 0), "fast": usage.get("fast", 0),
                      "models": usage.get("models", {})},
    }


def run_check(session: Session, emit: Emit) -> dict:
    """Full research + answer for a new check. Returns the UI payload (also emitted as 'result')."""
    t0 = time.perf_counter()
    usage = llm.start_usage()
    req = session.request
    for note in req.notes:
        emit({"type": "step", "text": note, "done": True, "warn": True})

    try:
        findings = research(session, emit)
    finally:
        session.request.drop_photos()  # do not keep the photos longer than needed, even if research fails
    t_research = time.perf_counter() - t0

    emit({"type": "step", "text": "Comparing your outfit with the crowd and the weather…"})
    brief = user_brief(req, findings)
    answer = _reason(
        [_text("user", brief)], session, emit, FinalAnswer, CHECK_TOOLS,
        max_calls=MAX_MAIN_CALLS,
        tool_budget=max(0, MAX_TOOL_CALLS - session.tool_calls),
        nudge=FINAL_NUDGE,
    )
    if not isinstance(answer, FinalAnswer):
        raise ExternalError("The stylist gave an answer in the wrong format.")
    session.final = answer
    # The chat history is kept as plain text, so any model can continue it (no thinking data).
    session.contents = [_text("user", brief), _text("model", answer.model_dump_json())]
    total_ms = int((time.perf_counter() - t0) * 1000)
    log.info(
        "check done in %.1fs (research %.1fs) | gemini main=%d (%.1fs) fast=%d (%.1fs) | tools=%d",
        total_ms / 1000, t_research, usage["main"], usage["main_seconds"], usage["fast"], usage["fast_seconds"],
        session.tool_calls,
    )
    payload = finalize(session, answer, total_ms=total_ms, usage=usage)
    emit({"type": "result", "data": payload})
    return payload


def run_followup(session: Session, message: str, emit: Emit) -> dict:
    """Answer a follow-up question in the same chat (may use a few more tools)."""
    t0 = time.perf_counter()
    usage = llm.start_usage()
    session.chat_turns += 1
    question = _text("user", message[:1000])
    emit({"type": "step", "text": "Thinking about your question…"})
    ans = _reason(
        session.contents + [question], session, emit, FollowUpAnswer, FOLLOWUP_TOOLS,
        max_calls=MAX_FOLLOWUP_MAIN_CALLS, tool_budget=MAX_FOLLOWUP_TOOL_CALLS, nudge=FOLLOWUP_NUDGE,
    )
    if not isinstance(ans, FollowUpAnswer):
        raise ExternalError("The stylist gave an answer in the wrong format.")
    session.contents += [question, _text("model", ans.model_dump_json())]
    all_items = {i.id: i.model_dump() for i in wardrobe_items(session)}
    ids = [i for i in ans.wardrobe_item_ids if i in all_items]
    score = ans.updated_fit_score if 0 <= ans.updated_fit_score <= 100 else None
    total_ms = int((time.perf_counter() - t0) * 1000)
    log.info("follow-up done in %.1fs | gemini main=%d fast=%d", total_ms / 1000, usage["main"], usage["fast"])
    payload = {
        "reply": strip_ids(ans.reply, {i: v.get("name", "") for i, v in all_items.items()}), "updated_fit_score": score, "items": {i: all_items[i] for i in ids},
        "timing": {"total_ms": total_ms},
        "llm_calls": {"main": usage["main"], "fast": usage["fast"], "models": usage.get("models", {})},
    }
    emit({"type": "reply", "data": payload})
    return payload
