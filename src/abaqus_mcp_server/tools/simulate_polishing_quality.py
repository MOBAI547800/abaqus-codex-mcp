"""MCP tool for rigid-equivalent polishing-quality simulation."""

from __future__ import annotations

from abaqus_mcp_server.app import mcp
from abaqus_mcp_server.config import AbaqusServerConfig
from abaqus_mcp_server.polishing_quality.service import (
    execute_quality_simulation,
    prepare_quality_simulation,
    simulation_preview_text,
)
from abaqus_mcp_server.tool_annotations import EXECUTION


@mcp.tool(
    name="simulate_polishing_quality",
    description=(
        "Preview or execute the rigid-equivalent rough/fine polishing pipeline. "
        "Outputs roundness, straightness, Ra with calibration status, and efficiency. "
        "Requires confirmed=true and the preview SHA-256; it does not launch Abaqus."
    ),
    annotations=EXECUTION,
)
async def simulate_polishing_quality(
    config_path: str,
    output_dir: str | None = None,
    confirmed: bool = False,
    approved_config_sha256: str | None = None,
) -> str:
    cfg = AbaqusServerConfig()
    try:
        prepared = prepare_quality_simulation(
            config_path=config_path,
            output_dir=output_dir,
            server_config=cfg,
        )
        if not confirmed:
            return simulation_preview_text(prepared)
        if not approved_config_sha256:
            return "Error: approved_config_sha256 is required when confirmed=true"
        result = await execute_quality_simulation(
            prepared, approved_config_sha256=approved_config_sha256
        )
    except (OSError, RuntimeError, ValueError) as exc:
        return f"Error simulating polishing quality: {str(exc)[:2000]}"
    metrics = result["metrics"]
    return "\n".join(
        [
            "=== Rigid Polishing Quality Simulation Completed ===",
            f"run_id: {result['run_id']}",
            f"results_dir: {result['results_dir']}",
            f"max_roundness_um: {metrics['roundness']['max_roundness_um']:.6g}",
            f"max_straightness_um: {metrics['straightness']['max_straightness_um']:.6g}",
            f"mean_Ra_um: {metrics['roughness']['mean_Ra_um']:.6g}",
            f"roughness_status: {metrics['roughness']['status']}",
            "material_removal_efficiency_mm3_per_min: "
            f"{metrics['efficiency']['material_removal_efficiency_mm3_per_min']:.6g}",
            f"efficiency_status: {metrics['efficiency']['status']}",
            f"quality_decision: {metrics['quality_decision']['overall']}",
            f"manifest_sha256: {result['manifest_sha256']}",
        ]
    )
