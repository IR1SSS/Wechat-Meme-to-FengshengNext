"""Enable optional private login notifications on an existing Ubuntu installation."""
import getpass
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
import time

ROOT = Path("/opt/wechat-cloud")
ENV = Path("/etc/wechat-login.env")
HOST = Path("/etc/opt/chrome_for_testing/native-messaging-hosts/org.wechatnext.login.json")
UNIT = Path("/etc/systemd/system/wechat-login.service")


def native_manifest(extension_path):
    # Unpacked extensions without a manifest key use the absolute Linux path.
    digest = hashlib.sha256(extension_path.encode()).hexdigest()[:32]
    extension_id = digest.translate(str.maketrans("0123456789abcdef", "abcdefghijklmnop"))
    return dict(name="org.wechatnext.login", description="Private login notification",
                path="/opt/wechat-cloud/login_host.py", type="stdio",
                allowed_origins=[f"chrome-extension://{extension_id}/"])


def write(path, text, mode=0o644):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        f.write(text.encode())
    tmp.chmod(mode)
    tmp.replace(path)


def check_host():
    payload = b'{"kind":"ping"}'
    test = subprocess.run(["runuser", "-u", "wxinbox", "--", str(ROOT/"login_host.py")],
                          input=struct.pack("=I", len(payload))+payload,
                          capture_output=True, timeout=10)
    if test.returncode or len(test.stdout)<5 or json.loads(test.stdout[4:]).get("action")!="pong":
        sys.exit("HOST_CHECK_FAILED: check host permissions and wechat-login socket")
    print("HOST_OK", flush=True)


def setup(files, upgrade=False):
    if sys.platform != "linux" or os.geteuid():
        sys.exit("Run as root on Ubuntu")
    for required in (ROOT/".managed", ROOT/"extension/manifest.json", Path("/etc/wechat-relay.env"),
                     Path("/opt/wechat-relay/venv/bin/python"), Path("/opt/wechat-relay/ding_relay.py")):
        if not required.is_file():
            sys.exit(f"Install cloud and relay first. Missing {required}")
    for name in ("login_host.py", "login_watch.py"):
        compile(files[name], name, "exec")
    if upgrade:
        if not ENV.is_file():
            sys.exit("First run python3 cloud/login_setup.py to configure one recipient")
    else:
        user = getpass.getpass("Administrator DingTalk userId (hidden, keep leading zeros): ").strip()
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", user):
            sys.exit("Enter one valid userId")
        if getpass.getpass("Repeat the same userId (hidden): ").strip() != user:
            sys.exit("Values do not match. No changes made.")
    os.umask(0o022)
    HOST.parent.mkdir(parents=True, exist_ok=True)
    write(HOST, json.dumps(native_manifest(str((ROOT/"extension").resolve()))))
    cloud_unit = UNIT.with_name("wechat-cloud.service")
    stop_line = "ExecStop=/bin/bash /opt/wechat-cloud/run.sh --stop"
    for name, content in files.items():
        if name == "wechat-cloud.service":
            continue
        path = UNIT if name == "wechat-login.service" else ROOT/name
        write(path, content, 0o755 if name == "login_host.py" else 0o644)
    if not upgrade:
        write(ENV, f"WECHAT_LOGIN_STAFF_ID={user}\n", 0o600)
    def control(*args):
        subprocess.run(["systemctl", *args], check=True)
    control("daemon-reload")
    control("enable", "wechat-login")
    control("restart", "wechat-login")
    for _ in range(40):
        time.sleep(0.25)
        if Path("/run/wechat-login/notify.sock").is_socket():
            break
    else:
        sys.exit("Login helper not ready. Check journalctl -u wechat-login")
    check_host()
    ready = Path("/run/wechat-login/browser-ready")
    ready.unlink(missing_ok=True)
    control("restart", "wechat-cloud")
    # Only the new supervisor understands --stop. Preserve any custom stop command.
    old_unit = cloud_unit.read_text()
    if "ExecStop=" not in old_unit and "/opt/wechat-cloud/run.sh" in old_unit:
        write(cloud_unit, old_unit.replace("[Service]\n", "[Service]\n"+stop_line+"\n", 1))
        control("daemon-reload")
    for _ in range(35):
        time.sleep(1)
        if ready.is_file():
            break
    for unit in ("wechat-login", "wechat-cloud", "wechat-relay"):
        control("is-active", unit)
    if not ready.is_file():
        sys.exit("BROWSER_NOT_CONNECTED: check the cloud desktop for a loading error or warning code")
    print("BROWSER_CONNECTED. Check browser events with journalctl -fu wechat-login")


if __name__ == "__main__":
    from build import files
    if sys.argv[1:] not in ([], ["--upgrade"]):
        sys.exit("Usage: python3 cloud/login_setup.py [--upgrade]")
    setup(files, upgrade=bool(sys.argv[1:]))
