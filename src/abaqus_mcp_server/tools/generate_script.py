"""Generate ready-to-run Abaqus Python scripts from descriptions."""

from __future__ import annotations

import logging
import hashlib
import math
import re
from pathlib import Path

from abaqus_mcp_server.app import mcp
from abaqus_mcp_server.atomic_io import atomic_write_text
from abaqus_mcp_server.config import AbaqusServerConfig
from abaqus_mcp_server.script_policy import record_generated_script
from abaqus_mcp_server.security import SecurityError, validate_filename, validate_path
from abaqus_mcp_server.tool_annotations import WORKSPACE_WRITE

logger = logging.getLogger(__name__)


@mcp.tool(
    name="generate_script",
    description="Generate an Abaqus Python script for common modeling tasks. "
    "Returns a ready-to-run Python script that can be saved and executed "
    "via the run_script tool. Supports: static_analysis, modal_analysis, "
    "contact_analysis, and cantilever_beam.",
    annotations=WORKSPACE_WRITE,
)
async def generate_script(
    task: str,
    model_name: str,
    output_script: str,
    parameters: str = "{}",
) -> str:
    """Generate an Abaqus Python modeling script.

    Args:
        task: Type of analysis (static_analysis, modal_analysis, contact_analysis, cantilever_beam).
        model_name: Name for the Abaqus model.
        output_script: Path to write the generated script (relative to workspace).
        parameters: JSON dict of model parameters (e.g., length, width, height, force).
    """
    import json as _json

    cfg = AbaqusServerConfig()
    ws = cfg.resolve_workspace()

    try:
        params = _json.loads(parameters)
    except _json.JSONDecodeError as exc:
        return f"Error: Invalid JSON parameters: {exc}"

    try:
        _validate_model_name(model_name)
        params = _validate_parameters(params)
    except (SecurityError, ValueError) as exc:
        return f"Error: Invalid model input: {exc}"

    # Validate output path
    try:
        output = validate_path(output_script, workspace=ws)
    except Exception as exc:
        return f"Error: Invalid output path: {exc}"

    if output.suffix.lower() not in (".py",):
        return "Error: output_script must have a .py extension."
    if output.exists() and not cfg.allow_overwrite:
        return (
            f"Error: Output already exists: {output}. "
            "Set ABAQUS_MCP_ALLOW_OVERWRITE=true to replace it."
        )

    # Generate based on task type
    gen_fns = {
        "cantilever_beam": _generate_cantilever,
        "static_analysis": _generate_static,
        "modal_analysis": _generate_modal,
        "contact_analysis": _generate_contact,
    }

    if task not in gen_fns:
        return f"Error: Unknown task '{task}'. Available: {', '.join(gen_fns.keys())}"

    script = gen_fns[task](model_name, params)

    # Publish atomically; a manifest records provenance but never substitutes
    # for the run_script hash check.
    try:
        atomic_write_text(output, script, overwrite=cfg.allow_overwrite)
    except FileExistsError as exc:
        return f"Error: {exc}"
    digest = hashlib.sha256(script.encode("utf-8")).hexdigest()
    relative_output = output.relative_to(ws).as_posix()
    record_generated_script(
        workspace=ws,
        relative_path=relative_output,
        sha256=digest,
        task=task,
        model_name=model_name,
    )

    lines = [
        f"=== Script Generated ===",
        f"Task: {task}",
        f"Model: {model_name}",
        f"Saved to: {relative_output}",
        f"SHA-256: {digest}",
        f"",
        f"First inspect: run_script(script_path='{relative_output}')",
        f"",
        f"--- Script preview (first 50 lines) ---",
    ]
    preview = script.splitlines()[:50]
    lines.extend(preview)

    return "\n".join(lines)


# ── Template generators ──────────────────────────────────────────────────────

_MODEL_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,79}$")
_PARAMETER_KEYS = {
    "length",
    "width",
    "height",
    "force",
    "youngs_modulus",
    "poissons_ratio",
    "mesh_size",
    "num_modes",
}


def _validate_model_name(name: str) -> None:
    validate_filename(name)
    if not _MODEL_NAME_RE.fullmatch(name):
        raise ValueError(
            "model_name must start with a letter and contain only letters, "
            "digits, underscores, or hyphens (maximum 80 characters)"
        )


def _validate_parameters(parameters: object) -> dict[str, int | float]:
    if not isinstance(parameters, dict):
        raise ValueError("parameters must be a JSON object")

    unknown = set(parameters) - _PARAMETER_KEYS
    if unknown:
        raise ValueError(f"unsupported parameter(s): {', '.join(sorted(unknown))}")

    validated: dict[str, int | float] = {}
    for key, value in parameters.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{key} must be a finite number")
        if not math.isfinite(float(value)):
            raise ValueError(f"{key} must be a finite number")
        validated[key] = value

    for key in ("length", "width", "height", "youngs_modulus", "mesh_size"):
        if key in validated and validated[key] <= 0:
            raise ValueError(f"{key} must be greater than zero")

    if "poissons_ratio" in validated and not (
        -1.0 < validated["poissons_ratio"] < 0.5
    ):
        raise ValueError("poissons_ratio must be between -1 and 0.5")

    if "num_modes" in validated:
        value = validated["num_modes"]
        if not isinstance(value, int) or not 1 <= value <= 1000:
            raise ValueError("num_modes must be an integer from 1 to 1000")

    return validated


def _generate_cantilever(name: str, p: dict) -> str:
    L = p.get("length", 100)
    W = p.get("width", 10)
    H = p.get("height", 10)
    F = p.get("force", 1000)
    E = p.get("youngs_modulus", 210000)
    nu = p.get("poissons_ratio", 0.3)
    mesh_size = p.get("mesh_size", 5)

    return f'''"""Cantilever beam static analysis — generated by Abaqus MCP Server."""

from abaqus import *
from abaqusConstants import *

# Create model
Mdb()
model = mdb.Model(name="{name}")
if "Model-1" in mdb.models:
    del mdb.models["Model-1"]

# Create part
s = model.ConstrainedSketch(name="beam_profile", sheetSize=200.0)
s.rectangle(point1=(0.0, 0.0), point2=({L}, {H}))
beam = model.Part(name="Beam", dimensionality=THREE_D, type=DEFORMABLE_BODY)
beam.BaseSolidExtrude(sketch=s, depth={W})

# Material
mat = model.Material(name="Steel")
mat.Elastic(table=(({E}, {nu}),))

# Section
model.HomogeneousSolidSection(name="BeamSection", material="Steel")
region = beam.Set(cells=beam.cells.findAt(((0, 0, 0),)), name="AllCells")
beam.SectionAssignment(region=region, sectionName="BeamSection")

# Assembly
ass = model.rootAssembly
inst = ass.Instance(name="Beam-1", part=beam, dependent=ON)

# Step
model.StaticStep(name="Step-1", previous="Initial", nlgeom=OFF,
    initialInc=0.1, maxInc=0.1, minInc=1e-05)

# Boundary condition — fixed end
fixed_faces = inst.faces.findAt(((0, {H/2}, {W/2}),))
fixed_region = inst.Set(faces=fixed_faces, name="FixedEnd")
model.EncastreBC(name="FixedEnd", createStepName="Initial", region=fixed_region)

# Load — point force at free end
load_face = inst.faces.findAt((({L}, {H/2}, {W/2}),))
load_region = inst.Set(faces=load_face, name="LoadedEnd")
model.Pressure(name="TipLoad", createStepName="Step-1",
    region=load_region, magnitude={F/(W*H)})

# Mesh
elem_type = mesh.ElemType(elemCode=C3D8R)
beam.setElementType(regions=(beam.cells,), elemTypes=(elem_type,))
beam.seedPart(size={mesh_size})
beam.generateMesh()

# Job
job = mdb.Job(name="{name}", model="{name}")
job.writeInput()
print("Job {name} input file written.")
'''


def _generate_static(name: str, p: dict) -> str:
    return _generate_cantilever(name, p)  # Alias for now


def _generate_modal(name: str, p: dict) -> str:
    L = p.get("length", 100)
    W = p.get("width", 10)
    H = p.get("height", 10)
    E = p.get("youngs_modulus", 210000)
    nu = p.get("poissons_ratio", 0.3)
    num_modes = p.get("num_modes", 10)

    return f'''"""Modal analysis — generated by Abaqus MCP Server."""

from abaqus import *
from abaqusConstants import *

Mdb()
model = mdb.Model(name="{name}")
if "Model-1" in mdb.models:
    del mdb.models["Model-1"]

# Geometry
s = model.ConstrainedSketch(name="profile", sheetSize=200.0)
s.rectangle(point1=(0.0, 0.0), point2=({L}, {H}))
beam = model.Part(name="Beam", dimensionality=THREE_D, type=DEFORMABLE_BODY)
beam.BaseSolidExtrude(sketch=s, depth={W})

# Material
mat = model.Material(name="Steel")
mat.Elastic(table=(({E}, {nu}),))
mat.Density(table=((7.85e-09,),))  # 7850 kg/m^3 in tonne/mm^3

model.HomogeneousSolidSection(name="BeamSection", material="Steel")
beam.SectionAssignment(
    region=beam.Set(cells=beam.cells.findAt(((0, 0, 0),)), name="AllCells"),
    sectionName="BeamSection")

ass = model.rootAssembly
inst = ass.Instance(name="Beam-1", part=beam, dependent=ON)

# Frequency step
model.FrequencyStep(name="Step-1", previous="Initial",
    numEigen={num_modes}, eigensolver=LANCZOS)

# Fixed end
fixed = inst.Set(faces=inst.faces.findAt(((0, {H/2}, {W/2}),)), name="Fixed")
model.EncastreBC(name="Fixed", createStepName="Initial", region=fixed)

# Mesh
elem_type = mesh.ElemType(elemCode=C3D8R)
beam.setElementType(regions=(beam.cells,), elemTypes=(elem_type,))
beam.seedPart(size={p.get("mesh_size", 5)})
beam.generateMesh()

job = mdb.Job(name="{name}", model="{name}")
job.writeInput()
print("Job {name} input file written.")
'''


def _generate_contact(name: str, p: dict) -> str:
    return f'''"""Contact analysis template — generated by Abaqus MCP Server.

This is a template; modify geometry, materials, and contact properties
to match your specific model.
"""
from abaqus import *
from abaqusConstants import *

Mdb()
model = mdb.Model(name="{name}")
if "Model-1" in mdb.models:
    del mdb.models["Model-1"]

# Create two parts in contact
# Part 1: Base
s1 = model.ConstrainedSketch(name="base_sketch", sheetSize=200.0)
s1.rectangle(point1=(0.0, 0.0), point2=(100, 20))
base = model.Part(name="Base", dimensionality=THREE_D, type=DEFORMABLE_BODY)
base.BaseSolidExtrude(sketch=s1, depth=100)

# Part 2: Punch
s2 = model.ConstrainedSketch(name="punch_sketch", sheetSize=200.0)
s2.rectangle(point1=(40, 20), point2=(60, 40))
punch = model.Part(name="Punch", dimensionality=THREE_D, type=DEFORMABLE_BODY)
punch.BaseSolidExtrude(sketch=s2, depth=100)

# Materials
steel = model.Material(name="Steel")
steel.Elastic(table=((210000, 0.3),))
model.HomogeneousSolidSection(name="SolidSection", material="Steel")

for part_name in ["Base", "Punch"]:
    p = model.parts[part_name]
    p.SectionAssignment(
        region=p.Set(cells=p.cells.findAt(((0, 0, 0),)), name="All"),
        sectionName="SolidSection")

# Assembly
ass = model.rootAssembly
base_inst = ass.Instance(name="Base-1", part=base, dependent=ON)
punch_inst = ass.Instance(name="Punch-1", part=punch, dependent=ON)

# Contact pair
model.SurfaceToSurfaceContactExp(name="Contact",
    master=base_inst.faces.findAt(((50, 20, 50),)),
    slave=punch_inst.faces.findAt(((50, 20, 50),)),
    sliding=FINITE)
model.interactions["Contact"].includedStepPairs = (("Step-1",),)

# Step
model.StaticStep(name="Step-1", previous="Initial",
    initialInc=0.01, maxInc=0.1, minInc=1e-08)

# BCs: fix base bottom, push punch down
base_bot = base_inst.Set(
    faces=base_inst.faces.findAt(((50, 0, 50),)), name="BaseBottom")
model.DisplacementBC(name="FixBase", createStepName="Initial",
    region=base_bot, u1=0.0, u2=0.0, u3=0.0)

punch_top = punch_inst.Set(
    faces=punch_inst.faces.findAt(((50, 40, 50),)), name="PunchTop")
model.DisplacementBC(name="PushDown", createStepName="Step-1",
    region=punch_top, u2=-5.0)

# Mesh
for part in [base, punch]:
    elem_type = mesh.ElemType(elemCode=C3D8R)
    part.setElementType(regions=(part.cells,), elemTypes=(elem_type,))
    part.seedPart(size=5)
    part.generateMesh()

job = mdb.Job(name="{name}", model="{name}")
job.writeInput()
print("Job {name} input file written.")
'''
