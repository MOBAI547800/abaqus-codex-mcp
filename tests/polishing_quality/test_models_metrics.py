from __future__ import annotations

import math

from abaqus_mcp_server.polishing_quality.efficiency import evaluate_efficiency
from abaqus_mcp_server.polishing_quality.geometry_update import (
    removed_volume_mm3,
    volume_conservation_error_pct,
)
from abaqus_mcp_server.polishing_quality.removal_model import (
    apply_removal,
    removal_increment,
)
from abaqus_mcp_server.polishing_quality.roundness import evaluate_roundness
from abaqus_mcp_server.polishing_quality.roughness_model import evolve_roughness
from abaqus_mcp_server.polishing_quality.straightness import evaluate_straightness
from abaqus_mcp_server.polishing_quality.surface_grid import build_surface_grid


def test_removal_is_monotonic_and_unverified_without_calibration(quality_config):
    result = removal_increment(
        pressure_MPa=0.2,
        relative_speed_mm_s=1000,
        delta_t_s=0.1,
        elapsed_stage_s=0,
        model=quality_config.removal_model,
        station=quality_config.rough_station,
    )
    assert result.status == "UNVERIFIED_DEFAULT"
    assert 0 < result.delta_h_mm <= quality_config.removal_model.max_step_removal_um / 1000
    assert apply_removal(13, result.delta_h_mm) < 13


def test_roughness_improves_but_remains_unverified(quality_config):
    value, status = evolve_roughness(
        initial_Ra_um=1.2,
        polishing_dose=1000,
        pressure_nonuniformity=0,
        model=quality_config.roughness_model,
        station=quality_config.fine_station,
    )
    assert quality_config.fine_station.Ra_floor_um <= value < 1.2
    assert status == "UNVERIFIED"


def test_known_ovality_and_bow_metrics(quality_config):
    grid = build_surface_grid(quality_config)
    roundness = evaluate_roundness(grid)
    straightness = evaluate_straightness(grid)
    assert 7.0 <= max(value.lsc_roundness_um for value in roundness) <= 9.5
    assert max(value.straightness_um for value in straightness) > 2.0


def test_eccentricity_is_removed_by_circle_fit(quality_config):
    payload = quality_config.model_dump()
    payload["workpiece"]["initial_surface"].update(
        {"ovality_um": 0, "axis_bow_um": 0, "eccentricity_um": 10}
    )
    config = type(quality_config).model_validate(payload)
    values = evaluate_roundness(build_surface_grid(config))
    assert max(value.lsc_roundness_um for value in values) < 0.1


def test_efficiency_units_and_volume_conservation(quality_config):
    grid = build_surface_grid(quality_config)
    for index in range(grid.size):
        grid.radius_mm[index] -= 0.001
        grid.removed_depth_mm[index] = 0.001
        grid.qualified[index] = index % 2 == 0
    metrics = evaluate_efficiency(
        grid, process_time_s=60, removal_status="CALIBRATED"
    )
    assert math.isclose(
        metrics.material_removal_efficiency_mm3_per_min,
        removed_volume_mm3(grid),
    )
    assert 0.4 < metrics.qualified_area_ratio < 0.6
    assert volume_conservation_error_pct(grid) < 0.01
