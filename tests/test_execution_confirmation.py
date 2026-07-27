"""Regression tests for content-bound execution confirmation."""

from __future__ import annotations

import re

import pytest

from abaqus_mcp_server.tools.run_script import run_script


@pytest.mark.asyncio
async def test_run_script_preview_requires_hash(monkeypatch, tmp_path):
    script = tmp_path / "scripts" / "model.py"
    script.parent.mkdir()
    script.write_text("from abaqus import mdb\nprint('safe')\n", encoding="utf-8")
    monkeypatch.setenv("ABAQUS_MCP_WORKSPACE_DIR", str(tmp_path))
    result = await run_script("scripts/model.py")
    assert "not executed" in result.lower()
    assert "sha-256" in result.lower()
    assert "not an operating-system sandbox" in result.lower()
    assert re.search(r"[0-9a-f]{64}", result)


@pytest.mark.asyncio
async def test_confirmed_still_requires_hash(monkeypatch, tmp_path):
    script = tmp_path / "model.py"
    script.write_text("print('safe')\n", encoding="utf-8")
    monkeypatch.setenv("ABAQUS_MCP_WORKSPACE_DIR", str(tmp_path))
    result = await run_script("model.py", confirmed=True)
    assert "requires approved_sha256" in result
