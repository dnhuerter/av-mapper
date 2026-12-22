from pathlib import Path
from unittest.mock import patch

import pytest

import analyse_audio
import check_new_recordings as scan
import search
import shares
import sources
import testrun


def test_output_alias_is_rejected_before_scanning(tmp_path, monkeypatch):
    folder = tmp_path / "source"
    folder.mkdir()
    alias = tmp_path / "linked"
    alias.symlink_to(folder)
    monkeypatch.setattr(scan, "SOURCES", [str(folder)])
    monkeypatch.setattr(scan, "CACHE_DIR", alias / "new")
    with patch.object(scan, "get_drive_service") as connect, pytest.raises(ValueError, match="read-only"):
        scan.main()
    connect.assert_not_called()
    assert not list(folder.iterdir())


def test_no_test_reset_inside_source(tmp_path, monkeypatch):
    project = tmp_path / "drive" / "series"
    project.mkdir(parents=True)
    monkeypatch.setattr(testrun, "CACHE", project.parent)
    with patch.object(testrun.shutil, "rmtree") as delete, pytest.raises(ValueError, match="read-only"):
        testrun.run(project, scan)
    delete.assert_not_called()


def test_remote_names_cannot_escape(tmp_path, monkeypatch):
    monkeypatch.setattr(scan, "DOWNLOAD_DIR", tmp_path)
    for name in ("/outside.txt", "../../outside.txt"):
        one, two = [scan.document_path({"id": key}, name) for key in ("one", "two")]
        assert one.resolve().is_relative_to(tmp_path.resolve())
        assert one != two
    with pytest.raises(ValueError):
        shares.env_for("id", {"name": "..", "recipients": []}, tmp_path)


def test_failed_download_preserves_previous_copy(tmp_path):
    original = tmp_path / "one.wav"
    original.write_bytes(b"old")
    with patch.object(scan, "MediaIoBaseDownload") as transfer, patch.object(scan, "get_drive_service") as service:
        transfer.return_value.next_chunk.side_effect = TimeoutError()
        with pytest.raises(TimeoutError):
            scan.download_file(service, "file", original)
    assert original.read_bytes() == b"old"
    assert list(tmp_path.iterdir()) == [original]


def test_ffmpeg_failure_removes_wav(tmp_path, monkeypatch):
    monkeypatch.setattr(analyse_audio.tempfile, "tempdir", str(tmp_path))
    with patch.object(analyse_audio.subprocess, "run", side_effect=FileNotFoundError), pytest.raises(FileNotFoundError):
        analyse_audio.main("source")
    assert not list(tmp_path.iterdir())


def test_missing_folder_on_connected_drive_and_reused_mount(tmp_path, monkeypatch):
    monkeypatch.setattr(sources, "VOLUMES", tmp_path)
    drive = tmp_path / "Card"
    drive.mkdir()
    path = drive / "audio" / "memo.wav"
    archive = {str(path): {"display_name": "Memo", "drive": "Card", "drive_id": "original"}}
    hits = search.search(archive, "memo")
    with patch.object(sources, "volume_uuid", return_value="original"):
        assert "original" in sources.scan([str(path.parent)], {".wav"})[1]
        assert "File missing" in search.answer_text("memo", hits, lang="en")
        assert "Datei fehlt" in search.answer_text("memo", hits, lang="de")
    with patch.object(sources, "volume_uuid", return_value="replacement"):
        assert "not connected" in search.answer_text("memo", hits, lang="en")
