"""Read-only DingTalk application and group checks. Never prints tokens."""
import getpass
import os
import sys
import re
import json
import time
from urllib.parse import urlsplit, quote_plus
import httpx

TARGET = os.getenv("DINGTALK_TARGET", "")
TOPIC = "/v1.0/im/bot/messages/get"


def ticket(client, key, secret):
    return call(client, "/v1.0/gateway/connections/open", {
        "clientId": key, "clientSecret": secret, "ua": "wechat-next-probe/1",
        "subscriptions": [{"type": "CALLBACK", "topic": TOPIC}],
    })


def listen(client, key, secret):
    from websockets.sync.client import connect
    session = ticket(client, key, secret)
    url = session.get("endpoint", "")
    parsed = urlsplit(url)
    if parsed.scheme != "wss" or not (parsed.hostname or "").endswith(".dingtalk.com"):
        return 4
    with connect(url + "?ticket=" + quote_plus(session["ticket"]), open_timeout=12) as ws:
        print("STREAM_READY 300s", flush=True)
        end = time.monotonic() + 300
        while time.monotonic() < end:
            frame = json.loads(ws.recv(timeout=max(0, end-time.monotonic())))
            head = frame["headers"]
            if head.get("topic") == "disconnect":
                break
            ping = frame.get("type") == "SYSTEM"
            ws.send(json.dumps({"code": 200, "message": "OK", "headers": {
                "messageId": head["messageId"], "contentType": "application/json"},
                "data": frame.get("data", "{}") if ping else "{}"}))
            if head.get("topic") != TOPIC or frame.get("type") != "CALLBACK":
                continue
            event = json.loads(frame["data"])
            if (str(event.get("conversationType")) == "2" and event.get("conversationTitle") == TARGET
                    and event.get("conversationId")):
                print("openConversationId =", event["conversationId"])
                return 0
            print("Ignored nonmatching or untitled callback", flush=True)
    return 4


def call(client, path, payload, token=None):
    headers = {"x-acs-dingtalk-access-token": token} if token else {}
    response = client.post(path, json=payload, headers=headers)
    try:
        data = response.json()
    except ValueError:
        print(path, response.status_code, "non-JSON")
        return {}
    if not isinstance(data, dict):
        return {}
    if not response.is_success or data.get("success") is False:
        code = str(data.get("code", "unknown"))
        print(path, response.status_code, code if re.fullmatch(r"[\w.-]{1,90}", code) else "unknown")
        scopes = set(re.findall(r"\b[a-zA-Z0-9_.-]+\.[a-zA-Z0-9_.-]+\.(?:read|write|manage|search)\b", str(data)))
        if scopes:
            print("Scopes:", sorted(scopes))
        if "userid" in str(data.get("message", "")).lower():
            print("Check DINGTALK_USER_ID")
        return {}
    return data


def probe(client, key, secret, user=None, robot=None):
    auth = call(client, "/v1.0/oauth2/accessToken", {"appKey": key, "appSecret": secret})
    token = auth.get("accessToken")
    if not token:
        print("AUTH_FAILED")
        return 1
    print("AUTH_OK")
    if "--verify-group" in sys.argv:
        from dotenv import dotenv_values
        cid = dotenv_values(".env")["DINGTALK_CONVERSATION_ID"]
        return check_robot(client, token, cid, robot or key)
    ids = set()
    for route, field in [("groups", "keyword"), ("innerGroups", "searchKey")]:
        payload = {field: TARGET}
        if user:
            payload["userId"] = user
        result = call(client, f"/v1.0/im/{route}/search", payload, token)
        rows = (result.get("result") or {}).get("groupList") or result.get("groupInfos") or []
        ids.update(row["openConversationId"] for row in rows
                   if row.get("title") == TARGET and row.get("openConversationId"))
        if ids:
            break
    if len(ids) != 1:
        print("No unique group confirmed")
        if not ids and "--check-stream" in sys.argv:
            print("STREAM_TICKET_OK =", bool(ticket(client, key, secret).get("ticket")))
        return 2
    cid = ids.pop()
    print("openConversationId =", cid)
    return check_robot(client, token, cid, robot or key)


def check_robot(client, token, cid, robot):
    bots = call(client, "/v1.0/robot/groups/robots/query", {"openConversationId": cid}, token)
    if "chatbotInstanceVOList" not in bots:
        print("ROBOT_UNVERIFIED")
        return 3
    match = any(b.get("robotCode") == robot for b in bots["chatbotInstanceVOList"])
    print("ROBOT_MATCH =", match)
    return 0 if match else 3


if __name__ == "__main__":
    if not TARGET and "--verify-group" not in sys.argv:
        sys.exit("Set DINGTALK_TARGET to the exact group title")
    key = os.getenv("DINGTALK_APP_KEY") or input("AppKey: ").strip()
    secret = os.getenv("DINGTALK_APP_SECRET") or getpass.getpass("AppSecret (hidden): ").strip()
    try:
        with httpx.Client(base_url="https://api.dingtalk.com", timeout=12) as api:
            if "--listen" in sys.argv:
                sys.exit(listen(api, key, secret))
            sys.exit(probe(api, key, secret, os.getenv("DINGTALK_USER_ID"), os.getenv("DINGTALK_ROBOT_CODE")))
    except Exception as exc:
        sys.exit(type(exc).__name__)
