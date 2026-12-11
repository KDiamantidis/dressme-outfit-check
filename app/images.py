"""Image helpers: validate uploads and shrink images before sending them to Gemini."""

from __future__ import annotations

import io

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_UPLOAD_BYTES = 8 * 1024 * 1024
MAX_SIDE_PX = 1024


class BadImage(ValueError):
    """The file is not an image we can read. Message is safe to show to users."""


def to_jpeg(data: bytes, max_side: int = MAX_SIDE_PX, quality: int = 85) -> bytes:
    """Open any common image, fix rotation, shrink so the long side <= max_side, return JPEG bytes."""
    if len(data) > MAX_UPLOAD_BYTES:
        raise BadImage("The photo is too big. Please use a photo under 8 MB.")
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except (UnidentifiedImageError, OSError) as exc:
        raise BadImage("We could not read this photo. Please use a JPG or PNG file.") from exc
    img = ImageOps.exif_transpose(img)
    if img.mode not in ("RGB", "L"):
        img = img.convert("RGB")
    img.thumbnail((max_side, max_side))
    out = io.BytesIO()
    img.convert("RGB").save(out, format="JPEG", quality=quality, optimize=True)
    return out.getvalue()
