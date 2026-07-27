"""Regression tests for bounded background launcher startup observation."""

from __future__ import annotations

import subprocess
from unittest.mock import AsyncMock, Mock, patch

import pytest

from abaqus_mcp_server.abaqus_cli import (
    AbaqusCLI,
    AbaqusCLIError,
    _probe_background_startup,
    _startup_probe_limits,
)
from abaqus_mcp_server.config import AbaqusServerConfig


class FakeProcess:
    def __init__(self, returncodes, pid=123):
        self._returncodes = iter(returncodes)
        self._last = None
        self.pid = pid

    def poll(self):
        try:
            self._last = next(self._returncodes)
        except StopIteration:
            pass
        return self._last


def test_configured_timeout_controls_deadline_instead_of_one_second():
    deadline, stable_window = _startup_probe_limits(10.0, 5.0)
    assert deadline == 15.0
    assert stable_window == 1.0


@pytest.mark.asyncio
async def test_fast_nonzero_launcher_exit_is_failed(tmp_path):
    state, message = await _probe_background_startup(
        FakeProcess([2]),
        job_name="beam",
        job_directory=tmp_path,
        startup_timeout=5,
    )
    assert state == "failed"
    assert "code 2" in message


@pytest.mark.asyncio
async def test_lock_file_returns_running_before_timeout(tmp_path):
    (tmp_path / "beam.lck").write_text("")
    state, _ = await _probe_background_startup(
        FakeProcess([None]),
        job_name="beam",
        job_directory=tmp_path,
        startup_timeout=5,
    )
    assert state == "running"


@pytest.mark.asyncio
async def test_status_file_returns_before_solver_completion(tmp_path):
    (tmp_path / "beam.sta").write_text("STEP 1 IS RUNNING")
    state, message = await _probe_background_startup(
        FakeProcess([None]),
        job_name="beam",
        job_directory=tmp_path,
        startup_timeout=5,
    )
    assert state == "running"
    assert ".sta" in message


@pytest.mark.asyncio
async def test_exited_launcher_with_fatal_log_is_failed(tmp_path):
    (tmp_path / "beam.log").write_text("Abaqus Error: input processing failed")
    state, message = await _probe_background_startup(
        FakeProcess([0]),
        job_name="beam",
        job_directory=tmp_path,
        startup_timeout=5,
    )
    assert state == "failed"
    assert "fatal/error" in message


@pytest.mark.asyncio
async def test_stable_launcher_returns_submitted_without_waiting_for_solver(tmp_path):
    with patch(
        "abaqus_mcp_server.abaqus_cli.time.monotonic",
        side_effect=[10.0, 10.2, 11.0],
    ), patch(
        "abaqus_mcp_server.abaqus_cli.asyncio.sleep", AsyncMock()
    ):
        state, message = await _probe_background_startup(
            FakeProcess([None, None]),
            job_name="beam",
            job_directory=tmp_path,
            startup_timeout=5,
        )
    assert state == "submitted"
    assert "stable window" in message


@pytest.mark.asyncio
async def test_hard_startup_timeout_is_explicit_and_does_not_hang(tmp_path):
    with patch(
        "abaqus_mcp_server.abaqus_cli.time.monotonic",
        side_effect=[10.0, 15.0],
    ):
        state, message = await _probe_background_startup(
            FakeProcess([None]),
            job_name="beam",
            job_directory=tmp_path,
            startup_timeout=5,
        )
    assert state == "startup_timeout"
    assert "timed out" in message


@pytest.mark.asyncio
async def test_background_popen_uses_files_and_does_not_inherit_stdio(tmp_path):
    inp = tmp_path / "beam.inp"
    inp.write_text("*HEADING")
    cli = AbaqusCLI(
        AbaqusServerConfig(
            abaqus_command="abaqus",
            workspace_dir=str(tmp_path),
            background_startup_timeout=5,
        )
    )
    process = FakeProcess([None], pid=987)
    with patch(
        "abaqus_mcp_server.abaqus_cli.subprocess.Popen",
        Mock(return_value=process),
    ) as popen, patch(
        "abaqus_mcp_server.abaqus_cli._probe_background_startup",
        AsyncMock(return_value=("submitted", "stable")),
    ) as probe:
        result = await cli.submit_job_background(
            inp,
            stdout_path=tmp_path / "launcher.stdout.log",
            stderr_path=tmp_path / "launcher.stderr.log",
            startup_timeout=5,
        )
    kwargs = popen.call_args.kwargs
    assert kwargs["stdin"] is subprocess.DEVNULL
    assert kwargs["stdout"] is not subprocess.PIPE
    assert kwargs["stderr"] is not subprocess.PIPE
    assert kwargs["shell"] is False
    assert probe.await_args.kwargs["startup_timeout"] == 5.0
    assert result.startup_probe_seconds == 5.0


@pytest.mark.asyncio
async def test_explicit_zero_startup_timeout_is_rejected_not_replaced_by_default(
    tmp_path,
):
    inp = tmp_path / "beam.inp"
    inp.write_text("*HEADING")
    cli = AbaqusCLI(
        AbaqusServerConfig(
            abaqus_command="abaqus",
            workspace_dir=str(tmp_path),
            background_startup_timeout=30,
        )
    )
    with pytest.raises(AbaqusCLIError, match="startup_timeout"):
        await cli.submit_job_background(
            inp,
            stdout_path=tmp_path / "stdout.log",
            stderr_path=tmp_path / "stderr.log",
            startup_timeout=0,
        )
