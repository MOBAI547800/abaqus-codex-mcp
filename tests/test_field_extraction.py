"""FieldOutput component, invariant, instance, and CSV semantics."""

from __future__ import annotations

import csv
import sys
from types import SimpleNamespace

import pytest

from abaqus_mcp_server.odb_worker import _field, _summary


class FakeValue:
    def __init__(self, data, *, node=None, element=None, instance="PART-1-1"):
        self.data = data
        self.nodeLabel = node
        self.elementLabel = element
        self.instance = SimpleNamespace(name=instance)
        self.position = "INTEGRATION_POINT"
        self.integrationPoint = 1


class FakeField:
    def __init__(self, labels, values):
        self.componentLabels = tuple(labels)
        self.values = values
        self.subsets = []
        self.scalar_requests = []

    def getSubset(self, *, region):
        self.subsets.append(region)
        return self

    def getScalarField(self, **kwargs):
        self.scalar_requests.append(kwargs)
        return FakeField((), [FakeValue(12.5, element=1)])


def _odb(field, *, frames=None, instances=None):
    frames = frames or [SimpleNamespace(fieldOutputs={"S": field})]
    return SimpleNamespace(
        steps={"Step-1": SimpleNamespace(frames=frames, historyRegions={})},
        rootAssembly=SimpleNamespace(
            instances=instances or {"PART-1-1": object()}
        ),
    )


def _payload(tmp_path, **overrides):
    value = {
        "step": "Step-1",
        "frame": -1,
        "variable": "S",
        "component": None,
        "instance": None,
        "csv_path": str(tmp_path / "field.csv"),
    }
    value.update(overrides)
    return value


def test_instance_subset_and_component_selection(tmp_path):
    region = object()
    field = FakeField(("S11", "S22"), [FakeValue((1.0, 2.0), element=1)])
    result = _field(
        _odb(field, instances={"PART-1-1": region}),
        _payload(tmp_path, component="S11", instance="part-1-1"),
    )
    assert field.subsets == [region]
    assert field.scalar_requests == [{"componentLabel": "S11"}]
    assert result["selection"] == "component"
    assert result["instance"] == "PART-1-1"


def test_invariant_uses_abaqus_constant(monkeypatch, tmp_path):
    marker = object()
    monkeypatch.setitem(sys.modules, "abaqusConstants", SimpleNamespace(MISES=marker))
    field = FakeField(("S11",), [FakeValue((1.0,), element=1)])
    result = _field(_odb(field), _payload(tmp_path, component="MISES"))
    assert field.scalar_requests == [{"invariant": marker}]
    assert result["selection"] == "invariant"


def test_raw_tensor_has_stable_columns_and_per_component_stats(tmp_path):
    field = FakeField(
        ("S11", "S22"),
        [
            FakeValue((1.0, 10.0), element=1),
            FakeValue((3.0, 14.0), element=2),
        ],
    )
    result = _field(_odb(field), _payload(tmp_path))
    assert result["statistics"]["S11"]["avg"] == 2.0
    assert result["statistics"]["S22"]["max"] == 14.0
    with (tmp_path / "field.csv").open(newline="", encoding="utf-8") as handle:
        header = next(csv.reader(handle))
    assert header[-2:] == ["S11", "S22"]
    assert "label_type" in header


def test_missing_instance_and_frame_range_are_diagnostic(tmp_path):
    field = FakeField(("S11",), [FakeValue((1.0,), element=1)])
    with pytest.raises(ValueError, match="Instance not found"):
        _field(_odb(field), _payload(tmp_path, instance="missing"))
    with pytest.raises(ValueError, match="legal range"):
        _field(_odb(field), _payload(tmp_path, frame=3))


def test_summary_handles_last_step_without_frames():
    odb = SimpleNamespace(
        steps={
            "WithFrames": SimpleNamespace(
                frames=[SimpleNamespace(fieldOutputs={"U": object()})],
                historyRegions={},
            ),
            "Empty": SimpleNamespace(frames=[], historyRegions={}),
        },
        rootAssembly=SimpleNamespace(instances={}),
    )
    assert _summary(odb)["field_outputs"] == ["U"]
