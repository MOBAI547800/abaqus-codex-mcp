"""Run a content-approved Abaqus Python script."""

from __future__ import annotations

import hashlib

from abaqus_mcp_server.abaqus_cli import AbaqusCLI, AbaqusCLIError
from abaqus_mcp_server.app import mcp
from abaqus_mcp_server.config import AbaqusServerConfig
from abaqus_mcp_server.script_policy import ScriptPolicyError, inspect_script
from abaqus_mcp_server.security import truncate_output
from abaqus_mcp_server.temp_artifacts import TempArtifactSession
from abaqus_mcp_server.tool_annotations import EXECUTION


@mcp.tool(
    name="run_script",
    description=(
        "Inspect or run a workspace Python script with Abaqus Python. First call "
        "with confirmed=False to obtain SHA-256 and risks; execution requires "
        "confirmed=True plus the same approved_sha256. This is not an OS sandbox."
    ),
    annotations=EXECUTION,
)
async def run_script(
    script_path: str,
    timeout_sec: int | None = None,
    confirmed: bool = False,
    approved_sha256: str | None = None,
    allow_high_risk: bool = False,
) -> str:
    cfg = AbaqusServerConfig()
    workspace = cfg.resolve_workspace()
    try:
        timeout = cfg.script_timeout if timeout_sec is None else timeout_sec
        if isinstance(timeout, bool) or not isinstance(timeout, int):
            raise ScriptPolicyError("timeout_sec must be an integer")
        if not 1 <= timeout <= cfg.script_timeout:
            raise ScriptPolicyError(
                f"timeout_sec must be between 1 and {cfg.script_timeout}"
            )
        inspection = inspect_script(
            script_path, workspace=workspace, max_bytes=cfg.script_max_bytes
        )
    except (OSError, ScriptPolicyError, ValueError) as exc:
        return f"Error inspecting script: {exc}"

    risk_lines = (
        "\n".join(f"  - {risk}" for risk in inspection.risks)
        if inspection.risks
        else "  (none detected)"
    )
    if not confirmed:
        return "\n".join(
            [
                "=== Script Approval Preview (not executed) ===",
                f"Script: {inspection.relative_path}",
                f"Size: {inspection.size} bytes",
                f"SHA-256: {inspection.sha256}",
                f"Timeout: {timeout}s",
                "Detected risks:",
                risk_lines,
                "Policy: high-risk scripts are disabled by default.",
                "Security boundary: path selection, content hash, and AST preflight only.",
                "This is NOT an operating-system sandbox; use a low-privilege account, "
                "VM, or dedicated compute node for true isolation.",
                "To execute, call again with confirmed=True and "
                f"approved_sha256='{inspection.sha256}'.",
            ]
        )
    if not approved_sha256:
        return "Error: confirmed=True also requires approved_sha256"
    if approved_sha256 != inspection.sha256:
        return (
            "Error: approved_sha256 does not match the current script. "
            f"Current SHA-256: {inspection.sha256}. Re-review before execution."
        )
    if inspection.risks and not (
        cfg.allow_high_risk_scripts and allow_high_risk
    ):
        return (
            "Error: High-risk script execution is blocked. Detected:\n"
            f"{risk_lines}\n"
            "Both ABAQUS_MCP_ALLOW_HIGH_RISK_SCRIPTS=true and "
            "allow_high_risk=True are required after review."
        )
    # Re-read immediately before launch and execute a private immutable snapshot,
    # not the user path, so replacement after approval cannot change the bytes.
    try:
        final_inspection = inspect_script(
            inspection.path,
            workspace=workspace,
            max_bytes=cfg.script_max_bytes,
        )
    except (OSError, ScriptPolicyError) as exc:
        return f"Error during final script validation: {exc}"
    if final_inspection.sha256 != approved_sha256:
        return "Error: Script changed after approval; execution refused"
    approved_bytes = final_inspection.path.read_bytes()
    if hashlib.sha256(approved_bytes).hexdigest() != approved_sha256:
        return "Error: Script changed while creating the approved snapshot"
    with TempArtifactSession(
        workspace,
        prefix="approved_script_",
        keep=cfg.keep_temp_artifacts,
    ) as session:
        approved_path = session.create_path("approved.py")
        approved_path.write_bytes(approved_bytes)
        try:
            result = await AbaqusCLI(cfg).run_python_script(
                approved_path,
                cwd=final_inspection.path.parent,
                timeout=timeout,
            )
        except AbaqusCLIError as exc:
            return f"Error running script: {exc}"
    return "\n".join(
        [
            "=== Script Execution ===",
            f"Script: {final_inspection.relative_path}",
            f"SHA-256: {final_inspection.sha256}",
            f"Exit code: {result.returncode}",
            f"Elapsed: {result.elapsed:.1f}s",
            "Security: content-bound approval completed; execution was not OS-sandboxed.",
            "--- stdout ---",
            truncate_output(result.stdout, cfg.max_output_chars),
            "--- stderr ---",
            truncate_output(result.stderr, cfg.max_output_chars),
        ]
    )
