"""First-run setup tests with a small in-memory SDK wheel and no network."""
import hashlib
import io
import json
import os
from unittest.mock import Mock
from zipfile import ZipFile

import pytest

from skygod import claude_setup as setup


@pytest.fixture
def release(tmp_path, monkeypatch):
    binary = b"sample binary"
    stream = io.BytesIO()
    with ZipFile(stream, "w") as archive:
        archive.writestr(f"claude_agent_sdk/_bundled/{setup.CLI}", binary)
    payload = stream.getvalue()
    wheel = {"filename": "test.whl", "url": "https://files.pythonhosted.org/test.whl",
             "size": len(payload), "digests": {"sha256": hashlib.sha256(payload).hexdigest()}}
    info = {"version": "1.0", "wheel": wheel["filename"], "size": len(binary),
            "sha256": hashlib.sha256(binary).hexdigest()}
    monkeypatch.setattr(setup, "manifest", lambda: info)
    monkeypatch.setattr(setup, "installed", lambda: None)
    monkeypatch.setattr(setup, "user_data_path", lambda *a, **k: tmp_path)

    def respond(url, timeout):
        if url == wheel["url"]:
            return io.BytesIO(payload)
        assert url == "https://pypi.org/pypi/claude-agent-sdk/1.0/json"
        return io.BytesIO(json.dumps({"urls": [wheel]}).encode())

    monkeypatch.setattr(setup, "urlopen", Mock(side_effect=respond))
    return info, wheel


def test_reuse_native_install(monkeypatch, tmp_path):
    cli = tmp_path / setup.CLI
    cli.touch(mode=0o755)
    monkeypatch.setattr(setup.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(os, "get_exec_path", lambda: [".", str(tmp_path)])
    monkeypatch.setattr(setup.subprocess, "run",
                        Mock(return_value=Mock(returncode=0, stdout="2.1.353 (Claude Code)")))
    assert setup.ensure_cli() == cli


def test_first_launch_then_offline_and_repair(release):
    path = setup.ensure_cli()
    assert path.read_bytes() == b"sample binary" and os.access(path, os.X_OK)
    assert setup.ensure_cli() == path
    assert setup.urlopen.call_count == 2
    path.write_bytes(b"broken binary")
    assert setup.ensure_cli().read_bytes() == b"sample binary"
    assert setup.urlopen.call_count == 4
    assert list(path.parent.iterdir()) == [path]


@pytest.mark.parametrize("damage", ["wheel", "binary", "interrupted"])
def test_no_partial_install(release, tmp_path, damage):
    info, wheel = release
    if damage == "wheel":
        wheel["digests"]["sha256"] = "0" * 64
    elif damage == "binary":
        info["sha256"] = "0" * 64
    else:
        setup.urlopen.side_effect = TimeoutError("offline")
    with pytest.raises((ValueError, TimeoutError)):
        setup.ensure_cli()
    assert not any(p.is_file() for p in tmp_path.rglob("*"))
