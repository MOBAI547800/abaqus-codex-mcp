"""Fixed ODB contact-metrics worker using JSON input and output only."""

from __future__ import print_function

import json
import math
import os
import sys

from odbAccess import openOdb


def write_json(path, value):
    temporary = path + ".tmp"
    with open(temporary, "w") as handle:
        json.dump(value, handle, indent=2, sort_keys=True)
        handle.write("\n")
    os.replace(temporary, path)


def vector_data(value):
    data = value.data
    try:
        result = [float(component) for component in data]
    except TypeError:
        result = [float(data)]
    while len(result) < 3:
        result.append(0.0)
    return result[:3]


def projection(vector, normal):
    magnitude = math.sqrt(sum(component * component for component in normal))
    if magnitude <= 0.0:
        raise ValueError("local normal is zero")
    return sum(vector[index] * normal[index] for index in range(3)) / magnitude


def sum_field_on_set(frame, variable, node_set):
    if variable not in frame.fieldOutputs:
        raise ValueError("missing field output: " + variable)
    subset = frame.fieldOutputs[variable].getSubset(region=node_set)
    total = [0.0, 0.0, 0.0]
    for value in subset.values:
        vector = vector_data(value)
        for index in range(3):
            total[index] += vector[index]
    return total


def component_range_on_set(frame, variable, node_set, component):
    subset = frame.fieldOutputs[variable].getSubset(region=node_set)
    values = [vector_data(value)[component] for value in subset.values]
    return [min(values), max(values)] if values else [0.0, 0.0]


def key_for_value(value):
    instance = getattr(value, "instance", None)
    instance_name = getattr(instance, "name", "")
    node_label = getattr(value, "nodeLabel", None)
    element_label = getattr(value, "elementLabel", None)
    if node_label is not None:
        return (instance_name, "node", int(node_label))
    return (instance_name, "element", element_label)


def weighted_percentile(values, weights, percentile):
    pairs = sorted(zip(values, weights), key=lambda item: item[0])
    threshold = sum(weights) * percentile / 100.0
    cumulative = 0.0
    for value, weight in pairs:
        cumulative += weight
        if cumulative >= threshold:
            return value
    return pairs[-1][0]


def history_final(step, variable):
    matches = []
    for region_name, region in step.historyRegions.items():
        if variable in region.historyOutputs:
            series = region.historyOutputs[variable].data
            if series:
                matches.append(float(series[-1][1]))
    if not matches:
        raise ValueError("missing history output: " + variable)
    return sum(matches)


def resolve_region(root, collection_name, requested, kind):
    collections = [getattr(root, collection_name)]
    collections.extend(
        getattr(instance, collection_name) for instance in root.instances.values()
    )
    exact = [
        regions[requested] for regions in collections if requested in regions
    ]
    if len(exact) == 1:
        return exact[0]
    matches = []
    available = []
    for regions in collections:
        available.extend(regions.keys())
        matches.extend(
            regions[name]
            for name in regions.keys()
            if name.upper().endswith(requested.upper())
        )
    if len(matches) != 1:
        raise ValueError(
            "{} '{}' was not found uniquely; available={}".format(
                kind, requested, sorted(set(available))
            )
        )
    return matches[0]


def collect_labels(items):
    labels = set()
    try:
        iterator = iter(items)
    except TypeError:
        iterator = ()
    for item in iterator:
        label = getattr(item, "label", None)
        if label is not None:
            labels.add(int(label))
        else:
            labels.update(collect_labels(item))
    return labels


def values_on_surface(field, surface):
    node_labels = collect_labels(surface.nodes)
    element_labels = collect_labels(surface.elements)
    return [
        value
        for value in field.values
        if (
            getattr(value, "nodeLabel", None) in node_labels
            or getattr(value, "elementLabel", None) in element_labels
        )
    ]


def contact_pair_field(frame, variable, secondary, main):
    suffix = secondary + "/" + main
    matches = [
        frame.fieldOutputs[name]
        for name in frame.fieldOutputs.keys()
        if name.startswith(variable) and name.strip().endswith(suffix)
    ]
    if len(matches) == 1:
        return matches[0]
    if variable in frame.fieldOutputs:
        return frame.fieldOutputs[variable]
    raise ValueError(
        "missing unique contact-pair field {} for {}".format(variable, suffix)
    )


def contact_values(frame, variable, secondary, main, fallback_surface):
    suffix = secondary + "/" + main
    matches = [
        frame.fieldOutputs[name]
        for name in frame.fieldOutputs.keys()
        if name.startswith(variable) and name.strip().endswith(suffix)
    ]
    if len(matches) == 1:
        return matches[0].values
    if variable in frame.fieldOutputs:
        return values_on_surface(frame.fieldOutputs[variable], fallback_surface)
    raise ValueError(
        "missing unique contact field {} for {}".format(variable, suffix)
    )


def main(payload_path, result_path):
    with open(payload_path, "r") as handle:
        payload = json.load(handle)
    odb_path = os.path.abspath(payload["odb_path"])
    normal = [float(value) for value in payload["local_normal"]]
    station = payload["station"].upper()
    odb = openOdb(odb_path, readOnly=True)
    try:
        step_name = payload.get("step") or "CalibrationHold"
        if step_name not in odb.steps:
            raise ValueError("missing step: " + step_name)
        step = odb.steps[step_name]
        if not step.frames:
            raise ValueError("step has no frames")
        frame_index = int(payload.get("frame", -1))
        frame = step.frames[frame_index]
        root = odb.rootAssembly
        workpiece_set = resolve_region(
            root,
            "nodeSets",
            payload.get("workpiece_set", "WORKPIECE_FIXED"),
            "node set",
        )
        frame_set_name = payload.get("frame_set", "ACTUATOR_RP_" + station)
        frame_set = resolve_region(root, "nodeSets", frame_set_name, "node set")
        motion_set = resolve_region(
            root, "nodeSets", "FRAME_RP_" + station, "node set"
        )
        belt_set = resolve_region(
            root, "nodeSets", "BELT_GUIDE_" + station, "node set"
        )
        workpiece_surface = resolve_region(
            root, "surfaces", "WORKPIECE_OUTER", "surface"
        )
        contact_secondary = "BELT_" + station + "_OUTER"
        contact_main = "WORKPIECE_OUTER"
        support_vector = sum_field_on_set(frame, "RF", workpiece_set)
        actuator_vector = sum_field_on_set(frame, "RF", frame_set)
        actuator_displacement = sum_field_on_set(frame, "U", frame_set)
        frame_displacement = sum_field_on_set(frame, "U", motion_set)
        belt_normal_displacement_range = component_range_on_set(
            frame, "U", belt_set, 1
        )
        support_force = abs(projection(support_vector, normal))
        frame_force = abs(projection(actuator_vector, normal))
        pretension_force = 0.0
        pretension_step = (
            odb.steps["BeltPretension"]
            if "BeltPretension" in odb.steps
            else None
        )
        if pretension_step is not None and pretension_step.frames:
            pretension_set_name = payload.get(
                "pretension_set", "SMALL_PULLEY_RP_" + station
            )
            pretension_set = resolve_region(
                root, "nodeSets", pretension_set_name, "node set"
            )
            pretension_vector = sum_field_on_set(
                pretension_step.frames[-1], "RF", pretension_set
            )
            pretension_force = math.sqrt(
                sum(component * component for component in pretension_vector)
            )

        pressure_values = contact_values(
            frame,
            "CPRESS",
            contact_secondary,
            contact_main,
            workpiece_surface,
        )
        area_values = contact_values(
            frame,
            "CNAREA",
            contact_secondary,
            contact_main,
            workpiece_surface,
        )
        area_map = {}
        for value in area_values:
            area_map[key_for_value(value)] = float(value.data)
        pressures = []
        areas = []
        for value in pressure_values:
            pressure = float(value.data)
            if pressure <= 0.0:
                continue
            key = key_for_value(value)
            if key not in area_map:
                raise ValueError(
                    "CNAREA does not align with CPRESS output locations: "
                    "pressure_key={!r}, area_keys_sample={!r}, counts=({}, {})".format(
                        key,
                        list(area_map.keys())[:5],
                        len(pressure_values),
                        len(area_values),
                    )
                    + ", contact_fields={!r}".format(
                        [
                            name
                            for name in frame.fieldOutputs.keys()
                            if name.startswith(("CPRESS", "CNAREA", "CNORMF"))
                        ]
                    )
                )
            area = area_map[key]
            if area <= 0.0:
                raise ValueError("CNAREA must be positive at active contact")
            pressures.append(pressure)
            areas.append(area)
        if not pressures:
            contact_force = 0.0
            area_total = 0.0
            mean = p50 = p90 = p95 = p99 = maximum = 0.0
        else:
            area_total = sum(areas)
            contact_force = sum(
                pressure * area for pressure, area in zip(pressures, areas)
            )
            mean = contact_force / area_total
            p50 = weighted_percentile(pressures, areas, 50.0)
            p90 = weighted_percentile(pressures, areas, 90.0)
            p95 = weighted_percentile(pressures, areas, 95.0)
            p99 = weighted_percentile(pressures, areas, 99.0)
            maximum = max(pressures)
        forces = [support_force, frame_force, contact_force]
        reference = max(forces) if forces else 0.0
        balance_error = (
            0.0
            if reference <= 1.0e-9
            else 100.0 * (max(forces) - min(forces)) / reference
        )
        penetration = 0.0
        try:
            opening_values = contact_values(
                frame,
                "COPEN",
                contact_secondary,
                contact_main,
                workpiece_surface,
            )
        except ValueError:
            opening_values = ()
        finite_openings = [
            float(value.data)
            for value in opening_values
            if abs(float(value.data)) < 1.0e20
        ]
        for value in opening_values:
            opening = float(value.data)
            if -1.0e20 < opening < 0.0:
                penetration = max(penetration, -opening)
        result = {
            "support_force_N": support_force,
            "frame_force_N": frame_force,
            "actuator_displacement_mm": actuator_displacement,
            "frame_displacement_mm": frame_displacement,
            "belt_normal_displacement_range_mm": belt_normal_displacement_range,
            "copen_range_mm": (
                [min(finite_openings), max(finite_openings)]
                if finite_openings
                else [0.0, 0.0]
            ),
            "contact_integral_force_N": contact_force,
            "force_balance_error_pct": balance_error,
            "contact_area_mm2": area_total,
            "mean_cpress_MPa": mean,
            "p50_cpress_MPa": p50,
            "p90_cpress_MPa": p90,
            "p95_cpress_MPa": p95,
            "p99_cpress_MPa": p99,
            "max_cpress_MPa": maximum,
            "max_penetration_mm": penetration,
            "pretension_actual_N": pretension_force,
            "allie": history_final(step, "ALLIE"),
            "allke": history_final(step, "ALLKE"),
            "allsd": history_final(step, "ALLSD"),
            "step": step_name,
            "frame": frame_index,
            "station": payload["station"],
            "odb_path": odb_path,
        }
        write_json(result_path, result)
    finally:
        odb.close()


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("usage: extract_contact_metrics.py payload.json result.json")
    main(sys.argv[1], sys.argv[2])
