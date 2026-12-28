import base64
import io
from datetime import datetime
from unittest.mock import Mock

from PIL import Image
import pytest

from cloud import login_watch as watch
from cloud.login_setup import native_manifest


@pytest.fixture(autouse=True)
def wall_clock(monkeypatch):
    clock = Mock(return_value=datetime(2026, 12, 28, 10, tzinfo=watch.BEIJING))
    monkeypatch.setattr(watch, "local_now", clock)
    return clock


@pytest.mark.parametrize("day,hour,minute,allowed", [
    (25,18,59,True), (25,19,0,False), (26,12,0,False),
    (27,10,0,False), (28,9,29,False), (28,9,30,True)])
def test_window(day, hour, minute, allowed):
    assert watch.in_window(datetime(2026,12,day,hour,minute,tzinfo=watch.BEIJING)) is allowed


def test_deferred_login(tmp_path, wall_clock):
    state = watch.State(Mock(), tmp_path/"restart")
    wall_clock.return_value = datetime(2026,12,25,19,0,tzinfo=watch.BEIJING)
    for kind in ("expired","login","qr"):
        assert state.handle({"kind":kind})["action"] == "wait"
    assert not state.flag.exists()
    state.messenger.send.assert_not_called()
    wall_clock.return_value = datetime(2026,12,28,9,30,tzinfo=watch.BEIJING)
    assert state.handle({"kind":"qr"})["action"] == "wait"
    assert state.handle({"kind":"login"})["action"] == "restart"
    assert state.flag.exists()


def test_manual_login_cancels_deferred(tmp_path, wall_clock):
    state = watch.State(Mock(), tmp_path/"restart")
    wall_clock.return_value = wall_clock.return_value.replace(hour=7)
    state.handle({"kind":"expired"})
    state.handle({"kind":"online"})
    wall_clock.return_value = wall_clock.return_value.replace(hour=10)
    state.handle({"kind":"online"})
    assert not state.deferred and not state.flag.exists()


def test_upload_crosses_closing_time(wall_clock):
    bot = Mock()
    wall_clock.side_effect = [wall_clock.return_value.replace(hour=18,minute=59),
                              wall_clock.return_value.replace(hour=19)]
    assert watch.DirectMessage(bot, "example").send(b"image") is False
    bot.client.post.assert_not_called()


def picture(color):
    buf = io.BytesIO()
    Image.new("RGB", (120, 120), color).save(buf, "PNG")
    return {"kind":"qr", "png":base64.b64encode(buf.getvalue()).decode()}


def test_private_only(monkeypatch):
    monkeypatch.setenv("WECHAT_LOGIN_STAFF_ID", "00example")
    bot = Mock(target={"robotCode":"example"})
    bot.upload.return_value = "media"
    response = bot.client.post.return_value
    response.json.return_value = {"processQueryKey":"accepted"}
    private = watch.DirectMessage(bot, watch.recipient())
    private.send(b"image")
    args, kwargs = bot.client.post.call_args
    assert args[0].endswith("/robot/oToMessages/batchSend")
    assert kwargs["json"]["userIds"] == ["00example"]
    assert "openConversationId" not in kwargs["json"]
    response.json.return_value["invalidStaffIdList"] = ["00example"]
    with pytest.raises(ValueError):
        private.send(b"image")
    bot.send.assert_not_called()
    bot.post.assert_not_called()
    monkeypatch.setenv("WECHAT_LOGIN_STAFF_ID", "one,two")
    with pytest.raises(ValueError):
        watch.recipient()


def test_recovery(monkeypatch, tmp_path):
    clock = Mock(return_value=0)
    monkeypatch.setattr(watch.time, "monotonic", clock)
    flag = tmp_path/"restart"
    messenger = Mock()
    state = watch.State(messenger, flag)
    def event(kind):
        return state.handle({"kind":kind})["action"]
    event("online")
    assert event("expired") == "restart" and flag.exists()
    assert event("login") == "wait"
    flag.unlink()
    clock.return_value = 15
    assert event("login") == "ready"
    state.handle(picture("red"))
    for t, color in [(20,"green"),(150,"red"),(160,"blue"),(500,"green"),(900,"pink")]:
        clock.return_value = t
        state.handle(picture(color))
    assert messenger.send.call_count == 3
    event("online")
    assert not state.sent and state.attempts == 0
    assert event("login") == "restart"


def test_start_logged_out(tmp_path):
    state = watch.State(Mock(), tmp_path/"flag")
    assert state.handle({"kind":"login"})["action"] == "ready"
    with pytest.raises(ValueError):
        state.handle({"kind":"qr","png":"invalid"})
    state.messenger.send.assert_not_called()
    host = native_manifest("/opt/wechat-cloud/extension")
    assert len(host["allowed_origins"]) == 1 and "*" not in str(host)


def test_probe_is_not_browser_confirmation(tmp_path):
    state = watch.State(Mock(), tmp_path/"restart")
    assert state.handle({"kind":"ping"})["action"] == "pong"
    assert not (tmp_path/"browser-ready").exists()
    assert state.handle({"kind":"page"})["action"] == "ok"
    assert (tmp_path/"browser-ready").exists()
    assert not state.online
    state.messenger.send.assert_not_called()
