from __future__ import annotations

import csv
import json

import pytest

from abaqus_mcp_server.polishing_quality.calibration import fit_calibration
from abaqus_mcp_server.polishing_quality.contact_kernel import pressure_kernel
from abaqus_mcp_server.polishing_quality.kinematics import traverse_position
from abaqus_mcp_server.polishing_quality.pipeline import run_quality_pipeline
from abaqus_mcp_server.polishing_quality.schema import RigidPolishingQualityConfig
from abaqus_mcp_server.polishing_quality.surface_grid import build_surface_grid
from abaqus_mcp_server.tools.simulate_polishing_quality import (
    simulate_polishing_quality,
)


def _write_calibration(path):
    fieldnames = [
        "stage",
        "grit",
        "normal_force_N",
        "belt_speed_mps",
        "workpiece_rpm",
        "traverse_speed_mms",
        "passes",
        "initial_Ra_um",
        "final_Ra_um",
        "removed_depth_um",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for stage, force, grit in (("rough", 30, "P240"), ("fine", 20, "P600")):
            writer.writerow(
                {
                    "stage": stage,
                    "grit": grit,
                    "normal_force_N": force,
                    "belt_speed_mps": 1.0,
                    "workpiece_rpm": 60,
                    "traverse_speed_mms": 10,
                    "passes": 2,
                    "initial_Ra_um": 1.2,
                    "final_Ra_um": 0.6,
                    "removed_depth_um": 2,
                }
            )


def test_calibration_fit_and_calibrated_pipeline(tmp_path, quality_config):
    calibration = tmp_path / "calibration.csv"
    _write_calibration(calibration)
    fits = fit_calibration(calibration)
    assert set(fits) == {"rough", "fine"}
    assert fits["rough"].removal_K > 0
    result = run_quality_pipeline(
        quality_config,
        results_root=tmp_path / "results",
        resolved_paths={"calibration": calibration},
    )
    assert result["metrics"]["roughness"]["status"] == "CALIBRATED"
    assert result["metrics"]["efficiency"]["status"] == "CALIBRATED"


def test_calibration_rejects_missing_columns(tmp_path):
    path = tmp_path / "bad.csv"
    path.write_text("stage,grit\nrough,P240\n", encoding="utf-8")
    with pytest.raises(ValueError, match="missing columns"):
        fit_calibration(path)


def test_custom_profile_interpolation(tmp_path, quality_config):
    profile = tmp_path / "profile.csv"
    profile.write_text(
        "time_fraction,position_fraction\n0,0\n0.5,0.25\n1,1\n",
        encoding="utf-8",
    )
    payload = quality_config.model_dump()
    payload["traverse"].update(
        {"profile": "custom_profile", "custom_profile_csv": "profile.csv"}
    )
    config = RigidPolishingQualityConfig.model_validate(payload)
    assert traverse_position(
        config, 0.5, 2.0, custom_profile_csv=profile
    ) == pytest.approx(1.25)


def test_measured_kernel_variant(tmp_path, quality_config):
    measured = tmp_path / "kernel.csv"
    measured.write_text(
        "normalized_x,normalized_y,weight\n0,0,1\n1,0,0.2\n0,1,0.2\n",
        encoding="utf-8",
    )
    payload = quality_config.model_dump()
    payload["rough_station"].update(
        {
            "contact_kernel": "measured_kernel",
            "measured_kernel_csv": "kernel.csv",
        }
    )
    config = RigidPolishingQualityConfig.model_validate(payload)
    kernel = pressure_kernel(
        build_surface_grid(config),
        center_x_mm=5,
        center_theta_deg=0,
        station=config.rough_station,
        measured_kernel_csv=measured,
    )
    assert kernel


@pytest.mark.asyncio
async def test_tool_preview_and_confirmation_gate(tmp_path, monkeypatch, quality_config):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "config.json").write_text(
        quality_config.model_dump_json(indent=2), encoding="utf-8"
    )
    monkeypatch.setenv("ABAQUS_MCP_WORKSPACE_DIR", str(workspace))
    preview = await simulate_polishing_quality("config.json")
    assert "Simulation Preview" in preview
    assert "UNVERIFIED" in preview
    error = await simulate_polishing_quality("config.json", confirmed=True)
    assert "approved_config_sha256 is required" in error
