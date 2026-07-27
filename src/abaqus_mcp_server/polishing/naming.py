"""Stable Abaqus-safe names."""

from __future__ import annotations

import re


def stable_name(*parts: object, maximum: int = 80) -> str:
    raw = "_".join(str(part) for part in parts if str(part))
    name = re.sub(r"[^A-Za-z0-9_]", "_", raw.upper())
    name = re.sub(r"_+", "_", name).strip("_")
    if not name or not name[0].isalpha():
        name = f"N_{name}"
    return name[:maximum]


def station_names(station: str) -> dict[str, str]:
    if station not in {"rough", "fine"}:
        raise ValueError("station must be rough or fine")
    prefix = stable_name(station)
    return {
        "belt_part": f"BELT_{prefix}",
        "belt_instance": f"BELT_{prefix}_1",
        "frame_rp": f"FRAME_RP_{prefix}",
        "actuator_rp": f"ACTUATOR_RP_{prefix}",
        "big_pulley_rp": f"BIG_PULLEY_RP_{prefix}",
        "small_pulley_rp": f"SMALL_PULLEY_RP_{prefix}",
        "belt_surface": f"BELT_CONTACT_{prefix}",
    }
