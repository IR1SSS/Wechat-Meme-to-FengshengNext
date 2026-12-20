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
        assert im.n_frames == 30 and im.info["loop"] == 0
        assert [x.info["duration"] for x in ImageSequence.Iterator(im)] == [50] * 30


@pytest.mark.parametrize("loop", [None, 0, 3])
def test_duplicate_frames_and_irregular_timing(loop):
    from ding_relay import _gif
    red = Image.new("RGBA", (280, 140), "red")
    blue = Image.new("RGBA", red.size, "blue")
    frames = [red, red, blue, blue, red]
    times = [0, 10, 20, 110, 70]
    raw = _gif(frames, times, loop)
    with Image.open(io.BytesIO(raw)) as im:
        assert im.info.get("loop") == loop
        assert im.n_frames == len(times)
        for frame, delay, expected in zip(ImageSequence.Iterator(im), times, frames, strict=True):
            assert frame.info["duration"] == delay
            assert frame.convert("RGBA").tobytes() == expected.tobytes()


def test_fast_motion_retains_order():
    frames = []
    times = [10, 20, 30, 40] * 6
    for i in range(len(times)):
        im = Image.new("RGB", (480, 120), "white")
        ImageDraw.Draw(im).rectangle((20*i, 25, 20*i+18, 100), fill="black")
        frames.append(im)
    buf = io.BytesIO()
    frames[0].save(buf, "GIF", save_all=True, append_images=frames[1:], duration=times)
    raw, ext, size = sticker(buf.getvalue())
    assert ext == "gif" and size[0] == 280
    with Image.open(io.BytesIO(raw)) as im:
        assert im.n_frames == len(times)
        for i, frame in enumerate(ImageSequence.Iterator(im)):
            assert frame.info["duration"] == times[i]
            assert frame.convert("L").getpixel((round((i+0.5)*im.width/24), im.height//2)) < 40


@pytest.mark.parametrize("extra", [-1, 0, 1])
def test_sampling_boundary(extra):
    from ding_relay import GIF_GOAL, _fit_frames
    full = bytes(GIF_GOAL + extra)
    delays = [20] * 12
    with patch("ding_relay._encode_frames", return_value=b"smaller") as encode:
        result, times = _fit_frames(list(range(12)), delays, 0, False, full)
    if extra <= 0:
        encode.assert_not_called()
        assert result is full and times == delays
    else:
        encode.assert_called_once()
        assert result == b"smaller" and 2 <= len(times) < len(delays)
    assert sum(times) == sum(delays)


def test_large_gif_fallback(monkeypatch):
    import ding_relay
    frames = [Image.new("RGB", (310, 120), (i * 10, 0, 100)) for i in range(20)]
    buf = io.BytesIO()
    frames[0].save(buf, "GIF", save_all=True, append_images=frames[1:], duration=20, loop=2)
    monkeypatch.setattr(ding_relay, "GIF_GOAL", 1)
    raw, _, _ = sticker(buf.getvalue())
    with Image.open(io.BytesIO(raw)) as im:
        assert 2 <= im.n_frames < 20 and im.info["loop"] == 2
        assert sum(x.info["duration"] for x in ImageSequence.Iterator(im)) == 400
