import math

import pytest
from pydantic import ValidationError

from abaqus_mcp_server.polishing.schema import DualBeltPolishingConfig


def test_default_schema_is_strict_and_complete():
    config = DualBeltPolishingConfig(project_name="dual_belt")
    assert config.units.model_dump() == {
        "length": "mm",
        "force": "N",
        "time": "s",
        "stress": "MPa",
        "mass": "tonne",
    }
    assert config.stations.rough.target_force_N == 30.0
    assert config.stations.fine.target_force_N == 20.0


@pytest.mark.parametrize(
    "payload",
    [
        {"project_name": "../escape"},
        {"project_name": "ok", "unknown": 1},
        {"project_name": "ok", "workpiece": {"diameter_mm": math.nan}},
        {"project_name": "ok", "workpiece": {"diameter_mm": True}},
        {"project_name": "ok", "mesh": {"belt_contact_size_mm": 0.0}},
        {
            "project_name": "ok",
            "stations": {
                "rough": {
                    "target_force_N": 30.0,
                    "pretension_force_N": 90.0,
                    "friction_coefficient": 0.45,
                    "side": -1,
                    "big_pulley_diameter_mm": 100.0,
                    "small_pulley_diameter_mm": 1.0,
                    "center_distance_mm": 10.0,
                }
            },
        },
    ],
)
def test_rejects_unsafe_or_nonphysical_input(payload):
    with pytest.raises(ValidationError):
        DualBeltPolishingConfig.model_validate(payload)
