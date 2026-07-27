"""Security and overwrite tests for generated Abaqus Python scripts."""

from __future__ import annotations

import json
from unittest.mock import patch

import pytest

from abaqus_mcp_server.tools.generate_script import generate_script


@pytest.mark.asyncio
async def test_rejects_model_name_code_injection(tmp_path):
    with patch(
        "abaqus_mcp_server.tools.generate_script.AbaqusServerConfig"
    ) as config_type:
        config = config_type.return_value
        config.resolve_workspace.return_value = tmp_path
        config.allow_overwrite = False

        result = await generate_script(
            "cantilever_beam",
            'Beam"); __import__("os").system("whoami") #',
            "scripts/beam.py",
        )

    assert "invalid model input" in result.lower()
    assert not (tmp_path / "scripts" / "beam.py").exists()


@pytest.mark.asyncio
async def test_rejects_non_numeric_template_parameter(tmp_path):
    with patch(
        "abaqus_mcp_server.tools.generate_script.AbaqusServerConfig"
    ) as config_type:
        config = config_type.return_value
        config.resolve_workspace.return_value = tmp_path
        config.allow_overwrite = False

        result = await generate_script(
            "cantilever_beam",
            "Beam",
            "scripts/beam.py",
            json.dumps({"length": "100); malicious()"}),
        )

    assert "length must be a finite number" in result


@pytest.mark.asyncio
async def test_refuses_overwrite_by_default(tmp_path):
    output = tmp_path / "scripts" / "beam.py"
    output.parent.mkdir()
    output.write_text("original", encoding="utf-8")

    with patch(
        "abaqus_mcp_server.tools.generate_script.AbaqusServerConfig"
    ) as config_type:
        config = config_type.return_value
        config.resolve_workspace.return_value = tmp_path
        config.allow_overwrite = False

        result = await generate_script(
            "cantilever_beam", "Beam", "scripts/beam.py"
        )

    assert "already exists" in result
    assert output.read_text(encoding="utf-8") == "original"


@pytest.mark.asyncio
async def test_generated_script_has_atomic_manifest(tmp_path):
    with patch(
        "abaqus_mcp_server.tools.generate_script.AbaqusServerConfig"
    ) as config_type:
        config = config_type.return_value
        config.resolve_workspace.return_value = tmp_path
        config.allow_overwrite = False
        result = await generate_script(
            "cantilever_beam", "Beam", "scripts/beam.py"
        )
    manifests = list((tmp_path / ".mcp_state" / "scripts").glob("*.json"))
    assert len(manifests) == 1
    manifest = json.loads(manifests[0].read_text(encoding="utf-8"))
    assert manifest["relative_path"] == "scripts/beam.py"
    assert manifest["sha256"] in result
