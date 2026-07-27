"""Delete only regenerable job intermediates after stable job resolution."""

from __future__ import annotations

from abaqus_mcp_server.abaqus_cli import AbaqusCLI
from abaqus_mcp_server.app import mcp
from abaqus_mcp_server.config import AbaqusServerConfig
from abaqus_mcp_server.job_registry import JobRegistry, JobRegistryError
from abaqus_mcp_server.tool_annotations import DESTRUCTIVE


@mcp.tool(
    name="clean_job",
    description=(
        "Delete regenerable intermediates for one resolved job while preserving "
        ".odb, .inp, and .cae. Prefer job_id. Requires confirmed=True."
    ),
    annotations=DESTRUCTIVE,
)
async def clean_job(
    job_name: str | None = None,
    job_id: str | None = None,
    job_dir: str | None = None,
    confirmed: bool = False,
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
    relative_dir = directory.relative_to(workspace).as_posix() or "."
    if not confirmed:
        return (
            "File deletion requires confirmation.\n"
            f"job_id: {record.job_id if record else '(legacy/unregistered)'}\n"
            f"job_name: {name}\ndirectory: {relative_dir}\n"
            "Deletes only configured intermediate extensions; keeps .odb/.inp/.cae.\n"
            "Call again with confirmed=True."
        )
    if (directory / f"{name}.lck").exists():
        return f"Error: Job '{name}' is running (.lck exists); cleanup refused"
    removed = await AbaqusCLI(cfg).clean_job(name, cwd=directory)
    lines = [
        f"=== Cleaned Job: {name} ===",
        f"directory: {relative_dir}",
        f"deleted: {len(removed)}",
        *[f"  - {path.name}" for path in sorted(removed)],
    ]
    if warnings:
        lines.append("Registry warnings: " + "; ".join(warnings[:5]))
    return "\n".join(lines)
