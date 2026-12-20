"""DingTalk image relay. Test sends only generated diagnostic patterns."""
import getpass
import hashlib
import io
import json
import os
import re
import sqlite3
import stat
import time
from pathlib import Path

import httpx
from PIL import GifImagePlugin, Image, ImageChops, ImageOps, ImageSequence

API = "https://api.dingtalk.com/v1.0/"


MAX_EDGE = 280
PNG_GOAL = 32 * 1024
GIF_GOAL = 512 * 1024


def _png(frame):
    """Prefer lossless PNG. A larger photo gets one palette conversion."""
    buf = io.BytesIO()
    frame.save(buf, "PNG", optimize=True)
    original = buf.getvalue()
    if len(original) <= PNG_GOAL:
        return original
    if frame.getchannel("A").getextrema() == (255, 255):
        frame = frame.convert("RGB")
    buf = io.BytesIO()
    frame.quantize(colors=256, dither=Image.Dither.NONE).save(buf, "PNG", optimize=True)
    return min(original, buf.getvalue(), key=len)


def _encode_frames(images, delays, loop, transparent):
    # Pillow save_all merges identical neighbours even with optimize=False.
    # Emit one image descriptor per source frame, including unchanged frames.
    info = {"transparency": 255, "background": 255}
    if loop is not None:
        info["loop"] = loop
    header, _ = GifImagePlugin.getheader(images[0].copy(), info=info)
    out = io.BytesIO()
    out.writelines(header)
    previous = None
    for image, delay in zip(images, delays, strict=True):
        part, offset = image, (0, 0)
        if previous is not None and not transparent:
            delta = ImageChops.subtract_modulo(image, previous)
            box = delta.getbbox() or (0, 0, 1, 1)
            offset = box[:2]
            part = image.crop(box)
            unchanged = delta.crop(box).point([255] + [0] * 255, mode="L")
            part.paste(255, mask=unchanged)
        out.writelines(GifImagePlugin.getdata(
            part, offset=offset, duration=delay, disposal=2 if transparent else 1,
            transparency=255))
        previous = image
    out.write(b";")
    return out.getvalue()


def _sample(frames, delays, interval):
    # Quantize frame start times, carrying skipped time into the previous frame.
    images, times = [], []
    elapsed = next_start = 0
    for frame, delay in zip(frames, delays, strict=True):
        if elapsed >= next_start:
            images.append(frame)
            times.append(delay)
            next_start = (elapsed // interval + 1) * interval
        else:
            times[-1] += delay
        elapsed += delay
    if len(images) < 2:
        return frames, delays
    return images, times


def _fit_frames(images, delays, loop, transparent, full):
    if len(full) <= GIF_GOAL:
        return full, delays
    best, times = full, delays
    previous = delays
    for interval in (50, 60, 80, 90, 100):
        sampled, durations = _sample(images, delays, interval)
        if durations == previous or len(sampled) == len(images):
            continue
        previous = durations
        if max(durations) > 655350:
            continue
        candidate = _encode_frames(sampled, durations, loop, transparent)
        if len(candidate) < len(best):
            best, times = candidate, durations
        if len(best) <= GIF_GOAL:
            break
    return best, times


def _gif(images, delays, loop):
    best = None
    # Each pass uses the decoded source. Never re-compress an earlier attempt.
    strip = Image.new("RGB", (48, 48 * len(images)))
    for i, frame in enumerate(images):
        strip.paste(frame.convert("RGB").resize((48, 48), Image.Resampling.BOX), (0, i * 48))
    transparent = any(im.getchannel("A").getextrema()[0] < 128 for im in images)
    # Palette entry 255 is reserved for transparency and unchanged pixels.
    for edge, colors in [(280, 255), (240, 192), (208, 128), (180, 128), (160, 96)]:
        palette = strip.quantize(colors=colors, dither=Image.Dither.NONE)
        output = []
        previous = None
        for frame in images:
            image = frame.copy()
            resample = Image.Resampling.BILINEAR if edge <= 180 else Image.Resampling.LANCZOS
            image.thumbnail((edge, edge), resample)
            rgb = image.convert("RGB")
            if previous is not None and not transparent and edge <= 208:
                # Stabilize near-identical pixels in noisy GIFs using the last kept colour.
                r, g, b = ImageChops.difference(rgb, previous).split()
                delta = ImageChops.lighter(r, ImageChops.lighter(g, b))
                rgb.paste(previous, mask=delta.point(lambda v: 255 if v < 18 else 0))
            previous = rgb
            indexed = rgb.quantize(palette=palette, dither=Image.Dither.NONE)
            indexed.putpalette(bytes(indexed.getpalette()[:765]).ljust(768, b"\x00"))
            if transparent:
                indexed.paste(255, mask=image.getchannel("A").point(lambda a: 255 if a < 128 else 0))
                indexed.info["transparency"] = 255
            output.append(indexed)
        candidate = _encode_frames(output, delays, loop, transparent)
        if best is None or len(candidate) < len(best):
            best = candidate
            best_frames = output
        if len(candidate) <= GIF_GOAL:
            break
    best, expected = _fit_frames(best_frames, delays, loop, transparent, best)
    with Image.open(io.BytesIO(best)) as check:
        if (check.info.get("loop") != loop or
                [f.info.get("duration", 0) for f in ImageSequence.Iterator(check)] != expected or
                sum(expected) != sum(delays)):
            raise ValueError("GIF frame timing mismatch")
    return best


def sticker(data):
    """Return upload bytes, type and dimensions. Never overwrite the download."""
    with Image.open(io.BytesIO(data), formats=("PNG", "JPEG", "WEBP", "GIF")) as src:
        width, height = src.size
        if width * height > 16_000_000:
            raise ValueError("Oversized canvas")
        animated = getattr(src, "is_animated", False)
        if not animated:
            if src.format == "PNG" and max(src.size) <= MAX_EDGE and len(data) <= PNG_GOAL:
                return data, "png", src.size
            img = ImageOps.exif_transpose(src)
            img.thumbnail((MAX_EDGE, MAX_EDGE), Image.Resampling.LANCZOS)
            img = img.convert("RGBA")
            img.info.clear()
            return _png(img), "png", img.size
        if src.format == "GIF" and max(src.size) <= MAX_EDGE and len(data) <= GIF_GOAL:
            return data, "gif", src.size
        loop = src.info.get("loop")
        frames, delays = [], []
        for index, frame in enumerate(ImageSequence.Iterator(src)):
            if index >= 300 or (index+1)*width*height > 100_000_000:
                raise ValueError("Animation decode budget exceeded")
            if index == 0 and src.format == "PNG" and src.info.get("default_image"):
                continue
            image = frame.convert("RGBA")
            image.thumbnail((MAX_EDGE, MAX_EDGE), Image.Resampling.LANCZOS)
            image.info.clear()
            frames.append(image)
            duration = frame.info.get("duration", 0 if src.format == "GIF" else 100)
            delays.append(round(duration / 10) * 10)
        result = _gif(frames, delays, loop)
        if src.format == "GIF" and len(result) >= len(data) and max(src.size) <= MAX_EDGE:
            return data, "gif", src.size
        with Image.open(io.BytesIO(result)) as check:
            log("gif_frames", len(frames), "->", check.n_frames,
                "over_budget" if len(result) > GIF_GOAL else "within_budget")
            return result, "gif", check.size


class ApiError(Exception):
    pass


def invoke(response):
    data = response.json()
    if (not response.is_success or data.get("errcode", 0) or data.get("code")
            or data.get("success") is False):
        code = str(data.get("code") or data.get("errcode"))
        if not re.fullmatch(r"[\w.-]{1,90}", code):
            code = "unknown"
        raise ApiError(f"HTTP {response.status_code} {code}")
    return data


class Bot:
    def __init__(self, client, key, secret, group, robot=None):
        self.client, self.key, self.secret = client, key, secret
        self.target = dict(robotCode=robot or key, openConversationId=group)
        self.expiry = 0

    def token(self):
        if time.monotonic() >= self.expiry:
            data = invoke(self.client.post(API+"oauth2/accessToken",
                          json=dict(appKey=self.key, appSecret=self.secret)))
            self.access = data["accessToken"]
            self.expiry = time.monotonic() + max(0, int(data["expireIn"])-180)
        return self.access

    def upload(self, image, ext):
        mime = "jpeg" if ext == "jpg" else ext
        response = self.client.post("https://oapi.dingtalk.com/media/upload",
            params={"access_token": self.token(), "type": "image"},
            files={"media": ("image."+ext, image, "image/"+mime)})
        return invoke(response)["media_id"]

    def post(self, method, **kw):
        return invoke(self.client.post(API+"robot/groupMessages/"+method,
            headers={"x-acs-dingtalk-access-token": self.token()}, json={**self.target, **kw}))

    def send(self, media):
        result = self.post("send", msgKey="sampleImageMsg",
                           msgParam=json.dumps({"photoURL": media}))
        if not result.get("processQueryKey"):
            raise ValueError("missing receipt")
        return result["processQueryKey"]

    def status(self, receipt):
        return self.post("query", processQueryKey=receipt, maxResults=1).get("sendStatus")


def diagnostic(ext):
    from PIL import Image, ImageDraw
    frames = []
    for k in range(12 if ext == "gif" else 1):
        im = Image.new("RGB", (280, 140), "#10243e")
        d = ImageDraw.Draw(im)
        d.text((20, 18), "NEXT   /   "+ext.upper()+" TEST", fill="white", font_size=24)
        for i in range(12):
            x = 20 + i*20
            d.rounded_rectangle((x,72,x+15,114),4,
                fill="#21dab8" if i<=k or ext=="png" else "#324965")
        frames.append(im)
    buf = io.BytesIO()
    if ext == "gif":
        frames[0].save(buf, "GIF", save_all=True, append_images=frames[1:], duration=120, loop=0)
    else:
        frames[0].save(buf, "PNG")
    return buf.getvalue()


def test_send(bot):
    group = bot.target["openConversationId"]
    if not group or input("Confirm two test images by typing the target group ID: ").strip() != group:
        raise SystemExit("Cancelled")
    for ext in ["png", "gif"]:
        stage = "upload"
        try:
            media = bot.upload(diagnostic(ext), ext)
            print(ext, "uploaded", flush=True)
            stage = "send"
            receipt = bot.send(media)
            print(ext, "accepted", flush=True)
            stage = "query"
            time.sleep(2)
            print(ext, "status", bot.status(receipt), flush=True)
        except Exception as exc:
            print(ext, stage, str(exc) if isinstance(exc, ApiError) else type(exc).__name__, flush=True)
            if stage != "query" and isinstance(exc, ApiError) and "403" in str(exc):
                break


def signature(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode):
        return None
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)


def log(*items):
    print(*items, flush=True)


class Relay:
    def __init__(self, folder, database, bot):
        self.folder, self.bot = Path(folder), bot
        self.db = sqlite3.connect(database, isolation_level=None)
        self.db.execute("CREATE TABLE IF NOT EXISTS jobs(mid TEXT PRIMARY KEY, digest TEXT, "
                        "state TEXT, receipt TEXT, due REAL, tries INTEGER, target TEXT)")
        self.db.execute("CREATE TABLE IF NOT EXISTS baseline(start REAL)")
        self.db.execute("INSERT INTO baseline SELECT ? WHERE NOT EXISTS (SELECT 1 FROM baseline)", (time.time(),))
        self.start = self.db.execute("SELECT start FROM baseline").fetchone()[0]
        self.target = json.dumps(bot.target, sort_keys=True)

    def save(self, mid, digest, state, receipt="", delay=0, tries=0):
        self.db.execute("INSERT OR REPLACE INTO jobs VALUES(?,?,?,?,?,?,?)",
                        (mid, digest, state, receipt, time.time()+delay, tries, self.target))
        log(mid, state)

    def process(self, path):
        m = re.fullmatch(r"([0-9]{1,20})(?: \([0-9]+\))?\.(gif|png|jpg|jpeg|webp)", path.name.lower())
        if not m:
            return
        mid, ext = m.groups()
        sig = signature(path)
        if not sig or not 0 < sig[2] <= 10500000:
            return
        modified = sig[3]/1e9
        if modified < self.start or modified > time.time()-4:
            return
        row = self.db.execute("SELECT digest,state,receipt,due,tries,target FROM jobs WHERE mid=?", (mid,)).fetchone()
        state, receipt, tries = "upload", "", 0
        if row:
            prior, state, receipt, due, tries, target = row
            if target != self.target or state in ("sending", "failed") or due > time.time():
                return
        data = path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if signature(path) != sig or (row and prior != digest):
            return
        if state == "upload":
            payload = data
            if os.getenv("STICKER_COMPRESS", "1") != "0":
                try:
                    payload, upload_ext, size = sticker(data)
                    log(mid, "sticker", ext, len(data), "->", upload_ext, len(payload),
                        f"{size[0]}x{size[1]}", "original" if payload is data else "converted")
                    ext = upload_ext
                except Exception as exc:
                    log(mid, "original_fallback", type(exc).__name__)
            try:
                media = self.bot.upload(payload, ext)
            except Exception as exc:
                log(mid, "upload", str(exc) if isinstance(exc, ApiError) else type(exc).__name__)
                self.save(mid, digest, "upload", delay=min(3600, 30*2**min(tries,7)), tries=tries+1)
                return
            # Persist before the non-idempotent call. An ambiguous timeout requires review.
            self.save(mid, digest, "sending")
            try:
                receipt = self.bot.send(media)
            except Exception as exc:
                log(mid, "CHECK_SEND", str(exc) if isinstance(exc, ApiError) else type(exc).__name__)
                return
            self.save(mid, digest, "pending", receipt, 2)
            return
        if state == "pending":
            try:
                result = self.bot.status(receipt)
            except Exception as exc:
                log(mid, "query", str(exc) if isinstance(exc, ApiError) else type(exc).__name__)
                result = None
            if result != "SUCCESS":
                if result in ("FAILED", "FAIL") or tries >= 12:
                    self.save(mid, digest, "failed", receipt)
                else:
                    self.save(mid, digest, "pending", receipt, min(3600, 5*2**tries), tries+1)
                return
            self.save(mid, digest, "sent")
            state = "sent"
        if state == "sent" and signature(path) == sig:
            path.unlink()
            log(mid, "deleted")

    def run(self):
        import fcntl
        with open("relay.lock", "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            log("READY", self.folder, "sticker_mode", os.getenv("STICKER_COMPRESS", "1"), "gif=full_first_512KiB")
            while True:
                for path in self.folder.iterdir():
                    try:
                        self.process(path)
                    except OSError as exc:
                        log("filesystem", type(exc).__name__)
                time.sleep(2)


def main():
    import argparse
    parser = argparse.ArgumentParser()
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--test-send", action="store_true")
    modes.add_argument("--watch", action="store_true")
    modes.add_argument("--check", action="store_true")
    args = parser.parse_args()
    key = os.environ["DINGTALK_APP_KEY"]
    if args.test_send:
        from dotenv import dotenv_values
        cfg = dotenv_values(Path(__file__).with_name(".env"))
        secret = getpass.getpass("AppSecret (hidden): ").strip()
    else:
        cfg = os.environ
        secret = cfg["DINGTALK_APP_SECRET"]
    with httpx.Client(timeout=20, trust_env=False) as client:
        bot = Bot(client, key, secret, cfg["DINGTALK_CONVERSATION_ID"], cfg.get("DINGTALK_ROBOT_CODE"))
        if args.test_send:
            test_send(bot)
        elif args.check:
            bot.token()
            log("AUTH_OK")
        else:
            Relay("/var/lib/wechat-cloud/Downloads/WeChat-GIF", "relay.db", bot).run()


if __name__ == "__main__":
    main()
