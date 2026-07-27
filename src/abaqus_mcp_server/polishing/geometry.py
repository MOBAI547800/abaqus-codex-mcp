"""Pure-Python open-belt geometry in the global YZ plane."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable

Point2 = tuple[float, float]


@dataclass(frozen=True)
class TangentPair:
    big: Point2
    small: Point2


@dataclass(frozen=True)
class BeltGeometry:
    big_center: Point2
    small_center: Point2
    big_radius: float
    small_radius: float
    upper: TangentPair
    lower: TangentPair
    tangent_length: float
    big_wrap_rad: float
    small_wrap_rad: float
    total_length: float


def _validate_radii(big_radius: float, small_radius: float) -> None:
    for value in (big_radius, small_radius):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("radii must be finite numbers")
        if not math.isfinite(value) or value <= 0:
            raise ValueError("radii must be positive and finite")


def open_belt_geometry(
    big_center: Point2,
    small_center: Point2,
    big_radius: float,
    small_radius: float,
) -> BeltGeometry:
    """Return the two external tangencies and standard open-belt properties."""
    _validate_radii(big_radius, small_radius)
    dy = small_center[0] - big_center[0]
    dz = small_center[1] - big_center[1]
    distance = math.hypot(dy, dz)
    radius_delta = big_radius - small_radius
    if distance <= abs(radius_delta):
        raise ValueError("pulley centers are too close for external tangents")
    ux, uy = dy / distance, dz / distance
    h = radius_delta / distance
    q = math.sqrt(1.0 - h * h)

    def tangent(sign: float) -> TangentPair:
        nx = h * ux - sign * q * uy
        ny = h * uy + sign * q * ux
        return TangentPair(
            big=(big_center[0] + big_radius * nx, big_center[1] + big_radius * ny),
            small=(
                small_center[0] + small_radius * nx,
                small_center[1] + small_radius * ny,
            ),
        )

    upper = tangent(1.0)
    lower = tangent(-1.0)
    alpha = math.asin(abs(radius_delta) / distance)
    big_wrap = math.pi + 2.0 * alpha
    small_wrap = math.pi - 2.0 * alpha
    tangent_length = math.sqrt(distance * distance - radius_delta * radius_delta)
    total = (
        2.0 * tangent_length
        + big_radius * big_wrap
        + small_radius * small_wrap
    )
    return BeltGeometry(
        big_center=big_center,
        small_center=small_center,
        big_radius=big_radius,
        small_radius=small_radius,
        upper=upper,
        lower=lower,
        tangent_length=tangent_length,
        big_wrap_rad=big_wrap,
        small_wrap_rad=small_wrap,
        total_length=total,
    )


def vector(a: Point2, b: Point2) -> Point2:
    return b[0] - a[0], b[1] - a[1]


def unit_tangent(a: Point2, b: Point2) -> Point2:
    vx, vy = vector(a, b)
    length = math.hypot(vx, vy)
    if length == 0:
        raise ValueError("coincident points do not define a tangent")
    return vx / length, vy / length


def unit_normal(tangent: Point2, *, orientation: int = 1) -> Point2:
    if orientation not in (-1, 1):
        raise ValueError("orientation must be -1 or 1")
    length = math.hypot(*tangent)
    if length == 0:
        raise ValueError("zero tangent does not define a normal")
    return orientation * -tangent[1] / length, orientation * tangent[0] / length


def rotate_point(point: Point2, pivot: Point2, angle_rad: float) -> Point2:
    if not math.isfinite(angle_rad):
        raise ValueError("angle must be finite")
    x, y = point[0] - pivot[0], point[1] - pivot[1]
    c, s = math.cos(angle_rad), math.sin(angle_rad)
    return pivot[0] + c * x - s * y, pivot[1] + s * x + c * y


def mirror_y(point: Point2) -> Point2:
    """Mirror a global (Y, Z) point about Y=0."""
    return -point[0], point[1]


def closest_segment(point: Point2, polyline: Iterable[Point2]) -> tuple[int, float]:
    points = list(polyline)
    if len(points) < 2:
        raise ValueError("at least two polyline points are required")
    best_index, best_distance = -1, math.inf
    for index, (a, b) in enumerate(zip(points, points[1:])):
        ab = vector(a, b)
        length2 = ab[0] ** 2 + ab[1] ** 2
        if length2 == 0:
            distance = math.dist(point, a)
        else:
            ap = vector(a, point)
            fraction = max(0.0, min(1.0, (ap[0] * ab[0] + ap[1] * ab[1]) / length2))
            projection = (a[0] + fraction * ab[0], a[1] + fraction * ab[1])
            distance = math.dist(point, projection)
        if distance < best_distance:
            best_index, best_distance = index, distance
    return best_index, best_distance


def sample_closed_path(geometry: BeltGeometry, arc_divisions: int = 24) -> list[Point2]:
    """Sample a closed, deterministic path for validation and worker payloads."""
    if isinstance(arc_divisions, bool) or arc_divisions < 4:
        raise ValueError("arc_divisions must be an integer >= 4")
    upper_angle = math.atan2(
        geometry.upper.big[1] - geometry.big_center[1],
        geometry.upper.big[0] - geometry.big_center[0],
    )
    lower_angle = math.atan2(
        geometry.lower.big[1] - geometry.big_center[1],
        geometry.lower.big[0] - geometry.big_center[0],
    )
    points = [geometry.upper.big, geometry.upper.small]
    small_start = math.atan2(
        geometry.upper.small[1] - geometry.small_center[1],
        geometry.upper.small[0] - geometry.small_center[0],
    )
    small_end = math.atan2(
        geometry.lower.small[1] - geometry.small_center[1],
        geometry.lower.small[0] - geometry.small_center[0],
    )
    while small_end <= small_start:
        small_end += 2.0 * math.pi
    if small_end - small_start > math.pi:
        small_end -= 2.0 * math.pi
    for index in range(1, arc_divisions + 1):
        angle = small_start + (small_end - small_start) * index / arc_divisions
        points.append(
            (
                geometry.small_center[0] + geometry.small_radius * math.cos(angle),
                geometry.small_center[1] + geometry.small_radius * math.sin(angle),
            )
        )
    points.append(geometry.lower.big)
    while upper_angle >= lower_angle:
        upper_angle -= 2.0 * math.pi
    if lower_angle - upper_angle < math.pi:
        upper_angle -= 2.0 * math.pi
    for index in range(1, arc_divisions + 1):
        angle = lower_angle + (upper_angle - lower_angle) * index / arc_divisions
        points.append(
            (
                geometry.big_center[0] + geometry.big_radius * math.cos(angle),
                geometry.big_center[1] + geometry.big_radius * math.sin(angle),
            )
        )
    points[-1] = points[0]
    return points
