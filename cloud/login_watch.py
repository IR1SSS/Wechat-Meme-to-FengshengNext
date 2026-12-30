"""QR notifications for the administrator of this server's own WeChat browser."""
import base64
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import re
import socketserver
import sys
import time

import httpx
from PIL import Image

if __package__:
    from .login_host import SOCKET, LIMIT
else:
    from login_host import SOCKET, LIMIT

sys.path.insert(0, "/opt/wechat-relay")
from ding_relay import API, Bot, invoke

RESTART = Path("/run/wechat-login/restart")
MAX_NOTICES = 3
BEIJING = timezone(timedelta(hours=8))


def local_now():
    return datetime.now(BEIJING)


def in_window(at):
    return at.weekday() < 5 and (9, 30) <= (at.hour, at.minute) < (19, 0)


def recipient():
    user = os.environ.get("WECHAT_LOGIN_STAFF_ID", "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", user):
        raise ValueError("Configure one recipient")
    return user


def clean_png(encoded):
    raw = base64.b64decode(encoded, validate=True)
    with Image.open(io.BytesIO(raw), formats=("PNG",)) as image:
        if image.width != image.height or not 80 <= image.width <= 1024 or image.is_animated:
            raise ValueError("Invalid QR dimensions")
        result = io.BytesIO()
        pixels = image.convert("RGBA")
        pixels.info.clear()
        pixels.save(result, "PNG")
        return result.getvalue()


class DirectMessage:
    def __init__(self, bot, user):
        self.bot = bot
        self.user = user

    def send(self, png):
        if not in_window(local_now()):
            return False
        media = self.bot.upload(png, "png")
        if not media:
            raise ValueError("Missing media")
        token = self.bot.token()
        if not in_window(local_now()):
            return False
        result = invoke(self.bot.client.post(
            API + "robot/oToMessages/batchSend",
            headers={"x-acs-dingtalk-access-token": token},
            json={"robotCode": self.bot.target["robotCode"], "userIds": [self.user],
                  "msgKey": "sampleImageMsg", "msgParam": json.dumps({"photoURL": media})}))
        if (not result.get("processQueryKey") or result.get("invalidStaffIdList")
                or result.get("flowControlledStaffIdList")):
            raise ValueError("Private delivery not accepted")
        return True


class State:
    def __init__(self, messenger, flag=RESTART):
        self.messenger = messenger
        self.flag = flag
        self.online = False
        self.recovering = False
        self.sent = set()
        self.next_send = 0
        self.last_restart = float("-inf")
        self.attempts = 0
        self.last_stage = None
        self.deferred = False
        self.recovery_day = None

    def handle(self, msg):
        kind = msg["kind"]
        now = time.monotonic()
        if kind == "ping":
            return {"action":"pong"}
        if kind in ("tab_reload", "tab_limit", "tab_error"):
            print(kind.upper(), flush=True)
            return {"action":"ok"}
        if kind == "page":
            self.flag.with_name("browser-ready").touch(mode=0o600)
            print("BROWSER_CONNECTED", flush=True)
            return {"action":"ok"}
        if kind in ("no_image", "capture_failed"):
            if kind != self.last_stage:
                print("QR_WAIT_IMAGE" if kind == "no_image" else "QR_CAPTURE_FAILED", flush=True)
            self.last_stage = kind
            return {"action":"ok"}
        if kind == "online":
            if not self.flag.exists() and now - self.last_restart > 10:
                if not self.online:
                    print("INBOX_ONLINE", flush=True)
                self.online = True
                self.deferred = False
                self.recovery_day = None
                self.last_stage = None
                self.recovering = False
                self.sent.clear()
                self.attempts = self.next_send = 0
            return {"action": "ok"}
        if kind not in ("login", "expired", "qr"):
            raise ValueError("Unknown event")
        wall = local_now()
        if not in_window(wall):
            if not self.deferred:
                print("LOGIN_DEFERRED Mon-Fri 09:30-19:00 UTC+8", flush=True)
            self.deferred = True
            return {"action": "wait", "wait": 15}
        # Act only on a fresh browser report. Never store or replay an overnight QR.
        if self.deferred or self.recovery_day not in (None, wall.date()):
            if kind == "qr":
                return {"action": "wait", "wait": 5}
            self.deferred = False
            self.recovering = False
            self.online = False
            self.last_stage = None
            self.sent.clear()
            self.attempts = self.next_send = 0
            kind = "expired"
        self.recovery_day = wall.date()
        if not self.recovering and (kind == "expired" or (kind == "login" and self.online)):
            if now - self.last_restart < 120:
                return {"action": "wait", "wait": 30}
            self.flag.touch(mode=0o600)
            self.last_restart = now
            self.online = False
            self.recovering = True
            print("SESSION_EXPIRED restart requested", flush=True)
            return {"action": "restart"}
        if kind == "expired" or self.online or self.flag.exists() or now - self.last_restart < 5:
            return {"action": "wait", "wait": 5}
        if self.attempts >= MAX_NOTICES:
            return {"action": "wait", "wait": 60}
        if now < self.next_send:
            return {"action": "wait", "wait": int(self.next_send - now) + 1}
        if kind == "login":
            if self.last_stage is None:
                print("LOGIN_PAGE", flush=True)
                self.last_stage = "login"
            self.recovering = True
            return {"action": "ready"}
        if not self.recovering:
            raise ValueError("No login page")
        png = clean_png(msg["png"])
        digest = hashlib.sha256(png).digest()
        if digest in self.sent:
            return {"action": "sent"}
        self.attempts += 1
        self.next_send = now + (120 if self.attempts == 1 else 300)
        if self.attempts == MAX_NOTICES:
            print("LAST_QR_ATTEMPT", flush=True)
        print("QR_DM_ATTEMPT", self.attempts, flush=True)
        if self.messenger.send(png) is False:
            self.deferred = True
            return {"action": "wait", "wait": 15}
        self.sent.add(digest)
        print("QR_DM_ACCEPTED", self.attempts, flush=True)
        return {"action": "sent"}


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(5)
        try:
            raw = self.rfile.read(LIMIT+1)
            if len(raw) > LIMIT:
                raise ValueError("Message too large")
            reply = self.server.state.handle(json.loads(raw))
        except Exception as exc:
            print("LOGIN_NOTICE_ERROR", type(exc).__name__, flush=True)
            reply = {"action": "error", "wait": 60}
        try:
            self.wfile.write(json.dumps(reply).encode())
        except OSError:
            pass


def main():
    user = recipient()
    os.umask(0o077)
    Path(SOCKET).unlink(missing_ok=True)
    with httpx.Client(timeout=10, trust_env=False) as client:
        key = os.environ["DINGTALK_APP_KEY"]
        bot = Bot(client, key, os.environ["DINGTALK_APP_SECRET"], None,
                  os.environ.get("DINGTALK_ROBOT_CODE"))
        with socketserver.UnixStreamServer(SOCKET, Handler) as server:
            server.state = State(DirectMessage(bot, user))
            print("LOGIN_WATCH_READY Mon-Fri 09:30-19:00 UTC+8", flush=True)
            server.serve_forever()


if __name__ == "__main__":
    main()
