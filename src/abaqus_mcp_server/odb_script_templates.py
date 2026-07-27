"""Compatibility helpers returning the fixed ODB worker source.

Deprecated template APIs are retained for import compatibility. Their arguments
are deliberately ignored so user-controlled values can never enter Python
source. New code uses :mod:`abaqus_mcp_server.odb_runner`.
"""

from __future__ import annotations

from pathlib import Path


def _fixed_worker_source() -> str:
    return Path(__file__).with_name("odb_worker.py").read_text(encoding="utf-8")


def make_odb_summary_script(odb_path: str | Path) -> str:
    del odb_path
    return _fixed_worker_source()


def make_field_output_script(
    odb_path: str | Path,
    step: str,
    frame: int,
    variable: str,
    component: str | None = None,
    instance: str | None = None,
) -> str:
    del odb_path, step, frame, variable, component, instance
    return _fixed_worker_source()


def make_history_output_script(
    odb_path: str | Path,
    step: str,
    variable: str,
    region_keyword: str = "Assembly",
) -> str:
    del odb_path, step, variable, region_keyword
    return _fixed_worker_source()
