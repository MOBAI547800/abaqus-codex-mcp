from __future__ import annotations

import json
import os
import time

import pytest

from abaqus_mcp_server.polishing_quality.cleanup import (
    apply_cleanup_plan,
    create_cleanup_plan,
    inventory_workspace,
)


def _make_old(path, content=b"x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    old = time.time() - 10 * 86400
    os.utime(path, (old, old))


def test_inventory_is_read_only_and_protects_recent_files(tmp_path):
    recent = tmp_path / "user_data.csv"
    recent.write_text("x", encoding="utf-8")
    before = recent.stat()
    records = inventory_workspace(tmp_path)
    after = recent.stat()
    record = next(value for value in records if value.relative_path == "user_data.csv")
    assert record.category == "MANUAL_REVIEW"
    assert (before.st_size, before.st_mtime) == (after.st_size, after.st_mtime)


def test_plan_and_apply_require_matching_sha(tmp_path):
    _make_old(tmp_path / "failed_case" / "job.odb", b"odb")
    _make_old(tmp_path / "job.lck", b"lock")
    output = tmp_path / "cleanup_plans" / "plan1"
    plan = create_cleanup_plan(tmp_path, output, recent_seconds=0)
    assert plan["estimated_release_bytes"] == 7
    with pytest.raises(ValueError, match="confirmation mismatch"):
        apply_cleanup_plan(output / "cleanup_plan.json", confirm_sha="bad")
    receipt = apply_cleanup_plan(
        output / "cleanup_plan.json", confirm_sha=plan["plan_sha256"]
    )
    assert receipt["deleted_count"] == 2
    assert not (tmp_path / "job.lck").exists()
    assert (output / "cleanup_receipt.json").exists()


def test_archive_failure_prevents_deletion(tmp_path, monkeypatch):
    legacy = tmp_path / "flexible_case" / "legacy.odb"
    _make_old(legacy, b"legacy")
    output = tmp_path / "cleanup_plans" / "plan2"
    plan = create_cleanup_plan(tmp_path, output, recent_seconds=0)

    def fail_replace(source, target):
        raise OSError("archive publish failed")

    monkeypatch.setattr(os, "replace", fail_replace)
    with pytest.raises(OSError, match="archive publish failed"):
        apply_cleanup_plan(output / "cleanup_plan.json", confirm_sha=plan["plan_sha256"])
    assert legacy.exists()


def test_symlink_is_manual_review(tmp_path):
    target = tmp_path / "target.txt"
    _make_old(target)
    link = tmp_path / "link.txt"
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip("symlink creation unavailable")
    records = inventory_workspace(tmp_path, recent_seconds=0)
    record = next(value for value in records if value.relative_path == "link.txt")
    assert record.category == "MANUAL_REVIEW"


def test_apply_can_remove_planned_empty_directory(tmp_path):
    empty = tmp_path / "failed_empty"
    empty.mkdir()
    old = time.time() - 10 * 86400
    os.utime(empty, (old, old))
    output = tmp_path / "cleanup_plans" / "plan3"
    plan = create_cleanup_plan(tmp_path, output, recent_seconds=0)
    receipt = apply_cleanup_plan(
        output / "cleanup_plan.json", confirm_sha=plan["plan_sha256"]
    )
    assert not empty.exists()
    assert receipt["deleted_count"] == 0
