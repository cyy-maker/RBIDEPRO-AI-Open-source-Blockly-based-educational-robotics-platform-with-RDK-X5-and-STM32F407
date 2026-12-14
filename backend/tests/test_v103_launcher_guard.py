"""A V10.4 EXE must not silently open an old V10.3 backend on port 8000."""
import importlib.util
import io
import json
from pathlib import Path


def test_health_guard_does_not_accept_previous_version(monkeypatch):
    path = Path(__file__).resolve().parents[1] / 'launcher.py'
    spec = importlib.util.spec_from_file_location('rbide_portable_launcher_v103', path)
    launcher = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(launcher)

    class Reply(io.BytesIO):
        def __enter__(self):
            return self
        def __exit__(self, *args):
            self.close()

    def fake_open_old(*args, **kwargs):
        return Reply(json.dumps({'status': 'ok', 'version': '10.0.0'}).encode())
    monkeypatch.setattr(launcher.urllib.request, 'urlopen', fake_open_old)
    assert launcher.hg_server_is_running() is False

    def fake_open_new(*args, **kwargs):
        return Reply(json.dumps({'status': 'ok', 'version': '10.0.0', 'sim_reset_revision': 'V10.4'}).encode())
    monkeypatch.setattr(launcher.urllib.request, 'urlopen', fake_open_new)
    assert launcher.hg_server_is_running() is True
