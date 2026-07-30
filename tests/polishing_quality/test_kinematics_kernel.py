from __future__ import annotations

import math

from abaqus_mcp_server.polishing_quality.contact_kernel import (
    integrated_force_N,
    pressure_kernel,
)
from abaqus_mcp_server.polishing_quality.kinematics import (
    cycle_time_s,
    iter_kinematic_samples,
    traverse_position,
)
from abaqus_mcp_server.polishing_quality.rigid_tool import (
    build_rigid_tool,
    relative_sliding_speed_mm_s,
)
from abaqus_mcp_server.polishing_quality.surface_grid import build_surface_grid


def test_triangle_wave_and_two_stage_schedule(quality_config):
    duration = cycle_time_s(quality_config) / 2
    assert traverse_position(quality_config, 0, duration) == 0
    midpoint = traverse_position(quality_config, duration / 2, duration)
    assert midpoint == quality_config.traverse.stroke_mm
    samples = list(iter_kinematic_samples(quality_config))
    assert {sample.station for sample in samples} == {"rough", "fine"}
    assert all(sample.delta_t_s > 0 for sample in samples)


def test_pressure_kernel_normalizes_to_force(quality_config):
    grid = build_surface_grid(quality_config)
    station = quality_config.rough_station
    kernel = pressure_kernel(
        grid,
        center_x_mm=5.0,
        center_theta_deg=0.0,
        station=station,
    )
    assert math.isclose(
        integrated_force_N(grid, kernel), station.normal_force_N, rel_tol=1e-12
    )
    assert all(pressure >= 0 for _, pressure in kernel)


def test_rigid_tool_speed_and_relative_speed(quality_config):
    tool = build_rigid_tool("rough", quality_config.rough_station)
    assert tool.mirrored_side == -1
    assert tool.belt_speed_mm_s > 0
    relative = relative_sliding_speed_mm_s(
        tool,
        workpiece_radius_mm=13,
        workpiece_rpm=quality_config.workpiece_motion.rpm,
        workpiece_direction="clockwise",
    )
    assert relative >= 0
