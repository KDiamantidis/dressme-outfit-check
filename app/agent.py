"""The stylist agent: a Gemini function-calling loop over our tools.

The system prompt describes the normal plan; the model decides the order and may skip
steps. Max 8 tool calls per request, then it must answer. The final answer is always
structured JSON (FinalAnswer). Progress is reported through `emit` (sent to the page as SSE).
"""

from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Literal

from google.genai import types
from pydantic import BaseModel, Field

from app import llm
from app.config import ROOT_DIR
from app.http import ExternalError
from app.tools import baseline as baseline_mod
from app.tools import outfit as outfit_mod
from app.tools import venue as venue_mod
from app.tools import venue_style as style_mod
from app.tools import wardrobe as wardrobe_mod
from app.tools import weather as weather_mod

log = logging.getLogger(__name__)

MAX_TOOL_CALLS = 8
MAX_FOLLOWUP_TOOL_CALLS = 4
SESSION_TTL_SECONDS = 3600
MAX_SESSIONS = 300

Emit = Callable[[dict], None]


# ---- final answer schema --------------------------------------------------------

class MainChange(BaseModel):
    change: str = Field(description="One clear instruction, e.g. 'Swap the white sneakers for your black Chelsea boots'")
    why: str
    wardrobe_item_id: str = Field(description="Id of the wardrobe item to use, or empty string if none")


class Alternative(BaseModel):
    title: str
    wardrobe_item_ids: list[str] = Field(description="Ids from the wardrobe search results only")
    why: str


class WeatherBlock(BaseModel):
    summary: str = Field(description="e.g. '-6°C, feels like -11°C at 03:00, dry'")
    bring: str


class FinalAnswer(BaseModel):
    verdict: str = Field(description="Short headline, e.g. 'Good fit — just add a coat'")
    fit_score: int = Field(description="0-100: how well the outfit fits this venue's crowd")
    reasons: list[str] = Field(description="2-4 short reasons for the score")
    main_change: MainChange
    alternatives: list[Alternative] = Field(description="2-3 options using the user's wardrobe")
    weather: WeatherBlock
    fit_notes: str = Field(description="Fit/proportion notes if the photo shows the outfit worn; else empty")
    evidence: list[str] = Field(description="What this is based on, with numbers, e.g. '1 of 10 venue photos showed guests'")
    confidence: Literal["high", "medium", "low"]


class FollowUpAnswer(BaseModel):
    reply: str = Field(description="Plain, short answer (2-5 sentences)")
    updated_fit_score: int = Field(description="New 0-100 score if the user's change affects it, else -1")
    wardrobe_item_ids: list[str] = Field(description="Wardrobe items mentioned in the reply")


# ---- session ----------------------------------------------------------------------

@dataclass
class CheckRequest:
    venue: str
    city: str
    date: str  # YYYY-MM-DD
    start_time: str  # HH:MM
    end_time: str  # HH:MM
    outfit_text: str = ""
    image_jpeg: bytes | None = None


@dataclass
class Session:
    id: str
    request: CheckRequest
    contents: list[types.Content] = field(default_factory=list)
    facts: dict[str, Any] = field(default_factory=dict)  # tool results we show in the UI
    final: FinalAnswer | None = None
    tool_calls: int = 0
    chat_turns: int = 0
    created: float = field(default_factory=time.time)
    lock: threading.Lock = field(default_factory=threading.Lock)


_sessions: dict[str, Session] = {}
_sessions_lock = threading.Lock()


def new_session(req: CheckRequest) -> Session:
    s = Session(id=uuid.uuid4().hex, request=req)
    with _sessions_lock:
        now = time.time()
        for sid in [k for k, v in _sessions.items() if now - v.created > SESSION_TTL_SECONDS]:
            del _sessions[sid]
        if len(_sessions) >= MAX_SESSIONS:
            oldest = min(_sessions.values(), key=lambda v: v.created)
            del _sessions[oldest.id]
        _sessions[s.id] = s
    return s


def get_session(session_id: str) -> Session | None:
    with _sessions_lock:
        s = _sessions.get(session_id)
    if s and time.time() - s.created > SESSION_TTL_SECONDS:
        return None
    return s


# ---- prompts ------------------------------------------------------------------------

def _style_guide() -> str:
    try:
        return (ROOT_DIR / "style_guide.md").read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""


SYSTEM_TEMPLATE = """You are dressme, a friendly, honest stylist agent. You help one person decide what to wear tonight
at a specific venue. You do research with tools before you judge. Use simple English.

The key idea: style norms change by country and by venue. Do NOT guess from stereotypes about a country.
Learn what THIS venue's crowd wears from its photos and reviews (build_venue_style_profile).

Normal plan (you decide the order and may skip steps that make no sense):
1. find_venue with the venue name and city.
2. build_venue_style_profile with the place_id.
3. If the profile says needs_baseline=true (fewer than 3 photos with people) or the venue was not found,
   call baseline_style with the city and the venue type, and treat it as low confidence.
4. get_weather_window with the venue's lat/lng and the exact start/end given by the user.
   If the venue was not found, skip weather unless you know the city's coordinates well.
5. analyze_outfit (it reads the user's photo or text itself; no arguments).
6. search_wardrobe for the gaps you found (e.g. shoes closer to the crowd's formality, a warm outer layer
   if the coldest hour is cold). Ask for 1-3 needs at once.
Be fast: call tools that do not depend on each other IN THE SAME TURN. For example, call find_venue and
analyze_outfit together first; then build_venue_style_profile and get_weather_window together.
Then stop calling tools and say "ready". You have at most {max_tools} tool calls.
If a tool fails, continue without it and mention what is missing in the evidence.

Rules:
- Only talk about clothes. Never describe or judge the person's body, face, age, gender or identity.
- Only recommend wardrobe items that appeared in search_wardrobe results, using their exact ids.
- Be specific and honest. Base the score on the crowd profile, the outfit and the weather.
- Confidence: high only with 6+ venue photos with people; medium with 3-5; low otherwise or when using baseline_style.

Style guide (general taste rules):
{style_guide}
"""


def system_prompt() -> str:
    return SYSTEM_TEMPLATE.format(max_tools=MAX_TOOL_CALLS, style_guide=_style_guide())


def user_brief(req: CheckRequest) -> str:
    start, end = weather_mod.make_window(req.date, req.start_time, req.end_time)
    outfit = "a photo (call analyze_outfit)" if req.image_jpeg else "a text description (call analyze_outfit)"
    if req.image_jpeg and req.outfit_text:
        outfit = "a photo plus a short text (call analyze_outfit)"
    return (
        f"Venue: {req.venue}\nCity: {req.city}\n"
        f"Time (venue local time): start {start}, end {end}\n"
        f"Outfit: {outfit}\n"
        "Please research and then judge my outfit for this place and time."
    )


# ---- tool declarations -------------------------------------------------------------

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

TOOL_DECLS = [
    _decl(
        "find_venue",
        "Find the venue on Google Maps. Returns place_id, address, lat/lng, types, price level, rating, reviews and other matches.",
        {"name": {"type": "string"}, "city": {"type": "string"}},
        ["name", "city"],
    ),
    _decl(
        "build_venue_style_profile",
        "Look at the venue's photos and reviews and describe what its crowd wears (clothing only). Cached for 7 days.",
        {"place_id": {"type": "string"}},
        ["place_id"],
    ),
    _decl(
        "get_weather_window",
        "Hourly weather between start and end (venue local time, 'YYYY-MM-DDTHH:MM'): coldest moment, rain, wind, what to bring.",
        {
            "lat": {"type": "number"},
            "lng": {"type": "number"},
            "start": {"type": "string"},
            "end": {"type": "string"},
        },
        ["lat", "lng", "start", "end"],
    ),
    _decl(
        "analyze_outfit",
        "Analyze the user's outfit from their photo or text: garments, colors, formality 1-5, photo kind (worn / flat lay), fit notes.",
        {},
        [],
    ),
    _decl(
        "search_wardrobe",
        "Search the user's wardrobe for items that fix gaps. Give 1-3 needs.",
        {"needs": {"type": "array", "items": NEED_SCHEMA}},
        ["needs"],
    ),
    _decl(
        "baseline_style",
        "Fallback: typical dress norms for this venue type in this city/country. Low confidence. Use when venue photos show too few people.",
        {"city": {"type": "string"}, "venue_type": {"type": "string"}},
        ["city", "venue_type"],
    ),
]
TOOLS = [types.Tool(function_declarations=TOOL_DECLS)]


# ---- tool execution with progress messages --------------------------------------

def _hhmm(iso: str | None) -> str:
    return iso[11:16] if iso and len(iso) >= 16 else (iso or "")


def run_tool(session: Session, name: str, args: dict, emit: Emit) -> dict:
    """Run one tool, emit human progress lines, return a JSON-able result for the model."""
    step = lambda text, **kw: emit({"type": "step", "tool": name, "text": text, **kw})  # noqa: E731
    req = session.request
    try:
        if name == "find_venue":
            step("Finding the venue…")
            v = venue_mod.find_venue(str(args.get("name") or req.venue), str(args.get("city") or req.city))
            session.facts["venue"] = {
                "name": v.name,
                "address": v.address,
                "place_id": v.place_id,
                "types": v.types[:4],
                "lat": v.lat,
                "lng": v.lng,
            }
            step(f"Found {v.name} — {v.address or req.city}", done=True)
            return v.for_agent()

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
            step("Looking at your outfit…")
            o = outfit_mod.analyze_outfit(req.image_jpeg, req.outfit_text)
            session.facts["outfit"] = o.model_dump()
            kind = {"worn": "worn photo", "flat_lay": "flat-lay photo", "text": "your description"}.get(o.photo_kind, "photo")
            step(f"Your outfit ({kind}): {o.vibe}, formality {o.overall_formality}/5", done=True)
            return o.model_dump()

        if name == "search_wardrobe":
            needs = [wardrobe_mod.Need.model_validate(n) for n in (args.get("needs") or [])][:3]
            step("Searching your wardrobe for " + ", ".join(n.slot for n in needs) + "…")
            results = wardrobe_mod.search_wardrobe(needs)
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

        if name == "baseline_style":
            city, vtype = str(args.get("city") or req.city), str(args.get("venue_type") or "bar")
            step(f"Too few guests in the venue photos — checking typical style for a {vtype.replace('_', ' ')} in {city}…")
            b = baseline_mod.baseline_style(city, vtype)
            session.facts["baseline"] = b.model_dump()
            step(f"Typical here: {b.crowd.vibe} (general knowledge, low confidence)", done=True)
            return b.model_dump()

        return {"error": f"Unknown tool {name}"}
    except venue_mod.VenueNotFound as exc:
        step("Could not find this venue on Google Maps — I will use general knowledge.", done=True, warn=True)
        return {"error": str(exc)}
    except (ExternalError, outfit_mod.NoOutfit, ValueError, KeyError, TypeError) as exc:
        log.warning("tool %s failed: %s", name, exc)
        step(f"Could not finish this step ({name.replace('_', ' ')}). I will continue without it.", done=True, warn=True)
        return {"error": f"{name} failed: {exc}"}


# ---- the loop ----------------------------------------------------------------------------

def _function_calls(resp: types.GenerateContentResponse) -> tuple[types.Content | None, list[types.FunctionCall]]:
    if not resp.candidates or not resp.candidates[0].content:
        return None, []
    content = resp.candidates[0].content
    calls = [p.function_call for p in (content.parts or []) if p.function_call]
    return content, calls


def _loop(session: Session, emit: Emit, budget: int) -> int:
    """Let the model call tools until it stops or the budget is used. Returns tool calls made."""
    config = types.GenerateContentConfig(
        system_instruction=system_prompt(),
        tools=TOOLS,
        temperature=0.3,
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        thinking_config=llm.thinking_config(),
    )
    used = 0
    for _round in range(budget + 2):
        resp = llm.generate(session.contents, config)
        content, calls = _function_calls(resp)
        if content is None:
            break
        session.contents.append(content)
        if not calls:
            break
        parts = []
        for fc in calls:
            if used >= budget:
                result = {"error": "Tool limit reached. Do not call more tools; answer now."}
            else:
                used += 1
                result = run_tool(session, fc.name, dict(fc.args or {}), emit)
            parts.append(
                types.Part(function_response=types.FunctionResponse(id=fc.id, name=fc.name, response=_jsonable(result)))
            )
        session.contents.append(types.Content(role="user", parts=parts))
        if used >= budget:
            break
    return used


def _jsonable(obj: Any) -> dict:
    data = json.loads(json.dumps(obj, default=str))
    return data if isinstance(data, dict) else {"result": data}


def _structured(session: Session, schema: type[BaseModel], instruction: str) -> BaseModel:
    """Ask for the final JSON. Tools stay declared (history has calls) but calling is off."""
    contents = session.contents + [types.Content(role="user", parts=[types.Part.from_text(text=instruction)])]
    config = types.GenerateContentConfig(
        system_instruction=system_prompt(),
        tools=TOOLS,
        tool_config=types.ToolConfig(function_calling_config=types.FunctionCallingConfig(mode="NONE")),
        temperature=0.3,
        response_mime_type="application/json",
        response_schema=schema,
        thinking_config=llm.thinking_config(),
    )
    resp = llm.generate(contents, config)
    parsed = resp.parsed
    if not isinstance(parsed, schema):
        parsed = schema.model_validate_json(resp.text or "")
    session.contents.append(types.Content(role="user", parts=[types.Part.from_text(text=instruction)]))
    session.contents.append(types.Content(role="model", parts=[types.Part.from_text(text=parsed.model_dump_json())]))
    return parsed


FINAL_INSTRUCTION = (
    "Now write the final answer as JSON. Use only wardrobe ids from the search results. "
    "Give exactly one main change and 2-3 alternatives. Put concrete numbers in evidence."
)

_CONF_ORDER = {"low": 0, "medium": 1, "high": 2}


def _evidence_confidence(facts: dict) -> str:
    p = facts.get("profile")
    if not p or facts.get("baseline") or "venue" not in facts:
        return "low"
    return style_mod.confidence_for(p.get("photos_with_people", 0))


def finalize(session: Session, answer: FinalAnswer) -> dict:
    """Clean the model's answer with hard facts and build the payload for the UI."""
    facts = session.facts
    hits: dict = facts.get("wardrobe_hits", {})
    all_items = {i.id: i.model_dump() for i in wardrobe_mod.load_wardrobe()}

    # Never show ids that do not exist; cap confidence by the evidence we really have.
    if answer.main_change.wardrobe_item_id not in all_items:
        answer.main_change.wardrobe_item_id = ""
    for alt in answer.alternatives:
        alt.wardrobe_item_ids = [i for i in alt.wardrobe_item_ids if i in all_items]
    answer.alternatives = answer.alternatives[:3]
    answer.fit_score = max(0, min(100, answer.fit_score))
    cap = _evidence_confidence(facts)
    if _CONF_ORDER[answer.confidence] > _CONF_ORDER[cap]:
        answer.confidence = cap  # type: ignore[assignment]

    used_ids = {answer.main_change.wardrobe_item_id} | {i for a in answer.alternatives for i in a.wardrobe_item_ids}
    used_ids.discard("")
    return {
        "session_id": session.id,
        "answer": answer.model_dump(),
        "items": {i: all_items.get(i) or hits.get(i) for i in used_ids},
        "venue": facts.get("venue"),
        "profile": facts.get("profile"),
        "baseline_used": bool(facts.get("baseline")),
        "weather": facts.get("weather"),
        "outfit": facts.get("outfit"),
        "places_used": "venue" in facts,
        "tool_calls": session.tool_calls,
    }


def run_check(session: Session, emit: Emit) -> dict:
    """Full research + answer for a new check. Returns the UI payload (also emitted as 'result')."""
    req = session.request
    session.contents = [types.Content(role="user", parts=[types.Part.from_text(text=user_brief(req))])]
    emit({"type": "step", "text": "Planning the research…"})
    session.tool_calls = _loop(session, emit, MAX_TOOL_CALLS)
    session.request.image_jpeg = None  # do not keep the photo longer than needed
    emit({"type": "step", "text": "Comparing your outfit with the crowd and the weather…"})
    answer = _structured(session, FinalAnswer, FINAL_INSTRUCTION)
    assert isinstance(answer, FinalAnswer)
    session.final = answer
    payload = finalize(session, answer)
    emit({"type": "result", "data": payload})
    return payload


def run_followup(session: Session, message: str, emit: Emit) -> dict:
    """Answer a follow-up question in the same chat (may use a few more tools)."""
    session.chat_turns += 1
    session.contents.append(types.Content(role="user", parts=[types.Part.from_text(text=message[:1000])]))
    emit({"type": "step", "text": "Thinking about your question…"})
    used = _loop(session, emit, MAX_FOLLOWUP_TOOL_CALLS)
    session.tool_calls += used
    ans = _structured(
        session,
        FollowUpAnswer,
        "Answer my last question as JSON. Use only wardrobe ids from search results. "
        "Set updated_fit_score to -1 if the score does not change.",
    )
    assert isinstance(ans, FollowUpAnswer)
    all_items = {i.id: i.model_dump() for i in wardrobe_mod.load_wardrobe()}
    ids = [i for i in ans.wardrobe_item_ids if i in all_items]
    score = ans.updated_fit_score if 0 <= ans.updated_fit_score <= 100 else None
    payload = {"reply": ans.reply, "updated_fit_score": score, "items": {i: all_items[i] for i in ids}}
    emit({"type": "reply", "data": payload})
    return payload
