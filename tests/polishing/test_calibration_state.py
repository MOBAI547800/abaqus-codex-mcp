import pytest

from abaqus_mcp_server.polishing.calibration_state import (
    load_state,
    save_state,
    verify_resume_state,
)


def test_state_is_atomic_and_hash_bound(tmp_path):
    path = tmp_path / "state.json"
    state = {"config_sha256": "a", "base_model_hash": "b", "iteration": 2}
    save_state(path, state)
    assert load_state(path) == state
    verify_resume_state(state, config_sha256="a", base_model_hash="b")
    with pytest.raises(ValueError):
        verify_resume_state(state, config_sha256="changed", base_model_hash="b")
