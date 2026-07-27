"""Run an Abaqus analysis synchronously and verify solver status files."""

from __future__ import annotations

from abaqus_mcp_server.abaqus_cli import (
    AbaqusCLI,
    AbaqusCLIError,
    AbaqusCLITimeoutError,
    reconcile_job_status,
)
from abaqus_mcp_server.app import mcp
from abaqus_mcp_server.config import AbaqusServerConfig
from abaqus_mcp_server.job_registry import JobRegistry
from abaqus_mcp_server.security import validate_path
from abaqus_mcp_server.tool_annotations import EXECUTION
from abaqus_mcp_server.tools.submit_job import _validate_cpus


@mcp.tool(
    name="run_job",
    description=(
        "Run an .inp analysis synchronously in Abaqus interactive mode and wait "
        "for completion. Success requires a real Abaqus success marker in .sta. "
        "Requires confirmed=True and terminates the owned process tree on timeout."
    ),
    annotations=EXECUTION,
)
async def run_job(
    input_file: str,
    cpus: int = 1,
    timeout_sec: int | None = None,
    confirmed: bool = False,
) -> str:
    cfg = AbaqusServerConfig()
    workspace = cfg.resolve_workspace()
    try:
        actual_cpus = _validate_cpus(cpus, cfg.max_cpus)
        timeout = cfg.job_timeout if timeout_sec is None else timeout_sec
        if isinstance(timeout, bool) or not isinstance(timeout, int):
            raise ValueError("timeout_sec must be an integer")
        if not 1 <= timeout <= cfg.job_timeout:
            raise ValueError(f"timeout_sec must be between 1 and {cfg.job_timeout}")
        resolved = validate_path(input_file, workspace=workspace, must_exist=True)
        if resolved.suffix.lower() != ".inp":
            raise ValueError("input_file must have an .inp extension")
    except (OSError, ValueError) as exc:
        return f"Error: {exc}"
    if not confirmed:
        return (
            "Synchronous solve requires confirmation.\n"
            f"Input: {resolved.relative_to(workspace).as_posix()}\n"
            f"CPUs: {actual_cpus}\nTimeout: {timeout}s\n"
            "Mode: interactive (waits for solver completion)\n"
            "Call again with confirmed=True."
        )
    registry = JobRegistry(workspace)
    cli = AbaqusCLI(cfg)
    try:
        result = await cli.run_job(
            resolved,
            job_name=resolved.stem,
            cpus=actual_cpus,
            cwd=resolved.parent,
            timeout=timeout,
        )
    except AbaqusCLITimeoutError as exc:
        return f"Error: {exc}"
    except AbaqusCLIError as exc:
        return f"Error running job: {exc}"
    file_status = await cli.get_job_status(resolved.stem, cwd=resolved.parent)
    status = reconcile_job_status(
        file_status,
        launcher_returncode=result.returncode,
        execution_mode="synchronous",
    )
    record = registry.new_record(
        job_name=resolved.stem,
        input_file=resolved,
        cpus=actual_cpus,
        execution_mode="synchronous",
        launcher_pid=None,
        initial_state=status,
        launcher_returncode=result.returncode,
    )
    registry.save(record)
    verified = status == "completed"
    return "\n".join(
        [
            "=== Abaqus Synchronous Job Result ===",
            f"job_id: {record.job_id}",
            f"job_name: {record.job_name}",
            f"directory: {record.relative_directory or '.'}",
            f"input: {record.input_file}",
            f"cpus: {actual_cpus}",
            f"timeout: {timeout}s",
            "execution_mode: synchronous",
            f"launcher_exit_code: {result.returncode}",
            f"status: {status}",
            f"solver_success_verified: {str(verified).lower()}",
            (
                "Result: completed from Abaqus .sta success marker"
                if verified
                else "Result: not completed; inspect job_status and read_job_logs"
            ),
            f"Inspect: job_status(job_id='{record.job_id}')",
            f"Logs: read_job_logs(job_id='{record.job_id}')",
        ]
    )
