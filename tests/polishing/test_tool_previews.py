import json

import pytest

from abaqus_mcp_server.polishing.schema import DualBeltPolishingConfig
from abaqus_mcp_server.tools.build_dual_belt_polishing_model import (
    build_dual_belt_polishing_model,
)
from abaqus_mcp_server.tools.calibrate_contact_force import calibrate_contact_force


@pytest.mark.asyncio
async def test_builder_tool_preview_and_confirmed_hash_required(tmp_path, monkeypatch):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "config.json").write_text(
        json.dumps({"project_name": "baseline"}), encoding="utf-8"
    )
    monkeypatch.setenv("ABAQUS_MCP_WORKSPACE_DIR", str(workspace))
    preview = await build_dual_belt_polishing_model("config.json")
    assert "Build Preview" in preview
    error = await build_dual_belt_polishing_model("config.json", confirmed=True)
    assert "approved_config_sha256 is required" in error


@pytest.mark.asyncio
async def test_calibrator_tool_preview_and_confirmed_hash_required(tmp_path, monkeypatch):
    workspace = tmp_path / "workspace"
    project = workspace / "projects" / "baseline"
    (project / "config").mkdir(parents=True)
    (project / "manifests").mkdir()
    config = DualBeltPolishingConfig(project_name="baseline")
    (project / "config" / "normalized_config.json").write_text(
        config.model_dump_json(), encoding="utf-8"
    )
    (project / "manifests" / "model_manifest.json").write_text(
        json.dumps({"config_sha256": "a" * 64, "model_hash": "b" * 64}),
        encoding="utf-8",
    )
    monkeypatch.setenv("ABAQUS_MCP_WORKSPACE_DIR", str(workspace))
    preview = await calibrate_contact_force("projects/baseline", "rough")
    assert "Calibration Preview" in preview
    error = await calibrate_contact_force(
        "projects/baseline", "rough", confirmed=True
    )
    assert "approved_config_sha256 is required" in error
