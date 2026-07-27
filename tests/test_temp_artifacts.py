"""Unique temporary sessions and non-overwriting atomic publication."""

from __future__ import annotations

from pathlib import Path

import pytest

from abaqus_mcp_server.temp_artifacts import TempArtifactSession, publish_file


def test_sessions_are_unique_and_cleanup_only_themselves(tmp_path):
    user_file = tmp_path / "_extract_field_model.py"
    user_file.write_text("user-owned", encoding="utf-8")
    first = TempArtifactSession(tmp_path, prefix="field_")
    second = TempArtifactSession(tmp_path, prefix="field_")
    assert first.directory != second.directory
    first.create_path("payload.json").write_text("one", encoding="utf-8")
    second.create_path("payload.json").write_text("two", encoding="utf-8")
    first.cleanup()
    assert not first.directory.exists()
    assert second.directory.exists()
    assert user_file.read_text(encoding="utf-8") == "user-owned"
    second.cleanup()


def test_exception_path_cleans_session(tmp_path):
    with pytest.raises(RuntimeError):
        with TempArtifactSession(tmp_path, prefix="failure_") as session:
            directory = session.directory
            raise RuntimeError("boom")
    assert not directory.exists()


def test_publish_refuses_overwrite_and_preserves_destination(tmp_path):
    temp = tmp_path / "temp.csv"
    target = tmp_path / "result.csv"
    temp.write_text("new", encoding="utf-8")
    target.write_text("old", encoding="utf-8")
    with pytest.raises(FileExistsError):
        publish_file(temp, target, overwrite=False)
    assert target.read_text(encoding="utf-8") == "old"
    assert temp.exists()


def test_publish_replaces_when_explicitly_allowed(tmp_path):
    temp = tmp_path / "temp.csv"
    target = tmp_path / "result.csv"
    temp.write_text("new", encoding="utf-8")
    target.write_text("old", encoding="utf-8")
    publish_file(temp, target, overwrite=True)
    assert target.read_text(encoding="utf-8") == "new"
    assert not temp.exists()
