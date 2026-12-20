"""Ubuntu 22.04 installation via python3 wechat-next.pyz."""
from pathlib import Path
import getpass
import os
import re
import subprocess
import sys
import zipfile

ROOT = Path("/opt/wechat-relay")
ENV = Path("/etc/wechat-relay.env")
UNIT = Path("/etc/systemd/system/wechat-relay.service")
PY = ROOT/"venv/bin/python"
FOLDER = Path("/var/lib/wechat-cloud/Downloads/WeChat-GIF")
KEY = ""
GROUP = ""

SERVICE = """[Unit]
Description=WeChat downloaded images to DingTalk robot
After=network-online.target wechat-cloud.service
Wants=network-online.target

[Service]
User=wxinbox
Group=wxinbox
StateDirectory=wechat-relay
StateDirectoryMode=0700
WorkingDirectory=/var/lib/wechat-relay
EnvironmentFile=/etc/wechat-relay.env
ExecStart=/opt/wechat-relay/venv/bin/python -u /opt/wechat-relay/ding_relay.py --watch
Restart=always
RestartSec=10
NoNewPrivileges=yes
PrivateTmp=yes
ProtectHome=yes
ProtectSystem=strict
ReadWritePaths=/var/lib/wechat-cloud/Downloads/WeChat-GIF
UMask=0077
LimitCORE=0

[Install]
WantedBy=multi-user.target
"""


def run(*cmd, **kwargs):
    subprocess.run(cmd, check=True, **kwargs)


def install(configure=False):
    if sys.platform != "linux" or os.geteuid():
        sys.exit("Run as root on Ubuntu")
    import pwd
    pwd.getpwnam("wxinbox")
    if not FOLDER.is_dir():
        sys.exit("Missing inbox directory")
    run("runuser","-u","wxinbox","--","test","-w",str(FOLDER))
    ROOT.mkdir(exist_ok=True)
    ROOT.chmod(0o755)
    os.umask(0o022)
    if not PY.exists():
        run("python3","-m","venv",ROOT/"venv")
    run(PY,"-m","pip","install","httpx==0.28.1","websockets==15.0.1","pillow==12.3.0")
    with zipfile.ZipFile(sys.argv[0]) as bundle:
        code = bundle.read("ding_relay.py")
    candidate = ROOT/"candidate.py"
    candidate.write_bytes(code)
    candidate.chmod(0o644)
    cfg = {}
    if ENV.exists():
        cfg.update(line.split("=", 1) for line in ENV.read_text().splitlines()
                   if line.startswith(("DINGTALK_", "STICKER_COMPRESS=")) and "=" in line)
    if configure or not ENV.exists():
        def ask(field, default):
            current = cfg.get(field, default)
            val = input(f"{field} [{current}]: ").strip() or current
            if not re.fullmatch(r"[a-zA-Z0-9_+./=-]{3,256}", val):
                sys.exit("Invalid "+field)
            return val
        key = ask("DINGTALK_APP_KEY", KEY)
        robot = ask("DINGTALK_ROBOT_CODE", key)
        secret = getpass.getpass("AppSecret (hidden, Enter keeps existing): ").strip() or cfg.get("DINGTALK_APP_SECRET","")
        if not re.fullmatch(r"[a-zA-Z0-9_.=-]{16,160}",secret):
            sys.exit("Check AppSecret")
        if input("Listen for group @mention via Stream? [y/N] ").lower().strip()=="y":
            title = input("Exact group title: ").strip()
            if not title:
                sys.exit("Empty title")
            with zipfile.ZipFile(sys.argv[0]) as bundle:
                probe = ROOT/"ding_probe.py"
                probe.write_bytes(bundle.read("ding_probe.py"))
            print("Mention the bot in the target group when STREAM_READY appears.", flush=True)
            with subprocess.Popen([PY,"-u",probe,"--listen"],env={**os.environ,
                "DINGTALK_APP_KEY":key, "DINGTALK_APP_SECRET":secret, "DINGTALK_TARGET":title},
                stdout=subprocess.PIPE, text=True) as proc:
                for line in proc.stdout:
                    print(line.rstrip(), flush=True)
                    if line.startswith("openConversationId = "):
                        cfg["DINGTALK_CONVERSATION_ID"]=line.split(" = ",1)[1].strip()
                if proc.wait()!=0:
                    sys.exit("Group lookup failed")
        group = ask("DINGTALK_CONVERSATION_ID", GROUP)
        if input("Confirm target "+group+" [y/N] ").strip().lower()!="y":
            sys.exit("Target not confirmed")
        cfg.update(DINGTALK_APP_SECRET=secret, DINGTALK_APP_KEY=key,
                   DINGTALK_CONVERSATION_ID=group, DINGTALK_ROBOT_CODE=robot)
    run(PY,candidate,"--check",env={**os.environ, **cfg})
    candidate.replace(ROOT/"ding_relay.py")
    if configure or not ENV.exists():
        tmp = ENV.with_suffix(".tmp")
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600),"w") as fp:
            for k,v in cfg.items():
                print(k+"="+v,file=fp)
        tmp.replace(ENV)
    UNIT.write_text(SERVICE)
    run("systemctl","daemon-reload")
    run("systemctl","enable",UNIT.name)
    run("systemctl","restart",UNIT.name)
    run("systemctl","is-active",UNIT.name)
    print("Target:", cfg["DINGTALK_CONVERSATION_ID"])
    print("Logs: journalctl -u wechat-relay -f")
