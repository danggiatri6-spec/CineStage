"""Calibrated world-target to CelStudio native arm-channel IK.

The solver uses the real CelStudio Rig.pose() shoulder anchors and arm segment
lengths. It emits native arm_l/r_x/y channels; the native Puppet rig remains
responsible for elbow placement, limb curves and drawing.
"""
from __future__ import annotations

import math
from typing import Any


class HandTargetSolveError(ValueError):
    pass


def _rotate(x: float, y: float, radians: float) -> tuple[float, float]:
    c, s = math.cos(radians), math.sin(radians)
    return x * c - y * s, x * s + y * c


def solve_hand_target_channels(
    rig: Any,
    performer: Any,
    target_world: tuple[float, float],
    time_seconds: float,
    side: str,
) -> dict[str, float]:
    """Solve one hand endpoint against a CelStudio Stage-space point.

    CelStudio performer root transform is inverted, then the rig's actual
    shoulder anchor is subtracted. Puppet's lean compensation and far-arm
    anatomical offset are inverted before returning arm channel values.
    """
    if side not in ("l", "r"):
        raise HandTargetSolveError("side must be 'l' or 'r'")
    if len(target_world) != 2 or not all(math.isfinite(float(v)) for v in target_world):
        raise HandTargetSolveError("target_world must contain two finite coordinates")
    if not math.isfinite(float(time_seconds)) or time_seconds < 0:
        raise HandTargetSolveError("time_seconds must be finite and non-negative")

    values = performer.values(float(time_seconds))
    wobble = performer.wobble(float(time_seconds), values.get("facing", 1.0))
    pose = rig.pose(values, wobble)

    scale = float(values.get("scale", 1.0))
    facing = 1.0 if float(values.get("facing", 1.0)) >= 0 else -1.0
    sx = float(values.get("sx", 1.0))
    sy = float(values.get("sy", 1.0))
    if abs(scale * sx) < 1e-8 or abs(scale * sy) < 1e-8:
        raise HandTargetSolveError("actor transform has a zero scale")
    dx = (float(target_world[0]) - float(values.get("x", 0.0))) / (scale * facing * sx)
    dy = (float(target_world[1]) - float(values.get("y", 0.0))) / (scale * sy)
    dx, dy = _rotate(dx, dy, -math.radians(float(values.get("rot", 0.0))))

    shoulder_key = f"shoulder_{side}"
    if shoulder_key not in pose:
        raise HandTargetSolveError(f"CelStudio rig pose has no {shoulder_key} anchor")
    shoulder_x, shoulder_y = (float(v) for v in pose[shoulder_key])
    desired_tx, desired_ty = dx - shoulder_x, dy - shoulder_y

    arm = rig.d.get("arm", {})
    upper, fore = float(arm.get("upper", 0)), float(arm.get("fore", 0))
    reach = upper + fore
    if upper <= 0 or fore <= 0 or reach <= 0:
        raise HandTargetSolveError("CelStudio rig has invalid upper/forearm lengths")
    distance = math.hypot(desired_tx, desired_ty)
    if distance > reach * 1.18 + 1e-6:
        raise HandTargetSolveError(
            f"hand target is outside {side}-arm reach ({distance:.1f}px > {reach * 1.18:.1f}px)"
        )

    # Puppet.pose rotates the arm vector by lean*0.6 before invoking two-bone IK.
    # Its far/right arm also receives a small forward anatomical offset.
    turn = min(1.0, max(0.0, float(values.get("turn", 0.0))))
    if side == "r" and desired_ty > 0:
        desired_tx -= 13.0 * turn * min(1.0, max(0.0, desired_ty / reach))
    raw_x, raw_y = _rotate(
        desired_tx, desired_ty, -math.radians(float(values.get("lean", 0.0)) * 0.6)
    )
    return {f"arm_{side}_x": round(raw_x, 4), f"arm_{side}_y": round(raw_y, 4)}
