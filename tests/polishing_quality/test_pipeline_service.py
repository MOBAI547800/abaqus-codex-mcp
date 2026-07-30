from __future__ import annotations

import json

import pytest

from abaqus_mcp_server.config import AbaqusServerConfig
from abaqus_mcp_server.polishing_quality.pipeline import run_quality_pipeline
from abaqus_mcp_server.polishing_quality.service import (
    execute_quality_simulation,
    prepare_quality_simulation,
    simulation_preview_text,
)


def test_pipeline_publishes_complete_unverified_bundle(tmp_path, quality_config):
    result = run_quality_pipeline(quality_config, results_root=tmp_path / "results")
    directory = tmp_path / "results" / result["run_id"]
    expected = {
        "normalized_config.json",
        "final_surface.csv",
        "removal_map.csv",
        "roughness_map.csv",
        "coverage_map.csv",
        "roundness_by_section.csv",
        "straightness_by_generatrix.csv",
        "efficiency.json",
        "quality_metrics.json",
        "quality_report.md",
        "calibration_status.json",
        "run_manifest.json",
    }
    assert {path.name for path in directory.iterdir()} == expected
    manifest = json.loads((directory / "run_manifest.json").read_text(encoding="utf-8"))
    assert manifest["status"] == "COMPLETED"
    assert result["metrics"]["roughness"]["status"] == "UNVERIFIED"
    assert result["metrics"]["efficiency"]["status"] == "UNVERIFIED"
    assert result["metrics"]["quality_decision"]["overall"] == "UNVERIFIED"


@pytest.mark.asyncio
async def test_service_binds_confirmation_to_config(tmp_path, quality_config):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    config_path = workspace / "config.json"
    config_path.write_text(
        quality_config.model_dump_json(indent=2), encoding="utf-8"
    )
    server_config = AbaqusServerConfig(workspace_dir=str(workspace))
    prepared = prepare_quality_simulation(
        config_path="config.json",
        output_dir=None,
        server_config=server_config,
    )
    assert "approval_sha256" in simulation_preview_text(prepared)
    with pytest.raises(ValueError, match="does not match"):
        await execute_quality_simulation(prepared, approved_config_sha256="0" * 64)
    result = await execute_quality_simulation(
        prepared, approved_config_sha256=prepared["approval_sha256"]
    )
    assert result["run_id"]


def test_service_rejects_workspace_escape(tmp_path, quality_config):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    outside = tmp_path / "outside.json"
    outside.write_text(quality_config.model_dump_json(), encoding="utf-8")
    with pytest.raises(Exception, match="escapes workspace"):
        prepare_quality_simulation(
            config_path=str(outside),
            output_dir=None,
            server_config=AbaqusServerConfig(workspace_dir=str(workspace)),
        )
