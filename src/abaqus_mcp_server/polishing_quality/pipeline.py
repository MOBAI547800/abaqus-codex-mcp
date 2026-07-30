"""Rigid-equivalent two-station polishing-quality pipeline."""

from __future__ import annotations

import os
import shutil
import uuid
from pathlib import Path
from typing import Any

from abaqus_mcp_server.atomic_io import atomic_write_json
from abaqus_mcp_server.polishing_quality.calibration import fit_calibration
from abaqus_mcp_server.polishing_quality.contact_kernel import pressure_kernel
from abaqus_mcp_server.polishing_quality.evaluator import evaluate_quality
from abaqus_mcp_server.polishing_quality.geometry_update import (
    volume_conservation_error_pct,
)
from abaqus_mcp_server.polishing_quality.kinematics import (
    cycle_time_s,
    iter_kinematic_samples,
)
from abaqus_mcp_server.polishing_quality.manifests import (
    file_inventory,
    sha256_value,
)
from abaqus_mcp_server.polishing_quality.removal_model import (
    apply_removal,
    removal_increment,
)
from abaqus_mcp_server.polishing_quality.reports import write_results
from abaqus_mcp_server.polishing_quality.rigid_tool import (
    build_rigid_tool,
    relative_sliding_speed_mm_s,
)
from abaqus_mcp_server.polishing_quality.roughness_model import evolve_roughness
from abaqus_mcp_server.polishing_quality.schema import RigidPolishingQualityConfig
from abaqus_mcp_server.polishing_quality.surface_grid import build_surface_grid


class QualitySimulationError(RuntimeError):
    pass


def run_quality_pipeline(
    config: RigidPolishingQualityConfig,
    *,
    results_root: Path,
    resolved_paths: dict[str, Path] | None = None,
) -> dict[str, Any]:
    paths = resolved_paths or {}
    if config.belt_model != "rigid_equivalent":
        raise QualitySimulationError(
            "simulate_polishing_quality only accepts belt_model=rigid_equivalent"
        )
    run_id = uuid.uuid4().hex
    results_root.mkdir(parents=True, exist_ok=True)
    final_dir = results_root / run_id
    staging = results_root / f".{run_id}.staging"
    if final_dir.exists() or staging.exists():
        raise FileExistsError("run directory already exists")
    staging.mkdir()
    try:
        effective_config, calibration_summary = _apply_calibration(config, paths)
        grid = build_surface_grid(
            effective_config, measured_csv=paths.get("initial_surface")
        )
        stage_dose = [0.0] * grid.size
        stage_pressure = [0.0] * grid.size
        elapsed_by_stage = {"rough": 0.0, "fine": 0.0}
        removal_status = (
            "CALIBRATED" if effective_config.removal_calibrated else "UNVERIFIED_DEFAULT"
        )
        roughness_status = (
            "CALIBRATED" if effective_config.roughness_calibrated else "UNVERIFIED"
        )

        current_stage: str | None = None
        for sample in iter_kinematic_samples(
            effective_config, custom_profile_csv=paths.get("custom_profile")
        ):
            if current_stage is not None and sample.station != current_stage:
                _finish_roughness_stage(
                    grid,
                    effective_config,
                    current_stage,
                    stage_dose,
                    stage_pressure,
                    roughness_status,
                )
                stage_dose = [0.0] * grid.size
                stage_pressure = [0.0] * grid.size
            current_stage = sample.station
            station = (
                effective_config.rough_station
                if sample.station == "rough"
                else effective_config.fine_station
            )
            tool = build_rigid_tool(sample.station, station)
            relative_speed = relative_sliding_speed_mm_s(
                tool,
                workpiece_radius_mm=effective_config.workpiece.diameter_mm / 2.0,
                workpiece_rpm=effective_config.workpiece_motion.rpm,
                workpiece_direction=effective_config.workpiece_motion.direction,
            )
            kernel = pressure_kernel(
                grid,
                center_x_mm=sample.center_x_mm,
                center_theta_deg=sample.center_theta_deg,
                station=station,
                measured_kernel_csv=paths.get(f"{sample.station}_kernel"),
            )
            elapsed = elapsed_by_stage[sample.station]
            for index, pressure in kernel:
                removal = removal_increment(
                    pressure_MPa=pressure,
                    relative_speed_mm_s=relative_speed,
                    delta_t_s=sample.delta_t_s,
                    elapsed_stage_s=elapsed,
                    model=effective_config.removal_model,
                    station=station,
                )
                updated = apply_removal(grid.radius_mm[index], removal.delta_h_mm)
                grid.radius_mm[index] = updated
                grid.removed_depth_mm[index] = (
                    grid.initial_radius_mm[index] - updated
                )
                local_dose = pressure * relative_speed * sample.delta_t_s
                grid.dose[index] += local_dose
                stage_dose[index] += local_dose
                grid.pressure_time_integral[index] += pressure * sample.delta_t_s
                stage_pressure[index] += pressure * sample.delta_t_s
                grid.sliding_distance_mm[index] += relative_speed * sample.delta_t_s
                grid.dwell_time_s[index] += sample.delta_t_s
            elapsed_by_stage[sample.station] += sample.delta_t_s

        if current_stage is not None:
            _finish_roughness_stage(
                grid,
                effective_config,
                current_stage,
                stage_dose,
                stage_pressure,
                roughness_status,
            )

        target_ra = effective_config.quality_targets.max_Ra_um
        for index in range(grid.size):
            touched = grid.dwell_time_s[index] > 0
            grid.qualified[index] = touched and (
                target_ra is None or grid.Ra_um[index] <= target_ra
            )
        process_time = cycle_time_s(effective_config)
        metrics, roundness, straightness = evaluate_quality(
            grid,
            config=effective_config,
            process_time_s=process_time,
            removal_status=removal_status,
            roughness_status=roughness_status,
        )
        metrics["volume_conservation_error_pct"] = volume_conservation_error_pct(grid)
        calibration_status = {
            "removal_result_status": removal_status,
            "roughness_status": roughness_status,
            "calibration_source": calibration_summary,
        }
        write_results(
            staging,
            normalized_config=effective_config.model_dump(mode="json"),
            grid=grid,
            metrics=metrics,
            roundness=roundness,
            straightness=straightness,
            calibration_status=calibration_status,
        )
        manifest = {
            "schema_version": "1.0",
            "run_id": run_id,
            "pipeline": "RigidEquivalentPolishingQualityPipeline",
            "config_sha256": sha256_value(effective_config.model_dump(mode="json")),
            "status": "COMPLETED",
            "files": file_inventory(staging, exclude={"run_manifest.json"}),
            "quality_decision": metrics["quality_decision"],
            "calibration_status": calibration_status,
        }
        manifest["manifest_sha256"] = sha256_value(manifest)
        atomic_write_json(staging / "run_manifest.json", manifest)
        os.replace(staging, final_dir)
        return {
            "run_id": run_id,
            "results_dir": str(final_dir),
            "metrics": metrics,
            "calibration_status": calibration_status,
            "manifest_sha256": manifest["manifest_sha256"],
        }
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def _apply_calibration(
    config: RigidPolishingQualityConfig, paths: dict[str, Path]
) -> tuple[RigidPolishingQualityConfig, dict[str, Any]]:
    calibration_path = paths.get("calibration")
    if calibration_path is None:
        return config, {"status": "NOT_PROVIDED"}
    fits = fit_calibration(calibration_path)
    updates: dict[str, Any] = {}
    for name, field in (("rough", "rough_station"), ("fine", "fine_station")):
        fit = fits.get(name)
        if fit is None:
            continue
        station = getattr(config, field)
        updates[field] = station.model_copy(
            update={"removal_K": fit.removal_K, "roughness_C": fit.roughness_C}
        )
    return config.model_copy(update=updates), {
        "status": "CALIBRATED",
        "path": calibration_path.name,
        "fits": {
            name: {
                "removal_K": fit.removal_K,
                "roughness_C": fit.roughness_C,
                "sample_count": fit.sample_count,
            }
            for name, fit in fits.items()
        },
    }


def _finish_roughness_stage(
    grid: Any,
    config: RigidPolishingQualityConfig,
    station_name: str,
    stage_dose: list[float],
    stage_pressure: list[float],
    roughness_status: str,
) -> None:
    station = (
        config.rough_station if station_name == "rough" else config.fine_station
    )
    positive = [value for value in stage_pressure if value > 0]
    mean_pressure = sum(positive) / len(positive) if positive else 0.0
    for index, dose in enumerate(stage_dose):
        if dose <= 0:
            continue
        nonuniformity = (
            abs(stage_pressure[index] - mean_pressure) / mean_pressure
            if mean_pressure
            else 0.0
        )
        value, _ = evolve_roughness(
            initial_Ra_um=grid.Ra_um[index],
            polishing_dose=dose,
            pressure_nonuniformity=nonuniformity,
            model=config.roughness_model,
            station=station,
        )
        grid.Ra_um[index] = value
        if station_name == "rough":
            grid.rough_passes[index] = config.traverse.cycles
        else:
            grid.fine_passes[index] = config.traverse.cycles
