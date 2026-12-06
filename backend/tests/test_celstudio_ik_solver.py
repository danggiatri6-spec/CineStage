import math
from types import SimpleNamespace

import pytest

from cinestage.celstudio.ik_solver import HandTargetSolveError, solve_hand_target_channels


class FakePerformer:
    def __init__(self, values):
        self._values = values
    def values(self, t):
        return dict(self._values)
    def wobble(self, t, facing=1.0):
        return {}


class FakeRig:
    d = {"arm": {"upper": 60.0, "fore": 50.0}}
    def pose(self, values, wobble):
        return {"shoulder_l": (5.0, 10.0), "shoulder_r": (-5.0, 10.0)}


def test_solver_inverts_actor_transform_and_uses_real_shoulder_anchor():
    values = {"x": 100.0, "y": 200.0, "scale": 2.0, "facing": -1.0,
              "sx": 1.0, "sy": 1.0, "rot": 0.0, "turn": 0.0, "lean": 0.0}
    result = solve_hand_target_channels(FakeRig(), FakePerformer(values), (60.0, 240.0), 0.5, "l")
    assert result == {"arm_l_x": 15.0, "arm_l_y": 10.0}


def test_solver_compensates_far_arm_anatomical_offset_and_lean():
    values = {"x": 0.0, "y": 0.0, "scale": 1.0, "facing": 1.0,
              "sx": 1.0, "sy": 1.0, "rot": 0.0, "turn": 1.0, "lean": 0.0}
    result = solve_hand_target_channels(FakeRig(), FakePerformer(values), (5.0, 30.0), 1.0, "r")
    assert result["arm_r_x"] == pytest.approx(10.0 - 13.0 * 20.0 / 110.0, abs=1e-3)
    assert result["arm_r_y"] == 20.0


def test_solver_rejects_unreachable_targets():
    values = {"x": 0.0, "y": 0.0, "scale": 1.0, "facing": 1.0,
              "sx": 1.0, "sy": 1.0, "rot": 0.0, "turn": 0.0, "lean": 0.0}
    with pytest.raises(HandTargetSolveError, match="outside"):
        solve_hand_target_channels(FakeRig(), FakePerformer(values), (500.0, 0.0), 0.0, "l")


def test_solver_rejects_invalid_arm_side_and_transform():
    values = {"x": 0.0, "y": 0.0, "scale": 0.0, "facing": 1.0,
              "sx": 1.0, "sy": 1.0, "rot": 0.0, "turn": 0.0, "lean": 0.0}
    with pytest.raises(HandTargetSolveError, match="side"):
        solve_hand_target_channels(FakeRig(), FakePerformer(values), (0.0, 0.0), 0.0, "middle")
    with pytest.raises(HandTargetSolveError, match="zero scale"):
        solve_hand_target_channels(FakeRig(), FakePerformer(values), (0.0, 0.0), 0.0, "l")
