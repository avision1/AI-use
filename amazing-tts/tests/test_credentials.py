import json
import subprocess
import sys
from pathlib import Path

import pytest

from amazingtts import cli
from amazingtts.credentials import gemini_key, google_env


ROOT = Path(__file__).resolve().parents[1]


def test_application_reads_only_gemini_api_key(monkeypatch, tmp_path):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("GOOGLE_API_KEY", "wrong-test-variable")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    path = tmp_path / "amazingtts" / "gemini.key"
    path.parent.mkdir()
    path.write_text("test-fake-key\n")
    path.chmod(0o600)
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        gemini_key()
    monkeypatch.setenv("GEMINI_API_KEY", "transient-fake-key")
    assert gemini_key() == "transient-fake-key"


def test_launcher_exports_private_saved_key_without_exposing_it(monkeypatch, tmp_path):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    path = tmp_path / "amazingtts" / "gemini.key"
    path.parent.mkdir()
    path.write_text("test-fake-key\n")
    launcher = ROOT / "scripts" / "with-gemini-key"
    command = ["bash", str(launcher), sys.executable, "-c",
               "from amazingtts.credentials import gemini_key; assert gemini_key() == 'test-fake-key'"]
    path.chmod(0o644)
    rejected = subprocess.run(command, capture_output=True, text=True)
    assert rejected.returncode == 1 and "mode 600" in rejected.stderr
    path.chmod(0o600)
    accepted = subprocess.run(command, capture_output=True, text=True)
    assert accepted.returncode == 0 and not accepted.stdout and not accepted.stderr


@pytest.mark.parametrize("command", [
    ["smoke"], ["annotate", "unused.sqlite3"],
    ["ablate", "unused.sqlite3", "unused-output", "--chapter", "1", "--lines", "1", "2"],
    ["blind-observe", "unused-input", "unused-output"],
])
def test_every_live_command_requires_both_flag_and_key(monkeypatch, capsys, command):
    monkeypatch.setenv("GEMINI_API_KEY", "fake-key")
    monkeypatch.setattr(cli, "GeminiAnnotator", lambda **kw: pytest.fail("network client constructed"))
    assert cli.main(command) == 0
    assert "use --live" in json.loads(capsys.readouterr().out)["reason"]
    monkeypatch.delenv("GEMINI_API_KEY")
    assert cli.main([*command, "--live"]) == 0
    assert "unset" in json.loads(capsys.readouterr().out)["reason"]


def test_scoped_google_file(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "ordinary")
    path = tmp_path / ".env"
    path.write_text('GOOGLE_API_KEY2="synthetic"\n')
    with google_env(path):
        assert gemini_key() == "synthetic"
    assert gemini_key() == "ordinary"
