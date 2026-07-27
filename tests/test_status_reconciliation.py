"""Status-file and launcher result reconciliation."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from abaqus_mcp_server.abaqus_cli import AbaqusResult, reconcile_job_status
from abaqus_mcp_server.tools.run_job import run_job


@pytest.mark.parametrize(
    "file_status, returncode, expected",
    [
        ("unknown", 2, "failed"),
        ("completed", 0, "completed"),
        ("failed", 0, "failed"),
        ("aborted", 0, "aborted"),
        ("running", None, "running"),
        ("completed", 2, "completed"),
    ],
)
def test_reconcile_status_priority(file_status, returncode, expected):
    assert (
        reconcile_job_status(
            file_status,
            launcher_returncode=returncode,
            execution_mode="synchronous",
        )
        == expected
    )


def test_registered_background_unknown_falls_back_to_initial_state():
    assert (
        reconcile_job_status(
            "unknown",
            launcher_returncode=None,
            execution_mode="background",
            initial_state="pending",
        )
        == "pending"
    )


@pytest.mark.asyncio
async def test_synchronous_nonzero_without_sta_is_failed_and_actionable(
    monkeypatch, tmp_path
):
    inp = tmp_path / "beam.inp"
    inp.write_text("*HEADING")
    monkeypatch.setenv("ABAQUS_MCP_WORKSPACE_DIR", str(tmp_path))
    with patch(
        "abaqus_mcp_server.tools.run_job.AbaqusCLI.run_job",
        AsyncMock(return_value=AbaqusResult(2, "", "fatal", 0.1)),
    ):
        result = await run_job("beam.inp", confirmed=True)
    assert "launcher_exit_code: 2" in result
    assert "status: failed" in result
    assert "solver_success_verified: false" in result
    assert "job_status(job_id='" in result
    assert "read_job_logs(job_id='" in result
