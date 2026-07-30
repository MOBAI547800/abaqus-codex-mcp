"""Protocol-level local verification for an installed Abaqus Codex MCP server."""

from __future__ import annotations

import asyncio
import argparse
import hashlib
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main(*, execute_smoke: bool = False) -> None:
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "abaqus_mcp_server.cli", "serve"],
        env=dict(os.environ),
    )

    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            print("Initializing MCP session...", flush=True)
            initialized = await session.initialize()
            print("Listing tools...", flush=True)
            tools = await session.list_tools()
            tool_map = {tool.name: tool for tool in tools.tools}
            required = {
                "submit_job",
                "run_job",
                "run_script",
                "job_status",
                "simulate_polishing_quality",
            }
            missing = required - set(tool_map)
            if missing:
                raise RuntimeError(f"Missing required tools: {sorted(missing)}")
            if len(tool_map) != 15:
                raise RuntimeError(f"Expected 15 tools, found {len(tool_map)}")
            run_script_properties = tool_map["run_script"].inputSchema["properties"]
            if "approved_sha256" not in run_script_properties:
                raise RuntimeError("run_script schema is missing approved_sha256")
            if "background" not in (tool_map["submit_job"].description or "").lower():
                raise RuntimeError("submit_job description is not background-specific")
            if "synchronous" not in (tool_map["run_job"].description or "").lower():
                raise RuntimeError("run_job description is not synchronous-specific")
            print("Calling check_environment...", flush=True)
            environment = await session.call_tool("check_environment", {})
            print("Calling validate_workspace...", flush=True)
            workspace = await session.call_tool(
                "validate_workspace", {"create_if_missing": True}
            )
            smoke = None
            if execute_smoke:
                workspace_root = Path(
                    os.environ.get("ABAQUS_MCP_WORKSPACE_DIR", "./abaqus_work")
                ).resolve()
                smoke_path = workspace_root / "scripts" / "codex_smoke.py"
                smoke_path.parent.mkdir(parents=True, exist_ok=True)
                smoke_path.write_text(
                    'print("ABAQUS_CODEX_MCP_SMOKE_OK")\n', encoding="utf-8"
                )
                digest = hashlib.sha256(smoke_path.read_bytes()).hexdigest()
                print("Calling run_script approval preview...", flush=True)
                await session.call_tool(
                    "run_script",
                    {
                        "script_path": "scripts/codex_smoke.py",
                        "timeout_sec": 60,
                        "confirmed": False,
                    },
                )
                print("Calling run_script with hash-bound confirmation...", flush=True)
                smoke = await session.call_tool(
                    "run_script",
                    {
                        "script_path": "scripts/codex_smoke.py",
                        "timeout_sec": 60,
                        "confirmed": True,
                        "approved_sha256": digest,
                    },
                )

            print(f"Server: {initialized.serverInfo.name}")
            print(f"Instructions: {initialized.instructions}")
            print("Tools:", ", ".join(sorted(tool.name for tool in tools.tools)))
            print(
                "Schema: run_job present; run_script approved_sha256 present; "
                "submit_job background and run_job synchronous descriptions verified"
            )
            print("\ncheck_environment:")
            for block in environment.content:
                if hasattr(block, "text"):
                    print(block.text)
            print("\nvalidate_workspace:")
            for block in workspace.content:
                if hasattr(block, "text"):
                    print(block.text)
            if smoke is not None:
                print("\nrun_script smoke test:")
                for block in smoke.content:
                    if hasattr(block, "text"):
                        print(block.text)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--execute-smoke",
        action="store_true",
        help="Run a harmless print-only script through Abaqus Python.",
    )
    args = parser.parse_args()
    asyncio.run(main(execute_smoke=args.execute_smoke))
