"""Aggregate the four requested polishing-quality indicators."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from abaqus_mcp_server.polishing_quality.efficiency import evaluate_efficiency
from abaqus_mcp_server.polishing_quality.roundness import (
    RoundnessSection,
    evaluate_roundness,
)
from abaqus_mcp_server.polishing_quality.schema import RigidPolishingQualityConfig
from abaqus_mcp_server.polishing_quality.straightness import (
    StraightnessGeneratrix,
    evaluate_straightness,
)
from abaqus_mcp_server.polishing_quality.surface_grid import SurfaceGrid


def percentile(values: list[float], quantile: float) -> float:
    if not values:
        raise ValueError("percentile requires at least one value")
    ordered = sorted(values)
    position = (len(ordered) - 1) * quantile
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    weight = position - lower
    return ordered[lower] * (1.0 - weight) + ordered[upper] * weight


def evaluate_quality(
    grid: SurfaceGrid,
    *,
    config: RigidPolishingQualityConfig,
    process_time_s: float,
    removal_status: str,
    roughness_status: str,
) -> tuple[dict[str, Any], list[RoundnessSection], list[StraightnessGeneratrix]]:
    roundness = evaluate_roundness(grid)
    straightness = evaluate_straightness(grid)
    efficiency = evaluate_efficiency(
        grid, process_time_s=process_time_s, removal_status=removal_status
    )

    roundness_values = [value.approximate_minimum_zone_um for value in roundness]
    straightness_values = [value.straightness_um for value in straightness]
    roughness_values = grid.Ra_um
    worst_roundness = max(roundness, key=lambda value: value.approximate_minimum_zone_um)
    worst_straightness = max(straightness, key=lambda value: value.straightness_um)

    metrics: dict[str, Any] = {
        "roundness": {
            "status": "VERIFIED_MODEL_OUTPUT",
            "max_roundness_um": max(roundness_values),
            "mean_roundness_um": sum(roundness_values) / len(roundness_values),
            "p95_roundness_um": percentile(roundness_values, 0.95),
            "worst_section_x_mm": worst_roundness.x_mm,
        },
        "straightness": {
            "status": "VERIFIED_MODEL_OUTPUT",
            "max_straightness_um": max(straightness_values),
            "mean_straightness_um": sum(straightness_values) / len(straightness_values),
            "p95_straightness_um": percentile(straightness_values, 0.95),
            "worst_theta_deg": worst_straightness.theta_deg,
        },
        "roughness": {
            "status": roughness_status,
            "mean_Ra_um": sum(roughness_values) / len(roughness_values),
            "max_Ra_um": max(roughness_values),
            "p95_Ra_um": percentile(roughness_values, 0.95),
            "qualified_area_ratio": efficiency.qualified_area_ratio,
        },
        "efficiency": asdict(efficiency),
    }
    metrics["quality_decision"] = quality_decision(metrics, config)
    return metrics, roundness, straightness


def quality_decision(
    metrics: dict[str, Any], config: RigidPolishingQualityConfig
) -> dict[str, Any]:
    targets = config.quality_targets
    checks: dict[str, str] = {}
    if targets.max_roundness_um is not None:
        checks["roundness"] = (
            "PASS"
            if metrics["roundness"]["max_roundness_um"] <= targets.max_roundness_um
            else "FAIL"
        )
    if targets.max_straightness_um is not None:
        checks["straightness"] = (
            "PASS"
            if metrics["straightness"]["max_straightness_um"]
            <= targets.max_straightness_um
            else "FAIL"
        )
    if targets.max_Ra_um is not None:
        checks["roughness"] = (
            "UNVERIFIED"
            if metrics["roughness"]["status"] != "CALIBRATED"
            else (
                "PASS"
                if metrics["roughness"]["max_Ra_um"] <= targets.max_Ra_um
                else "FAIL"
            )
        )
    if targets.minimum_efficiency_mm3_per_min is not None:
        checks["efficiency"] = (
            "UNVERIFIED"
            if metrics["efficiency"]["status"] != "CALIBRATED"
            else (
                "PASS"
                if metrics["efficiency"]["material_removal_efficiency_mm3_per_min"]
                >= targets.minimum_efficiency_mm3_per_min
                else "FAIL"
            )
        )
    if not checks:
        overall = "UNVERIFIED"
    elif "FAIL" in checks.values():
        overall = "FAIL"
    elif "UNVERIFIED" in checks.values():
        overall = "UNVERIFIED"
    else:
        overall = "PASS"
    return {"overall": overall, "checks": checks}
