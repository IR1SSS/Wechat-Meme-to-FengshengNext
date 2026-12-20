from unittest.mock import Mock
import subprocess
import tempfile
from pathlib import Path

import pytest
from cloud import upgrade_relay as update


@pytest.mark.parametrize("fail", [False, True])
def test_relay_only(monkeypatch, fail):
    with tempfile.TemporaryDirectory(dir="tests") as folder:
        root = Path(folder)
        live = root / "ding_relay.py"
        backup = root / "ding_relay.py.previous"
        live.write_bytes(b"original")
        monkeypatch.setattr(update, "ROOT", root)
        monkeypatch.setattr(update, "CURRENT", live)
        monkeypatch.setattr(update, "BACKUP", backup)
        monkeypatch.setattr(update, "run", Mock())
        restart = Mock()
        monkeypatch.setattr(update, "restart", restart)
        if fail:
            restart.side_effect = [subprocess.CalledProcessError(1, "restart"), None]
            with pytest.raises(subprocess.CalledProcessError):
                update.upgrade(b"candidate")
            assert live.read_bytes() == b"original"
            assert restart.call_count == 2
        else:
            update.upgrade(b"candidate")
            update.upgrade(b"candidate")
            assert live.read_bytes() == b"candidate"
            assert backup.read_bytes() == b"original"
            restart.assert_called_once()
