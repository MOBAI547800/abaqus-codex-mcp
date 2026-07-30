from __future__ import annotations

import csv

import pytest
from pydantic import ValidationError

from abaqus_mcp_server.polishing_quality.schema import RigidPolishingQualityConfig
from abaqus_mcp_server.polishing_quality.surface_grid import build_surface_grid


def test_periodic_grid_has_no_duplicate_360_cell(quality_config):
    grid = build_surface_grid(quality_config)
    assert grid.theta_deg[0] == 0.0
    assert grid.theta_deg[-1] == 330.0
    assert grid.index(0, grid.nt) == grid.index(0, 0)
    assert grid.size == grid.nx * grid.nt


@pytest.mark.parametrize(
    "patch",
    [
        {"workpiece_motion": {"rpm": 0}},
        {"surface_grid": {"axial_step_mm": 1, "angular_step_deg": 7}},
        {"polishing_zone": {"start_mm": 15, "length_mm": 10}},
        {"traverse": {"speed_mms": 2, "stroke_mm": 80, "cycles": 1, "acceleration_time_s": 1}},
    ],
)
def test_rejects_missing_or_nonphysical_inputs(patch, quality_config):
    payload = quality_config.model_dump()
    payload.update(patch)
    with pytest.raises(ValidationError):
        RigidPolishingQualityConfig.model_validate(payload)


def test_boolean_is_rejected_for_numeric_fields(quality_config):
    payload = quality_config.model_dump()
    payload["workpiece_motion"]["rpm"] = True
    with pytest.raises(ValidationError, match="boolean is not a valid numeric"):
        RigidPolishingQualityConfig.model_validate(payload)


def test_measured_surface_requires_complete_grid(tmp_path, quality_config):
    payload = quality_config.model_dump()
    payload["workpiece"]["initial_surface"] = {
        "type": "measured_surface_csv",
        "csv_path": "surface.csv",
        "initial_Ra_um": 1.0,
    }
    config = RigidPolishingQualityConfig.model_validate(payload)
    path = tmp_path / "surface.csv"
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=["x_mm", "theta_deg", "radius_mm", "Ra_um"]
        )
        writer.writeheader()
        writer.writerow({"x_mm": 0, "theta_deg": 0, "radius_mm": 13, "Ra_um": 1})
    with pytest.raises(ValueError, match="incomplete"):
        build_surface_grid(config, measured_csv=path)
