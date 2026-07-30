"""Extract rigid-contact validation evidence from the three Abaqus ODB files.

Run with Abaqus Python.  The script deliberately uses only fixed filenames and
does not evaluate user-provided source.
"""

from __future__ import print_function

import json
import os
import re

from odbAccess import openOdb


WORKSPACE = os.environ.get("ABAQUS_MCP_WORKSPACE_DIR", r"D:\AbaqusCodexWorkspace")
JOBS = os.path.join(WORKSPACE, "jobs", "rigid_contact_validation")
RESULTS = os.path.join(WORKSPACE, "results")
CASE_NAMES = (
    "rough_rigid_contact_validation",
    "fine_rigid_contact_validation",
    "combined_rigid_contact_validation",
)


def _metadata(inp_path):
    interference = None
    stations = []
    with open(inp_path, "r") as handle:
        for line in handle:
            if line.startswith("** INITIAL_INTERFERENCE_MM="):
                interference = float(line.split("=", 1)[1])
            elif line.startswith("** STATIONS_JSON="):
                stations = json.loads(line.split("=", 1)[1])
    return interference, stations


def _support_reaction(frame):
    field = frame.fieldOutputs["RF"]
    total = 0.0
    count = 0
    for value in field.values:
        if value.nodeLabel <= 81:
            total += float(value.data[1])
            count += 1
    return total, count


def _contact_values(frame):
    try:
        field = frame.fieldOutputs["CPRESS"]
    except Exception:
        return []
    values = []
    node_maps = {}
    element_maps = {}
    for value in field.values:
        pressure = float(value.data)
        if pressure <= 1.0e-10:
            continue
        x_value = None
        instance_name = value.instance.name if value.instance is not None else None
        if instance_name is not None and instance_name not in node_maps:
            node_maps[instance_name] = dict(
                (node.label, node.coordinates) for node in value.instance.nodes
            )
            element_maps[instance_name] = dict(
                (element.label, element.connectivity)
                for element in value.instance.elements
            )
        if getattr(value, "nodeLabel", None):
            try:
                x_value = float(node_maps[instance_name][value.nodeLabel][0])
            except Exception:
                x_value = None
        if x_value is None and getattr(value, "elementLabel", None):
            try:
                coordinates = [
                    node_maps[instance_name][label][0]
                    for label in element_maps[instance_name][value.elementLabel]
                ]
                x_value = float(sum(coordinates) / len(coordinates))
            except Exception:
                x_value = None
        values.append({"x_mm": x_value, "pressure_MPa": pressure})
    return values


def _station_evidence(station, contact_values):
    center = float(station["x_mm"])
    half_window = 0.75 * float(station["width_mm"]) + 1.0
    local = [
        value
        for value in contact_values
        if value["x_mm"] is not None
        and abs(value["x_mm"] - center) <= half_window
    ]
    xs = [value["x_mm"] for value in local]
    if xs:
        width = max(xs) - min(xs)
        location = sum(xs) / len(xs)
    else:
        width = None
        location = None
    expected_width = float(station["width_mm"])
    return {
        "name": station["name"],
        "expected_force_N": float(station["force_N"]),
        "expected_center_x_mm": center,
        "expected_contact_width_mm": expected_width,
        "contact_point_count": len(local),
        "contact_center_x_mm": location,
        "contact_width_mm": width,
        "contact_location_ok": (
            location is not None and abs(location - center) <= 1.5
        ),
        "contact_width_order_ok": (
            width is not None
            and width >= 0.25 * expected_width
            and width <= 2.0 * expected_width
        ),
    }


def extract_case(case_name):
    inp_path = os.path.join(JOBS, case_name + ".inp")
    odb_path = os.path.join(JOBS, case_name + ".odb")
    interference, stations = _metadata(inp_path)
    odb = openOdb(odb_path, readOnly=True)
    try:
        step = odb.steps["RigidContactLoad"]
        frame = step.frames[-1]
        reaction, support_nodes = _support_reaction(frame)
        contacts = _contact_values(frame)
        station_results = [
            _station_evidence(station, contacts) for station in stations
        ]
        expected_force = sum(float(item["force_N"]) for item in stations)
        force_error_pct = (
            abs(abs(reaction) - expected_force) / expected_force * 100.0
        )
        checks = {
            "rf_equilibrium_ok": force_error_pct <= 2.0,
            "contact_location_ok": all(
                item["contact_location_ok"] for item in station_results
            ),
            "geometric_interference_ok": (
                interference is not None and 0.0 <= interference <= 0.01
            ),
            "contact_width_order_ok": all(
                item["contact_width_order_ok"] for item in station_results
            ),
            "both_stations_loaded_ok": (
                len(stations) != 2
                or sum(item["contact_point_count"] > 0 for item in station_results)
                == 2
            ),
        }
        return {
            "case": case_name,
            "odb_path": odb_path,
            "last_frame_value": float(frame.frameValue),
            "support_node_count": support_nodes,
            "support_rf2_N": reaction,
            "expected_total_force_N": expected_force,
            "force_error_pct": force_error_pct,
            "initial_interference_mm": interference,
            "stations": station_results,
            "checks": checks,
            "passed": all(checks.values()),
        }
    finally:
        odb.close()


def main():
    if not os.path.isdir(RESULTS):
        os.makedirs(RESULTS)
    cases = []
    errors = []
    for case_name in CASE_NAMES:
        try:
            cases.append(extract_case(case_name))
        except Exception as exc:
            errors.append({"case": case_name, "error": str(exc)})
    result = {
        "model": "rigid_equivalent",
        "flexible_belt_deformation": False,
        "cases": cases,
        "errors": errors,
        "passed": len(cases) == len(CASE_NAMES)
        and not errors
        and all(item["passed"] for item in cases),
    }
    output = os.path.join(RESULTS, "rigid_contact_validation.json")
    with open(output, "w") as handle:
        json.dump(result, handle, indent=2, sort_keys=True)
        handle.write("\n")
    print(output)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
