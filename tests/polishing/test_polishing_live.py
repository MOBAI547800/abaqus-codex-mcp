"""Opt-in licensed Abaqus tests; never treated as mocked live evidence."""

import os

import pytest


@pytest.mark.skipif(
    os.environ.get("ABAQUS_MCP_RUN_POLISHING_LIVE") != "1",
    reason="set ABAQUS_MCP_RUN_POLISHING_LIVE=1 for licensed local validation",
)
def test_live_gate_is_explicitly_opt_in():
    assert os.environ["ABAQUS_MCP_RUN_POLISHING_LIVE"] == "1"
