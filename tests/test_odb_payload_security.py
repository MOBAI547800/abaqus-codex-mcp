"""ODB selectors remain JSON data and never become Python source."""

from __future__ import annotations

import ast
import json

import pytest

from abaqus_mcp_server.odb_runner import OdbRunnerError, validate_odb_text
from abaqus_mcp_server.odb_script_templates import (
    make_field_output_script,
    make_history_output_script,
)


@pytest.mark.parametrize(
    "malicious",
    [
        '"',
        "'",
        "); __import__('os').system('whoami') #",
        "__import__('pathlib').Path('owned').touch()",
    ],
)
def test_malicious_selectors_are_absent_from_worker_source(malicious):
    field = make_field_output_script(
        "model.odb", malicious, -1, malicious, malicious, malicious
    )
    history = make_history_output_script(
        "model.odb", malicious, malicious, malicious
    )
    ast.parse(field)
    ast.parse(history)
    assert field == make_field_output_script(
        "safe.odb", "SafeStep", 0, "S", "S11", "PART-1-1"
    )
    assert history == make_history_output_script(
        "safe.odb", "SafeStep", "ALLIE", "Assembly"
    )


def test_payload_round_trip_preserves_data():
    payload = {
        "step": 'Step"); harmless_data_only #',
        "variable": "__import__('os')",
        "component": "S11",
        "instance": "PART-1-1",
    }
    assert json.loads(json.dumps(payload)) == payload


@pytest.mark.parametrize("value", ["bad\nstep", "bad\x00step", "bad\tstep"])
def test_control_characters_are_rejected(value):
    with pytest.raises(OdbRunnerError, match="control"):
        validate_odb_text(value, field="step")


def test_quotes_are_allowed_as_data():
    value = 'Step"); still-data'
    assert validate_odb_text(value, field="step") == value
