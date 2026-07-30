"""Secure preview/execute orchestration for the quality-simulation MCP tool."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from abaqus_mcp_server.config import AbaqusServerConfig
from abaqus_mcp_server.polishing_quality.manifests import sha256_file, sha256_value
from abaqus_mcp_server.polishing_quality.pipeline import run_quality_pipeline
from abaqus_mcp_server.polishing_quality.schema import load_quality_config
from abaqus_mcp_server.security import validate_path


def prepare_quality_simulation(
    *,
    config_path: str,
    output_dir: str | None,
    server_config: AbaqusServerConfig,
) -> dict[str, Any]:
    workspace = server_config.resolve_workspace()
    source = validate_path(config_path, workspace=workspace, must_exist=True)
    if not source.is_file():
        raise ValueError("config_path must be a file")
    config = load_quality_config(source)
    results_root = validate_path(
        output_dir or "results/rigid_polishing_quality",
        workspace=workspace,
    )
    resolved_paths: dict[str, Path] = {}
    initial = config.workpiece.initial_surface
    if initial.csv_path:
        resolved_paths["initial_surface"] = validate_path(
            initial.csv_path, workspace=workspace, must_exist=True
        )
    if config.traverse.custom_profile_csv:
        resolved_paths["custom_profile"] = validate_path(
            config.traverse.custom_profile_csv, workspace=workspace, must_exist=True
        )
    for name, station in (
        ("rough", config.rough_station),
        ("fine", config.fine_station),
    ):
        if station.measured_kernel_csv:
            resolved_paths[f"{name}_kernel"] = validate_path(
                station.measured_kernel_csv, workspace=workspace, must_exist=True
            )
    calibration_path = (
        config.removal_model.calibration_file
        or config.roughness_model.calibration_file
    )
    if (
        config.removal_model.calibration_file
        and config.roughness_model.calibration_file
        and config.removal_model.calibration_file
        != config.roughness_model.calibration_file
    ):
        raise ValueError("removal and roughness calibration files must be identical")
    if calibration_path:
        resolved_paths["calibration"] = validate_path(
            calibration_path, workspace=workspace, must_exist=True
        )
    approval_payload = {
        "config": config.model_dump(mode="json"),
        "referenced_files": {
            name: {
                "relative_path": path.relative_to(workspace).as_posix(),
                "sha256": sha256_file(path),
            }
            for name, path in sorted(resolved_paths.items())
        },
        "results_root": results_root.relative_to(workspace).as_posix(),
    }
    return {
        "config": config,
        "source": source,
        "results_root": results_root,
        "resolved_paths": resolved_paths,
        "approval_payload": approval_payload,
        "approval_sha256": sha256_value(approval_payload),
    }


def simulation_preview_text(prepared: dict[str, Any]) -> str:
    config = prepared["config"]
    return "\n".join(
        [
            "=== Rigid Polishing Quality Simulation Preview ===",
            f"config: {prepared['source']}",
            f"results_root: {prepared['results_root']}",
            f"approval_sha256: {prepared['approval_sha256']}",
            f"workpiece: D{config.workpiece.diameter_mm:g} x L{config.workpiece.length_mm:g} mm",
            f"polishing_zone_mm: {config.polishing_zone.length_mm:g}",
            f"rough_force_N: {config.rough_station.normal_force_N:g}",
            f"fine_force_N: {config.fine_station.normal_force_N:g}",
            f"removal_status: {'CALIBRATED' if config.removal_calibrated else 'UNVERIFIED_DEFAULT'}",
            f"roughness_status: {'CALIBRATED' if config.roughness_calibrated else 'UNVERIFIED'}",
            "No Abaqus solve is launched by this tool.",
            "Re-run with confirmed=true and approved_config_sha256 equal to the value above.",
        ]
    )


async def execute_quality_simulation(
    prepared: dict[str, Any], *, approved_config_sha256: str
) -> dict[str, Any]:
    if approved_config_sha256 != prepared["approval_sha256"]:
        raise ValueError("approved_config_sha256 does not match the current input bundle")
    return await asyncio.to_thread(
        run_quality_pipeline,
        prepared["config"],
        results_root=prepared["results_root"],
        resolved_paths=prepared["resolved_paths"],
    )
