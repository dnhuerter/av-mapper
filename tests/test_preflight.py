import os
import smtplib
import subprocess
import sys
import time
import wave
from pathlib import Path
from unittest.mock import patch

import check_new_recordings as scan
import detection


def test_cli_auth_failure_reports_step_and_timing_without_secrets(tmp_path):
    env = {"PATH": os.environ["PATH"], "AVMAPPER_CONFIG_FILE": str(tmp_path / "empty"),
           "AVMAPPER_KEY_FILE": str(tmp_path / "private-token-name")}
    proc = subprocess.run([sys.executable, scan.__file__], env=env, text=True, capture_output=True)
    assert proc.returncode != 0
    assert "Scan failed: Drive authentication failed" in proc.stderr
    assert "Traceback" not in proc.stderr and "private-token-name" not in proc.stderr
    assert "Timing | Scan" in proc.stdout and "Export/mail" in proc.stdout


def test_mail_auth_and_tool_failures_are_concise(capsys):
    with patch.multiple(scan, EMAIL_SENDER="test@example.com", EMAIL_PASSWORD="dummy",
                        EMAIL_RECEIVER="test@example.com"), patch.object(smtplib, "SMTP_SSL") as smtp:
        smtp.return_value.__enter__.return_value.login.side_effect = smtplib.SMTPAuthenticationError(535, b"secret")
        assert not scan.send_email("test", "test")
    output = capsys.readouterr().out
    assert "SMTP login failed" in output and "secret" not in output
    detection._warn_once.cache_clear()
    with patch.object(subprocess, "run", side_effect=FileNotFoundError):
        assert detection.levels(Path("missing")) == []
        assert detection.levels(Path("missing")) == []
    with patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired("private", 1)):
        assert detection.probe(Path("missing")) == {}
    output = capsys.readouterr().err
    assert output.count("ffmpeg levels") == 1
    assert "ffprobe metadata" in output and "timeout" in output and "private" not in output


def test_local_cold_and_warm_scan(tmp_path, monkeypatch, capsys):
    source, cache, edit = [tmp_path / name for name in ("source", "cache", "edit")]
    source.mkdir()
    edit.mkdir()
    take = source / "S1E1.wav"
    with wave.open(str(take), "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", "NONE"))
        wav.writeframes(bytes(32000))
    os.utime(take, (time.time() - 600,) * 2)
    original = take.read_bytes(), take.stat().st_mtime_ns
    monkeypatch.setattr(scan.releases, "plan", lambda *args, **kwargs: None)
    with patch.multiple(scan, LOCAL_ONLY=True, SOURCES=[str(source)], PROJECT_DIR="", WORKSPACE_DIR="",
                        PROJECT_FOLDER_ID="", SCRIPTS_FOLDER_ID="", RECORDINGS_FOLDER_ID="", RECORDINGS_DIR="",
                        SHARED_FOLDER_ID="", CACHE_DIR=cache, STATE_FILE=cache / "seen.json", DRIVES_FILE=cache / "drives.json",
                        ARCHIVE_INDEX=cache / "index.json", TIMELINE=cache / "timeline.html", DAW="reaper",
                        SCHNITT_DIR=edit, EDIT_DIR=edit / "sessions", RECORDINGS_LINKS_DIR=edit / "links",
                        SHARE_AAF=False, WHISPER_VENV_PYTHON=tmp_path / "missing"), \
            patch.object(detection, "ANALYSIS_PYTHON", tmp_path / "missing"), \
            patch.object(scan, "ANALYSIS_PYTHON", tmp_path / "missing"), \
            patch.object(scan, "notify_macos"), patch.object(scan, "timeline_link", return_value=""), \
            patch.object(scan, "send_email", return_value=True) as send, \
            patch.object(scan, "describe", wraps=scan.describe) as describe:
        scan.main()
        scan.main()
        describe.assert_called_once()
        send.assert_called_once()
        assert scan.TIMELINE.exists() and (cache / "map.html").exists()
        assert len(list(edit.rglob("*.rpp"))) == 1
    assert list(source.iterdir()) == [take]
    assert original == (take.read_bytes(), take.stat().st_mtime_ns)
    output = capsys.readouterr().out
    assert all(output.count(stage) == 2 for stage in ("Timing | Scan", "Transcription/analysis", "QA ", "Export/mail"))
    print(output)
