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
