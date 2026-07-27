"""FastMCP application singleton.

All tool modules import ``mcp`` from here and decorate with ``@mcp.tool()``.
"""

from mcp.server.fastmcp import FastMCP

mcp = FastMCP(
    name="Abaqus Codex MCP",
    instructions=(
        "Operate Abaqus only inside ABAQUS_MCP_WORKSPACE_DIR. Start with "
        "check_environment, then validate_workspace. Prefer read-only status/log "
        "tools before writes. Never claim a solve succeeded without Abaqus output. "
        "run_script, submit_job, and clean_job require explicit confirmed=true; "
        "explain the command, files, CPU count, and deletion scope before confirming. "
        "Use relative workspace paths and monitor long jobs with job_status."
    ),
)

# Import tool modules so @mcp.tool() decorators fire
import abaqus_mcp_server.tools  # noqa: E402, F401
