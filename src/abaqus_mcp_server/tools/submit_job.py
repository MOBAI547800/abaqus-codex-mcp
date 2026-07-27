"""Start an Abaqus analysis in background mode and return promptly."""

from __future__ import annotations

from abaqus_mcp_server.abaqus_cli import AbaqusCLI, AbaqusCLIError
from abaqus_mcp_server.app import mcp
from abaqus_mcp_server.config import AbaqusServerConfig
from abaqus_mcp_server.job_registry import JobRegistry
from abaqus_mcp_server.security import validate_path
from abaqus_mcp_server.tool_annotations import EXECUTION


def _validate_cpus(cpus: int, maximum: int) -> int:
    if isinstance(cpus, bool) or not isinstance(cpus, int):
        raise ValueError("cpus must be an integer")
    if not 1 <= cpus <= maximum:
        raise ValueError(f"cpus must be between 1 and {maximum}")
    return cpus


@mcp.tool(
    name="submit_job",
    description=(
        "Submit an .inp analysis in Abaqus background mode and return promptly "
        "with a stable job_id. This does not wait for solve completion. Requires "
        "confirmed=True; monitor with job_status(job_id=...)."
    ),
    annotations=EXECUTION,
)
async def submit_job(
    input_file: str,
    cpus: int = 1,
    confirmed: bool = False,
) -> str:
    cfg = AbaqusServerConfig()
    workspace = cfg.resolve_workspace()
    try:
        actual_cpus = _validate_cpus(cpus, cfg.max_cpus)
        resolved = validate_path(input_file, workspace=workspace, must_exist=True)
        if resolved.suffix.lower() != ".inp":
            raise ValueError("input_file must have an .inp extension")
    except (OSError, ValueError) as exc:
        return f"Error: {exc}"
    if not confirmed:
        return (
            "Background job submission requires confirmation.\n"
            f"Input: {resolved.relative_to(workspace).as_posix()}\n"
            f"Directory: {resolved.parent.relative_to(workspace).as_posix() or '.'}\n"
            f"CPUs: {actual_cpus}\n"
            "Mode: background (returns before solve completion)\n"
            "Call again with confirmed=True."
        )
    if (resolved.parent / f"{resolved.stem}.lck").exists():
        return f"Error: Job '{resolved.stem}' is already running (.lck exists)"

    registry = JobRegistry(workspace)
    job_id = registry.create_job_id()
    stdout_path, stderr_path = registry.log_paths(job_id)
    pending = registry.new_record(
        job_id=job_id,
        job_name=resolved.stem,
        input_file=resolved,
        cpus=actual_cpus,
        execution_mode="background",
        launcher_pid=None,
        initial_state="pending",
    )
    try:
        registry.save(pending)
    except (OSError, ValueError) as exc:
        return (
            "Error: Could not save pending job registry; Abaqus was not started: "
            f"{exc}"
        )

    cli = AbaqusCLI(cfg)
    try:
        submission = await cli.submit_job_background(
            resolved,
            job_name=resolved.stem,
            cpus=actual_cpus,
            cwd=resolved.parent,
            stdout_path=stdout_path,
            stderr_path=stderr_path,
        )
    except AbaqusCLIError as exc:
        message = str(exc)[:1000]
        try:
            registry.update(
                pending,
                initial_state="failed_to_start",
                last_error=message,
            )
        except (OSError, ValueError) as update_exc:
            return (
                f"Error submitting background job; job_id: {job_id}; "
                f"registry remains pending because failure update failed: {update_exc}; "
                f"launcher error: {message}"
            )
        return (
            f"Error submitting background job; job_id: {job_id}; "
            f"status: failed_to_start; {message}"
        )
    initial_state = (
        "failed_to_start"
        if submission.observed_state == "failed"
        else submission.observed_state
    )
    try:
        record = registry.update(
            pending,
            launcher_pid=submission.pid,
            initial_state=initial_state,
            launcher_returncode=submission.returncode,
            last_error=(
                submission.startup_message
                if initial_state == "failed_to_start"
                else None
            ),
        )
    except (OSError, ValueError) as exc:
        return (
            "Warning: Abaqus launcher started but registry update failed; "
            f"job_id: {job_id}; status remains pending; {exc}\n"
            f"Monitor: job_status(job_id='{job_id}')\n"
            f"Logs: read_job_logs(job_id='{job_id}')"
        )
    if initial_state == "failed_to_start":
        stderr = stderr_path.read_text(encoding="utf-8", errors="replace")
        return (
            f"Background submission failed; job_id: {record.job_id}; "
            f"status: failed_to_start; launcher exit code "
            f"{submission.returncode}: {stderr[:cfg.max_output_chars]}\n"
            f"Monitor: job_status(job_id='{record.job_id}')\n"
            f"Logs: read_job_logs(job_id='{record.job_id}')"
        )
    relative_dir = record.relative_directory or "."
    return "\n".join(
        [
            "=== Abaqus Job Submitted in Background ===",
            f"job_id: {record.job_id}",
            f"job_name: {record.job_name}",
            f"directory: {relative_dir}",
            f"input: {record.input_file}",
            f"cpus: {record.cpus}",
            "execution_mode: background",
            f"status: {initial_state}",
            f"launcher_pid: {record.launcher_pid}",
            f"startup_probe_seconds: {submission.startup_probe_seconds:g}",
            f"startup_observation: {submission.startup_message}",
            f"Monitor: job_status(job_id='{record.job_id}')",
            f"Logs: read_job_logs(job_id='{record.job_id}')",
        ]
    )
