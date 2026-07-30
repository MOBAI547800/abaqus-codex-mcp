"""Rigid-equivalent local polishing tool definitions."""

from __future__ import annotations

from dataclasses import dataclass
from math import pi

from abaqus_mcp_server.polishing_quality.schema import StationConfig


@dataclass(frozen=True)
class RigidEquivalentTool:
    station: str
    geometry: str
    width_mm: float
    effective_length_mm: float
    normal_force_N: float
    belt_speed_mm_s: float
    direction: str
    mirrored_side: int


def build_rigid_tool(station: str, config: StationConfig) -> RigidEquivalentTool:
    if station not in {"rough", "fine"}:
        raise ValueError("station must be 'rough' or 'fine'")
    speed = pi * config.drive_pulley_diameter_mm * config.belt_rpm / 60.0
    return RigidEquivalentTool(
        station=station,
        geometry=config.tool.type,
        width_mm=config.tool.width_mm,
        effective_length_mm=config.tool.effective_length_mm,
        normal_force_N=config.normal_force_N,
        belt_speed_mm_s=speed,
        direction=config.direction,
        mirrored_side=-1 if station == "rough" else 1,
    )


def relative_sliding_speed_mm_s(
    tool: RigidEquivalentTool,
    *,
    workpiece_radius_mm: float,
    workpiece_rpm: float,
    workpiece_direction: str,
) -> float:
    workpiece_surface_speed = 2.0 * pi * workpiece_radius_mm * workpiece_rpm / 60.0
    if tool.direction == workpiece_direction:
        return abs(tool.belt_speed_mm_s - workpiece_surface_speed)
    return tool.belt_speed_mm_s + workpiece_surface_speed
