"""Download demo wardrobe photos from Pixabay (free licence), politely.

    python scripts/fetch_pixabay.py            # run the plan below
    python scripts/fetch_pixabay.py --dry-run  # show picks, download nothing

Rules we follow (Pixabay API terms):
- search results are cached for 24 h (data/wardrobes/.cache/, not in git), max ~1 request per second
- each photo is downloaded ONCE, shrunk to max 600 px, and stored in the repo (no hotlinking)
- author + Pixabay page are recorded for every photo (data/wardrobes/photos/_meta.json -> CREDITS.md)
No Gemini is used. Item fields (name, type, formality, warmth) are written by hand after looking at the photos.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import sys
import time
from pathlib import Path

import httpx
from dotenv import load_dotenv
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
WARDROBES = ROOT / "data" / "wardrobes"
PHOTOS = WARDROBES / "photos"
CACHE = WARDROBES / ".cache"
META = PHOTOS / "_meta.json"
API = "https://pixabay.com/api/"
MAX_SIDE = 600
CACHE_SECONDS = 24 * 3600

# Tags that usually mean a person (face) is in the photo.
PERSON_TAGS = {"girl", "selfie", "portrait", "face", "person", "people", "couple", "boy", "child", "kid",
               "baby", "beauty", "smile", "smiling", "hair", "bride", "groom", "lady", "guy", "teen"}
GOOD_TAGS = {"isolated", "white background", "background", "product", "flat lay", "flatlay", "studio",
             "cutout", "mockup", "blank", "clothing", "apparel", "garment"}

# (query, how many photos to take)
PLAN: list[tuple[str, int]] = [
    # tops
    ("t-shirt isolated", 3), ("polo shirt isolated", 1), ("dress shirt isolated", 3), ("hoodie isolated", 2),
    ("sweater isolated", 3), ("cardigan isolated", 1), ("blouse isolated", 3), ("tank top isolated", 1),
    # bottoms
    ("jeans isolated", 4), ("trousers isolated", 2), ("chinos isolated", 1), ("skirt isolated", 3),
    # dresses
    ("dress isolated", 4), ("evening dress isolated", 2),
    # outerwear
    ("coat isolated", 3), ("trench coat isolated", 1), ("leather jacket isolated", 2), ("blazer isolated", 2),
    ("denim jacket isolated", 1), ("down jacket isolated", 2),
    # shoes
    ("sneakers isolated", 4), ("boots isolated", 3), ("ankle boots isolated", 2), ("oxford shoes isolated", 2),
    ("loafers isolated", 1), ("high heels isolated", 3), ("ballet flats isolated", 1),
    # accessories
    ("scarf isolated", 3), ("belt isolated", 2), ("handbag isolated", 3), ("clutch bag isolated", 1),
    ("backpack isolated", 1), ("necklace isolated", 2), ("earrings isolated", 1), ("watch isolated", 2),
    ("tie isolated", 1), ("beanie hat isolated", 1), ("gloves isolated", 1),
]


def _key() -> str:
    load_dotenv(ROOT / ".env")
    key = os.getenv("PIXABAY_API_KEY", "").strip()
    if not key:
        raise SystemExit("PIXABAY_API_KEY is not set in .env")
    return key


def search(client: httpx.Client, key: str, query: str) -> list[dict]:
    """Pixabay search, cached for 24 h. Sleeps ~1 s after a real request (rate limit 100/min)."""
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / (hashlib.sha1(query.encode()).hexdigest()[:16] + ".json")
    if path.exists() and time.time() - path.stat().st_mtime < CACHE_SECONDS:
        return json.loads(path.read_text(encoding="utf-8"))["hits"]
    resp = client.get(API, params={"key": key, "q": query, "image_type": "photo", "per_page": 50,
                                   "safesearch": "true", "order": "popular"})
    resp.raise_for_status()
    data = resp.json()
    path.write_text(json.dumps({"query": query, "hits": data.get("hits", [])}), encoding="utf-8")
    time.sleep(1.1)
    return data.get("hits", [])


def score(hit: dict) -> float | None:
    """Higher is better; None = skip (person tags, AI-generated, low quality)."""
    tags = {t.strip().lower() for t in hit.get("tags", "").split(",")}
    if tags & PERSON_TAGS or hit.get("isAiGenerated") or hit.get("isLowQuality"):
        return None
    return 3 * len(tags & GOOD_TAGS) + min(hit.get("likes", 0), 200) / 100


def download(client: httpx.Client, hit: dict) -> Path:
    out = PHOTOS / f"px-{hit['id']}.jpg"
    if out.exists():
        return out
    resp = client.get(hit["webformatURL"])
    resp.raise_for_status()
    img = Image.open(io.BytesIO(resp.content)).convert("RGB")
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    img.save(out, format="JPEG", quality=85, optimize=True)
    time.sleep(0.5)
    return out


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--skip", default="", help="Comma list of Pixabay ids to never pick (rejected after review)")
    ap.add_argument("--only", default="", help="Only run queries containing this text")
    ap.add_argument("--ids", default="", help="Download these hand-picked ids (query:id,...) from cached searches")
    ap.add_argument("--reject", default="", help="Mark these ids as rejected after looking at them (file is deleted)")
    args = ap.parse_args()

    PHOTOS.mkdir(parents=True, exist_ok=True)
    meta = json.loads(META.read_text(encoding="utf-8")) if META.exists() else {}
    skip = {s.strip() for s in args.skip.split(",") if s.strip()} | {m for m, v in meta.items() if v.get("rejected")}
    if args.reject:
        for pid in (x.strip() for x in args.reject.split(",") if x.strip()):
            if pid in meta:
                (PHOTOS / meta[pid]["file"]).unlink(missing_ok=True)
                meta[pid]["rejected"] = True
        META.write_text(json.dumps(meta, indent=1, ensure_ascii=False), encoding="utf-8")
        print("rejected:", args.reject)
        return
    key = _key()
    downloads = 0
    if args.ids:
        with httpx.Client(timeout=30, headers={"User-Agent": "dressme-outfit-check (hackathon demo)"}) as client:
            for pair in (x.strip() for x in args.ids.split(",") if x.strip()):
                query, pid = pair.rsplit(":", 1)
                if pid in meta:
                    continue
                hit = next((h for h in search(client, key, query) if str(h["id"]) == pid), None)
                if not hit:
                    print("not in results:", pair)
                    continue
                path = download(client, hit)
                downloads += 1
                meta[pid] = {"file": path.name, "query": query, "author": hit["user"], "author_id": hit["user_id"],
                             "page": hit["pageURL"], "tags": hit["tags"]}
                META.write_text(json.dumps(meta, indent=1, ensure_ascii=False), encoding="utf-8")
                print("got", pid, hit["tags"][:60])
        print(f"\nDownloaded now: {downloads}. Total ever downloaded: {len(meta)}.")
        return
    with httpx.Client(timeout=30, headers={"User-Agent": "dressme-outfit-check (hackathon demo)"}) as client:
        for query, n in PLAN:
            if args.only and args.only not in query:
                continue
            have = [m for m, v in meta.items() if v.get("query") == query and not v.get("rejected")]
            need = n - len(have)
            if need <= 0:
                continue
            hits = search(client, key, query)
            ranked = sorted((h for h in hits if score(h) is not None), key=score, reverse=True)
            picks = [h for h in ranked if str(h["id"]) not in meta and str(h["id"]) not in skip][:need]
            for h in picks:
                print(f"{query:28} -> {h['id']} by {h['user']}: {h['tags'][:60]}")
                if args.dry_run:
                    continue
                path = download(client, h)
                downloads += 1
                meta[str(h["id"])] = {
                    "file": path.name, "query": query, "author": h["user"], "author_id": h["user_id"],
                    "page": h["pageURL"], "tags": h["tags"],
                }
                META.write_text(json.dumps(meta, indent=1, ensure_ascii=False), encoding="utf-8")
    kept = sum(1 for v in meta.values() if not v.get("rejected"))
    print(f"\nDownloaded now: {downloads}. Photos kept: {kept}. Total ever downloaded: {len(meta)}.")


if __name__ == "__main__":
    try:
        main()
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        hint = " (rate limit: wait a minute)" if code == 429 else " (check PIXABAY_API_KEY)" if code in (400, 401, 403) else ""
        raise SystemExit(f"Pixabay answered HTTP {code}{hint}. Nothing more was downloaded.") from None
    except httpx.HTTPError as exc:
        raise SystemExit(f"Could not reach Pixabay ({type(exc).__name__}). Try again later.") from None
