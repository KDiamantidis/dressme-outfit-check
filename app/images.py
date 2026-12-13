"""Image helpers: validate uploads and shrink images before sending them to Gemini."""

from __future__ import annotations

import io
import logging
import warnings

from PIL import Image, ImageOps

log = logging.getLogger(__name__)

MAX_UPLOAD_BYTES = 8 * 1024 * 1024
MAX_SIDE_PX = 1024
MAX_OUTFIT_PHOTOS = 10  # photos of one outfit (clothes, shoes, accessories), all analysed in ONE fast call
# A phone photo is ~12-50 MP. Anything far bigger is a mistake or a "decompression bomb".
MAX_PIXELS = 80_000_000
Image.MAX_IMAGE_PIXELS = MAX_PIXELS

# ISO-BMFF brands used by iPhone HEIC/HEIF photos (bytes 8-12 of the file).
_HEIF_BRANDS = {b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis", b"mif1", b"msf1"}


class BadImage(ValueError):
    """The file is not an image we can read. Message is safe to show to users."""


def is_heif(data: bytes) -> bool:
    """True for HEIC/HEIF files (iPhone default format)."""
    return len(data) >= 12 and data[4:8] == b"ftyp" and data[8:12] in _HEIF_BRANDS


def _flatten(img: Image.Image) -> Image.Image:
    """RGB image; transparent areas become white (not black), like a product photo."""
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        canvas = Image.new("RGB", rgba.size, (255, 255, 255))
        canvas.paste(rgba, mask=rgba.getchannel("A"))
        return canvas
    return img.convert("RGB")


def to_jpeg(data: bytes, max_side: int = MAX_SIDE_PX, quality: int = 85) -> bytes:
    """Open any common image, fix rotation, shrink so the long side <= max_side, return JPEG bytes."""
    if len(data) > MAX_UPLOAD_BYTES:
        raise BadImage("The photo is too big. Please use a photo under 8 MB.")
    if not data:
        raise BadImage("The photo is empty. Please choose another one.")
    if is_heif(data):
        raise BadImage(
            "iPhone HEIC photos are not supported yet. Please share the photo as JPG "
            "(or take a screenshot of it) and try again."
        )
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            img = Image.open(io.BytesIO(data))
            if img.width * img.height > MAX_PIXELS:
                raise BadImage("This photo has too many pixels. Please use a normal phone photo.")
            img.draft("RGB", (max_side * 2, max_side * 2))  # JPEG: decode at a smaller size (fast, less memory)
            img.load()
            img = ImageOps.exif_transpose(img) or img
            img.thumbnail((max_side, max_side))
            img = _flatten(img)
    except BadImage:
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise BadImage("This photo has too many pixels. Please use a normal phone photo.") from exc
    except Exception as exc:  # any decoder error: truncated file, unknown format, odd metadata
        log.info("could not read upload: %s", exc)
        raise BadImage("We could not read this photo. Please use a JPG or PNG file.") from exc
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=quality, optimize=True)
    return out.getvalue()
