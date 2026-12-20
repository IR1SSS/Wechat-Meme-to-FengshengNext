"""Upgrade only the relay on an existing server. No login or test sends."""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

ROOT = Path("/opt/wechat-relay")
PY = ROOT / "venv/bin/python"
CURRENT = ROOT / "ding_relay.py"
BACKUP = ROOT / "ding_relay.py.previous"
SERVICE = "wechat-relay.service"


def source():
    if zipfile.is_zipfile(sys.argv[0]):
        with zipfile.ZipFile(sys.argv[0]) as bundle:
            return bundle.read("ding_relay.py")
    return (Path(__file__).resolve().parents[1] / "ding_relay.py").read_bytes()


def run(*args):
    subprocess.run(args, check=True)


def restart():
    run("systemctl", "restart", SERVICE)
    time.sleep(3)
    run("systemctl", "is-active", "--quiet", SERVICE)


def upgrade(code):
    if CURRENT.read_bytes() == code:
        print("Already up to date.")
        return
    with tempfile.TemporaryDirectory(dir=ROOT) as temp:
        pending = Path(temp) / "candidate.py"
        pending.write_bytes(code)
        pending.chmod(0o644)
        run(PY, "-m", "pip", "install", "--only-binary=:all:", "pillow==12.3.0")
        run(PY, "-I", "-c", """
import runpy, sys
relay = runpy.run_path(sys.argv[1])
for ext in ('png', 'gif'):
    raw = relay['diagnostic'](ext)
    if relay['sticker'](raw)[0] != raw:
        raise RuntimeError("Diagnostic preservation failed")
""", pending)
        backup = Path(temp) / "backup.py"
        shutil.copy2(CURRENT, backup)
        backup.replace(BACKUP)
        pending.replace(CURRENT)
        try:
            restart()
        except (Exception, KeyboardInterrupt):
            print("Restart failed. Restoring previous version.")
            BACKUP.replace(CURRENT)
            restart()
            raise
    print("Relay upgraded. Check journalctl -u wechat-relay -n 15 --no-pager")


if __name__ == "__main__":
    if sys.argv[1:] == ["--bundle"]:
        with zipfile.ZipFile("wechat-relay-update.pyz", "w", zipfile.ZIP_DEFLATED) as z:
            z.write(__file__, "__main__.py")
            z.writestr("ding_relay.py", source())
    elif sys.argv[1:]:
        sys.exit("Usage: python3 cloud/upgrade_relay.py [--bundle]")
    elif sys.platform != "linux" or os.geteuid():
        sys.exit("Run as root on Ubuntu")
    elif not (CURRENT.is_file() and PY.is_file() and Path("/etc/wechat-relay.env").is_file()):
        sys.exit("Existing relay installation not found")
    else:
        run("systemctl", "is-active", "--quiet", SERVICE)
        upgrade(source())
