import os
import tempfile
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
from ding_relay import Relay, diagnostic


@pytest.fixture
def case():
    with tempfile.TemporaryDirectory(dir="tests") as tmp:
        folder = Path(tmp)
        db = folder / "state.db"
        bot = Mock(target={"openConversationId": "cidtest"})
        bot.send.return_value = "receipt"
        bot.status.return_value = "SUCCESS"
        with patch("ding_relay.time.time", return_value=100) as clock:
            relay = Relay(folder, db, bot)
            f = folder/"123.gif"
            f.write_bytes(diagnostic("gif"))
            os.utime(f, (110,110))
            clock.return_value = 120
            yield relay, f, bot, clock
            relay.db.close()


def test_restart_and_cleanup(case):
    relay, f, bot, clock = case
    relay.process(f)
    assert f.exists()
    relay.db.close()
    other = Relay(f.parent, f.parent/"state.db", bot)
    clock.return_value = 130
    with patch.object(Path, "unlink", side_effect=PermissionError), pytest.raises(PermissionError):
        other.process(f)
    assert f.exists()
    other.process(f)
    assert not f.exists()
    bot.send.assert_called_once()
    bot.status.assert_called_once_with("receipt")
    other.db.close()


@pytest.mark.parametrize("status", ["FAILED", "PENDING", None, TimeoutError()])
def test_no_success(case, status):
    relay, f, bot, clock = case
    bot.status.side_effect = [status]
    relay.process(f)
    clock.return_value = 130
    relay.process(f)
    assert f.exists()
    bot.send.assert_called_once()


def test_ambiguous(case):
    relay, f, bot, clock = case
    bot.send.side_effect = TimeoutError()
    relay.process(f)
    clock.return_value = 900
    relay.process(f)
    assert f.exists()
    bot.send.assert_called_once()


def test_upload_retry(case):
    relay, f, bot, clock = case
    bot.upload.side_effect = [TimeoutError(), "media"]
    relay.process(f)
    assert f.exists() and not bot.send.called
    clock.return_value = 160
    relay.process(f)
    clock.return_value = 170
    relay.process(f)
    assert not f.exists()
    bot.send.assert_called_once_with("media")


def test_ignore(case):
    relay, f, bot, clock = case
    os.utime(f, (90,90))
    relay.process(f)
    for name in ["photo.png", "456.gif.crdownload", "123.txt"]:
        path = f.parent/name
        path.write_bytes(b"test")
        os.utime(path,(110,110))
        relay.process(path)
        assert path.exists()
    assert f.exists() and not bot.upload.called


def test_replaced(case):
    relay, f, bot, clock = case
    relay.process(f)
    f.write_bytes(b"replacement")
    os.utime(f,(121,121))
    clock.return_value = 135
    relay.process(f)
    assert f.exists() and not bot.status.called
    bot.send.assert_called_once()


def test_upload_uses_copy(case):
    import io
    from PIL import Image
    relay, f, bot, clock = case
    buf = io.BytesIO()
    Image.new("RGB", (800, 400), "red").save(buf, "JPEG")
    f = f.with_suffix(".jpg")
    f.write_bytes(buf.getvalue())
    os.utime(f, (110, 110))
    relay.process(f)
    content, ext = bot.upload.call_args.args
    assert ext == "png" and Image.open(io.BytesIO(content)).size == (280, 140)
    assert f.read_bytes() == buf.getvalue()
    clock.return_value = 130
    relay.process(f)
    assert not f.exists()


def test_disable_and_fallback(case, monkeypatch):
    relay, f, bot, clock = case
    monkeypatch.setenv("STICKER_COMPRESS", "0")
    with patch("ding_relay.sticker") as convert:
        relay.process(f)
        convert.assert_not_called()
    monkeypatch.setenv("STICKER_COMPRESS", "1")
    f2 = f.with_name("124.gif")
    f2.write_bytes(f.read_bytes())
    os.utime(f2, (110,110))
    with patch("ding_relay.sticker", side_effect=ValueError):
        relay.process(f2)
    assert bot.upload.call_count == 2
    bot.upload.assert_called_with(f.read_bytes(), "gif")
