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
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Literal

from google.genai import types
from pydantic import BaseModel, Field

from app import llm
from app.config import ROOT_DIR
from app.http import ExternalError, QuotaError
from app.tools import baseline as baseline_mod
from app.tools import outfit as outfit_mod
from app.tools import venue as venue_mod
from app.tools import venue_style as style_mod
from app.tools import wardrobe as wardrobe_mod
from app.tools import weather as weather_mod

log = logging.getLogger(__name__)

MAX_TOOL_CALLS = 8  # research steps + agent tool calls, per check
MAX_MAIN_CALLS = 3  # GEMINI_MODEL calls per check
MAX_FOLLOWUP_MAIN_CALLS = 2
MAX_FOLLOWUP_TOOL_CALLS = 3
SESSION_TTL_SECONDS = 3600
MAX_SESSIONS = 300

Emit = Callable[[dict], None]


# ---- answer schemas -------------------------------------------------------------

class MainChange(BaseModel):
    change: str = Field(description="Exactly ONE change about ONE item, e.g. 'Swap the white sneakers for your black "
                        "Chelsea boots'. Never two changes; other ideas go in alternatives")
    why: str
    wardrobe_item_id: str = Field(description="Id of the ONE wardrobe item this change uses, or empty string if none")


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
    reply: str = Field(description="Plain, short answer (2-5 sentences). Name items in words, never by id")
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
    wardrobe: str = wardrobe_mod.DEFAULT_WARDROBE  # "men", "women" or "mine"


@dataclass
class Session:
    id: str
    request: CheckRequest
    contents: list[types.Content] = field(default_factory=list)
    facts: dict[str, Any] = field(default_factory=dict)  # tool results we show in the UI
    final: FinalAnswer | None = None
    tool_calls: int = 0
    chat_turns: int = 0
    timings: list[dict] = field(default_factory=list)
    created: float = field(default_factory=time.time)
    lock: threading.Lock = field(default_factory=threading.Lock)


_sessions: dict[str, Session] = {}
_count_lock = threading.Lock()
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


SYSTEM_TEMPLATE = """You are dressme, a friendly, honest stylist agent. You help one person decide what to wear
at a specific venue at a specific time. Use simple English.

The key idea: style norms change by country and by venue. Do NOT guess from stereotypes about a country.
Judge against what THIS venue's crowd wears, from the venue style profile (learned from the venue's own
photos and reviews). If the profile is missing or has needs_baseline=true, use the baseline_style result
and say that confidence is low.

You get the research already done (venue, crowd profile, weather for the exact hours, the user's outfit).
The wardrobe is already searched for the usual gaps (wardrobe_options: outer layer if cold, shoes and
the top or bottom at the crowd's formality). Normally answer right away with the final JSON.
Only call search_wardrobe if you need a different kind of item, and baseline_style only if it is missing
and you really need it.

Seasons: venue photos have no dates. Take formality and style from the venue profile only. Warmth comes
ONLY from the weather research. Never suggest seasonal pieces because they appear in photos (shorts,
sandals, summer dresses outdoors). If the profile's photo_season is "summer" while the night is cold,
say in the evidence that the photos look like summer and were used for style only.

Rules:
- Only talk about clothes. Never describe or judge the person's body, face, age, gender or identity.
- Only recommend wardrobe items that appeared in search_wardrobe results, using their exact ids.
- Ids are only for the id fields. In all text the user reads, name items in plain words ("your black
  Chelsea boots"), never by id.
- main_change is exactly ONE change with ONE linked wardrobe item (the change with the biggest effect).
  Never combine two changes in it ("add a coat and swap the shoes" is two). Put other ideas in alternatives.
- Alternatives are 2-3 OTHER options: each uses different wardrobe items than the main change.
- Start the reasons with how the outfit compares to what THIS venue's crowd wears.
- Be specific and honest. Base the score on the crowd profile, the outfit and the weather.
- Confidence: high only with 6+ venue photos with people; medium with 3-5; low otherwise or when using baseline_style.
- If a research step failed, say what is missing in the evidence.

Style guide (general taste rules):
{style_guide}
"""


def system_prompt() -> str:
    return SYSTEM_TEMPLATE.format(style_guide=_style_guide())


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
    except (ExternalError, outfit_mod.NoOutfit, ValueError, KeyError, TypeError) as exc:
        log.warning("tool %s failed: %s", name, exc)
        step(f"Could not finish this step ({name.replace('_', ' ')}). I will continue without it.", done=True, warn=True)
        return {"error": f"{name} failed: {exc}"}
    finally:
        took = ms()
        with _count_lock:
            session.timings.append({"step": name, "ms": took})
        log.info("tool %s took %.1fs", name, took / 1000)


def _run_tool(session: Session, name: str, args: dict, step, req: CheckRequest) -> dict:
    if name == "find_venue":
        step("Finding the venue…")
        v = venue_mod.find_venue(str(args.get("name") or req.venue), str(args.get("city") or req.city))
        session.facts["venue"] = {
            "name": v.name, "address": v.address, "place_id": v.place_id,
            "types": v.types[:4], "primary_type": v.primary_type, "lat": v.lat, "lng": v.lng,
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
        step("Searching your wardrobe for " + (", ".join(n.slot for n in needs) or "options") + "…")
        results = wardrobe_mod.search_wardrobe(needs, items=wardrobe_mod.load_wardrobe(wardrobe=session.request.wardrobe))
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
        step(f"Checking typical style for a {vtype.replace('_', ' ')} in {city}…")
        b = baseline_mod.baseline_style(city, vtype)
        session.facts["baseline"] = b.model_dump()
        step(f"Typical here: {b.crowd.vibe} (general knowledge, low confidence)", done=True)
        return b.model_dump()

    return {"error": f"Unknown tool {name}"}


# ---- phase 1: research in parallel ----------------------------------------------

def research(session: Session, emit: Emit) -> dict:
    """Run the fixed research steps in parallel (asyncio + threads). Returns results for the agent."""
    return asyncio.run(_research(session, emit))


async def _research(session: Session, emit: Emit) -> dict:
    req = session.request
    start, end = weather_mod.make_window(req.date, req.start_time, req.end_time)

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

    if needs_baseline:
        out["baseline_style"] = await tool("baseline_style", {"city": req.city, "venue_type": venue_type})

    out["outfit"] = await outfit_task

    # Search the wardrobe for the usual gaps now (no LLM), so the agent can answer in ONE call.
    facts = session.facts
    crowd = (facts.get("profile") or {}).get("crowd") or (facts.get("baseline") or {}).get("crowd") or {}
    needs = wardrobe_mod.needs_for(crowd.get("formality"), facts.get("outfit"), facts.get("weather"))
    out["wardrobe_options"] = await tool("search_wardrobe", {"needs": [n.model_dump(exclude_defaults=True) for n in needs]})
    return out


def _weather_by_city(session: Session, start: str, end: str, emit: Emit) -> dict:
    """Venue not found: get the city's coordinates from Open-Meteo, then the weather."""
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
) -> tuple[BaseModel, list[types.Content]]:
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
            return answer, contents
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
        answer, _ = _reason_once(base, session, emit, schema, tools,
                                 max_calls=max_calls, tool_budget=tool_budget, nudge=nudge)
        return answer
    except _ModelSwitch as switch:
        log.warning("main model %s ran out of quota mid-check; restarting the reasoning on the next model", switch)
        emit({"type": "step", "text": "Switching to a backup AI model…"})
        remaining = max(0, MAX_TOOL_CALLS + MAX_FOLLOWUP_TOOL_CALLS - session.tool_calls)
        answer, _ = _reason_once(base, session, emit, schema, tools,
                                 max_calls=max_calls, tool_budget=min(tool_budget, remaining), nudge=nudge)
        return answer


FINAL_NUDGE = (
    "Now give the final answer as JSON. Use only wardrobe ids from the search results. "
    "main_change must be exactly ONE change with ONE linked wardrobe item; put every other idea in "
    "alternatives (2-3). Put concrete numbers in evidence."
)
FOLLOWUP_NUDGE = (
    "Answer my last question as JSON. Use only wardrobe ids from search results. "
    "Set updated_fit_score to -1 if the score does not change."
)

_CONF_ORDER = {"low": 0, "medium": 1, "high": 2}


def user_brief(req: CheckRequest, findings: dict) -> str:
    start, end = weather_mod.make_window(req.date, req.start_time, req.end_time)
    return (
        f"Venue: {req.venue}\nCity: {req.city}\n"
        f"Time (venue local time): start {start}, end {end}\n\n"
        "Research already done (JSON):\n"
        f"{json.dumps(_jsonable(findings), ensure_ascii=False)}\n\n"
        "Judge my outfit for this place and time. Search my wardrobe if a change would help, then answer."
    )


def _evidence_confidence(facts: dict) -> str:
    p = facts.get("profile")
    if not p or facts.get("baseline") or "venue" not in facts:
        return "low"
    return style_mod.confidence_for(p.get("photos_with_people", 0))


def finalize(session: Session, answer: FinalAnswer, *, total_ms: int, usage: dict) -> dict:
    """Clean the model's answer with hard facts and build the payload for the UI."""
    facts = session.facts
    hits: dict = facts.get("wardrobe_hits", {})
    all_items = {i.id: i.model_dump() for i in wardrobe_mod.load_wardrobe(wardrobe=session.request.wardrobe)}

    # Never show ids that do not exist; cap confidence by the evidence we really have.
    if answer.main_change.wardrobe_item_id not in all_items:
        answer.main_change.wardrobe_item_id = ""
    main_id = answer.main_change.wardrobe_item_id
    cleaned = []
    for alt in answer.alternatives:
        had_items = bool(alt.wardrobe_item_ids)
        alt.wardrobe_item_ids = [i for i in alt.wardrobe_item_ids if i in all_items and i != main_id]
        if had_items and not alt.wardrobe_item_ids:
            continue  # it only repeated the main change (or used unknown ids)
        cleaned.append(alt)
    answer.alternatives = cleaned[:3]
    answer.fit_score = max(0, min(100, answer.fit_score))
    cap = _evidence_confidence(facts)
    if _CONF_ORDER[answer.confidence] > _CONF_ORDER[cap]:
        answer.confidence = cap  # type: ignore[assignment]

    profile = facts.get("profile") or {}
    if profile.get("photo_season") == "summer" and not any("summer" in e.lower() for e in answer.evidence):
        answer.evidence.append("The venue photos look like summer: used for style and formality only, not for warmth.")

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
        "timing": {"total_ms": total_ms, "steps": session.timings},
        "llm_calls": {"main": usage.get("main", 0), "fast": usage.get("fast", 0),
                      "models": usage.get("models", {})},
    }


def run_check(session: Session, emit: Emit) -> dict:
    """Full research + answer for a new check. Returns the UI payload (also emitted as 'result')."""
    t0 = time.perf_counter()
    usage = llm.start_usage()
    req = session.request

    findings = research(session, emit)
    session.request.image_jpeg = None  # do not keep the photo longer than needed
    t_research = time.perf_counter() - t0

    emit({"type": "step", "text": "Comparing your outfit with the crowd and the weather…"})
    brief = user_brief(req, findings)
    answer = _reason(
        [_text("user", brief)], session, emit, FinalAnswer, CHECK_TOOLS,
        max_calls=MAX_MAIN_CALLS,
        tool_budget=max(0, MAX_TOOL_CALLS - session.tool_calls),
        nudge=FINAL_NUDGE,
    )
    assert isinstance(answer, FinalAnswer)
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
    assert isinstance(ans, FollowUpAnswer)
    session.contents += [question, _text("model", ans.model_dump_json())]
    all_items = {i.id: i.model_dump() for i in wardrobe_mod.load_wardrobe(wardrobe=session.request.wardrobe)}
    ids = [i for i in ans.wardrobe_item_ids if i in all_items]
    score = ans.updated_fit_score if 0 <= ans.updated_fit_score <= 100 else None
    total_ms = int((time.perf_counter() - t0) * 1000)
    log.info("follow-up done in %.1fs | gemini main=%d fast=%d", total_ms / 1000, usage["main"], usage["fast"])
    payload = {
        "reply": ans.reply, "updated_fit_score": score, "items": {i: all_items[i] for i in ids},
        "timing": {"total_ms": total_ms},
        "llm_calls": {"main": usage["main"], "fast": usage["fast"], "models": usage.get("models", {})},
    }
    emit({"type": "reply", "data": payload})
    return payload
