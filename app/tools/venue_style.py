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
