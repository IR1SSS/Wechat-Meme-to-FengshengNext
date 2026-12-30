import sys
import tempfile
from pathlib import Path
from unittest.mock import Mock, patch
from zipfile import ZipFile

from cloud import relay_install as installer


def test_bundle():
    with ZipFile("wechat-next.pyz") as bundle:
        assert set(bundle.namelist()) == {"chrome-linux64.zip", "__main__.py", "README.md",
                                          "browser_install.py", "relay_install.py", "login_setup.py",
                                          "ding_probe.py", "ding_relay.py"}
        for name in ("README.md", "ding_probe.py", "ding_relay.py"):
            assert bundle.read(name).decode() == Path(name).read_text(encoding="utf-8-sig")
        assert b"enable','--now','wechat-cloud" in bundle.read("browser_install.py")
        assert b"Restart=always" in bundle.read("browser_install.py")


def test_preserve_config_on_upgrade(monkeypatch):
    with tempfile.TemporaryDirectory(dir="tests") as folder:
        base = Path(folder)
        cfg = base / "relay.env"
        cfg.write_text("# existing\nDINGTALK_APP_KEY=testid\nDINGTALK_APP_SECRET=fake\n"
                       "DINGTALK_CONVERSATION_ID=cidTest==\nDINGTALK_ROBOT_CODE=custom\n")
        original = cfg.read_bytes()
        mocked = Mock()
        with patch.multiple(installer, ROOT=base, PY=base/"python", UNIT=base/"service",
                            FOLDER=base, ENV=cfg, run=mocked), patch.dict(sys.modules, pwd=Mock()), \
                patch.object(sys,"platform","linux"), patch.object(sys,"argv",["wechat-next.pyz"]), \
                patch.object(installer.os,"geteuid",return_value=0,create=True), patch.object(installer.os,"umask"):
            installer.install()
        assert original == cfg.read_bytes()
        assert (base/"service").read_text() == installer.SERVICE
        mocked.assert_any_call("systemctl", "enable", "service")
        mocked.assert_any_call("systemctl", "restart", "service")


def test_extension():
    import ast
    import json
    import subprocess
    with ZipFile("wechat-next.pyz") as bundle:
        tree = ast.parse(bundle.read("browser_install.py"))
    files = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
                 and getattr(n.targets[0], "id", None) == "FILES")
    launcher = files["run.sh"]
    assert "--restore-last-session" not in launcher and "--hide-crash-restore-bubble" in launcher
    assert '"${args[@]}" https://mp.weixin.qq.com/' in launcher
    assert 'ExecStop=/bin/bash /opt/wechat-cloud/run.sh --stop' in files['wechat-cloud.service']
    subprocess.run(["node", "tests/test_boot.cjs"], input=json.dumps(files).encode(), check=True)
    subprocess.run(["node", "tests/test_login.cjs"], input=json.dumps(files).encode(), check=True)
    subprocess.run(["node", "tests/test_watch.cjs"], input=json.dumps(files).encode(), check=True)
    for script in ("test_switch.cjs", "test_live.cjs", "test_schedule.cjs"):
        subprocess.run(["node", "tests/"+script], check=True)
