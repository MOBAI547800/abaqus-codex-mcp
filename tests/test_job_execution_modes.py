"""Background submit and synchronous solve semantics."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from abaqus_mcp_server.abaqus_cli import (
    AbaqusCLI,
    AbaqusResult,
    BackgroundSubmission,
)
from abaqus_mcp_server.config import AbaqusServerConfig
from abaqus_mcp_server.job_registry import JobRegistry
from abaqus_mcp_server.tools.job_status import job_status
from abaqus_mcp_server.tools.read_job_logs import read_job_logs
from abaqus_mcp_server.tools.run_job import run_job
from abaqus_mcp_server.tools.submit_job import submit_job


def test_live_example_defines_printed_node_set():
    example = (
        __import__("pathlib").Path(__file__).resolve().parents[1]
        / "examples"
        / "simple_beam"
        / "beam.inp"
    ).read_text(encoding="utf-8")
    assert "*NODE, NSET=ALL" in example
    assert "*OUTPUT, HISTORY, VARIABLE=PRESELECT" in example


@pytest.mark.asyncio
async def test_cli_synchronous_command_contains_interactive(tmp_path):
    inp = tmp_path / "beam.inp"
    inp.write_text("*HEADING")
    cli = AbaqusCLI(
        AbaqusServerConfig(abaqus_command="abaqus", workspace_dir=str(tmp_path))
    )
    with patch.object(
        cli, "_run", AsyncMock(return_value=AbaqusResult(0, "", "", 0.1))
    ) as run:
        await cli.run_job(inp, cpus=1, cwd=tmp_path)
    args = run.call_args.args[0]
    assert "interactive" in args
    assert "background" not in args


@pytest.mark.asyncio
async def test_submit_job_returns_job_id_without_waiting(monkeypatch, tmp_path):
    inp = tmp_path / "nested" / "beam.inp"
    inp.parent.mkdir()
    inp.write_text("*HEADING")
    monkeypatch.setenv("ABAQUS_MCP_WORKSPACE_DIR", str(tmp_path))

    async def fake_submit(self, input_file, **kwargs):
        return BackgroundSubmission(
            pid=123,
            returncode=None,
            elapsed=0.1,
            stdout_path=kwargs["stdout_path"],
            stderr_path=kwargs["stderr_path"],
        )

    with patch(
        "abaqus_mcp_server.tools.submit_job.AbaqusCLI.submit_job_background",
        fake_submit,
    ):
        result = await submit_job("nested/beam.inp", confirmed=True)
    assert "execution_mode: background" in result
    assert "job_id:" in result
    assert "job_status(job_id=" in result


@pytest.mark.asyncio
async def test_pending_record_is_saved_before_background_launcher(
    monkeypatch, tmp_path
):
    inp = tmp_path / "beam.inp"
    inp.write_text("*HEADING")
    monkeypatch.setenv("ABAQUS_MCP_WORKSPACE_DIR", str(tmp_path))
    events = []
    original_save = JobRegistry.save

    def tracking_save(self, record):
        events.append(f"save:{record.initial_state}")
        return original_save(self, record)

    async def fake_submit(self, input_file, **kwargs):
        events.append("start_launcher")
        assert events == ["save:pending", "start_launcher"]
        return BackgroundSubmission(
            pid=123,
            returncode=None,
            elapsed=0.1,
            stdout_path=kwargs["stdout_path"],
            stderr_path=kwargs["stderr_path"],
            observed_state="running",
            startup_message="Observed Abaqus lock file",
            startup_probe_seconds=5,
        )

    with patch.object(JobRegistry, "save", tracking_save), patch(
        "abaqus_mcp_server.tools.submit_job.AbaqusCLI.submit_job_background",
        fake_submit,
    ):
        result = await submit_job("beam.inp", confirmed=True)
    assert events == ["save:pending", "start_launcher", "save:running"]
    assert "startup_probe_seconds: 5" in result
    assert "startup_observation: Observed Abaqus lock file" in result


@pytest.mark.asyncio
async def test_pending_save_failure_does_not_start_launcher(monkeypatch, tmp_path):
    inp = tmp_path / "beam.inp"
    inp.write_text("*HEADING")
    monkeypatch.setenv("ABAQUS_MCP_WORKSPACE_DIR", str(tmp_path))
    launcher = AsyncMock()
    with patch.object(JobRegistry, "save", side_effect=OSError("disk full")), patch(
        "abaqus_mcp_server.tools.submit_job.AbaqusCLI.submit_job_background",
        launcher,
    ):
        result = await submit_job("beam.inp", confirmed=True)
    assert "Abaqus was not started" in result
    launcher.assert_not_awaited()


@pytest.mark.asyncio
async def test_launcher_exception_keeps_failed_record_and_job_id(
    monkeypatch, tmp_path
):
    inp = tmp_path / "beam.inp"
    inp.write_text("*HEADING")
    monkeypatch.setenv("ABAQUS_MCP_WORKSPACE_DIR", str(tmp_path))
    from abaqus_mcp_server.abaqus_cli import AbaqusCLIError

    with patch(
        "abaqus_mcp_server.tools.submit_job.AbaqusCLI.submit_job_background",
        AsyncMock(side_effect=AbaqusCLIError("launcher missing")),
    ):
        result = await submit_job("beam.inp", confirmed=True)
    job_id = result.split("job_id: ", 1)[1].split(";", 1)[0]
    record = JobRegistry(tmp_path).load(job_id)
    assert record.initial_state == "failed_to_start"
    assert record.last_error == "launcher missing"
    assert f"job_id: {job_id}" in result
    assert "status: failed_to_start" in await job_status(job_id=job_id)
    logs = await read_job_logs(job_id=job_id)
    assert "registry launcher error" in logs
    assert "launcher missing" in logs


@pytest.mark.asyncio
async def test_launcher_nonzero_is_registered_as_failed_to_start(
    monkeypatch, tmp_path
):
    inp = tmp_path / "beam.inp"
    inp.write_text("*HEADING")
    monkeypatch.setenv("ABAQUS_MCP_WORKSPACE_DIR", str(tmp_path))

    async def fake_submit(self, input_file, **kwargs):
        kwargs["stderr_path"].write_text("fatal launcher error")
        return BackgroundSubmission(
            pid=456,
            returncode=2,
            elapsed=0.2,
            stdout_path=kwargs["stdout_path"],
            stderr_path=kwargs["stderr_path"],
            observed_state="failed",
            startup_message="Launcher exited with code 2",
            startup_probe_seconds=5,
        )

    with patch(
        "abaqus_mcp_server.tools.submit_job.AbaqusCLI.submit_job_background",
        fake_submit,
    ):
        result = await submit_job("beam.inp", confirmed=True)
    job_id = result.split("job_id: ", 1)[1].split(";", 1)[0]
    record = JobRegistry(tmp_path).load(job_id)
    assert record.initial_state == "failed_to_start"
    assert record.launcher_returncode == 2
    assert "status: failed_to_start" in result


@pytest.mark.asyncio
async def test_final_registry_update_failure_leaves_pending_record(
    monkeypatch, tmp_path
):
    inp = tmp_path / "beam.inp"
    inp.write_text("*HEADING")
    monkeypatch.setenv("ABAQUS_MCP_WORKSPACE_DIR", str(tmp_path))
    original_save = JobRegistry.save
    calls = 0

    def fail_second_save(self, record):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("second write failed")
        return original_save(self, record)

    async def fake_submit(self, input_file, **kwargs):
        return BackgroundSubmission(
            pid=789,
            returncode=None,
            elapsed=0.1,
            stdout_path=kwargs["stdout_path"],
            stderr_path=kwargs["stderr_path"],
        )

    with patch.object(JobRegistry, "save", fail_second_save), patch(
        "abaqus_mcp_server.tools.submit_job.AbaqusCLI.submit_job_background",
        fake_submit,
    ):
        result = await submit_job("beam.inp", confirmed=True)
    job_id = result.split("job_id: ", 1)[1].split(";", 1)[0]
    assert JobRegistry(tmp_path).load(job_id).initial_state == "pending"
    assert "registry update failed" in result


@pytest.mark.asyncio
async def test_pending_job_is_queryable_by_status_and_logs(monkeypatch, tmp_path):
    inp = tmp_path / "beam.inp"
    inp.write_text("*HEADING")
    monkeypatch.setenv("ABAQUS_MCP_WORKSPACE_DIR", str(tmp_path))
    registry = JobRegistry(tmp_path)
    record = registry.new_record(
        job_name="beam",
        input_file=inp,
        cpus=1,
        execution_mode="background",
        launcher_pid=None,
        initial_state="pending",
    )
    registry.save(record)
    assert "status: pending" in await job_status(job_id=record.job_id)
    logs = await read_job_logs(job_id=record.job_id)
    assert f"job_id: {record.job_id}" in logs


@pytest.mark.asyncio
async def test_run_job_requires_sta_success_marker(monkeypatch, tmp_path):
    inp = tmp_path / "beam.inp"
    inp.write_text("*HEADING")
    (tmp_path / "beam.sta").write_text(
        "THE ANALYSIS HAS COMPLETED SUCCESSFULLY"
    )
    monkeypatch.setenv("ABAQUS_MCP_WORKSPACE_DIR", str(tmp_path))
    with patch(
        "abaqus_mcp_server.tools.run_job.AbaqusCLI.run_job",
        AsyncMock(return_value=AbaqusResult(0, "", "", 1.0)),
    ):
        result = await run_job("beam.inp", confirmed=True)
    assert "execution_mode: synchronous" in result
    assert "solver_success_verified: true" in result


@pytest.mark.asyncio
@pytest.mark.parametrize("cpus", [0, -1, True])
async def test_tools_reject_invalid_cpus(monkeypatch, tmp_path, cpus):
    inp = tmp_path / "beam.inp"
    inp.write_text("*HEADING")
    monkeypatch.setenv("ABAQUS_MCP_WORKSPACE_DIR", str(tmp_path))
    assert "cpus" in (await submit_job("beam.inp", cpus=cpus)).lower()
    assert "cpus" in (await run_job("beam.inp", cpus=cpus)).lower()
