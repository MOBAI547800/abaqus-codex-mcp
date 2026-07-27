"""Regression tests for server-side execution confirmation gates."""

from __future__ import annotations

import pytest

from abaqus_mcp_server.tools.run_script import run_script


@pytest.mark.asyncio
async def test_run_script_requires_explicit_confirmation():
    result = await run_script("scripts/model.py")
    assert "requires confirmation" in result.lower()
    assert "confirmed=True" in result
