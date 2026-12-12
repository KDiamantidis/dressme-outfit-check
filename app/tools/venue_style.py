"""Tool 2: build_venue_style_profile — learn what the crowd wears from the venue's own photos.

Privacy: we never identify or describe people or faces, only clothing. Google photos and
review texts stay in memory; only our derived profile is cached (SQLite, 7 days).
"""

from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Literal

from pydantic import BaseModel, Field

from app import db, llm
from app.images import to_jpeg
from app.tools import venue as venue_mod

log = logging.getLogger(__name__)

MAX_PHOTOS = 10  # Places (New) returns at most 10 photo references per place
MIN_PEOPLE_PHOTOS = 3


# ---- what Gemini must return -------------------------------------------------

class PhotoCheck(BaseModel):
    index: int = Field(description="Photo number as given in the prompt (1-based)")
    shows_people: bool = Field(description="True only if clothing of at least one guest is clearly visible")
    kind: Literal["people", "food_drink", "interior", "exterior", "stage", "logo_or_text", "other"]


class CrowdClothing(BaseModel):
    formality: int = Field(description="1 = very casual, 2 = casual, 3 = smart casual, 4 = dressy, 5 = formal. 0 if unknown")
    tops: list[str] = Field(description="Typical tops, e.g. 't-shirts', 'dark shirts'")
    bottoms: list[str]
    shoes: list[str]
    outerwear: list[str]
    colors: list[str] = Field(description="Main colors in the crowd's clothing")
    vibe: str = Field(description="Two to six words, e.g. 'relaxed indie, dark tones'")
    summary: str = Field(description="One or two sentences about the clothing only")


Season = Literal["summer", "winter", "mixed", "unknown"]


class PhotoAnalysis(BaseModel):
    photos: list[PhotoCheck]
    crowd: CrowdClothing
    photo_season: Season = Field(
        default="unknown",
        description="Which season the guest photos look like (bare arms, shorts, outdoor summer = summer; "
        "coats, scarves = winter). 'mixed' if both, 'unknown' if you cannot tell"
    )
    dress_code_notes: list[str] = Field(
        description="Short paraphrases of what reviews say about dress code or door policy. Empty if nothing."
    )
    reviews_mentioning_dress_code: int


# ---- what the tool returns ----------------------------------------------------

class VenueStyleProfile(BaseModel):
    place_id: str
    venue_name: str
    photos_used: int
    photos_with_people: int
    crowd: CrowdClothing | None = None
    photo_season: Season = Field(
        default="unknown",
        description="Season the venue photos look like. Photos have no dates: use them for style, never for warmth",
    )
    dress_code_notes: list[str] = Field(default_factory=list)
    reviews_checked: int = 0
    reviews_mentioning_dress_code: int = 0
    confidence: Literal["high", "medium", "low"]
    needs_baseline: bool = Field(description=f"True when fewer than {MIN_PEOPLE_PHOTOS} photos show people")
    from_cache: bool = False
    created_at: float = Field(default_factory=time.time)


SYSTEM = """You help a fashion stylist understand the dress style of one venue.
You get numbered photos from the venue's public map listing and some guest reviews.

Rules:
- Look ONLY at clothing. Never identify, name or describe people, faces, bodies, age, gender or ethnicity.
- For each photo say if guests' clothing is clearly visible. Ignore food, drinks, empty rooms, logos, menus, staff uniforms and performers on stage.
- Describe the crowd's clothing using only photos that show guests. If none do, set formality to 0 and leave the lists empty.
- The photos have no dates and can be from any season. Take FORMALITY and STYLE from them (how polished,
  dressy or casual; fit; colors; shoe type: sneakers vs boots vs heels vs loafers). Do NOT list seasonal
  pieces as typical (shorts, sandals, flip-flops, tank tops, summer dresses outdoors, heavy winter coats):
  describe the year-round style instead, e.g. "light casual tops" rather than "tank tops".
- Say which season the photos look like in photo_season.
- From the reviews, note only what they say about dress code, door policy or how people dress. Paraphrase; do not copy names.
"""


def confidence_for(photos_with_people: int) -> Literal["high", "medium", "low"]:
    """6+ photos with guests = high, 3-5 = medium, fewer = low."""
    if photos_with_people >= 6:
        return "high"
    if photos_with_people >= MIN_PEOPLE_PHOTOS:
        return "medium"
    return "low"


def _download_all(photo_names: list[str]) -> list[bytes]:
    def one(name: str) -> bytes | None:
        try:
            return to_jpeg(venue_mod.download_photo(name), max_side=800, quality=80)
        except Exception as exc:  # a missing photo should not stop the analysis
            log.warning("venue photo download failed: %s", exc)
            return None

    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(one, photo_names[:MAX_PHOTOS]))
    return [r for r in results if r]


def build_venue_style_profile(
    place_id: str,
    *,
    on_progress: Callable[[str], None] | None = None,
    use_cache: bool = True,
) -> VenueStyleProfile:
    """Look at the venue's photos + reviews and describe what its crowd wears."""
    say = on_progress or (lambda _msg: None)

    if use_cache:
        cached = db.get_cached_profile(place_id)
        if cached:
            profile = VenueStyleProfile.model_validate(cached)
            profile.from_cache = True
            return profile

    venue = venue_mod.get_venue(place_id)
    photos = _download_all(venue.photo_names)
    say(f"Looking at {len(photos)} venue photos…")

    reviews = [r.text for r in venue.reviews if r.text]
    if venue.photo_names and not photos:
        log.warning("no venue photo could be downloaded for %s", venue.name)
    if not photos and not reviews:
        return VenueStyleProfile(
            place_id=place_id,
            venue_name=venue.name,
            photos_used=0,
            photos_with_people=0,
            confidence="low",
            needs_baseline=True,
        )

    parts: list = [f"Venue: {venue.name} ({', '.join(venue.types[:4])}), {venue.address or ''}"]
    for i, jpeg in enumerate(photos, start=1):
        parts.append(f"Photo {i}:")
        parts.append(llm.image_part(jpeg))
    if reviews:
        parts.append("Guest reviews:\n" + "\n".join(f"- {t}" for t in reviews))
    else:
        parts.append("Guest reviews: none available.")

    analysis = llm.generate_structured(parts, PhotoAnalysis, system=SYSTEM, temperature=0.2, model="fast")

    valid = {p.index for p in analysis.photos if p.shows_people and 1 <= p.index <= len(photos)}
    with_people = len(valid)
    profile = VenueStyleProfile(
        place_id=place_id,
        venue_name=venue.name,
        photos_used=len(photos),
        photos_with_people=with_people,
        crowd=analysis.crowd if with_people > 0 and analysis.crowd.formality > 0 else None,
        photo_season=analysis.photo_season if with_people > 0 else "unknown",
        dress_code_notes=analysis.dress_code_notes[:5],
        reviews_checked=len(reviews),
        reviews_mentioning_dress_code=min(analysis.reviews_mentioning_dress_code, len(reviews)),
        confidence=confidence_for(with_people),
        needs_baseline=with_people < MIN_PEOPLE_PHOTOS,
    )
    # Do not keep a profile built while Google photos failed: it would hide the venue's crowd for 7 days.
    if len(photos) * 2 >= len(venue.photo_names[:MAX_PHOTOS]):
        db.save_profile(place_id, profile.model_dump())
    else:
        log.warning("only %d of %d venue photos downloaded; profile not cached", len(photos), len(venue.photo_names))
    return profile


# ---- fallback: similar places nearby ------------------------------------------------------

NEARBY_VENUES = 3  # look at 2-3 places of the same type
NEARBY_PER_VENUE = 10
NEARBY_MAX_PHOTOS = 20
NEARBY_CELL = 0.01  # cache per area: a grid cell of ~1 km, and per type


class NearbyProfile(BaseModel):
    """What the crowd wears at 2-3 similar places near the venue (when its own photos show too few guests)."""
    place_type: str
    venues: list[str]
    photos_used: int
    photos_with_people: int
    crowd: CrowdClothing
    photo_season: Season = "unknown"
    confidence: Literal["medium"] = "medium"
    from_cache: bool = False


NEARBY_SYSTEM = """You help a fashion stylist understand the dress style of a kind of venue in one area.
You get numbered photos from the public map listings of a few similar places close to each other.

Rules:
- Look ONLY at clothing. Never identify, name or describe people, faces, bodies, age, gender or ethnicity.
- For each photo say if guests' clothing is clearly visible. Ignore food, drinks, empty rooms, logos, menus, staff uniforms and performers on stage.
- Describe the clothing of the guests across all these places together, using only photos that show guests.
  If none do, set formality to 0 and leave the lists empty.
- The photos have no dates. Take FORMALITY and STYLE from them; do not list seasonal pieces as typical
  (shorts, sandals, tank tops, heavy winter coats). Say which season the photos look like in photo_season.
- There are no reviews: leave dress_code_notes empty and reviews_mentioning_dress_code 0.
"""


def nearby_key(lat: float, lng: float, place_type: str) -> str:
    cell = lambda x: round(round(x / NEARBY_CELL) * NEARBY_CELL, 2)  # noqa: E731
    return f"nearby:{place_type.strip().lower()}:{cell(lat):.2f}:{cell(lng):.2f}"


def _share(counts: list[int], total: int) -> list[int]:
    """How many photos to take from each place: at most NEARBY_PER_VENUE each and `total` in all, fair turns."""
    take = [0] * len(counts)
    while sum(take) < total:
        moved = False
        for i, n in enumerate(counts):
            if sum(take) < total and take[i] < min(n, NEARBY_PER_VENUE):
                take[i] += 1
                moved = True
        if not moved:
            break
    return take


def nearby_crowd_profile(
    venue: venue_mod.Venue,
    *,
    on_progress: Callable[[str], None] | None = None,
    use_cache: bool = True,
) -> NearbyProfile | None:
    """Look at 2-3 places of the same type within ~2 km (most reviewed first): their photos (max 10 per place,
    20 in all) in ONE fast-model call. None when there is no such place or their photos show too few guests
    (then general knowledge is the last fallback)."""
    say = on_progress or (lambda _msg: None)
    place_type = venue.primary_type or (venue.types[0] if venue.types else "")
    if not place_type or (venue.lat == 0 and venue.lng == 0):
        return None
    key = nearby_key(venue.lat, venue.lng, place_type)
    if use_cache and (cached := db.get_cached_profile(key)):
        if not cached.get("crowd"):
            return None  # we looked recently and found nothing useful
        profile = NearbyProfile.model_validate(cached)
        profile.from_cache = True
        return profile

    places = venue_mod.nearby_similar(venue.lat, venue.lng, place_type, exclude=venue.place_id,
                                      limit=NEARBY_VENUES)
    if len(places) < 2:
        db.save_profile(key, {"crowd": None, "venues": [p.name for p in places]})
        return None
    take = _share([len(p.photo_names[:MAX_PHOTOS]) for p in places], NEARBY_MAX_PHOTOS)
    names = [n for p, k in zip(places, take) for n in p.photo_names[:k]]
    labels = [p.name for p, k in zip(places, take) for _ in range(k)]
    say(f"Looking at photos of {len(places)} similar places nearby…")

    def one(name: str) -> bytes | None:
        try:
            return to_jpeg(venue_mod.download_photo(name), max_side=800, quality=80)
        except Exception as exc:  # a missing photo should not stop the analysis
            log.warning("nearby photo download failed: %s", exc)
            return None

    with ThreadPoolExecutor(max_workers=5) as pool:
        got = list(pool.map(one, names))
    photos = [(label, jpeg) for label, jpeg in zip(labels, got) if jpeg]
    if not photos:
        return None  # nothing downloaded: do not cache, Google may be back soon

    parts: list = [f"Places ({place_type.replace('_', ' ')}), all within 2 km of each other: "
                   + "; ".join(p.name for p in places)]
    for i, (label, jpeg) in enumerate(photos, start=1):
        parts.append(f"Photo {i} ({label}):")
        parts.append(llm.image_part(jpeg))
    analysis = llm.generate_structured(parts, PhotoAnalysis, system=NEARBY_SYSTEM, temperature=0.2, model="fast")

    with_people = len({p.index for p in analysis.photos if p.shows_people and 1 <= p.index <= len(photos)})
    used = [p.name for p in places if any(label == p.name for label, _ in photos)]
    if with_people < MIN_PEOPLE_PHOTOS or analysis.crowd.formality <= 0:
        if len(photos) * 2 >= len(names):
            db.save_profile(key, {"crowd": None, "venues": used})
        return None
    profile = NearbyProfile(place_type=place_type, venues=used, photos_used=len(photos),
                            photos_with_people=with_people, crowd=analysis.crowd, photo_season=analysis.photo_season)
    if len(photos) * 2 >= len(names):  # not when most downloads failed
        db.save_profile(key, profile.model_dump())
    return profile
