"""Read Abaqus logs using the same stable job resolution as status and cleanup."""

from __future__ import annotations

from abaqus_mcp_server.abaqus_cli import AbaqusCLI
from abaqus_mcp_server.app import mcp
from abaqus_mcp_server.config import AbaqusServerConfig
from abaqus_mcp_server.job_registry import JobRegistry, JobRegistryError
from abaqus_mcp_server.security import truncate_output
from abaqus_mcp_server.tool_annotations import READ_ONLY

LOG_TYPES = ("sta", "msg", "dat", "log")


@mcp.tool(
    name="read_job_logs",
    description=(
        "Read .sta/.msg/.dat/.log for a stable job reference. Prefer job_id; "
        "ambiguous job names are rejected instead of selecting the first match."
    ),
    annotations=READ_ONLY,
)
async def read_job_logs(
    job_name: str | None = None,
    job_id: str | None = None,
    job_dir: str | None = None,
    log_types: str = "all",
    tail_lines: int = 200,
) -> str:
    cfg = AbaqusServerConfig()
    if (
        isinstance(tail_lines, bool)
        or not isinstance(tail_lines, int)
        or not 1 <= tail_lines <= 10000
    ):
        return "Error: tail_lines must be an integer from 1 to 10000"
    registry = JobRegistry(cfg.resolve_workspace())
    try:
        name, directory, record, warnings = registry.resolve(
            job_id=job_id, job_name=job_name, job_dir=job_dir
        )
    except JobRegistryError as exc:
        return f"Error resolving job: {exc}"
    requested = (
        list(LOG_TYPES)
        if log_types.casefold() == "all"
        else [item.strip().lower() for item in log_types.split(",")]
    )
    invalid = [item for item in requested if item not in LOG_TYPES]
    if invalid:
        return f"Error: Unknown log type(s): {', '.join(invalid)}"
    cli = AbaqusCLI(cfg)
    lines = [
        f"=== Logs for Job: {name} ===",
        f"job_id: {record.job_id if record else '(legacy/unregistered)'}",
        f"directory: {directory.relative_to(cfg.resolve_workspace()).as_posix() or '.'}",
    ]
    for extension in requested:
        path = directory / f"{name}.{extension}"
        lines.append(f"--- .{extension} ---")
        if not path.exists():
            lines.append("(file not found)")
            continue
        content = await cli.read_file(path, tail_lines=tail_lines)
        lines.append(truncate_output(content, cfg.max_output_chars))
    if record is not None:
        for label, relative_path in (
            ("launcher stdout", record.launcher_stdout),
            ("launcher stderr", record.launcher_stderr),
        ):
            path = registry.workspace / relative_path
            lines.append(f"--- {label} ---")
            if not path.exists():
                lines.append("(file not found)")
            else:
                content = await cli.read_file(path, tail_lines=tail_lines)
                lines.append(truncate_output(content, cfg.max_output_chars))
        if record.last_error:
            lines.extend(
                [
                    "--- registry launcher error ---",
                    truncate_output(record.last_error, cfg.max_output_chars),
                ]
            )
    if warnings:
        lines.append("Registry warnings: " + "; ".join(warnings[:5]))
    return "\n".join(lines)
