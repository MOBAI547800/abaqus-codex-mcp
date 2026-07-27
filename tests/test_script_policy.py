"""Hash approval, AST risk checks, size limits, and TOCTOU behavior."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from abaqus_mcp_server.abaqus_cli import AbaqusResult
from abaqus_mcp_server.script_policy import ScriptPolicyError, inspect_script
from abaqus_mcp_server.tools.run_script import run_script


def test_safe_abaqus_script_is_not_flagged(tmp_path):
    script = tmp_path / "safe.py"
    script.write_text(
        "from abaqus import mdb\nfrom abaqusConstants import THREE_D\nprint(mdb)\n"
    )
    assert inspect_script(script, workspace=tmp_path, max_bytes=10000).risks == ()


@pytest.mark.parametrize(
    "source, expected",
    [
        ("import subprocess\n", "high-risk import: subprocess"),
        ("import os\nos.system('whoami')\n", "high-risk call: os.system"),
        ("eval('1+1')\n", "high-risk call: eval"),
    ],
)
def test_high_risk_ast_is_detected(tmp_path, source, expected):
    script = tmp_path / "risk.py"
    script.write_text(source)
    assert expected in inspect_script(
        script, workspace=tmp_path, max_bytes=10000
    ).risks


@pytest.mark.parametrize(
    "source, expected",
    [
        ("import os as x\nx.system('whoami')\n", "high-risk call: os.system"),
        (
            "from os import system as run\nrun('whoami')\n",
            "high-risk call: os.system",
        ),
        (
            "import subprocess as sp\nsp.Popen(['cmd'])\n",
            "high-risk call: subprocess.Popen",
        ),
        (
            "from pathlib import Path\nPath('x').unlink()\n",
            "high-risk call: pathlib.Path.unlink",
        ),
        (
            "from pathlib import Path as P\nP('x').rmdir()\n",
            "high-risk call: pathlib.Path.rmdir",
        ),
    ],
)
def test_import_aliases_and_path_deletion_are_detected(tmp_path, source, expected):
    script = tmp_path / "aliased.py"
    script.write_text(source)
    risks = inspect_script(script, workspace=tmp_path, max_bytes=10000).risks
    assert expected in risks


def test_subprocess_alias_reports_import_and_call(tmp_path):
    script = tmp_path / "subprocess_alias.py"
    script.write_text("import subprocess as sp\nsp.Popen(['cmd'])\n")
    risks = inspect_script(script, workspace=tmp_path, max_bytes=10000).risks
    assert "high-risk import: subprocess" in risks
    assert "high-risk call: subprocess.Popen" in risks


def test_unknown_alias_and_normal_abaqus_imports_do_not_crash_or_false_positive(
    tmp_path,
):
    script = tmp_path / "abaqus_normal.py"
    script.write_text(
        "from abaqus import mdb\n"
        "from abaqusConstants import THREE_D\n"
        "import mesh\n"
        "from odbAccess import openOdb\n"
        "unknown.builder().run()\n"
    )
    assert inspect_script(script, workspace=tmp_path, max_bytes=10000).risks == ()


def test_syntax_encoding_and_size_errors_are_rejected(tmp_path):
    syntax = tmp_path / "syntax.py"
    syntax.write_text("if:\n")
    with pytest.raises(ScriptPolicyError, match="syntax"):
        inspect_script(syntax, workspace=tmp_path, max_bytes=100)
    binary = tmp_path / "binary.py"
    binary.write_bytes(b"\xff\xfe")
    with pytest.raises(ScriptPolicyError, match="UTF-8"):
        inspect_script(binary, workspace=tmp_path, max_bytes=100)
    large = tmp_path / "large.py"
    large.write_text("x" * 101)
    with pytest.raises(ScriptPolicyError, match="maximum"):
        inspect_script(large, workspace=tmp_path, max_bytes=100)


@pytest.mark.asyncio
async def test_hash_mismatch_and_high_risk_default_block(monkeypatch, tmp_path):
    script = tmp_path / "risk.py"
    script.write_text("import os\nos.system('whoami')\n")
    monkeypatch.setenv("ABAQUS_MCP_WORKSPACE_DIR", str(tmp_path))
    preview = await run_script("risk.py")
    digest = preview.split("SHA-256: ", 1)[1].splitlines()[0]
    mismatch = await run_script(
        "risk.py", confirmed=True, approved_sha256="0" * 64
    )
    blocked = await run_script(
        "risk.py", confirmed=True, approved_sha256=digest, allow_high_risk=True
    )
    assert "does not match" in mismatch
    assert "high-risk script execution is blocked" in blocked.lower()


@pytest.mark.asyncio
async def test_file_modified_after_preview_is_rejected(monkeypatch, tmp_path):
    script = tmp_path / "model.py"
    script.write_text("print('first')\n")
    monkeypatch.setenv("ABAQUS_MCP_WORKSPACE_DIR", str(tmp_path))
    preview = await run_script("model.py")
    approved = preview.split("SHA-256: ", 1)[1].splitlines()[0]
    script.write_text("print('changed')\n")
    result = await run_script(
        "model.py", confirmed=True, approved_sha256=approved
    )
    assert "does not match" in result


@pytest.mark.asyncio
async def test_approved_safe_script_executes_with_same_hash(monkeypatch, tmp_path):
    script = tmp_path / "safe.py"
    script.write_text("print('safe')\n")
    monkeypatch.setenv("ABAQUS_MCP_WORKSPACE_DIR", str(tmp_path))
    preview = await run_script("safe.py")
    digest = preview.split("SHA-256: ", 1)[1].splitlines()[0]
    with patch(
        "abaqus_mcp_server.tools.run_script.AbaqusCLI.run_python_script",
        AsyncMock(return_value=AbaqusResult(0, "safe", "", 0.1)),
    ) as execute:
        result = await run_script(
            "safe.py", confirmed=True, approved_sha256=digest
        )
    assert "Exit code: 0" in result
    assert digest in result
    executed_path = execute.await_args.args[0]
    assert executed_path.name == "approved.py"
    assert ".mcp_tmp" in executed_path.parts
