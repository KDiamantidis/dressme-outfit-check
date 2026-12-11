"""Upload handling: odd formats, transparency, rotation, huge images."""

import io

import pytest
from PIL import Image

from app import images
from app.images import BadImage, to_jpeg


def _png(mode: str, size=(40, 30), color=(0, 0, 0, 0)) -> bytes:
    buf = io.BytesIO()
    Image.new(mode, size, color).save(buf, format="PNG")
    return buf.getvalue()


def _open(jpeg: bytes) -> Image.Image:
    return Image.open(io.BytesIO(jpeg))


def test_transparent_png_becomes_white_not_black():
    out = _open(to_jpeg(_png("RGBA", color=(0, 0, 0, 0))))
    assert out.format == "JPEG" and out.mode == "RGB"
    assert min(out.getpixel((10, 10))) > 240  # white background


def test_palette_png_with_transparency():
    img = Image.new("P", (20, 20), 0)
    img.info["transparency"] = 0
    buf = io.BytesIO()
    img.save(buf, format="PNG", transparency=0)
    out = _open(to_jpeg(buf.getvalue()))
    assert min(out.getpixel((5, 5))) > 240


def test_grayscale_and_cmyk_are_converted():
    for mode, color in (("L", 128), ("CMYK", (0, 0, 0, 0))):
        buf = io.BytesIO()
        Image.new(mode, (30, 30), color).save(buf, format="JPEG")
        assert _open(to_jpeg(buf.getvalue())).mode == "RGB"


def test_rotated_exif_is_applied():
    img = Image.new("RGB", (60, 20), (200, 10, 10))  # wide
    exif = Image.Exif()
    exif[0x0112] = 6  # orientation: rotate 90° -> should become tall
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif.tobytes())
    out = _open(to_jpeg(buf.getvalue()))
    assert out.height > out.width


def test_big_photo_is_shrunk():
    buf = io.BytesIO()
    Image.new("RGB", (4000, 3000), (10, 10, 10)).save(buf, format="JPEG")
    out = _open(to_jpeg(buf.getvalue()))
    assert max(out.size) <= images.MAX_SIDE_PX


def test_heic_gets_a_clear_message():
    heic = b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00mif1heic" + b"\x00" * 100
    with pytest.raises(BadImage, match="HEIC"):
        to_jpeg(heic)


@pytest.mark.parametrize("data", [b"", b"not an image", b"\x89PNG\r\n\x1a\n" + b"\x00" * 20])
def test_garbage_is_rejected_kindly(data):
    with pytest.raises(BadImage):
        to_jpeg(data)


def test_truncated_jpeg_is_rejected_kindly():
    buf = io.BytesIO()
    Image.new("RGB", (300, 300), (1, 2, 3)).save(buf, format="JPEG")
    with pytest.raises(BadImage):
        to_jpeg(buf.getvalue()[:200])


def test_decompression_bomb_is_rejected(monkeypatch):
    monkeypatch.setattr(images, "MAX_PIXELS", 1000)
    with pytest.raises(BadImage, match="too many pixels"):
        to_jpeg(_png("RGB", size=(100, 100), color=(1, 2, 3)))


def test_too_big_file():
    with pytest.raises(BadImage, match="8 MB"):
        to_jpeg(b"x" * (images.MAX_UPLOAD_BYTES + 1))
