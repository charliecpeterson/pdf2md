"""Bundle images are lossless WebP, and a model server still receives PNG."""

from __future__ import annotations

import io

from PIL import Image

from pdf2md import render
from pdf2md.reader import _LOCAL_IMAGE
from pdf2md.render import png_bytes, save_image


def _image() -> Image.Image:
    image = Image.new("RGB", (64, 48), "white")
    for x in range(64):
        for y in range(0, 48, 3):
            image.putpixel((x, y), (x * 4, y * 5, (x * y) % 256))
    return image


def test_a_webp_crop_keeps_every_pixel(tmp_path):
    image = _image()
    saved = save_image(image, tmp_path / "assets" / "crop_p1.webp")
    assert saved == tmp_path / "assets" / "crop_p1.webp"
    with Image.open(saved) as back:
        assert (back.format, back.size) == ("WEBP", (64, 48))
        assert back.convert("RGB").tobytes() == image.tobytes()


def test_an_image_too_large_for_webp_is_saved_as_png(tmp_path, monkeypatch):
    monkeypatch.setattr(render, "_WEBP_MAX_SIDE", 63)
    saved = save_image(_image(), tmp_path / "page_001.webp")
    assert saved.name == "page_001.png"
    assert [path.name for path in tmp_path.iterdir()] == ["page_001.png"]


def test_a_model_gets_the_same_png_from_either_format(tmp_path):
    # Vision answers are cached under a hash of these bytes, so a cache filled when crops
    # were PNG has to keep matching.
    png = save_image(_image(), tmp_path / "crop.png")
    webp = save_image(_image(), tmp_path / "crop.webp")
    assert png_bytes(webp) == png.read_bytes() == png_bytes(png)
    assert Image.open(io.BytesIO(png_bytes(webp))).format == "PNG"


def test_the_offline_reader_shows_both_formats():
    assert _LOCAL_IMAGE.fullmatch("assets/tables_0_p3.webp")
    assert _LOCAL_IMAGE.fullmatch("assets/page_001.png")
    assert not _LOCAL_IMAGE.fullmatch("assets/../secret.webp")
