from __future__ import annotations

import pytest

from abaqus_mcp_server.polishing_quality.schema import RigidPolishingQualityConfig


@pytest.fixture
def quality_config() -> RigidPolishingQualityConfig:
    return RigidPolishingQualityConfig.model_validate(
        {
            "project_name": "test_quality",
            "workpiece": {
                "diameter_mm": 26.0,
                "length_mm": 20.0,
                "initial_surface": {
                    "type": "synthetic_error",
                    "initial_Ra_um": 1.2,
                    "ovality_um": 8.0,
                    "axis_bow_um": 3.0,
                },
            },
            "polishing_zone": {"start_mm": 0.0, "length_mm": 10.0},
            "surface_grid": {"axial_step_mm": 2.0, "angular_step_deg": 30.0},
            "workpiece_motion": {"rpm": 60.0, "direction": "clockwise"},
            "traverse": {
                "speed_mms": 10.0,
                "stroke_mm": 10.0,
                "profile": "triangle_wave",
                "cycles": 1,
                "acceleration_time_s": 0.1,
            },
            "rough_station": {
                "enabled": True,
                "normal_force_N": 30.0,
                "belt_rpm": 300.0,
                "grit": "P240",
                "tool": {"effective_length_mm": 4.0},
                "circumferential_contact_width_mm": 8.0,
            },
            "fine_station": {
                "enabled": True,
                "normal_force_N": 20.0,
                "belt_rpm": 400.0,
                "grit": "P600",
                "tool": {"effective_length_mm": 4.0},
                "circumferential_contact_width_mm": 8.0,
            },
            "removal_model": {
                "time_step_s": 0.2,
                "max_step_removal_um": 0.2,
            },
            "quality_targets": {
                "max_roundness_um": 20.0,
                "max_straightness_um": 20.0,
                "max_Ra_um": 1.0,
                "minimum_efficiency_mm3_per_min": 0.000001,
            },
        }
    )
