import json
from unittest.mock import patch

import httpx
import ding_probe as ding
import pytest


@pytest.fixture(autouse=True)
def sample_target(monkeypatch):
    monkeypatch.setattr(ding, "TARGET", "Example group")


def test_stream_filters_and_stops(capsys):
    def event(title, cid):
        return json.dumps({"type": "CALLBACK", "headers": {"messageId": cid, "topic": ding.TOPIC},
                           "data": json.dumps({"conversationType": "2", "conversationTitle": title,
                                               "conversationId": cid, "text": "private"})})

    with patch.object(ding, "ticket", return_value={"endpoint": "wss://test.dingtalk.com", "ticket": "fake"}), \
            patch("websockets.sync.client.connect") as connect:
        ws = connect.return_value.__enter__.return_value
        ws.recv.side_effect = [event(ding.TARGET+"2", "cidOther"), event(ding.TARGET, "cidTarget")]
        assert ding.listen(None, "", "") == 0
        assert ws.send.call_count == 2
    out = capsys.readouterr().out
    assert "cidTarget" in out and "cidOther" not in out and "private" not in out


def test_search_fallback(capsys):
    def request(req):
        assert req.method == "POST"
        if req.url.path.endswith("/accessToken"):
            return httpx.Response(200, json={"accessToken": "privateToken"})
        assert req.headers["x-acs-dingtalk-access-token"] == "privateToken"
        if req.url.path.endswith("/groups/search"):
            return httpx.Response(403, json={"code": "Forbidden", "message": "privateToken"})
        if req.url.path.endswith("/innerGroups/search"):
            return httpx.Response(200, json={"groupInfos": [{"title": ding.TARGET, "openConversationId": "cidX"}]})
        assert req.url.path.endswith("/robots/query")
        return httpx.Response(200, json={"chatbotInstanceVOList": [{"robotCode": "key"}]})

    with httpx.Client(base_url="https://example.invalid", transport=httpx.MockTransport(request)) as api:
        assert ding.probe(api, "key", "privateSecret") == 0
    assert "private" not in capsys.readouterr().out
