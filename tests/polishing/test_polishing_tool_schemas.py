import pytest

from tests.conftest import mcp_connection


@pytest.mark.asyncio
async def test_exact_tool_count_and_polishing_confirmation_schema():
    async with mcp_connection() as session:
        result = await session.list_tools()
        tools = {tool.name: tool for tool in result.tools}
        assert len(tools) == 15
        for name in (
            "build_dual_belt_polishing_model",
            "calibrate_contact_force",
            "simulate_polishing_quality",
        ):
            assert name in tools
            properties = tools[name].inputSchema["properties"]
            assert "confirmed" in properties
            assert "approved_config_sha256" in properties
            assert tools[name].annotations.readOnlyHint is False
