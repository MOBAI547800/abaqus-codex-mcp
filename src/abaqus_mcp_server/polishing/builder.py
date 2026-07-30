"""Safe orchestration for the fixed dual-belt Abaqus builder worker."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from abaqus_mcp_server.abaqus_cli import AbaqusCLI, AbaqusCLIError
from abaqus_mcp_server.atomic_io import atomic_write_json
from abaqus_mcp_server.config import AbaqusServerConfig
from abaqus_mcp_server.polishing.geometry import open_belt_geometry
from abaqus_mcp_server.polishing.manifests import sha256_value
from abaqus_mcp_server.polishing.schema import DualBeltPolishingConfig, load_config
from abaqus_mcp_server.security import validate_path
from abaqus_mcp_server.temp_artifacts import TempArtifactSession


class BuilderError(RuntimeError):
    pass


def prepare_build(
    *,
    config_path: str,
    output_dir: str | None,
    server_config: AbaqusServerConfig,
    create_cae: bool,
    write_input: bool,
) -> dict[str, Any]:
    workspace = server_config.resolve_workspace()
    resolved_config = validate_path(config_path, workspace=workspace, must_exist=True)
    if resolved_config.suffix.lower() != ".json":
        raise BuilderError("config_path must have a .json extension")
    config = load_config(resolved_config)
    normalized = config.normalized_dict()
    normalized["outputs"]["create_cae"] = bool(create_cae)
    normalized["outputs"]["write_input"] = bool(write_input)
    config_sha = sha256_value(normalized)
    destination = (
        validate_path(output_dir, workspace=workspace)
        if output_dir
        else validate_path(
            f"projects/{config.project_name}", workspace=workspace
        )
    )
    stations: dict[str, Any] = {}
    for name, station in (
        ("rough", config.stations.rough),
        ("fine", config.stations.fine),
    ):
        geometry = open_belt_geometry(
            (0.0, 0.0),
            (0.0, station.center_distance_mm),
            station.big_pulley_diameter_mm / 2.0,
            station.small_pulley_diameter_mm / 2.0,
        )
        stations[name] = {
            "enabled": station.enabled,
            "side": station.side,
            "target_force_N": station.target_force_N,
            "pretension_force_N": station.pretension_force_N,
            "belt_length_mm": geometry.total_length,
            "big_wrap_deg": geometry.big_wrap_rad * 180.0 / 3.141592653589793,
            "small_wrap_deg": geometry.small_wrap_rad * 180.0 / 3.141592653589793,
        }
    return {
        "config": config,
        "normalized_config": normalized,
        "config_sha256": config_sha,
        "config_path": resolved_config,
        "output_dir": destination,
        "stations": stations,
        "estimated_jobs": 0,
        "uncalibrated_parameters": list(config.uncalibrated_parameters),
    }


async def execute_build(
    prepared: dict[str, Any],
    *,
    approved_config_sha256: str,
    server_config: AbaqusServerConfig,
) -> dict[str, Any]:
    expected = prepared["config_sha256"]
    if approved_config_sha256 != expected:
        raise BuilderError(
            "approved_config_sha256 does not match the current normalized configuration"
        )
    destination: Path = prepared["output_dir"]
    if destination.exists():
        raise BuilderError(f"output directory already exists: {destination.name}")
    workspace = server_config.resolve_workspace()
    worker = Path(__file__).with_name("workers") / "build_dual_belt_model.py"
    if not worker.is_file():
        raise BuilderError("fixed builder worker is missing")

    with TempArtifactSession(
        workspace,
        prefix="polishing_build_",
        keep=server_config.keep_temp_artifacts,
    ) as session:
        staging = session.directory / "project"
        staging.mkdir()
        payload_path = session.directory / "payload.json"
        result_path = session.directory / "result.json"
        payload = {
            "schema_version": "1.0",
            "config_sha256": expected,
            "config": prepared["normalized_config"],
            "staging_dir": str(staging),
        }
        atomic_write_json(payload_path, payload, overwrite=False)
        cli = AbaqusCLI(server_config)
        try:
            runner = (
                cli.run_cae_script
                if prepared["normalized_config"]["outputs"]["create_cae"]
                else cli.run_python_script
            )
            process = await runner(
                worker,
                args=[str(payload_path), str(result_path)],
                cwd=session.directory,
                timeout=max(
                    server_config.script_timeout,
                    min(prepared["config"].solver.timeout_sec, 1800),
                ),
            )
        except AbaqusCLIError as exc:
            raise BuilderError(f"Abaqus builder worker failed to start: {exc}") from exc
        if process.returncode != 0:
            raise BuilderError(
                "Abaqus builder worker failed: "
                + (process.stderr or process.stdout)[-2000:]
            )
        if not result_path.is_file():
            raise BuilderError("builder worker did not create a JSON result")
        result = json.loads(result_path.read_text(encoding="utf-8"))
        if not isinstance(result, dict) or result.get("status") != "built":
            raise BuilderError(f"builder worker reported failure: {result}")
        required = [
            "config/normalized_config.json",
            "manifests/model_manifest.json",
            "reports/geometry_validation.json",
            "reports/build_report.md",
        ]
        if prepared["normalized_config"]["outputs"]["write_input"]:
            required.append(
                f"model/{prepared['config'].project_name}.inp"
            )
        if prepared["normalized_config"]["outputs"]["create_cae"]:
            required.append(
                f"model/{prepared['config'].project_name}.cae"
            )
        for relative in required:
            path = staging / relative
            if not path.is_file() or path.stat().st_size == 0:
                raise BuilderError(f"builder artifact is missing or empty: {relative}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        os.replace(staging, destination)
        result["project_dir"] = str(destination)
        result["cae_path"] = (
            str(destination / "model" / f"{prepared['config'].project_name}.cae")
            if prepared["normalized_config"]["outputs"]["create_cae"]
            else None
        )
        result["inp_path"] = (
            str(destination / "model" / f"{prepared['config'].project_name}.inp")
            if prepared["normalized_config"]["outputs"]["write_input"]
            else None
        )
        return result


def build_preview_text(prepared: dict[str, Any]) -> str:
    config: DualBeltPolishingConfig = prepared["config"]
    lines = [
        "=== Dual-Belt Polishing Model Build Preview ===",
        f"project_name: {config.project_name}",
        f"config_sha256: {prepared['config_sha256']}",
        f"output_dir: {prepared['output_dir']}",
        (
            "workpiece: true cylinder, "
            f"D={config.workpiece.diameter_mm:g} mm, "
            f"L={config.workpiece.length_mm:g} mm, C3D8R"
        ),
        "stations:",
    ]
    for name, summary in prepared["stations"].items():
        lines.append(
            f"  {name}: enabled={summary['enabled']}, side={summary['side']}, "
            f"belt_length={summary['belt_length_mm']:.6f} mm, "
            f"target={summary['target_force_N']:g} N"
        )
    lines.extend(
        [
            "parts: workpiece + two closed S4R belts + four discrete-rigid pulleys",
            "loading: belt pretension + compliant frame/actuator loading",
            "steps: Initial -> BeltPretension -> ContactApproach -> "
            "ContactEquilibrium -> CalibrationHold",
            "uncalibrated_parameters:",
            *[
                f"  - {name}"
                for name in prepared["uncalibrated_parameters"]
            ],
            "Abaqus will not run until confirmed=true and the same SHA is supplied.",
            (
                "Confirm with approved_config_sha256="
                f"{prepared['config_sha256']}"
            ),
        ]
    )
    return "\n".join(lines)
