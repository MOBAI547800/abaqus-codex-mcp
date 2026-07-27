import json

import pytest

from abaqus_mcp_server.config import AbaqusServerConfig
from abaqus_mcp_server.polishing.builder import BuilderError, execute_build, prepare_build


@pytest.mark.asyncio
async def test_confirmation_hash_mismatch_stops_before_abaqus(tmp_path, monkeypatch):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "config.json").write_text(
        json.dumps({"project_name": "baseline"}), encoding="utf-8"
    )
    monkeypatch.setenv("ABAQUS_MCP_WORKSPACE_DIR", str(workspace))
    config = AbaqusServerConfig()
    prepared = prepare_build(
        config_path="config.json",
        output_dir=None,
        server_config=config,
        create_cae=True,
        write_input=True,
    )
    with pytest.raises(BuilderError, match="does not match"):
        await execute_build(
            prepared,
            approved_config_sha256="0" * 64,
            server_config=config,
        )
