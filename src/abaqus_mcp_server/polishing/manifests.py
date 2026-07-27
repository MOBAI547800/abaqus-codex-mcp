"""Canonical hashing and lineage manifests."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from abaqus_mcp_server.atomic_io import atomic_write_json


def canonical_json(value: Any) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")


def sha256_value(value: Any) -> str:
    return hashlib.sha256(canonical_json(value)).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_manifest(path: Path, value: dict[str, Any], *, overwrite: bool = False) -> None:
    atomic_write_json(path, value, overwrite=overwrite)


def belt_lineage(
    *,
    station: str,
    nodes: list[list[float]],
    elements: list[list[int]],
    element_type: str,
    thickness_mm: float,
    material: dict[str, Any],
    local_orientation: list[float],
    path_parameters: dict[str, Any],
) -> dict[str, Any]:
    payload = {
        "station": station,
        "nodes": nodes,
        "elements": elements,
        "element_type": element_type,
        "thickness_mm": thickness_mm,
        "material": material,
        "local_orientation": local_orientation,
        "path_parameters": path_parameters,
    }
    return {"schema_version": "1.0", "sha256": sha256_value(payload), **payload}
