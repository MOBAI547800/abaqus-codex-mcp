"""Roundness evaluation from final polar surface sections."""

from __future__ import annotations

import math
from dataclasses import dataclass

from abaqus_mcp_server.polishing_quality.surface_grid import SurfaceGrid


@dataclass(frozen=True)
class RoundnessSection:
    x_mm: float
    lsc_roundness_um: float
    approximate_minimum_zone_um: float
    center_x_mm: float
    center_y_mm: float


def evaluate_roundness(grid: SurfaceGrid) -> list[RoundnessSection]:
    result: list[RoundnessSection] = []
    angles = [math.radians(value) for value in grid.theta_deg]
    for ix, x_value in enumerate(grid.x_mm):
        radii = grid.section(ix)
        points = [
            (radius * math.cos(angle), radius * math.sin(angle))
            for radius, angle in zip(radii, angles)
        ]
        center_x, center_y, _ = least_squares_circle(points)
        distances = [
            math.hypot(px - center_x, py - center_y) for px, py in points
        ]
        peak_to_valley = (max(distances) - min(distances)) * 1000.0
        minimum_zone = approximate_minimum_zone(points, center_x, center_y) * 1000.0
        result.append(
            RoundnessSection(
                x_mm=x_value,
                lsc_roundness_um=peak_to_valley,
                approximate_minimum_zone_um=minimum_zone,
                center_x_mm=center_x,
                center_y_mm=center_y,
            )
        )
    return result


def least_squares_circle(points: list[tuple[float, float]]) -> tuple[float, float, float]:
    if len(points) < 3:
        raise ValueError("least-squares circle requires at least three points")
    n = float(len(points))
    sx = sum(x for x, _ in points)
    sy = sum(y for _, y in points)
    sxx = sum(x * x for x, _ in points)
    syy = sum(y * y for _, y in points)
    sxy = sum(x * y for x, y in points)
    sz = sum(x * x + y * y for x, y in points)
    sxz = sum(x * (x * x + y * y) for x, y in points)
    syz = sum(y * (x * x + y * y) for x, y in points)
    matrix = [
        [sxx, sxy, sx],
        [sxy, syy, sy],
        [sx, sy, n],
    ]
    rhs = [-sxz, -syz, -sz]
    a, b, c = _solve_3x3(matrix, rhs)
    center_x = -a / 2.0
    center_y = -b / 2.0
    radius_squared = center_x * center_x + center_y * center_y - c
    if radius_squared <= 0:
        raise ValueError("least-squares circle produced non-positive radius")
    return center_x, center_y, math.sqrt(radius_squared)


def approximate_minimum_zone(
    points: list[tuple[float, float]],
    initial_x: float,
    initial_y: float,
) -> float:
    best_x, best_y = initial_x, initial_y
    distances = [math.hypot(x - best_x, y - best_y) for x, y in points]
    best_span = max(distances) - min(distances)
    step = max(best_span, 1.0e-6)
    for _ in range(12):
        improved = False
        for dx, dy in (
            (-step, 0.0),
            (step, 0.0),
            (0.0, -step),
            (0.0, step),
            (-step, -step),
            (-step, step),
            (step, -step),
            (step, step),
        ):
            trial_x, trial_y = best_x + dx, best_y + dy
            trial = [math.hypot(x - trial_x, y - trial_y) for x, y in points]
            span = max(trial) - min(trial)
            if span < best_span:
                best_x, best_y, best_span = trial_x, trial_y, span
                improved = True
        if not improved:
            step *= 0.5
    return best_span


def _solve_3x3(matrix: list[list[float]], rhs: list[float]) -> tuple[float, float, float]:
    augmented = [row[:] + [value] for row, value in zip(matrix, rhs)]
    for column in range(3):
        pivot = max(range(column, 3), key=lambda row: abs(augmented[row][column]))
        if abs(augmented[pivot][column]) < 1.0e-18:
            raise ValueError("singular circle fit")
        augmented[column], augmented[pivot] = augmented[pivot], augmented[column]
        divisor = augmented[column][column]
        augmented[column] = [value / divisor for value in augmented[column]]
        for row in range(3):
            if row == column:
                continue
            factor = augmented[row][column]
            augmented[row] = [
                value - factor * pivot_value
                for value, pivot_value in zip(augmented[row], augmented[column])
            ]
    return augmented[0][3], augmented[1][3], augmented[2][3]
