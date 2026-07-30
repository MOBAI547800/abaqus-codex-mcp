"""Fixed CLI worker for the pure-Python quality pipeline."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from abaqus_mcp_server.atomic_io import atomic_write_json
from abaqus_mcp_server.polishing_quality.pipeline import run_quality_pipeline
from abaqus_mcp_server.polishing_quality.schema import RigidPolishingQualityConfig


def main() -> int:
    if len(sys.argv) != 4:
        raise SystemExit("usage: run_quality_simulation.py payload.json result.json results_root")
    payload_path, result_path, results_root = map(Path, sys.argv[1:])
    payload = json.loads(payload_path.read_text(encoding="utf-8"))
    config = RigidPolishingQualityConfig.model_validate(payload["config"])
    paths = {name: Path(value) for name, value in payload.get("resolved_paths", {}).items()}
    result = run_quality_pipeline(config, results_root=results_root, resolved_paths=paths)
    atomic_write_json(result_path, result, overwrite=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
