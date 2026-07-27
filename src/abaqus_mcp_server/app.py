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
        "submit_job is background; run_job is synchronous. Both require confirmed=true "
        "and return a job_id for job_status/read_job_logs. run_script requires "
        "confirmed=true plus the reviewed SHA-256 and is not an OS sandbox. clean_job "
        "requires confirmed=true and preserves ODB/INP/CAE. Explain commands, files, "
        "CPU count, timeout, risks, and deletion scope before confirming."
    ),
)

# Import tool modules so @mcp.tool() decorators fire
import abaqus_mcp_server.tools  # noqa: E402, F401
