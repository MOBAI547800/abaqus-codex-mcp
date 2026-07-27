"""Atomic, resumable calibration state."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from abaqus_mcp_server.atomic_io import atomic_write_json


def load_state(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("calibration state must be a JSON object")
    return value


def save_state(path: Path, state: dict[str, Any]) -> None:
    atomic_write_json(path, state, overwrite=True)


def verify_resume_state(
    state: dict[str, Any], *, config_sha256: str, base_model_hash: str
) -> None:
    if state.get("config_sha256") != config_sha256:
        raise ValueError("resume state config hash does not match")
    if state.get("base_model_hash") != base_model_hash:
        raise ValueError("resume state base model hash does not match")
