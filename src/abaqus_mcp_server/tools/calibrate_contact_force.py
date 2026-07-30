"""MCP tool for real, resumable contact-force calibration."""

from __future__ import annotations

from abaqus_mcp_server.app import mcp
from abaqus_mcp_server.config import AbaqusServerConfig
from abaqus_mcp_server.polishing.calibration import CalibrationError
from abaqus_mcp_server.polishing.calibrator import (
    CalibratorOrchestrationError,
    calibration_preview_text,
    execute_calibration,
    prepare_calibration,
)
from abaqus_mcp_server.tool_annotations import EXECUTION


@mcp.tool(
    name="calibrate_contact_force",
    description=(
        "Legacy flexible-shell compatibility tool. Preview or run resumable real-Abaqus "
        "contact-force calibration for rough "
        "(30 N), fine (20 N), or both stations. Uses protected bracketing, "
        "secant/bisection, fixed ODB metrics, independent final jobs, and G0-G7. "
        "Requires confirmed=true and the preview SHA-256."
    ),
    annotations=EXECUTION,
)
async def calibrate_contact_force(
    project_dir: str,
    station: str,
    calibration_config_path: str | None = None,
    target_force_N: float | None = None,
    cpus: int = 1,
    confirmed: bool = False,
    approved_config_sha256: str | None = None,
    resume: bool = True,
) -> str:
    cfg = AbaqusServerConfig()
    try:
        prepared = prepare_calibration(
            project_dir=project_dir,
            station=station,
            calibration_config_path=calibration_config_path,
            target_force_N=target_force_N,
            cpus=cpus,
            server_config=cfg,
        )
        if not confirmed:
            return calibration_preview_text(prepared)
        if not approved_config_sha256:
            return "Error: approved_config_sha256 is required when confirmed=true"
        result = await execute_calibration(
            prepared,
            approved_config_sha256=approved_config_sha256,
            resume=resume,
            server_config=cfg,
        )
    except (
        CalibrationError,
        CalibratorOrchestrationError,
        OSError,
        ValueError,
    ) as exc:
        code = getattr(exc, "code", type(exc).__name__)
        return f"Error calibrating contact force [{code}]: {str(exc)[:2000]}"
    lines = [
        "=== Contact Force Calibration Converged ===",
        f"calibration_id: {result['calibration_id']}",
        f"calibration_dir: {result['calibration_dir']}",
    ]
    for name, station_result in result["stations"].items():
        metrics = station_result["metrics"]
        lines.extend(
            [
                f"{name}: target achieved in independent final job",
                f"  calibrated_value: {station_result['candidate']:.12g}",
                f"  support_force_N: {station_result['force_N']:.6g}",
                f"  frame_force_N: {metrics['frame_force_N']:.6g}",
                f"  contact_integral_force_N: {metrics['contact_integral_force_N']:.6g}",
                f"  force_balance_error_pct: {metrics['force_balance_error_pct']:.6g}",
                f"  final_job_id: {station_result['job_id']}",
                "  quality_gates: PASS",
            ]
        )
    return "\n".join(lines)
