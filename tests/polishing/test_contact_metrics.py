import math

import pytest

from abaqus_mcp_server.polishing.result_reader import (
    contact_statistics,
    force_balance_error_pct,
    integrate_pressure,
    project_force,
)


def test_projection_sign_balance_and_area_integration():
    assert project_force((0.0, -30.0, 0.0), (0.0, -1.0, 0.0)) == 30.0
    assert integrate_pressure([2.0, 4.0], [3.0, 1.0]) == 10.0
    assert force_balance_error_pct(30.0, 29.0, 30.0) == pytest.approx(100 / 30)
    stats = contact_statistics([2.0, 4.0], [3.0, 1.0])
    assert stats["contact_area_mm2"] == 4.0
    assert stats["mean_cpress_MPa"] == 2.5
    assert stats["p95_cpress_MPa"] == 4.0


@pytest.mark.parametrize(
    "pressures,areas",
    [([], []), ([math.nan], [1.0]), ([1.0], [0.0])],
)
def test_invalid_pressure_integration_is_rejected(pressures, areas):
    with pytest.raises(ValueError):
        integrate_pressure(pressures, areas)
