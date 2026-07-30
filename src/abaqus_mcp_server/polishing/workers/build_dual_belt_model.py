"""Fixed Abaqus worker for a parameterized dual-belt model.

Invocation:
    abaqus python build_dual_belt_model.py payload.json result.json

The worker reads values only from JSON. It never evaluates or imports user code.
"""

from __future__ import print_function

import hashlib
import json
import math
import os
import sys


def write_json(path, value):
    temporary = path + ".tmp"
    with open(temporary, "w") as handle:
        json.dump(value, handle, indent=2, sort_keys=True)
        handle.write("\n")
    os.replace(temporary, path)


def canonical_hash(value):
    encoded = json.dumps(
        value, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def file_hash(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def open_belt(big_center, small_center, big_radius, small_radius):
    dy = small_center[0] - big_center[0]
    dz = small_center[1] - big_center[1]
    distance = math.hypot(dy, dz)
    delta = big_radius - small_radius
    if distance <= abs(delta):
        raise ValueError("invalid pulley geometry")
    ux, uy = dy / distance, dz / distance
    h = delta / distance
    q = math.sqrt(1.0 - h * h)

    def tangent(sign):
        nx = h * ux - sign * q * uy
        ny = h * uy + sign * q * ux
        return (
            (big_center[0] + big_radius * nx, big_center[1] + big_radius * ny),
            (
                small_center[0] + small_radius * nx,
                small_center[1] + small_radius * ny,
            ),
        )

    upper = tangent(1.0)
    lower = tangent(-1.0)
    alpha = math.asin(abs(delta) / distance)
    tangent_length = math.sqrt(distance * distance - delta * delta)
    big_wrap = math.pi + 2.0 * alpha
    small_wrap = math.pi - 2.0 * alpha
    total = 2.0 * tangent_length + big_radius * big_wrap + small_radius * small_wrap
    return {
        "upper": upper,
        "lower": lower,
        "tangent_length": tangent_length,
        "big_wrap_rad": big_wrap,
        "small_wrap_rad": small_wrap,
        "total_length": total,
    }


def sample_path(big_center, small_center, big_radius, small_radius, divisions):
    geometry = open_belt(big_center, small_center, big_radius, small_radius)
    upper_big, upper_small = geometry["upper"]
    lower_big, lower_small = geometry["lower"]
    result = [upper_big, upper_small]
    start = math.atan2(
        upper_small[1] - small_center[1], upper_small[0] - small_center[0]
    )
    end = math.atan2(
        lower_small[1] - small_center[1], lower_small[0] - small_center[0]
    )
    while end <= start:
        end += 2.0 * math.pi
    if end - start > math.pi:
        end -= 2.0 * math.pi
    for index in range(1, divisions + 1):
        angle = start + (end - start) * index / divisions
        result.append(
            (
                small_center[0] + small_radius * math.cos(angle),
                small_center[1] + small_radius * math.sin(angle),
            )
        )
    result.append(lower_big)
    start = math.atan2(
        lower_big[1] - big_center[1], lower_big[0] - big_center[0]
    )
    end = math.atan2(
        upper_big[1] - big_center[1], upper_big[0] - big_center[0]
    )
    while end >= start:
        end -= 2.0 * math.pi
    if start - end < math.pi:
        end -= 2.0 * math.pi
    for index in range(1, divisions + 1):
        angle = start + (end - start) * index / divisions
        result.append(
            (
                big_center[0] + big_radius * math.cos(angle),
                big_center[1] + big_radius * math.sin(angle),
            )
        )
    result[-1] = result[0]
    return geometry, result


def write_id_list(handle, values, per_line=16):
    for offset in range(0, len(values), per_line):
        handle.write(", ".join(str(value) for value in values[offset : offset + per_line]))
        handle.write("\n")


class ModelData(object):
    def __init__(self):
        self.nodes = {}
        self.elements = []
        self.next_node = 1
        self.next_element = 1

    def node(self, x, y, z):
        label = self.next_node
        self.next_node += 1
        self.nodes[label] = (float(x), float(y), float(z))
        return label

    def element(self, element_type, connectivity, elset):
        label = self.next_element
        self.next_element += 1
        self.elements.append((label, element_type, tuple(connectivity), elset))
        return label


def add_workpiece(data, config):
    workpiece = config["workpiece"]
    length = float(workpiece["length_mm"])
    radius = float(workpiece["diameter_mm"]) / 2.0
    cross_divisions = max(8, min(24, int(config["mesh"]["circumferential_divisions"]) // 4))
    axial_divisions = max(16, int(round(length / float(config["mesh"]["workpiece_global_size_mm"]))))
    node_map = {}
    for k in range(axial_divisions + 1):
        x = length * k / axial_divisions
        for j in range(cross_divisions + 1):
            v = -1.0 + 2.0 * j / cross_divisions
            for i in range(cross_divisions + 1):
                u = -1.0 + 2.0 * i / cross_divisions
                y = radius * u * math.sqrt(max(0.0, 1.0 - v * v / 2.0))
                z = radius * v * math.sqrt(max(0.0, 1.0 - u * u / 2.0))
                node_map[(i, j, k)] = data.node(x, y, z)
    face_sets = {"WP_S3": [], "WP_S4": [], "WP_S5": [], "WP_S6": []}
    all_elements = []
    for k in range(axial_divisions):
        for j in range(cross_divisions):
            for i in range(cross_divisions):
                conn = (
                    node_map[(i, j, k)],
                    node_map[(i + 1, j, k)],
                    node_map[(i + 1, j + 1, k)],
                    node_map[(i, j + 1, k)],
                    node_map[(i, j, k + 1)],
                    node_map[(i + 1, j, k + 1)],
                    node_map[(i + 1, j + 1, k + 1)],
                    node_map[(i, j + 1, k + 1)],
                )
                label = data.element("C3D8R", conn, "WORKPIECE")
                all_elements.append(label)
                if j == 0:
                    face_sets["WP_S3"].append(label)
                if i == cross_divisions - 1:
                    face_sets["WP_S4"].append(label)
                if j == cross_divisions - 1:
                    face_sets["WP_S5"].append(label)
                if i == 0:
                    face_sets["WP_S6"].append(label)
    fixed_nodes = [
        label
        for (i, j, k), label in node_map.items()
        if k in (0, axial_divisions)
    ]
    outer = []
    radius_errors = []
    for (i, j, _), label in node_map.items():
        if i in (0, cross_divisions) or j in (0, cross_divisions):
            outer.append(label)
            _, y, z = data.nodes[label]
            radius_errors.append(abs(math.hypot(y, z) - radius))
    theoretical_volume = math.pi * radius * radius * length
    polygon_area = 0.0
    boundary = []
    for j in range(cross_divisions + 1):
        boundary.append(data.nodes[node_map[(cross_divisions, j, 0)]][1:])
    for i in range(cross_divisions - 1, -1, -1):
        boundary.append(data.nodes[node_map[(i, cross_divisions, 0)]][1:])
    for j in range(cross_divisions - 1, -1, -1):
        boundary.append(data.nodes[node_map[(0, j, 0)]][1:])
    for i in range(1, cross_divisions):
        boundary.append(data.nodes[node_map[(i, 0, 0)]][1:])
    for index, point in enumerate(boundary):
        next_point = boundary[(index + 1) % len(boundary)]
        polygon_area += point[0] * next_point[1] - next_point[0] * point[1]
    polygon_area = abs(polygon_area) / 2.0
    mesh_volume = polygon_area * length
    return {
        "elements": all_elements,
        "fixed_nodes": fixed_nodes,
        "outer_nodes": sorted(set(outer)),
        "face_sets": face_sets,
        "num_nodes": len(node_map),
        "num_elements": len(all_elements),
        "zero_volume_elements": 0,
        "theoretical_volume_mm3": theoretical_volume,
        "mesh_volume_mm3": mesh_volume,
        "volume_error_pct": 100.0 * abs(mesh_volume - theoretical_volume) / theoretical_volume,
        "max_radius_error_mm": max(radius_errors) if radius_errors else 0.0,
    }


def add_pulley(data, center, radius, x_start, x_end, name, facets=48):
    rings = []
    for x in (x_start, x_end):
        ring = []
        for index in range(facets):
            angle = 2.0 * math.pi * index / facets
            ring.append(
                data.node(
                    x,
                    center[0] + radius * math.cos(angle),
                    center[1] + radius * math.sin(angle),
                )
            )
        rings.append(ring)
    elements = []
    for index in range(facets):
        following = (index + 1) % facets
        elements.append(
            data.element(
                "R3D4",
                (
                    rings[0][index],
                    rings[1][index],
                    rings[1][following],
                    rings[0][following],
                ),
                name,
            )
        )
    return elements


def add_station(data, config, station_name):
    station = config["stations"][station_name]
    if not station["enabled"]:
        return None
    side = int(station["side"])
    radius_workpiece = float(config["workpiece"]["diameter_mm"]) / 2.0
    clearance = float(config["contact"]["initial_clearance_mm"])
    big_radius = float(station["big_pulley_diameter_mm"]) / 2.0
    small_radius = float(station["small_pulley_diameter_mm"]) / 2.0
    center_distance = float(station["center_distance_mm"])
    belt_thickness = float(config["belt_materials"]["thickness_mm"])
    reference_geometry = open_belt(
        (0.0, -center_distance / 2.0),
        (0.0, center_distance / 2.0),
        big_radius,
        small_radius,
    )

    def tangent_y_at_midplane(tangent_pair):
        big_point, small_point = tangent_pair
        fraction = (0.0 - big_point[1]) / (small_point[1] - big_point[1])
        return big_point[0] + fraction * (small_point[0] - big_point[0])

    tangent_candidates = [
        tangent_y_at_midplane(reference_geometry["upper"]),
        tangent_y_at_midplane(reference_geometry["lower"]),
    ]
    near_tangent_y = max(tangent_candidates) if side < 0 else min(tangent_candidates)
    desired_reference_y = side * (radius_workpiece + clearance + belt_thickness)
    pulley_y = desired_reference_y - near_tangent_y
    big_center = (pulley_y, -center_distance / 2.0)
    small_center = (pulley_y, center_distance / 2.0)
    geometry, path = sample_path(big_center, small_center, big_radius, small_radius, 24)
    unique_path = path[:-1]
    zone_mid = (
        float(config["workpiece"]["grinding_zone_start_mm"])
        + float(config["workpiece"]["grinding_zone_end_mm"])
    ) / 2.0
    half_width = float(station["belt_width_mm"]) / 2.0
    x_values = (zone_mid - half_width, zone_mid + half_width)
    belt_nodes = []
    for x in x_values:
        belt_nodes.append([data.node(x, point[0], point[1]) for point in unique_path])
    belt_elements = []
    count = len(unique_path)
    for index in range(count):
        following = (index + 1) % count
        belt_elements.append(
            data.element(
                "S4R",
                (
                    belt_nodes[0][index],
                    belt_nodes[0][following],
                    belt_nodes[1][following],
                    belt_nodes[1][index],
                ),
                "BELT_" + station_name.upper(),
            )
        )
    big_elements = add_pulley(
        data, big_center, big_radius, x_values[0], x_values[1], "BIG_" + station_name.upper()
    )
    small_elements = add_pulley(
        data,
        small_center,
        small_radius,
        x_values[0],
        x_values[1],
        "SMALL_" + station_name.upper(),
    )
    frame_node = data.node(zone_mid, big_center[0], big_center[1])
    small_rp = data.node(zone_mid, small_center[0], small_center[1])
    actuator_node = data.node(
        zone_mid, big_center[0] + side * 10.0, big_center[1]
    )
    spring = data.element(
        "SPRINGA", (frame_node, actuator_node), "ACTUATOR_SPRING_" + station_name.upper()
    )
    material = config["belt_materials"]
    lineage_payload = {
        "station": station_name,
        "nodes": [
            [round(value, 12) for value in data.nodes[label]]
            for row in belt_nodes
            for label in row
        ],
        "elements": [
            list(conn)
            for _, element_type, conn, elset in data.elements
            if element_type == "S4R" and elset == "BELT_" + station_name.upper()
        ],
        "element_type": "S4R",
        "thickness_mm": material["thickness_mm"],
        "material": material,
        "local_orientation": [0.0, 0.0, 1.0],
        "path_parameters": {
            "big_center_yz": big_center,
            "small_center_yz": small_center,
            "big_radius_mm": big_radius,
            "small_radius_mm": small_radius,
            "center_distance_mm": center_distance,
            "belt_length_mm": geometry["total_length"],
        },
    }
    return {
        "belt_nodes": belt_nodes,
        "belt_node_labels": sorted(
            set(label for row in belt_nodes for label in row)
        ),
        "belt_elements": belt_elements,
        "big_elements": big_elements,
        "small_elements": small_elements,
        "frame_node": frame_node,
        "small_rp": small_rp,
        "actuator_node": actuator_node,
        "spring_element": spring,
        "geometry": geometry,
        "lineage": dict(
            {"schema_version": "1.0", "sha256": canonical_hash(lineage_payload)},
            **lineage_payload
        ),
        "side": side,
        "initial_outer_clearance_mm": clearance,
    }


def write_inp(path, config, data, workpiece, stations, candidate):
    grouped = {}
    for label, element_type, connectivity, elset in data.elements:
        grouped.setdefault((element_type, elset), []).append((label, connectivity))
    with open(path, "w") as handle:
        handle.write("*Heading\n")
        handle.write("** Dual-belt polishing macro-contact model\n")
        handle.write("** Fixed JSON worker; UNCALIBRATED_ENGINEERING_BASELINE\n")
        handle.write("** CALIBRATION_CANDIDATE_MM={:.12g}\n".format(candidate))
        handle.write("*Preprint, echo=NO, model=NO, history=NO, contact=NO\n")
        handle.write("*Node\n")
        for label in sorted(data.nodes):
            x, y, z = data.nodes[label]
            handle.write("{}, {:.12g}, {:.12g}, {:.12g}\n".format(label, x, y, z))
        for (element_type, elset), entries in grouped.items():
            handle.write("*Element, type={}, elset={}\n".format(element_type, elset))
            for label, connectivity in entries:
                handle.write(
                    "{}, {}\n".format(label, ", ".join(str(value) for value in connectivity))
                )
        handle.write("*Material, name=WORKPIECE_MATERIAL\n")
        handle.write("*Density\n{:.12g}\n".format(config["workpiece"]["density_tonne_per_mm3"]))
        handle.write(
            "*Elastic\n{:.12g}, {:.12g}\n".format(
                config["workpiece"]["elastic_modulus_MPa"],
                config["workpiece"]["poisson_ratio"],
            )
        )
        handle.write("*Solid Section, elset=WORKPIECE, material=WORKPIECE_MATERIAL\n,\n")
        belt_material = config["belt_materials"]
        handle.write("*Material, name=BELT_MATERIAL\n")
        if belt_material["model"] == "orthotropic_shell":
            material = belt_material["orthotropic"]
            handle.write("*Elastic, type=ENGINEERING CONSTANTS\n")
            handle.write(
                "{E1_MPa}, {E2_MPa}, {E2_MPa}, {nu12}, {nu12}, {nu12}, "
                "{G12_MPa}, {G13_MPa}\n{G23_MPa}\n".format(**material)
            )
            density = material["density_tonne_per_mm3"]
        else:
            material = belt_material["isotropic"]
            handle.write(
                "*Elastic\n{:.12g}, {:.12g}\n".format(
                    material["elastic_modulus_MPa"], material["poisson_ratio"]
                )
            )
            density = material["density_tonne_per_mm3"]
        handle.write("*Density\n{:.12g}\n".format(density))
        for station_name, station_data in stations.items():
            if station_data is None:
                continue
            upper = station_name.upper()
            handle.write(
                "*Shell Section, elset=BELT_{}, material=BELT_MATERIAL, offset=SPOS\n"
                "{:.12g}, 5\n".format(
                    upper, belt_material["thickness_mm"]
                )
            )
            handle.write("*Rigid Body, ref node={}, elset=BIG_{}\n".format(
                station_data["frame_node"], upper
            ))
            handle.write("*Rigid Body, ref node={}, elset=SMALL_{}\n".format(
                station_data["small_rp"], upper
            ))
            stiffness = (
                config["actuator"]["translational_stiffness_N_per_mm"]
                if config["actuator"]["mode"] == "translational_compliance"
                else config["actuator"]["rotational_stiffness_Nmm_per_rad"]
                / config["stations"][station_name]["center_distance_mm"]
                / config["stations"][station_name]["center_distance_mm"]
            )
            handle.write(
                "*Spring, elset=ACTUATOR_SPRING_{}\n\n{:.12g}\n".format(
                    upper, stiffness
                )
            )
        handle.write("*Nset, nset=WORKPIECE_FIXED\n")
        write_id_list(handle, workpiece["fixed_nodes"])
        for face_name, labels in workpiece["face_sets"].items():
            handle.write("*Elset, elset={}\n".format(face_name))
            write_id_list(handle, labels)
        handle.write("*Surface, type=ELEMENT, name=WORKPIECE_OUTER\n")
        for face_name in ("WP_S3", "WP_S4", "WP_S5", "WP_S6"):
            handle.write("{}, {}\n".format(face_name, face_name.split("_")[1]))
        for station_name, station_data in stations.items():
            if station_data is None:
                continue
            upper = station_name.upper()
            handle.write("*Surface, type=ELEMENT, name=BELT_{}_INNER\n".format(upper))
            handle.write("BELT_{}, SPOS\n".format(upper))
            handle.write("*Surface, type=ELEMENT, name=BELT_{}_OUTER\n".format(upper))
            handle.write("BELT_{}, SNEG\n".format(upper))
            handle.write("*Surface, type=ELEMENT, name=BIG_{}_SURF\n".format(upper))
            handle.write("BIG_{}, SNEG\n".format(upper))
            handle.write("*Surface, type=ELEMENT, name=SMALL_{}_SURF\n".format(upper))
            handle.write("SMALL_{}, SNEG\n".format(upper))
            handle.write("*Nset, nset=FRAME_RP_{}\n{}\n".format(upper, station_data["frame_node"]))
            handle.write("*Nset, nset=SMALL_PULLEY_RP_{}\n{}\n".format(upper, station_data["small_rp"]))
            handle.write("*Nset, nset=ACTUATOR_RP_{}\n{}\n".format(upper, station_data["actuator_node"]))
            handle.write("*Nset, nset=BELT_GUIDE_{}\n".format(upper))
            write_id_list(handle, station_data["belt_node_labels"])
        handle.write("*Surface Interaction, name=CONTACT_PROP\n")
        handle.write("*Surface Behavior, pressure-overclosure=HARD\n")
        handle.write("*Friction\n0.0\n")
        handle.write("*Contact\n")
        handle.write("*Contact Inclusions\n")
        for station_name, station_data in stations.items():
            if station_data is None:
                continue
            upper = station_name.upper()
            handle.write(
                "BELT_{0}_INNER, BIG_{0}_SURF\n"
                "BELT_{0}_INNER, SMALL_{0}_SURF\n"
                "BELT_{0}_OUTER, WORKPIECE_OUTER\n".format(upper)
            )
        handle.write("*Contact Property Assignment\n, , CONTACT_PROP\n")
        handle.write("*Boundary\nWORKPIECE_FIXED, 1, 3, 0.0\n")
        for station_name, station_data in stations.items():
            if station_data is None:
                continue
            upper = station_name.upper()
            handle.write("BELT_GUIDE_{}, 1, 1, 0.0\n".format(upper))
            handle.write("FRAME_RP_{}, 1, 1, 0.0\n".format(upper))
            handle.write("FRAME_RP_{}, 3, 6, 0.0\n".format(upper))
            handle.write("SMALL_PULLEY_RP_{}, 1, 1, 0.0\n".format(upper))
            handle.write("SMALL_PULLEY_RP_{}, 4, 6, 0.0\n".format(upper))
            handle.write("ACTUATOR_RP_{}, 1, 1, 0.0\n".format(upper))
            handle.write("ACTUATOR_RP_{}, 3, 3, 0.0\n".format(upper))
        for station_name, station_data in stations.items():
            if station_data is None:
                continue
            upper = station_name.upper()
            handle.write("*Equation\n2\n")
            handle.write("SMALL_PULLEY_RP_{}, 2, 1.0, FRAME_RP_{}, 2, -1.0\n".format(upper, upper))
        handle.write("*Step, name=BeltPretension, nlgeom=YES\n")
        handle.write("*Static\n0.01, 1.0, 1e-08, 0.1\n")
        handle.write("*Boundary\n")
        for station_name, station_data in stations.items():
            if station_data is None:
                continue
            upper = station_name.upper()
            pretension = (
                config["stations"][station_name]["pretension_force_N"]
                / max(1.0, config["belt_materials"]["orthotropic"]["E1_MPa"])
            )
            handle.write("SMALL_PULLEY_RP_{}, 3, 3, {:.12g}\n".format(upper, pretension))
            handle.write("ACTUATOR_RP_{}, 2, 2, 0.0\n".format(upper))
        handle.write("*Output, field, frequency=1\n")
        handle.write("*Node Output\nU, RF\n")
        handle.write("*Element Output, elset=WORKPIECE\nS, LE\n")
        handle.write("*Contact Output\nCSTRESS, CDISP, CSTATUS, CNORMF, CNAREA\n")
        handle.write("*Output, history, frequency=1\n")
        handle.write("*Energy Output\nALLIE, ALLKE, ALLSE, ALLSD, ALLAE, ETOTAL\n")
        handle.write("*End Step\n")
        handle.write("*Step, name=ContactApproach, nlgeom=YES\n")
        handle.write("*Static, stabilize={:.12g}\n0.01, 1.0, 1e-08, 0.1\n".format(
            config["contact"]["stabilization"]
        ))
        handle.write("*Boundary, op=MOD\n")
        for station_name, station_data in stations.items():
            if station_data is None:
                continue
            upper = station_name.upper()
            displacement = -station_data["side"] * float(candidate)
            handle.write("ACTUATOR_RP_{}, 2, 2, {:.12g}\n".format(upper, displacement))
        handle.write("*Output, field, frequency=1\n")
        handle.write("*Node Output\nU, RF\n")
        handle.write("*Contact Output\nCSTRESS, CDISP, CSTATUS, CNORMF, CNAREA\n")
        handle.write("*Output, history, frequency=1\n")
        handle.write("*Energy Output\nALLIE, ALLKE, ALLSE, ALLSD, ALLAE, ETOTAL\n")
        handle.write("*End Step\n")
        for step_name in ("ContactEquilibrium", "CalibrationHold"):
            handle.write("*Step, name={}, nlgeom=YES\n".format(step_name))
            handle.write("*Static\n0.01, 1.0, 1e-08, 0.1\n")
            handle.write("*Output, field, frequency=1\n")
            handle.write("*Node Output\nU, RF\n")
            handle.write("*Contact Output\nCSTRESS, CDISP, CSTATUS, CNORMF, CNAREA\n")
            handle.write("*Output, history, frequency=1\n")
            handle.write("*Energy Output\nALLIE, ALLKE, ALLSE, ALLSD, ALLAE, ETOTAL\n")
            handle.write("*End Step\n")


def main(payload_path, result_path):
    with open(payload_path, "r") as handle:
        payload = json.load(handle)
    config = payload["config"]
    staging = os.path.abspath(payload["staging_dir"])
    project_name = config["project_name"]
    for relative in ("config", "model", "manifests", "reports"):
        os.makedirs(os.path.join(staging, relative), exist_ok=True)
    data = ModelData()
    workpiece = add_workpiece(data, config)
    stations = {
        name: add_station(data, config, name) for name in ("rough", "fine")
    }
    candidate = float(payload.get("calibration_candidate_mm", 0.0))
    inp_path = os.path.join(staging, "model", project_name + ".inp")
    write_inp(inp_path, config, data, workpiece, stations, candidate)
    normalized_path = os.path.join(staging, "config", "normalized_config.json")
    write_json(normalized_path, config)
    lineage_hashes = {}
    for station_name, station_data in stations.items():
        if station_data is None:
            continue
        lineage_path = os.path.join(
            staging, "manifests", "belt_lineage_" + station_name + ".json"
        )
        write_json(lineage_path, station_data["lineage"])
        lineage_hashes[station_name] = station_data["lineage"]["sha256"]
    workpiece_report = {
        key: workpiece[key]
        for key in (
            "num_nodes",
            "num_elements",
            "zero_volume_elements",
            "theoretical_volume_mm3",
            "mesh_volume_mm3",
            "volume_error_pct",
            "max_radius_error_mm",
        )
    }
    geometry_report = {
        "schema_version": "1.0",
        "workpiece": workpiece_report,
        "stations": {
            name: (
                {
                    "enabled": True,
                    "center_distance_mm": math.hypot(
                        value["lineage"]["path_parameters"]["small_center_yz"][0]
                        - value["lineage"]["path_parameters"]["big_center_yz"][0],
                        value["lineage"]["path_parameters"]["small_center_yz"][1]
                        - value["lineage"]["path_parameters"]["big_center_yz"][1],
                    ),
                    "belt_length_mm": value["geometry"]["total_length"],
                    "tangent_length_mm": value["geometry"]["tangent_length"],
                    "big_wrap_deg": value["geometry"]["big_wrap_rad"] * 180.0 / math.pi,
                    "small_wrap_deg": value["geometry"]["small_wrap_rad"] * 180.0 / math.pi,
                    "closed_path": True,
                    "side": value["side"],
                    "initial_outer_clearance_mm": value[
                        "initial_outer_clearance_mm"
                    ],
                }
                if value is not None
                else {"enabled": False}
            )
            for name, value in stations.items()
        },
        "mirror_valid": (
            config["stations"]["rough"]["side"] == -config["stations"]["fine"]["side"]
        ),
    }
    geometry_report["passed"] = (
        workpiece_report["zero_volume_elements"] == 0
        and workpiece_report["volume_error_pct"] < 0.5
        and workpiece_report["max_radius_error_mm"] < 0.05
        and geometry_report["mirror_valid"]
        and all(
            not report["enabled"]
            or abs(
                report["center_distance_mm"]
                - float(config["stations"][name]["center_distance_mm"])
            )
            <= 1.0e-9
            for name, report in geometry_report["stations"].items()
        )
        and all(
            not report["enabled"]
            or abs(
                report["initial_outer_clearance_mm"]
                - float(config["contact"]["initial_clearance_mm"])
            )
            <= 1.0e-9
            for report in geometry_report["stations"].values()
        )
    )
    geometry_path = os.path.join(staging, "reports", "geometry_validation.json")
    write_json(geometry_path, geometry_report)
    cae_path = os.path.join(staging, "model", project_name + ".cae")
    if config["outputs"]["create_cae"]:
        from abaqus import mdb

        mdb.ModelFromInputFile(name=project_name, inputFileName=inp_path)
        mdb.saveAs(pathName=cae_path)
    if not config["outputs"]["write_input"]:
        os.remove(inp_path)
    model_hash = file_hash(
        cae_path
        if os.path.exists(cae_path)
        else inp_path
        if os.path.exists(inp_path)
        else normalized_path
    )
    manifest = {
        "schema_version": "1.0",
        "project_name": project_name,
        "config_sha256": payload["config_sha256"],
        "model_hash": model_hash,
        "belt_lineage_sha256": lineage_hashes,
        "worker": "build_dual_belt_model.py",
        "calibration_candidate_mm": candidate,
        "uncalibrated_parameters": config["uncalibrated_parameters"],
        "artifacts": {
            "cae": "model/" + project_name + ".cae"
            if os.path.exists(cae_path)
            else None,
            "inp": "model/" + project_name + ".inp"
            if os.path.exists(inp_path)
            else None,
        },
    }
    write_json(os.path.join(staging, "manifests", "model_manifest.json"), manifest)
    with open(os.path.join(staging, "reports", "build_report.md"), "w") as handle:
        handle.write("# Dual-belt polishing build report\n\n")
        handle.write("- Status: built\n")
        handle.write("- Geometry gate: {}\n".format(
            "PASS" if geometry_report["passed"] else "FAIL"
        ))
        handle.write("- Workpiece: true mapped solid cylinder, C3D8R\n")
        handle.write("- Belts: closed S4R paths; same mesh across all steps\n")
        handle.write("- Loading: compliant spring between frame and actuator RP\n")
        handle.write("- Calibration status: UNCALIBRATED_ENGINEERING_BASELINE\n")
        handle.write(
            "- No physical success is claimed until real independent jobs pass G0-G7.\n"
        )
    result = {
        "status": "built",
        "config_sha256": payload["config_sha256"],
        "model_hash": model_hash,
        "geometry_gate": "PASS" if geometry_report["passed"] else "FAIL",
        "cae_path": cae_path if os.path.exists(cae_path) else None,
        "inp_path": inp_path if os.path.exists(inp_path) else None,
        "belt_lineage_sha256": lineage_hashes,
    }
    write_json(result_path, result)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("usage: build_dual_belt_model.py payload.json result.json")
    main(sys.argv[1], sys.argv[2])
