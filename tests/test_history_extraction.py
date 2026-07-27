"""HistoryOutput semantics using fake ODB objects only."""

from __future__ import annotations

import csv
from types import SimpleNamespace

import pytest

from abaqus_mcp_server.odb_worker import _history


def _odb(regions):
    return SimpleNamespace(
        steps={"Step-1": SimpleNamespace(historyRegions=regions)}
    )


def _region(values):
    return SimpleNamespace(
        historyOutputs={"ALLIE": SimpleNamespace(data=values)}
    )


def test_three_history_points_preserve_time_value_pairs(tmp_path):
    csv_path = tmp_path / "history.csv"
    data = _history(
        _odb({"Assembly ASSEMBLY": _region(((0.0, 1.0), (0.5, 2.0), (1.0, 4.0)))}),
        {
            "step": "Step-1",
            "variable": "ALLIE",
            "region_keyword": "Assembly ASSEMBLY",
            "csv_path": str(csv_path),
        },
    )
    assert data["num_points"] == 3
    assert data["statistics"]["final"] == 4.0
    with csv_path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.reader(handle))
    assert rows[1:] == [["0.0", "1.0"], ["0.5", "2.0"], ["1.0", "4.0"]]


def test_exact_region_wins_over_substring(tmp_path):
    regions = {
        "Assembly": _region(((0, 1),)),
        "Assembly ASSEMBLY": _region(((0, 2),)),
    }
    result = _history(
        _odb(regions),
        {
            "step": "Step-1",
            "variable": "ALLIE",
            "region_keyword": "Assembly",
            "csv_path": str(tmp_path / "exact.csv"),
        },
    )
    assert result["region"] == "Assembly"
    assert result["statistics"]["final"] == 1.0


def test_ambiguous_region_is_rejected(tmp_path):
    regions = {
        "Node ASSEMBLY.1": _region(((0, 1),)),
        "Node ASSEMBLY.2": _region(((0, 2),)),
    }
    with pytest.raises(ValueError, match="ambiguous"):
        _history(
            _odb(regions),
            {
                "step": "Step-1",
                "variable": "ALLIE",
                "region_keyword": "assembly",
                "csv_path": str(tmp_path / "ambiguous.csv"),
            },
        )


@pytest.mark.parametrize("values", [(), ((0.0, float("nan")),)])
def test_empty_or_nonfinite_history_is_diagnostic(tmp_path, values):
    with pytest.raises(ValueError):
        _history(
            _odb({"Assembly": _region(values)}),
            {
                "step": "Step-1",
                "variable": "ALLIE",
                "region_keyword": "Assembly",
                "csv_path": str(tmp_path / "bad.csv"),
            },
        )
