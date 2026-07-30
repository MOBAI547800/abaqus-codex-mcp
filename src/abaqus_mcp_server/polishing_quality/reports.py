"""CSV, JSON, and Markdown result writers."""

from __future__ import annotations

import csv
import io
import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

from abaqus_mcp_server.atomic_io import atomic_write_json, atomic_write_text
from abaqus_mcp_server.polishing_quality.roundness import RoundnessSection
from abaqus_mcp_server.polishing_quality.straightness import StraightnessGeneratrix
from abaqus_mcp_server.polishing_quality.surface_grid import SurfaceGrid


def write_results(
    directory: Path,
    *,
    normalized_config: dict[str, Any],
    grid: SurfaceGrid,
    metrics: dict[str, Any],
    roundness: list[RoundnessSection],
    straightness: list[StraightnessGeneratrix],
    calibration_status: dict[str, Any],
) -> None:
    atomic_write_json(directory / "normalized_config.json", normalized_config)
    _write_surface(directory / "final_surface.csv", grid)
    _write_map(directory / "removal_map.csv", grid, "removed_depth_um")
    _write_map(directory / "roughness_map.csv", grid, "Ra_um")
    _write_map(directory / "coverage_map.csv", grid, "dwell_time_s")
    _write_dataclasses(directory / "roundness_by_section.csv", roundness)
    _write_dataclasses(directory / "straightness_by_generatrix.csv", straightness)
    atomic_write_json(directory / "efficiency.json", metrics["efficiency"])
    atomic_write_json(directory / "quality_metrics.json", metrics)
    atomic_write_json(directory / "calibration_status.json", calibration_status)
    atomic_write_text(directory / "quality_report.md", quality_report(metrics))


def _write_surface(path: Path, grid: SurfaceGrid) -> None:
    rows = []
    for ix, x_value in enumerate(grid.x_mm):
        for itheta, theta in enumerate(grid.theta_deg):
            index = grid.index(ix, itheta)
            rows.append(
                {
                    "x_mm": x_value,
                    "theta_deg": theta,
                    "initial_radius_mm": grid.initial_radius_mm[index],
                    "radius_mm": grid.radius_mm[index],
                    "removed_depth_um": grid.removed_depth_mm[index] * 1000.0,
                    "Ra_um": grid.Ra_um[index],
                    "dose": grid.dose[index],
                    "pressure_time_integral_N_s_per_mm2": grid.pressure_time_integral[index],
                    "sliding_distance_mm": grid.sliding_distance_mm[index],
                    "rough_passes": grid.rough_passes[index],
                    "fine_passes": grid.fine_passes[index],
                    "qualified": grid.qualified[index],
                }
            )
    _write_dict_rows(path, rows)


def _write_map(path: Path, grid: SurfaceGrid, field: str) -> None:
    rows = []
    for ix, x_value in enumerate(grid.x_mm):
        for itheta, theta in enumerate(grid.theta_deg):
            index = grid.index(ix, itheta)
            if field == "removed_depth_um":
                value = grid.removed_depth_mm[index] * 1000.0
            elif field == "Ra_um":
                value = grid.Ra_um[index]
            else:
                value = grid.dwell_time_s[index]
            rows.append({"x_mm": x_value, "theta_deg": theta, field: value})
    _write_dict_rows(path, rows)


def _write_dataclasses(path: Path, values: list[Any]) -> None:
    _write_dict_rows(path, [asdict(value) for value in values])


def _write_dict_rows(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        raise ValueError(f"cannot write empty CSV: {path.name}")
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    atomic_write_text(path, buffer.getvalue())


def quality_report(metrics: dict[str, Any]) -> str:
    roundness = metrics["roundness"]
    straightness = metrics["straightness"]
    roughness = metrics["roughness"]
    efficiency = metrics["efficiency"]
    decision = metrics["quality_decision"]
    return "\n".join(
        [
            "# 刚性等效双砂带抛光质量报告",
            "",
            f"- 综合状态：`{decision['overall']}`",
            f"- 最大圆度：{roundness['max_roundness_um']:.6g} μm",
            f"- 最大直线度：{straightness['max_straightness_um']:.6g} μm",
            f"- 平均 Ra：{roughness['mean_Ra_um']:.6g} μm（`{roughness['status']}`）",
            "- 材料去除效率："
            f"{efficiency['material_removal_efficiency_mm3_per_min']:.6g} mm³/min"
            f"（`{efficiency['status']}`）",
            f"- 达标面积比例：{efficiency['qualified_area_ratio']:.6%}",
            "",
            "## 适用边界",
            "",
            "- 本模型使用刚性等效打磨面，不模拟柔性砂带变形。",
            "- 未经实验标定的 Ra 与材料去除效率仅为趋势值，不可作为生产验收值。",
            "",
        ]
    )
