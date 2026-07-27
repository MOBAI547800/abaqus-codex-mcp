"""Tests for the fixed-worker ODB summary tool."""

from __future__ import annotations

import ast
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from abaqus_mcp_server.tools.extract_odb_summary import (
    _make_summary_script,
    extract_odb_summary,
)


def test_fixed_worker_is_valid_and_read_only():
    code = _make_summary_script(Path("C:/workspace/model.odb"))
    ast.parse(code)
    assert "readOnly=True" in code
    assert "C:/workspace/model.odb" not in code


@pytest.mark.asyncio
async def test_formats_summary_from_runner(tmp_path):
    odb = tmp_path / "test.odb"
    odb.write_text("mock")
    data = {
        "ok": True,
        "steps": ["Step-1"],
        "frames": {"Step-1": 5},
        "instances": ["PART-1-1"],
        "field_outputs": ["U", "S"],
        "history_regions": ["Assembly ASSEMBLY"],
    }
    with patch(
        "abaqus_mcp_server.tools.extract_odb_summary.AbaqusServerConfig"
    ) as config_type, patch(
        "abaqus_mcp_server.tools.extract_odb_summary.run_odb_operation",
        AsyncMock(return_value=data),
    ):
        config_type.return_value.resolve_workspace.return_value = tmp_path
        result = await extract_odb_summary(str(odb))
    assert "Step-1" in result
    assert "PART-1-1" in result
    assert str(tmp_path) not in result


@pytest.mark.asyncio
async def test_rejects_non_odb_and_missing_files(tmp_path):
    text = tmp_path / "notes.txt"
    text.write_text("not odb")
    with patch(
        "abaqus_mcp_server.tools.extract_odb_summary.AbaqusServerConfig"
    ) as config_type:
        config_type.return_value.resolve_workspace.return_value = tmp_path
        non_odb = await extract_odb_summary(str(text))
        missing = await extract_odb_summary(str(tmp_path / "missing.odb"))
    assert ".odb extension" in non_odb
    assert "does not exist" in missing
