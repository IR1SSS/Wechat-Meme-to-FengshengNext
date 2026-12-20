import io
from unittest.mock import patch

import pytest
from PIL import Image, ImageDraw, ImageSequence

from ding_relay import diagnostic, sticker


@pytest.mark.parametrize("ext", ["png", "gif"])
def test_small_samples_untouched(ext):
    data = diagnostic(ext)
    assert sticker(data) == (data, ext, (280, 140))


@pytest.mark.parametrize("fmt,size", [("JPEG", (120, 80)), ("WEBP", (840, 420)), ("PNG", (600, 300))])
def test_static_normalization(fmt, size):
    buf = io.BytesIO()
    Image.new("RGB", size, "orange").save(buf, fmt)
    raw, ext, dimensions = sticker(buf.getvalue())
    with Image.open(io.BytesIO(raw)) as image:
        assert ext == "png" and image.format == "PNG"
        assert dimensions == image.size == ((120, 80) if size[0] < 280 else (280, 140))


def test_transparent_animation():
    frames = []
    for i in range(12):
        im = Image.new("RGBA", (420, 210))
        ImageDraw.Draw(im).rectangle((30*i, 50, 30*i+45, 95), fill="red")
        frames.append(im)
    buf = io.BytesIO()
    frames[0].save(buf, "GIF", save_all=True, append_images=frames[1:],
                   duration=100, loop=3, disposal=2)
    raw, ext, dimensions = sticker(buf.getvalue())
    with Image.open(io.BytesIO(raw)) as image:
        assert ext == "gif" and dimensions == (280, 140)
        assert image.n_frames == 12 and image.info["loop"] == 3
        for i, frame in enumerate(ImageSequence.Iterator(image)):
            pixels = frame.convert("RGBA")
            assert pixels.getpixel((20*i+10, 45))[3] == 255
            assert pixels.getpixel((270, 120))[3] == 0
            if i:
                assert pixels.getpixel((20*i-10, 45))[3] == 0


def test_large_animation_timing():
    frames = [Image.effect_noise((240, 240), 55) for _ in range(30)]
    buf = io.BytesIO()
    frames[0].save(buf, "GIF", save_all=True, append_images=frames[1:], duration=50, loop=0)
    raw, ext, size = sticker(buf.getvalue())
    assert len(raw) < len(buf.getvalue())
    assert min(size) >= 160
    with Image.open(io.BytesIO(raw)) as im:
        assert im.n_frames >= 15 and im.info["loop"] == 0
        assert sum(x.info["duration"] for x in ImageSequence.Iterator(im)) == 1500
