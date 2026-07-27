"""Static Abaqus Python worker for ODB summary, field, and history extraction."""

from __future__ import annotations

import csv
import json
import math
import sys
from pathlib import Path
from typing import Any


def _write_result(path: Path, value: dict[str, Any]) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    temporary.replace(path)


def _match_unique(
    requested: str, candidates: list[str], *, label: str
) -> str:
    if requested in candidates:
        return requested
    case_matches = [item for item in candidates if item.casefold() == requested.casefold()]
    if len(case_matches) == 1:
        return case_matches[0]
    if len(case_matches) > 1:
        raise ValueError(f"{label} match is ambiguous: {case_matches[:10]}")
    substring = [
        item for item in candidates if requested.casefold() in item.casefold()
    ]
    if len(substring) == 1:
        return substring[0]
    if len(substring) > 1:
        raise ValueError(f"{label} match is ambiguous: {substring[:10]}")
    if len(candidates) == 1:
        return candidates[0]
    raise ValueError(f"{label} not found; available: {candidates[:20]}")


def _match_instance(requested: str, candidates: list[str]) -> str:
    if requested in candidates:
        return requested
    matches = [item for item in candidates if item.casefold() == requested.casefold()]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        raise ValueError(f"Instance match is ambiguous: {matches[:10]}")
    raise ValueError(f"Instance not found; available: {candidates[:20]}")


def _finite(value: Any, *, label: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{label} contains NaN or infinity")
    return number


def _summary(odb: Any) -> dict[str, Any]:
    steps = list(odb.steps.keys())
    frames = {name: len(odb.steps[name].frames) for name in steps}
    field_outputs: list[str] = []
    for name in reversed(steps):
        step = odb.steps[name]
        if step.frames:
            field_outputs = list(step.frames[-1].fieldOutputs.keys())
            break
    history_regions = (
        list(odb.steps[steps[-1]].historyRegions.keys()) if steps else []
    )
    return {
        "ok": True,
        "operation": "summary",
        "steps": steps,
        "frames": frames,
        "instances": list(odb.rootAssembly.instances.keys()),
        "field_outputs": field_outputs,
        "history_regions": history_regions,
    }


def _resolve_frame(step: Any, index: int) -> tuple[Any, int]:
    count = len(step.frames)
    if count == 0:
        raise ValueError("Selected step has no frames")
    resolved = index if index >= 0 else count + index
    if resolved < 0 or resolved >= count:
        raise ValueError(
            f"Frame index {index} is out of range; {count} frame(s), "
            f"legal range is {-count}..{count - 1}"
        )
    return step.frames[resolved], resolved


def _position(value: Any) -> str:
    return str(getattr(value, "position", ""))


def _section_point(value: Any) -> str:
    point = getattr(value, "sectionPoint", None)
    return "" if point is None else str(point)


def _data_values(data: Any) -> list[float]:
    if isinstance(data, (int, float)):
        return [_finite(data, label="Field value")]
    try:
        return [_finite(item, label="Field value") for item in data]
    except TypeError:
        return [_finite(data, label="Field value")]


def _field(odb: Any, payload: dict[str, Any]) -> dict[str, Any]:
    step_name = payload["step"]
    if step_name not in odb.steps:
        raise ValueError(
            f"Step not found; available: {list(odb.steps.keys())[:20]}"
        )
    frame, frame_index = _resolve_frame(odb.steps[step_name], int(payload["frame"]))
    variable = payload["variable"]
    if variable not in frame.fieldOutputs:
        raise ValueError(
            f"Variable not found; available: {list(frame.fieldOutputs.keys())[:20]}"
        )
    field = frame.fieldOutputs[variable]
    requested_instance = payload.get("instance")
    used_instance = "all instances"
    if requested_instance:
        names = list(odb.rootAssembly.instances.keys())
        used_instance = _match_instance(requested_instance, names)
        field = field.getSubset(region=odb.rootAssembly.instances[used_instance])

    component_labels = list(getattr(field, "componentLabels", ()) or ())
    requested_component = payload.get("component")
    selection = "raw"
    selected_label = ""
    if requested_component:
        component_match = next(
            (
                label
                for label in component_labels
                if label.casefold() == requested_component.casefold()
            ),
            None,
        )
        if component_match:
            field = field.getScalarField(componentLabel=component_match)
            selection = "component"
            selected_label = component_match
            component_labels = []
        else:
            invariant_name = requested_component.upper()
            invariant_names = {
                "MISES",
                "TRESCA",
                "PRESS",
                "MAX_PRINCIPAL",
                "MID_PRINCIPAL",
                "MIN_PRINCIPAL",
                "MAX_IN_PLANE_PRINCIPAL",
                "MIN_IN_PLANE_PRINCIPAL",
                "OUTOFPLANE_PRINCIPAL",
                "MAGNITUDE",
            }
            if invariant_name not in invariant_names:
                raise ValueError(
                    "Unknown component/invariant; components: "
                    f"{component_labels[:20]}; invariants: {sorted(invariant_names)}"
                )
            import abaqusConstants

            invariant = getattr(abaqusConstants, invariant_name, None)
            if invariant is None:
                raise ValueError(
                    f"Invariant {invariant_name} is unavailable in this Abaqus version"
                )
            try:
                field = field.getScalarField(invariant=invariant)
            except Exception as exc:
                raise ValueError(
                    f"Invariant {invariant_name} is not supported for {variable}: {exc}"
                )
            selection = "invariant"
            selected_label = invariant_name
            component_labels = []

    extracted: list[tuple[Any, list[float]]] = []
    width = 1
    for value in field.values:
        numbers = _data_values(value.data)
        width = max(width, len(numbers))
        extracted.append((value, numbers))
    if not extracted:
        raise ValueError("Selected field output contains no values")
    if component_labels and len(component_labels) != width:
        component_labels = [f"value_{index + 1}" for index in range(width)]
    elif not component_labels:
        component_labels = ["value"] if width == 1 else [
            f"value_{index + 1}" for index in range(width)
        ]

    csv_path = Path(payload["csv_path"])
    header = [
        "instance",
        "label_type",
        "label",
        "position",
        "integration_point",
        "section_point",
        *component_labels,
    ]
    columns: list[list[float]] = [[] for _ in component_labels]
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        for value, numbers in extracted:
            node_label = getattr(value, "nodeLabel", None)
            element_label = getattr(value, "elementLabel", None)
            label_type = "node" if node_label is not None else (
                "element" if element_label is not None else ""
            )
            label = node_label if node_label is not None else (
                element_label if element_label is not None else ""
            )
            instance = getattr(getattr(value, "instance", None), "name", "")
            padded = numbers + [""] * (len(component_labels) - len(numbers))
            for index, number in enumerate(numbers):
                columns[index].append(number)
            writer.writerow(
                [
                    instance,
                    label_type,
                    label,
                    _position(value),
                    getattr(value, "integrationPoint", ""),
                    _section_point(value),
                    *padded,
                ]
            )
    statistics = {
        name: {
            "min": min(values),
            "max": max(values),
            "avg": sum(values) / len(values),
        }
        for name, values in zip(component_labels, columns)
        if values
    }
    return {
        "ok": True,
        "operation": "field",
        "step": step_name,
        "frame": frame_index,
        "variable": variable,
        "selection": selection,
        "component": selected_label,
        "instance": used_instance,
        "component_labels": component_labels,
        "num_points": len(extracted),
        "statistics": statistics,
    }


def _history(odb: Any, payload: dict[str, Any]) -> dict[str, Any]:
    step_name = payload["step"]
    if step_name not in odb.steps:
        raise ValueError(
            f"Step not found; available: {list(odb.steps.keys())[:20]}"
        )
    regions = odb.steps[step_name].historyRegions
    names = list(regions.keys())
    region_name = _match_unique(
        payload["region_keyword"], names, label="History region"
    )
    outputs = regions[region_name].historyOutputs
    variable = payload["variable"]
    if variable not in outputs:
        raise ValueError(
            f"History variable not found; available: {list(outputs.keys())[:20]}"
        )
    rows = [
        [
            _finite(time_value, label="History time"),
            _finite(output_value, label="History value"),
        ]
        for time_value, output_value in outputs[variable].data
    ]
    if not rows:
        raise ValueError("Selected history output contains no data points")
    csv_path = Path(payload["csv_path"])
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["time", "value"])
        writer.writerows(rows)
    values = [row[1] for row in rows]
    return {
        "ok": True,
        "operation": "history",
        "step": step_name,
        "variable": variable,
        "region": region_name,
        "num_points": len(rows),
        "statistics": {
            "min": min(values),
            "max": max(values),
            "avg": sum(values) / len(values),
            "final": values[-1],
        },
    }


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        return 2
    payload_path, result_path = map(Path, args)
    try:
        payload = json.loads(payload_path.read_text(encoding="utf-8"))
        from odbAccess import openOdb

        odb = openOdb(payload["odb_path"], readOnly=True)
        try:
            operation = payload["operation"]
            if operation == "summary":
                result = _summary(odb)
            elif operation == "field":
                result = _field(odb, payload)
            elif operation == "history":
                result = _history(odb, payload)
            else:
                raise ValueError(f"Unsupported operation: {operation}")
        finally:
            odb.close()
        _write_result(result_path, result)
        return 0
    except Exception as exc:
        _write_result(
            result_path,
            {"ok": False, "message": str(exc)[:1000]},
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
