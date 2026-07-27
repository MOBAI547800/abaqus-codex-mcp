"""Tests for CLI entry point and basic server connectivity."""

from __future__ import annotations

import pytest

from tests.conftest import mcp_connection

# Expected MVP tool names
EXPECTED_TOOLS = {
    "check_environment",
    "validate_workspace",
    "generate_script",
    "run_script",
    "submit_job",
    "run_job",
    "job_status",
    "read_job_logs",
    "extract_odb_summary",
    "extract_field_output",
    "extract_history_output",
    "clean_job",
}


class TestServerStartup:
    """Verify the server starts and responds to MCP protocol messages."""

    @pytest.mark.asyncio
    async def test_server_initializes(self):
        """Server should accept initialize and respond without error."""
        async with mcp_connection() as session:
            assert session is not None

    @pytest.mark.asyncio
    async def test_list_tools_returns_expected_tools(self):
        """After tool registration, list_tools should include all MVP tools."""
        async with mcp_connection() as session:
            result = await session.list_tools()
            tool_names = {t.name for t in result.tools}
            missing = EXPECTED_TOOLS - tool_names
            assert not missing, f"Missing tools: {missing}"
            assert EXPECTED_TOOLS.issubset(tool_names), (
                f"Expected at least {EXPECTED_TOOLS}, got {tool_names}"
            )

    @pytest.mark.asyncio
    async def test_codex_instructions_are_exposed(self):
        async with mcp_connection(initialize=False) as session:
            result = await session.initialize()
            assert result.instructions
            assert "check_environment" in result.instructions
            assert "confirmed=true" in result.instructions

    @pytest.mark.asyncio
    async def test_tool_annotations_match_side_effects(self):
        async with mcp_connection() as session:
            result = await session.list_tools()
            tools = {tool.name: tool for tool in result.tools}

            assert tools["check_environment"].annotations.readOnlyHint is True
            assert tools["job_status"].annotations.readOnlyHint is True
            assert tools["generate_script"].annotations.readOnlyHint is False
            assert tools["run_script"].annotations.readOnlyHint is False
            assert tools["run_job"].annotations.readOnlyHint is False
            assert tools["clean_job"].annotations.destructiveHint is True

    @pytest.mark.asyncio
    async def test_execution_tool_schemas_and_descriptions(self):
        async with mcp_connection() as session:
            result = await session.list_tools()
            tools = {tool.name: tool for tool in result.tools}
            run_script_schema = tools["run_script"].inputSchema["properties"]
            assert "approved_sha256" in run_script_schema
            assert "allow_high_risk" in run_script_schema
            assert "background" in tools["submit_job"].description.lower()
            assert "synchronous" in tools["run_job"].description.lower()
            assert "check_job_status" not in str(result.tools)

    @pytest.mark.asyncio
    async def test_server_responds_to_ping(self):
        """Server should respond to ping without error."""
        async with mcp_connection() as session:
            result = await session.send_ping()
            # send_ping returns EmptyResult on success
            assert result is not None
