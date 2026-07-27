"""Minimal real-Abaqus verification through the installed MCP protocol."""

from __future__ import annotations

import asyncio
import os
import re
import shutil
import sys
import uuid
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def _text(result: object) -> str:
    blocks = getattr(result, "content", [])
    return "\n".join(
        block.text for block in blocks if hasattr(block, "text")
    )


def _require(text: str, expected: str, *, operation: str) -> None:
    if expected not in text:
        raise RuntimeError(f"{operation} did not contain {expected!r}:\n{text}")


def _job_id(text: str) -> str:
    match = re.search(r"^job_id:\s*([0-9a-f]{32})$", text, re.MULTILINE)
    if not match:
        raise RuntimeError(f"Could not read job_id:\n{text}")
    return match.group(1)


def _summary_value(text: str, label: str) -> str:
    match = re.search(rf"^{re.escape(label)}:\s*(.+)$", text, re.MULTILINE)
    if not match or match.group(1) == "(none)":
        raise RuntimeError(f"ODB summary did not provide {label}:\n{text}")
    return match.group(1).split(",", 1)[0].strip()


async def main() -> None:
    repository = Path(__file__).resolve().parents[1]
    workspace = Path(
        os.environ.get("ABAQUS_MCP_WORKSPACE_DIR", "./abaqus_work")
    ).resolve()
    jobs = workspace / "jobs"
    results = workspace / "results"
    jobs.mkdir(parents=True, exist_ok=True)
    results.mkdir(parents=True, exist_ok=True)
    suffix = uuid.uuid4().hex[:8]
    source = repository / "examples" / "simple_beam" / "beam.inp"
    sync_input = jobs / f"live_sync_{suffix}.inp"
    background_input = jobs / f"live_background_{suffix}.inp"
    shutil.copy2(source, sync_input)
    shutil.copy2(source, background_input)

    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "abaqus_mcp_server.cli", "serve"],
        env=dict(os.environ),
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            sync = _text(
                await session.call_tool(
                    "run_job",
                    {
                        "input_file": f"jobs/{sync_input.name}",
                        "cpus": 1,
                        "timeout_sec": 300,
                        "confirmed": True,
                    },
                )
            )
            print(sync, flush=True)
            _require(
                sync,
                "solver_success_verified: true",
                operation="synchronous solve",
            )
            sync_id = _job_id(sync)

            status = _text(
                await session.call_tool("job_status", {"job_id": sync_id})
            )
            print(status, flush=True)
            _require(status, "status: completed", operation="sync status")

            odb_relative = f"jobs/{sync_input.stem}.odb"
            summary = _text(
                await session.call_tool(
                    "extract_odb_summary", {"odb_path": odb_relative}
                )
            )
            print(summary, flush=True)
            instance = _summary_value(summary, "Instances")
            region = _summary_value(summary, "History regions")

            field = _text(
                await session.call_tool(
                    "extract_field_output",
                    {
                        "odb_path": odb_relative,
                        "step": "Step-1",
                        "frame": -1,
                        "variable": "S",
                        "component": "MISES",
                        "instance": instance,
                        "output_csv": f"results/{sync_input.stem}_mises.csv",
                        "allow_overwrite": False,
                    },
                )
            )
            print(field, flush=True)
            _require(field, "Data points:", operation="field extraction")

            history = _text(
                await session.call_tool(
                    "extract_history_output",
                    {
                        "odb_path": odb_relative,
                        "step": "Step-1",
                        "variable": "ALLIE",
                        "region_keyword": region,
                        "output_csv": f"results/{sync_input.stem}_allie.csv",
                        "allow_overwrite": False,
                    },
                )
            )
            print(history, flush=True)
            _require(history, "Data points:", operation="history extraction")

            background = _text(
                await session.call_tool(
                    "submit_job",
                    {
                        "input_file": f"jobs/{background_input.name}",
                        "cpus": 1,
                        "confirmed": True,
                    },
                )
            )
            print(background, flush=True)
            _require(
                background,
                "execution_mode: background",
                operation="background submit",
            )
            background_id = _job_id(background)
            final_status = ""
            for _ in range(120):
                final_status = _text(
                    await session.call_tool(
                        "job_status", {"job_id": background_id}
                    )
                )
                if any(
                    marker in final_status
                    for marker in (
                        "status: completed",
                        "status: failed",
                        "status: aborted",
                    )
                ):
                    break
                await asyncio.sleep(1)
            print(final_status, flush=True)
            _require(
                final_status,
                "status: completed",
                operation="background completion",
            )

            cleaned = _text(
                await session.call_tool(
                    "clean_job",
                    {"job_id": background_id, "confirmed": True},
                )
            )
            print(cleaned, flush=True)
            if not background_input.exists() or not background_input.with_suffix(
                ".odb"
            ).exists():
                raise RuntimeError("clean_job removed a protected INP or ODB file")

    print(
        "LIVE_VERIFICATION_OK "
        f"sync_job_id={sync_id} background_job_id={background_id}",
        flush=True,
    )


if __name__ == "__main__":
    asyncio.run(main())
