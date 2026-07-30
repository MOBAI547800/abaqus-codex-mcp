"""MCP tool for the fixed dual-belt model builder."""

from __future__ import annotations

from abaqus_mcp_server.app import mcp
from abaqus_mcp_server.config import AbaqusServerConfig
from abaqus_mcp_server.polishing.builder import (
    BuilderError,
    build_preview_text,
    execute_build,
    prepare_build,
)
from abaqus_mcp_server.tool_annotations import EXECUTION


@mcp.tool(
    name="build_dual_belt_polishing_model",
    description=(
        "Legacy flexible-shell compatibility tool. Preview or build a parameterized "
        "true-cylinder, mirrored dual-belt "
        "Abaqus model through a fixed JSON worker. Execution requires confirmed=true "
        "and the SHA-256 returned by preview. New quality simulations should use "
        "simulate_polishing_quality with belt_model=rigid_equivalent."
    ),
    annotations=EXECUTION,
)
async def build_dual_belt_polishing_model(
    config_path: str,
    output_dir: str | None = None,
    create_cae: bool = True,
    write_input: bool = True,
    confirmed: bool = False,
    approved_config_sha256: str | None = None,
) -> str:
    cfg = AbaqusServerConfig()
    try:
        prepared = prepare_build(
            config_path=config_path,
            output_dir=output_dir,
            server_config=cfg,
            create_cae=create_cae,
            write_input=write_input,
        )
        if not confirmed:
            return build_preview_text(prepared)
        if not approved_config_sha256:
            return "Error: approved_config_sha256 is required when confirmed=true"
        result = await execute_build(
            prepared,
            approved_config_sha256=approved_config_sha256,
            server_config=cfg,
        )
    except (BuilderError, OSError, ValueError) as exc:
        return f"Error building dual-belt polishing model: {str(exc)[:2000]}"
    return "\n".join(
        [
            "=== Dual-Belt Polishing Model Built ===",
            f"project_dir: {result['project_dir']}",
            f"config_sha256: {result['config_sha256']}",
            f"model_hash: {result['model_hash']}",
            f"CAE: {result.get('cae_path', 'disabled')}",
            f"INP: {result.get('inp_path', 'disabled')}",
            f"geometry_gate: {result['geometry_gate']}",
            "No force-calibration success is claimed until real final jobs pass G0-G7.",
        ]
    )
