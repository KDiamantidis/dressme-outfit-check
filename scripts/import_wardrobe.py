"""Build data/wardrobe.json from photos in data/wardrobe_photos/.

    python scripts/import_wardrobe.py
    python scripts/import_wardrobe.py --dry-run
    python scripts/import_wardrobe.py --force --prune
    python scripts/import_wardrobe.py --model gemini-3.1-flash-lite   # use a separate model (own quota)

One garment per photo (jpg, jpeg, png, webp). Gemini describes each new photo once.
Items that are already in wardrobe.json (matched by the `source` file name) are kept
as they are, so your hand edits are safe. Use --force to analyse everything again.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Literal

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pydantic import BaseModel, Field  # noqa: E402

from app.config import DATA_DIR  # noqa: E402
from app.images import to_jpeg  # noqa: E402

PHOTOS_DIR = DATA_DIR / "wardrobe_photos"
WARDROBE_PATH = DATA_DIR / "wardrobe.json"
EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
THUMB_SIDE = 400
WEB_PREFIX = "/wardrobe-photos/thumbs/"
DEFAULT_NOTE = "Wardrobe built from photos by scripts/import_wardrobe.py. Hand edits are kept on re-run."

SYSTEM = (
    "You catalogue clothes for a personal wardrobe app. The photo shows one garment, shoe or accessory. "
    "Describe only the garment, never a person: ignore any face, body or background. "
    "Use short, plain English."
)
PROMPT = (
    "Describe this item. name: short, e.g. 'Black leather chelsea boots'. "
    "type: one of top, bottom, shoes, outerwear, accessory. color: main color in one or two words. "
    "style: a few words, e.g. 'slim, smart casual'. "
    "formality: 1 (very casual) to 5 (formal). warmth: 1 (very light) to 5 (very warm)."
)


class GarmentInfo(BaseModel):
    name: str = Field(description="Short item name, e.g. 'Black leather chelsea boots'")
    type: Literal["top", "bottom", "shoes", "outerwear", "accessory"]
    color: str = Field(description="Main color, one or two words")
    style: str = Field(default="", description="A few style words")
    formality: int = Field(description="1 (very casual) to 5 (formal)")
    warmth: int = Field(description="1 (very light) to 5 (very warm)")


AnalyseFn = Callable[[bytes], GarmentInfo]


@dataclass
class Flags:
    force: bool = False
    dry_run: bool = False
    prune: bool = False
    keep_placeholders: bool = False


@dataclass
class Result:
    added: int = 0
    kept: int = 0
    reanalysed: int = 0
    failed: int = 0
    pruned: int = 0
    placeholders_removed: int = 0
    kept_missing: int = 0
    total: int = 0


def slugify(stem: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", stem.lower()).strip("-")
    return s or "item"


def clamp(n: object) -> int:
    try:
        return max(1, min(5, int(n)))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 3


def make_analyser(models: list[str] | None = None) -> AnalyseFn:
    """Gemini analyser. `models`: explicit model chain (from --model); default = the fast chain from .env."""

    def analyse(jpeg: bytes) -> GarmentInfo:
        from app import llm

        return llm.generate_structured(
            [llm.image_part(jpeg), PROMPT], GarmentInfo, system=SYSTEM, temperature=0.2,
            model="fast", chain=models or None,
        )

    return analyse


gemini_analyse = make_analyser()


def list_photos(photos_dir: Path) -> list[Path]:
    if not photos_dir.is_dir():
        return []
    return sorted(
        (p for p in photos_dir.iterdir() if p.is_file() and p.suffix.lower() in EXTENSIONS),
        key=lambda p: p.name.lower(),
    )


def load_existing(path: Path) -> tuple[str, list[dict]]:
    if not path.exists():
        return DEFAULT_NOTE, []
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        return data.get("note") or DEFAULT_NOTE, list(data.get("items", []))
    return DEFAULT_NOTE, list(data)


def make_thumb(src: Path, dest: Path) -> bytes:
    """Write a 400px JPEG thumbnail; return the bytes."""
    jpeg = to_jpeg(src.read_bytes(), max_side=THUMB_SIDE, quality=82)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(jpeg)
    return jpeg


def run_import(
    photos_dir: Path,
    wardrobe_path: Path,
    flags: Flags,
    analyse_fn: AnalyseFn,
    log: Callable[[str], None] = print,
) -> Result:
    res = Result()
    note, existing = load_existing(wardrobe_path)
    by_source = {it["source"]: it for it in existing if it.get("source")}
    placeholders = [it for it in existing if not it.get("source")]
    photos = list_photos(photos_dir)
    thumbs_dir = photos_dir / "thumbs"
    dry = flags.dry_run
    prefix = "[dry-run] " if dry else ""

    new_items: dict[str, dict] = {}  # source -> item (fresh or kept)
    used_ids = {it.get("id") for it in existing if it.get("source") not in {p.name for p in photos}}
    for photo in photos:
        item_id = slugify(photo.stem)
        thumb = thumbs_dir / f"{photo.stem}.jpg"
        old = by_source.get(photo.name)
        if item_id in used_ids or (old is None and any(i["id"] == item_id for i in new_items.values())):
            log(f"WARNING: {photo.name}: id '{item_id}' is already used by another photo, skipped.")
            res.failed += 1
            continue
        if old is not None and not flags.force:
            res.kept += 1
            new_items[photo.name] = old
            used_ids.add(old.get("id"))
            if not dry and not thumb.exists():
                try:
                    make_thumb(photo, thumb)
                except Exception as exc:  # noqa: BLE001
                    log(f"WARNING: {photo.name}: could not make thumbnail: {exc}")
            log(f"{prefix}keep      {photo.name}")
            continue
        action = "analyse" if old is None else "re-analyse"
        if dry:
            log(f"{prefix}{action} {photo.name}")
            if old is None:
                res.added += 1
            else:
                res.reanalysed += 1
            continue
        try:
            jpeg = make_thumb(photo, thumb)
            big = to_jpeg(photo.read_bytes())
            info = analyse_fn(big)
            del jpeg
        except Exception as exc:  # noqa: BLE001
            log(f"WARNING: {photo.name}: failed ({exc}). Skipped.")
            res.failed += 1
            if old is not None:
                new_items[photo.name] = old
                used_ids.add(old.get("id"))
            continue
        item = {
            "id": old.get("id", item_id) if old else item_id,
            "name": info.name.strip(),
            "type": info.type,
            "color": info.color.strip(),
            "style": (info.style or "").strip(),
            "formality": clamp(info.formality),
            "warmth": clamp(info.warmth),
            "image": WEB_PREFIX + thumb.name,
            "source": photo.name,
        }
        new_items[photo.name] = item
        used_ids.add(item["id"])
        if old is None:
            res.added += 1
        else:
            res.reanalysed += 1
        log(f"{action}  {photo.name} -> {item['name']} ({item['type']})")

    present = {p.name for p in photos}
    missing = [it for s, it in by_source.items() if s not in present]
    kept_missing: list[dict] = []
    for it in missing:
        if flags.prune:
            res.pruned += 1
            log(f"{prefix}prune     {it['source']} (photo not found)")
        else:
            kept_missing.append(it)
            res.kept_missing += 1
            log(f"{prefix}note      {it['source']}: photo not found, item kept (use --prune to remove)")

    has_photo_items = bool(new_items) or bool(kept_missing)
    keep_ph: list[dict] = []
    if placeholders:
        if flags.keep_placeholders or not has_photo_items or (dry and not (new_items or res.added)):
            keep_ph = placeholders
        else:
            res.placeholders_removed = len(placeholders)

    # Keep the original order for existing items, then new ones.
    order = {it.get("id"): n for n, it in enumerate(existing)}
    photo_items = list(new_items.values()) + kept_missing
    photo_items.sort(key=lambda it: (order.get(it["id"], len(order)), it["id"]))
    items = keep_ph + photo_items
    res.total = len(items)

    if not dry:
        wardrobe_path.parent.mkdir(parents=True, exist_ok=True)
        out = {"note": note, "items": items}
        wardrobe_path.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return res


def summary(res: Result, flags: Flags) -> str:
    lines = ["", "Done." if not flags.dry_run else "Dry run finished. Nothing was written."]
    lines.append(f"  New items: {res.added}")
    if res.reanalysed:
        lines.append(f"  Analysed again: {res.reanalysed}")
    lines.append(f"  Kept as they were: {res.kept}")
    if res.failed:
        lines.append(f"  Failed or skipped: {res.failed}")
    if res.pruned:
        lines.append(f"  Removed (photo gone): {res.pruned}")
    if res.kept_missing:
        lines.append(f"  Kept although photo is gone: {res.kept_missing}")
    if res.placeholders_removed:
        lines.append(f"  Placeholder items removed: {res.placeholders_removed}")
    if not flags.dry_run:
        lines.append(f"  Items in wardrobe now: {res.total}")
    return "\n".join(lines)


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--photos", type=Path, default=PHOTOS_DIR, help="Folder with the photos")
    ap.add_argument("--wardrobe", type=Path, default=WARDROBE_PATH, help="wardrobe.json to write")
    ap.add_argument("--force", action="store_true", help="Analyse all photos again (overwrites hand edits)")
    ap.add_argument("--dry-run", action="store_true", help="Show what would happen, change nothing")
    ap.add_argument("--prune", action="store_true", help="Remove items whose photo no longer exists")
    ap.add_argument("--keep-placeholders", action="store_true", help="Keep the old placeholder items")
    ap.add_argument(
        "--model",
        help="Gemini model(s) to use, comma list tried in order on quota errors, e.g. "
        "'gemini-3.1-flash-lite' (default: GEMINI_MODEL_FAST + GEMINI_MODEL_FAST_FALLBACKS)",
    )
    args = ap.parse_args()

    if not list_photos(args.photos):
        print(f"No photos found in {args.photos}. Put your jpg/png/webp photos there and run again.")
        sys.exit(1)
    flags = Flags(args.force, args.dry_run, args.prune, args.keep_placeholders)
    models = [m.strip() for m in (args.model or "").split(",") if m.strip()]
    if models:
        print(f"Using model(s): {', '.join(models)}")
    res = run_import(args.photos, args.wardrobe, flags, make_analyser(models))
    print(summary(res, flags))


if __name__ == "__main__":
    main()
