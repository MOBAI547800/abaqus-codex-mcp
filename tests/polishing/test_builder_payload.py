import json

import pytest

from abaqus_mcp_server.config import AbaqusServerConfig
from abaqus_mcp_server.polishing.builder import build_preview_text, prepare_build
from abaqus_mcp_server.polishing.manifests import belt_lineage, sha256_file, sha256_value
from abaqus_mcp_server.polishing.naming import stable_name, station_names


def test_builder_payload_is_sha_bound_and_user_text_never_enters_worker(tmp_path, monkeypatch):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    config_path = workspace / "baseline.json"
    config_path.write_text(
        json.dumps({"schema_version": "1.0", "project_name": "baseline"}),
        encoding="utf-8",
    )
    monkeypatch.setenv("ABAQUS_MCP_WORKSPACE_DIR", str(workspace))
    prepared = prepare_build(
        config_path="baseline.json",
        output_dir=None,
        server_config=AbaqusServerConfig(),
        create_cae=True,
        write_input=True,
    )
    assert len(prepared["config_sha256"]) == 64
    assert prepared["output_dir"] == workspace / "projects" / "baseline"
    assert prepared["stations"]["rough"]["belt_length_mm"] == pytest.approx(552.49759904)
    assert prepared["config_sha256"] in build_preview_text(prepared)
    worker = (
        __import__("pathlib").Path(__file__).parents[2]
        / "src/abaqus_mcp_server/polishing/workers/build_dual_belt_model.py"
    )
    assert "payload.json" in worker.read_text(encoding="utf-8")
    assert "eval(" not in worker.read_text(encoding="utf-8")


def test_hash_lineage_and_names_are_stable(tmp_path):
    value = {"b": 2, "a": 1}
    assert sha256_value(value) == sha256_value({"a": 1, "b": 2})
    path = tmp_path / "value.txt"
    path.write_text("value", encoding="utf-8")
    assert len(sha256_file(path)) == 64
    lineage = belt_lineage(
        station="rough",
        nodes=[[0.0, 0.0, 0.0]],
        elements=[[1, 1, 1, 1]],
        element_type="S4R",
        thickness_mm=1.0,
        material={"E": 1.0},
        local_orientation=[1.0, 0.0, 0.0],
        path_parameters={"length": 1.0},
    )
    assert len(lineage["sha256"]) == 64
    assert stable_name("rough belt") == "ROUGH_BELT"
    assert station_names("fine")["frame_rp"] == "FRAME_RP_FINE"
    with pytest.raises(ValueError):
        station_names("other")
