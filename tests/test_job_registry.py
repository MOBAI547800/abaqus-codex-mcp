"""Persistent job identity and nested-directory resolution."""

from __future__ import annotations

import json

import pytest

from abaqus_mcp_server.job_registry import JobRegistry, JobRegistryError


def _record(registry, input_file, *, name="beam"):
    record = registry.new_record(
        job_name=name,
        input_file=input_file,
        cpus=2,
        execution_mode="background",
        launcher_pid=123,
        initial_state="submitted",
    )
    registry.save(record)
    return record


def test_nested_job_resolves_by_id(tmp_path):
    inp = tmp_path / "projects" / "a" / "beam.inp"
    inp.parent.mkdir(parents=True)
    inp.write_text("*HEADING")
    registry = JobRegistry(tmp_path)
    record = _record(registry, inp)
    name, directory, loaded, _ = registry.resolve(
        job_id=record.job_id, job_name=None, job_dir=None
    )
    assert name == "beam"
    assert directory == inp.parent
    assert loaded and loaded.input_file == "projects/a/beam.inp"


def test_duplicate_names_require_id_or_directory(tmp_path):
    registry = JobRegistry(tmp_path)
    for directory in ("a", "b"):
        inp = tmp_path / directory / "beam.inp"
        inp.parent.mkdir()
        inp.write_text("*HEADING")
        _record(registry, inp)
    with pytest.raises(JobRegistryError, match="ambiguous"):
        registry.resolve(job_id=None, job_name="beam", job_dir=None)
    _, directory, _, _ = registry.resolve(
        job_id=None, job_name="beam", job_dir="b"
    )
    assert directory == (tmp_path / "b")


def test_corrupt_and_escaping_registry_entries_are_diagnostic(tmp_path):
    registry = JobRegistry(tmp_path)
    corrupt = registry.jobs_dir / ("a" * 32 + ".json")
    corrupt.write_text("{bad json", encoding="utf-8")
    with pytest.raises(JobRegistryError, match="corrupt"):
        registry.load("a" * 32)

    unsafe_id = "b" * 32
    unsafe = {
        "job_id": unsafe_id,
        "job_name": "beam",
        "input_file": "../outside.inp",
        "relative_directory": "..",
        "cpus": 1,
        "execution_mode": "background",
        "submitted_at": "now",
        "launcher_pid": 1,
        "launcher_stdout": ".mcp_state/launch_logs/x.stdout.log",
        "launcher_stderr": ".mcp_state/launch_logs/x.stderr.log",
        "initial_state": "submitted",
        "launcher_returncode": None,
    }
    (registry.jobs_dir / f"{unsafe_id}.json").write_text(
        json.dumps(unsafe), encoding="utf-8"
    )
    with pytest.raises(JobRegistryError, match="unsafe"):
        registry.load(unsafe_id)


def test_legacy_recursive_discovery(tmp_path):
    nested = tmp_path / "legacy" / "deep"
    nested.mkdir(parents=True)
    (nested / "old.sta").write_text("running")
    name, directory, record, _ = JobRegistry(tmp_path).resolve(
        job_id=None, job_name="old", job_dir=None
    )
    assert name == "old"
    assert directory == nested
    assert record is None


def test_update_preserves_job_id_and_atomically_replaces_record(tmp_path):
    inp = tmp_path / "beam.inp"
    inp.write_text("*HEADING")
    registry = JobRegistry(tmp_path)
    pending = registry.new_record(
        job_name="beam",
        input_file=inp,
        cpus=1,
        execution_mode="background",
        launcher_pid=None,
        initial_state="pending",
    )
    registry.save(pending)
    updated = registry.update(
        pending,
        launcher_pid=321,
        initial_state="running",
        launcher_returncode=None,
    )
    loaded = registry.load(pending.job_id)
    assert updated.job_id == pending.job_id
    assert loaded.job_id == pending.job_id
    assert loaded.initial_state == "running"
    assert loaded.launcher_pid == 321
    assert loaded.updated_at


def test_update_cannot_change_job_id(tmp_path):
    inp = tmp_path / "beam.inp"
    inp.write_text("*HEADING")
    registry = JobRegistry(tmp_path)
    record = registry.new_record(
        job_name="beam",
        input_file=inp,
        cpus=1,
        execution_mode="background",
        launcher_pid=None,
        initial_state="pending",
    )
    with pytest.raises(JobRegistryError, match="cannot change job_id"):
        registry.update(record, job_id="a" * 32)
