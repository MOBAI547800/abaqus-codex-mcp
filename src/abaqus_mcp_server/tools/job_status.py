"""Resolve a stable job reference and report Abaqus status."""

from __future__ import annotations

from abaqus_mcp_server.abaqus_cli import AbaqusCLI, reconcile_job_status
from abaqus_mcp_server.app import mcp
from abaqus_mcp_server.config import AbaqusServerConfig
from abaqus_mcp_server.job_registry import JobRegistry, JobRegistryError
from abaqus_mcp_server.security import truncate_output
from abaqus_mcp_server.tool_annotations import READ_ONLY


@mcp.tool(
    name="job_status",
    description=(
        "Read status for a registered or legacy Abaqus job. Prefer job_id; "
        "job_name plus job_dir is supported, and ambiguous names are rejected."
    ),
    annotations=READ_ONLY,
)
async def job_status(
    job_name: str | None = None,
    job_id: str | None = None,
    job_dir: str | None = None,
) -> str:
    cfg = AbaqusServerConfig()
    workspace = cfg.resolve_workspace()
    registry = JobRegistry(workspace)
    try:
        name, directory, record, warnings = registry.resolve(
            job_id=job_id, job_name=job_name, job_dir=job_dir
        )
    except JobRegistryError as exc:
        return f"Error resolving job: {exc}"
    cli = AbaqusCLI(cfg)
    status = await cli.get_job_status(name, cwd=directory)
    if record is not None:
        status = reconcile_job_status(
            status,
            launcher_returncode=record.launcher_returncode,
            execution_mode=record.execution_mode,
            initial_state=record.initial_state,
        )
    lines = [
        f"=== Job Status: {name} ===",
        f"job_id: {record.job_id if record else '(legacy/unregistered)'}",
        f"directory: {directory.relative_to(workspace).as_posix() or '.'}",
        f"status: {status}",
    ]
    sta = directory / f"{name}.sta"
    if sta.exists():
        tail = "\n".join(
            sta.read_text(encoding="utf-8", errors="replace").splitlines()[-10:]
        )
        lines.extend([".sta tail:", truncate_output(tail, cfg.max_output_chars)])
    if warnings:
        lines.append("Registry warnings: " + "; ".join(warnings[:5]))
    if record and record.last_error:
        lines.append(
            "launcher_error: "
            + truncate_output(record.last_error, cfg.max_output_chars)
        )
    return "\n".join(lines)
