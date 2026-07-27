import math

import pytest

from abaqus_mcp_server.polishing.geometry import (
    closest_segment,
    mirror_y,
    open_belt_geometry,
    rotate_point,
    sample_closed_path,
    unit_normal,
    unit_tangent,
)


def test_v9_open_belt_reference_geometry():
    geometry = open_belt_geometry((0.0, 0.0), (0.0, 207.0), 31.5, 12.0)
    assert geometry.tangent_length == pytest.approx(206.07947496)
    assert geometry.total_length == pytest.approx(552.49759904)
    assert math.degrees(geometry.big_wrap_rad) == pytest.approx(190.810887)
    assert math.degrees(geometry.small_wrap_rad) == pytest.approx(169.189113)
    tangent = unit_tangent(geometry.upper.big, geometry.upper.small)
    radius = (
        geometry.upper.big[0] - geometry.big_center[0],
        geometry.upper.big[1] - geometry.big_center[1],
    )
    assert tangent[0] * radius[0] + tangent[1] * radius[1] == pytest.approx(0.0)


def test_path_closes_and_transforms_are_deterministic():
    geometry = open_belt_geometry((0.0, 0.0), (0.0, 207.0), 31.5, 12.0)
    path = sample_closed_path(geometry)
    assert path[0] == path[-1]
    assert mirror_y((3.0, 4.0)) == (-3.0, 4.0)
    assert rotate_point((1.0, 0.0), (0.0, 0.0), math.pi / 2) == pytest.approx((0.0, 1.0))
    assert unit_normal((1.0, 0.0)) == (0.0, 1.0)
    assert closest_segment((0.5, 0.2), [(0.0, 0.0), (1.0, 0.0)])[0] == 0


def test_sampled_path_has_consistent_clockwise_winding():
    geometry = open_belt_geometry((0.0, -103.5), (0.0, 103.5), 31.5, 12.0)
    points = sample_closed_path(geometry, arc_divisions=24)
    signed_area = sum(
        a[0] * b[1] - b[0] * a[1]
        for a, b in zip(points, points[1:])
    ) / 2.0
    assert signed_area < 0.0
