"""Build the three small rigid-contact Abaqus verification input decks.

This worker is intentionally independent of Abaqus/CAE.  It writes deterministic
2-D plane-strain decks containing an elastic workpiece and one or two rigid,
flat contact shoes.  The shoes represent the contact support of the equivalent
rigid abrasive-belt model; they do not model belt deformation.

Usage:
    python build_rigid_polishing_verification.py OUTPUT_DIRECTORY
"""

from __future__ import print_function

import json
import os
import sys


CASES = {
    "rough_rigid_contact_validation": [
        {"name": "ROUGH", "x_mm": 0.0, "width_mm": 8.0, "force_N": 30.0}
    ],
    "fine_rigid_contact_validation": [
        {"name": "FINE", "x_mm": 0.0, "width_mm": 5.0, "force_N": 20.0}
    ],
    "combined_rigid_contact_validation": [
        {"name": "ROUGH", "x_mm": -20.0, "width_mm": 8.0, "force_N": 30.0},
        {"name": "FINE", "x_mm": 20.0, "width_mm": 5.0, "force_N": 20.0},
    ],
}


def _write_id_list(handle, labels):
    for start in range(0, len(labels), 16):
        handle.write(", ".join(str(value) for value in labels[start : start + 16]))
        handle.write("\n")


def _build_case(path, stations):
    length_mm = 80.0
    height_mm = 13.0
    nx = 80
    ny = 13
    dx = length_mm / nx
    dy = height_mm / ny
    interference_mm = 0.001

    def node_label(ix, iy):
        return iy * (nx + 1) + ix + 1

    bottom_nodes = [node_label(ix, 0) for ix in range(nx + 1)]
    top_elements = []
    with open(path, "w") as handle:
        handle.write("*Heading\n")
        handle.write("** Rigid-equivalent polishing contact verification\n")
        handle.write("** No flexible abrasive-belt deformation is represented.\n")
        handle.write("** INITIAL_INTERFERENCE_MM={:.12g}\n".format(interference_mm))
        handle.write("** STATIONS_JSON={}\n".format(json.dumps(stations, sort_keys=True)))
        handle.write("*Preprint, echo=NO, model=NO, history=NO, contact=NO\n")
        handle.write("*Node\n")
        for iy in range(ny + 1):
            y = iy * dy
            for ix in range(nx + 1):
                x = -0.5 * length_mm + ix * dx
                handle.write(
                    "{}, {:.12g}, {:.12g}\n".format(node_label(ix, iy), x, y)
                )
        handle.write("*Element, type=CPE4R, elset=WORKPIECE\n")
        element_label = 1
        for iy in range(ny):
            for ix in range(nx):
                n1 = node_label(ix, iy)
                n2 = node_label(ix + 1, iy)
                n3 = node_label(ix + 1, iy + 1)
                n4 = node_label(ix, iy + 1)
                handle.write(
                    "{}, {}, {}, {}, {}\n".format(element_label, n1, n2, n3, n4)
                )
                if iy == ny - 1:
                    top_elements.append(element_label)
                element_label += 1
        handle.write("*Nset, nset=WORKPIECE_BOTTOM\n")
        _write_id_list(handle, bottom_nodes)
        handle.write("*Elset, elset=WORKPIECE_TOP\n")
        _write_id_list(handle, top_elements)
        handle.write("*Surface, type=ELEMENT, name=WORKPIECE_CONTACT\n")
        handle.write("WORKPIECE_TOP, S3\n")
        rp_labels = []
        for index, station in enumerate(stations):
            base = 900001 + index * 10
            rp = base
            left = base + 1
            right = base + 2
            rp_labels.append(rp)
            y = height_mm - interference_mm
            half_width = 0.5 * station["width_mm"]
            handle.write("*Node\n")
            handle.write("{}, {:.12g}, {:.12g}\n".format(rp, station["x_mm"], y))
            handle.write(
                "{}, {:.12g}, {:.12g}\n".format(
                    left, station["x_mm"] - half_width, y
                )
            )
            handle.write(
                "{}, {:.12g}, {:.12g}\n".format(
                    right, station["x_mm"] + half_width, y
                )
            )
            upper = station["name"].upper()
            handle.write(
                "*Element, type=R2D2, elset=SHOE_{}\n{}, {}, {}\n".format(
                    upper, base, left, right
                )
            )
            handle.write(
                "*Nset, nset=RP_{}\n{}\n".format(upper, rp)
            )
            handle.write(
                "*Rigid Body, ref node={}, elset=SHOE_{}\n".format(rp, upper)
            )
            handle.write(
                "*Surface, type=ELEMENT, name=SHOE_{}_CONTACT\n".format(upper)
            )
            handle.write("SHOE_{}, SNEG\n".format(upper))
        handle.write("*Material, name=WORKPIECE_MATERIAL\n")
        handle.write("*Elastic\n210000., 0.30\n")
        handle.write(
            "*Solid Section, elset=WORKPIECE, material=WORKPIECE_MATERIAL\n,\n"
        )
        handle.write("*Surface Interaction, name=FRICTIONLESS_HARD\n")
        handle.write("*Surface Behavior, pressure-overclosure=HARD\n")
        handle.write("*Friction\n0.0\n")
        handle.write("*Contact\n")
        handle.write("*Contact Inclusions\n")
        for station in stations:
            upper = station["name"].upper()
            handle.write(
                "SHOE_{}_CONTACT, WORKPIECE_CONTACT\n".format(upper)
            )
        handle.write("*Contact Property Assignment\n, , FRICTIONLESS_HARD\n")
        handle.write("*Boundary\n")
        handle.write("WORKPIECE_BOTTOM, 1, 2, 0.0\n")
        for station in stations:
            upper = station["name"].upper()
            handle.write("RP_{}, 1, 1, 0.0\n".format(upper))
            handle.write("RP_{}, 6, 6, 0.0\n".format(upper))
        handle.write("*Step, name=RigidContactLoad, nlgeom=YES\n")
        handle.write("*Static, stabilize=2e-4\n0.02, 1.0, 1e-08, 0.05\n")
        handle.write("*Cload\n")
        for station in stations:
            handle.write(
                "RP_{}, 2, -{:.12g}\n".format(
                    station["name"].upper(), station["force_N"]
                )
            )
        handle.write("*Output, field, frequency=1\n")
        handle.write("*Node Output\nCOORD, U, RF\n")
        handle.write("*Element Output, elset=WORKPIECE\nS, LE\n")
        handle.write("*Contact Output\nCSTRESS, CDISP, CSTATUS, CNORMF, CNAREA\n")
        handle.write("*Output, history, frequency=1\n")
        handle.write("*Energy Output\nALLIE, ALLKE, ALLSE, ALLSD, ALLAE, ETOTAL\n")
        handle.write("*End Step\n")
    return {
        "input_file": os.path.abspath(path),
        "stations": stations,
        "initial_interference_mm": interference_mm,
        "element_size_mm": dx,
        "expected_total_force_N": sum(item["force_N"] for item in stations),
    }


def main(output_directory):
    if not os.path.isdir(output_directory):
        os.makedirs(output_directory)
    manifest = {}
    for name, stations in sorted(CASES.items()):
        path = os.path.join(output_directory, name + ".inp")
        manifest[name] = _build_case(path, stations)
    manifest_path = os.path.join(
        output_directory, "rigid_contact_validation_manifest.json"
    )
    with open(manifest_path, "w") as handle:
        json.dump(manifest, handle, indent=2, sort_keys=True)
        handle.write("\n")
    print(manifest_path)
    return 0


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else os.getcwd()
    sys.exit(main(os.path.abspath(target)))
