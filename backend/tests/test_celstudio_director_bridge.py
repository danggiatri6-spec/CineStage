import pytest

from cinestage.celstudio.director_bridge import (
    CelStudioDirectorMapping,
    CelStudioProjection,
    compile_director_to_celstudio_script,
)


def base_script():
    return {
        "schema_version": 2, "kind": "script", "id": "demo", "fps": 24,
        "width": 1920, "height": 1080,
        "characters": {"alice_rig": {}, "bob_rig": {}},
        "sets": {"room": {}}, "props": {},
        "shots": [],
    }


def director_plan():
    return {
        "shot_id": "shot-01", "duration_seconds": 3.0, "fps": 24,
        "scene_summary": "Two people face one another",
        "participants": [{"actor_id": "alice"}, {"actor_id": "bob"}],
        "blocking": [
            {"actor_id": "alice", "root_transform": {
                "position": {"x": -1.0, "y": 0.0, "z": 0.0},
                "rotation": {"x": 0.0, "y": 0.70710678, "z": 0.0, "w": 0.70710678},
            }},
            {"actor_id": "bob", "root_transform": {
                "position": {"x": 1.0, "y": 0.0, "z": 0.0},
                "rotation": {"x": 0.0, "y": -0.70710678, "z": 0.0, "w": 0.70710678},
            }},
        ],
        "performances": [
            {"actor_id": "alice", "gaze_target": {"entity": {"entity_id": "bob"}}, "emotional_state": "worried"},
            {"actor_id": "bob", "gaze_target": {"entity": {"entity_id": "alice"}}, "emotional_state": "surprise"},
        ],
        "interactions": [],
    }


def mapping():
    return CelStudioDirectorMapping(
        set_name="room",
        character_by_actor={"alice": "alice_rig", "bob": "bob_rig"},
        projection=CelStudioProjection(
            pixels_per_meter=100, origin_x=640, ground_y=600,
            screen_right_axis="x", depth_axis="z",
        ),
    )


def test_bridge_creates_native_celstudio_actor_specs_and_mutual_gaze():
    result = compile_director_to_celstudio_script(director_plan(), base_script(), mapping())
    shot = result.script["shots"][0]
    assert shot["id"] == "shot-01"
    assert shot["actors"][0]["start"]["x"] == 540
    assert shot["actors"][1]["start"]["x"] == 740
    assert shot["actors"][0]["start"]["facing"] == 1.0
    assert shot["actors"][1]["start"]["facing"] == -1.0
    gaze = [a for a in shot["actions"] if a["do"] == "look_at"]
    assert len(gaze) == 2
    assert {a["on"] for a in gaze} == {"alice", "bob"}
    assert {a["name"] for a in shot["actions"] if a["do"] == "face"} == {"worried", "surprise"}
    assert result.findings == ()


def test_bridge_preserves_base_script_without_mutating_it():
    original = base_script()
    result = compile_director_to_celstudio_script(director_plan(), original, mapping())
    assert original["shots"] == []
    assert len(result.script["shots"]) == 1


def test_bridge_requires_explicit_character_and_set_mappings():
    incomplete = CelStudioDirectorMapping(
        set_name="room", character_by_actor={"alice": "alice_rig"},
        projection=mapping().projection,
    )
    with pytest.raises(ValueError, match="Missing explicit CelStudio character mapping"):
        compile_director_to_celstudio_script(director_plan(), base_script(), incomplete)


def test_bridge_reports_unmapped_hand_contact_without_faking_ik():
    plan = director_plan()
    plan["performances"][0]["right_hand"] = {"gesture": "reach", "target": {"entity": {"entity_id": "bob"}}}
    plan["interactions"] = [{
        "interaction_id": "touch-1", "type": "touch", "source": {"entity_id": "alice"},
        "target": {"entity_id": "bob"}, "interval": {"start": 1.0, "end": 2.0},
    }]
    result = compile_director_to_celstudio_script(plan, base_script(), mapping())
    codes = {finding["code"] for finding in result.findings}
    assert "celstudio.native_ik_runtime_unavailable" in codes
    assert "celstudio.contact_spec_incomplete" in codes


def test_bridge_rejects_unknown_character_asset_mapping():
    bad = CelStudioDirectorMapping(
        set_name="room", character_by_actor={"alice": "alice_rig", "bob": "not-in-project"},
        projection=mapping().projection,
    )
    with pytest.raises(ValueError, match="not in base project"):
        compile_director_to_celstudio_script(director_plan(), base_script(), bad)


class FakeNativeIK:
    def __init__(self):
        self.calls = []
    def solve_hand_target(self, root, script, shot_id, actor_id, target_world, t, side):
        self.calls.append((actor_id, tuple(target_world), t, side))
        return {f"arm_{side}_x": 25.0, f"arm_{side}_y": 40.0}
    def resolve_actor_anchor(self, root, script, shot_id, actor_id, anchor_name, t):
        assert actor_id == "bob"
        assert anchor_name == "hand_r"
        return (750.0, 520.0)


def test_bridge_solves_world_hand_target_into_native_arm_channels():
    plan = director_plan()
    plan["performances"][0]["right_hand"] = {
        "target": {"point": {"x": -0.2, "y": 1.0, "z": 0.0}, "frame": "world"},
        "events": [{"type": "reach", "interval": {"start": 1.0, "end": 2.0},
                    "transition_seconds": 0.4,
                    "target": {"point": {"x": 0.0, "y": 1.0, "z": 0.0}, "frame": "world"}}],
    }
    native = FakeNativeIK()
    result = compile_director_to_celstudio_script(
        plan, base_script(), mapping(), native_adapter=native, project_root="project"
    )
    actions = [a for a in result.script["shots"][0]["actions"] if a.get("arm_r_x") is not None]
    assert len(actions) == 2
    assert actions[0]["t"] == 0.0
    assert actions[1]["t"] == 1.0
    assert actions[1]["dur"] == 0.4
    assert native.calls[0][1] == (620.0, 500.0)
    assert native.calls[1][1] == (640.0, 500.0)
    assert not any(f["code"] == "celstudio.native_ik_runtime_unavailable" for f in result.findings)


def test_bridge_resolves_hand_target_to_another_actors_native_anchor():
    plan = director_plan()
    plan["performances"][0]["left_hand"] = {
        "events": [{
            "type": "touch", "interval": {"start": 1.0, "end": 1.5},
            "target": {"entity": {"entity_id": "bob", "body_part": "right_hand"}},
        }]
    }
    native = FakeNativeIK()
    result = compile_director_to_celstudio_script(
        plan, base_script(), mapping(), native_adapter=native, project_root="project"
    )
    assert native.calls == [("alice", (750.0, 520.0), 1.0, "l")]
    action = next(a for a in result.script["shots"][0]["actions"] if a.get("arm_l_x") == 25.0)
    assert action["t"] == 1.0
    assert not result.findings


class FakePairedContact:
    def __init__(self, fail_actor=None):
        self.fail_actor = fail_actor
        self.resolved = []
        self.solved = []

    def resolve_actor_anchor(self, root, script, shot_id, actor_id, anchor_name, t):
        self.resolved.append((actor_id, anchor_name, t))
        return {"alice": (500.0, 400.0), "bob": (700.0, 500.0)}[actor_id]

    def solve_hand_target(self, root, script, shot_id, actor_id, target_world, t, side):
        self.solved.append((actor_id, target_world, t, side))
        if actor_id == self.fail_actor:
            raise ValueError("hand target out of reach")
        return {f"arm_{side}_x": 12.0, f"arm_{side}_y": 34.0}


def paired_touch_plan():
    plan = director_plan()
    plan["interactions"] = [{
        "interaction_id": "handshake-1", "type": "touch",
        "source": {"entity_id": "alice", "body_part": "right_hand"},
        "target": {"entity_id": "bob", "body_part": "left_hand"},
        "interval": {"start": 1.0, "end": 2.0},
    }]
    return plan


def test_bridge_solves_two_person_contact_to_shared_midpoint():
    native = FakePairedContact()
    result = compile_director_to_celstudio_script(
        paired_touch_plan(), base_script(), mapping(),
        native_adapter=native, project_root="project",
    )
    paired = [a for a in result.script["shots"][0]["actions"] if "arm_r_x" in a or "arm_l_x" in a]
    assert len(paired) == 2
    assert {a["on"] for a in paired} == {"alice", "bob"}
    assert all(a["t"] == 1.0 and a["dur"] == 1.0 for a in paired)
    assert native.solved == [
        ("alice", (600.0, 450.0), 1.0, "r"),
        ("bob", (600.0, 450.0), 1.0, "l"),
    ]
    assert not result.findings


def test_bridge_rejects_paired_contact_atomically_if_either_hand_is_unreachable():
    native = FakePairedContact(fail_actor="bob")
    result = compile_director_to_celstudio_script(
        paired_touch_plan(), base_script(), mapping(),
        native_adapter=native, project_root="project",
    )
    paired = [a for a in result.script["shots"][0]["actions"] if "arm_r_x" in a or "arm_l_x" in a]
    assert paired == []
    finding = next(f for f in result.findings if f["code"] == "celstudio.contact_ik_rejected")
    assert "atomically" in finding["message"]


def handoff_plan():
    plan = director_plan()
    plan["interactions"] = [{
        "interaction_id": "cup-transfer", "type": "handoff",
        "source": {"entity_id": "alice", "body_part": "right_hand"},
        "target": {"entity_id": "bob", "body_part": "left_hand"},
        "interval": {"start": 1.0, "end": 2.5},
        "transfer_complete_at": 2.0, "prop_id": "cup",
    }]
    return plan


def handoff_base_script():
    script = base_script()
    script["props"] = {"cup": {"sheet": "cup.png", "cells": [[0, 0, 32, 32]], "upp": 1.0}}
    return script


def test_bridge_creates_native_anchor_based_prop_handoff():
    native = FakePairedContact()
    result = compile_director_to_celstudio_script(
        handoff_plan(), handoff_base_script(), mapping(),
        native_adapter=native, project_root="project",
    )
    shot = result.script["shots"][0]
    assert len(shot["props"]) == 2
    source_prop, target_prop = shot["props"]
    assert source_prop["spec"]["anchor"] == {"actor": "alice", "point": "hand_r"}
    assert target_prop["spec"]["anchor"] == {"actor": "bob", "point": "hand_l"}
    assert source_prop["spec"]["channels"]["opacity"] == [
        [0.0, 1.0, "step"], [2.0, 0.0, "step"]
    ]
    assert target_prop["spec"]["channels"]["opacity"] == [
        [0.0, 0.0, "step"], [2.0, 1.0, "step"]
    ]
    assert len([a for a in shot["actions"] if a.get("do") == "to"]) == 2
    assert not result.findings


def test_bridge_rejects_handoff_atomically_if_receiver_ik_fails():
    native = FakePairedContact(fail_actor="bob")
    result = compile_director_to_celstudio_script(
        handoff_plan(), handoff_base_script(), mapping(),
        native_adapter=native, project_root="project",
    )
    shot = result.script["shots"][0]
    assert shot["props"] == []
    assert not [a for a in shot["actions"] if "arm_r_x" in a or "arm_l_x" in a]
    assert any(f["code"] == "celstudio.handoff_ik_rejected" for f in result.findings)


def test_bridge_rejects_handoff_without_registered_prop_asset():
    result = compile_director_to_celstudio_script(
        handoff_plan(), base_script(), mapping(),
        native_adapter=FakePairedContact(), project_root="project",
    )
    assert result.script["shots"][0]["props"] == []
    assert any(f["code"] == "celstudio.handoff_spec_incomplete" for f in result.findings)


def test_bridge_maps_prop_state_events_to_native_hand_anchors():
    plan = director_plan()
    plan["prop_state_events"] = [
        {"event_id": "picked-up", "prop_id": "cup", "time": 0.0,
         "state": "owned_by_actor", "actor_id": "alice", "hand": "right"},
        {"event_id": "transferred", "prop_id": "cup", "time": 1.5,
         "state": "owned_by_actor", "actor_id": "bob", "hand": "left"},
    ]
    result = compile_director_to_celstudio_script(
        plan, handoff_base_script(), mapping()
    )
    props = result.script["shots"][0]["props"]
    assert len(props) == 2
    assert props[0]["spec"]["anchor"] == {"actor": "alice", "point": "hand_r"}
    assert props[1]["spec"]["anchor"] == {"actor": "bob", "point": "hand_l"}
    assert props[0]["spec"]["channels"]["opacity"] == [
        [0.0, 1.0, "step"], [1.5, 0.0, "step"]
    ]
    assert props[1]["spec"]["channels"]["opacity"] == [[0.0, 0.0, "step"], [1.5, 1.0, "step"]]
    assert not result.findings


def test_bridge_does_not_guess_surface_or_two_hand_prop_placement():
    plan = director_plan()
    plan["prop_state_events"] = [
        {"event_id": "placed", "prop_id": "cup", "time": 1.0, "state": "placed_at"},
        {"event_id": "two-handed", "prop_id": "cup", "time": 2.0,
         "state": "owned_by_actor", "actor_id": "alice", "hand": "both"},
    ]
    result = compile_director_to_celstudio_script(
        plan, handoff_base_script(), mapping()
    )
    assert result.script["shots"][0]["props"] == []
    codes = {f["code"] for f in result.findings}
    assert "celstudio.prop_surface_anchor_unsupported" in codes
    assert "celstudio.prop_owner_anchor_incomplete" in codes


def test_director_plan_import_saves_only_after_native_validation():
    from types import SimpleNamespace
    from cinestage.celstudio.director_bridge import import_director_plan_into_episode

    class Adapter:
        def __init__(self):
            self.saved = None
        def load_episode(self, root, episode_id):
            return {"root": "episode-root", "script": base_script(), "revision": 4}
        def validate(self, root, script):
            assert root == "episode-root"
            assert script["shots"][-1]["id"] == "shot-01"
            return []
        def save_episode(self, root, episode_id, script, *, expected_revision):
            self.saved = (root, episode_id, script, expected_revision)
            return SimpleNamespace(script=script, revision=5)

    adapter = Adapter()
    result = import_director_plan_into_episode(
        director_plan(), adapter, "series-root", "ep01", mapping(),
        expected_revision=4,
    )
    assert result["saved"] is True
    assert result["revision"] == 5
    assert result["shot_id"] == "shot-01"
    assert adapter.saved[0:2] == ("series-root", "ep01")
    assert adapter.saved[3] == 4


def test_director_plan_import_refuses_native_diagnostics_without_writing():
    from cinestage.celstudio.director_bridge import (
        DirectorEpisodeImportRejected, import_director_plan_into_episode,
    )

    class Adapter:
        saved = False
        def load_episode(self, root, episode_id):
            return {"root": "episode-root", "script": base_script(), "revision": 4}
        def validate(self, root, script):
            return ["native schema error"]
        def save_episode(self, *args, **kwargs):
            self.saved = True
            raise AssertionError("must not save an invalid native script")

    adapter = Adapter()
    with pytest.raises(DirectorEpisodeImportRejected, match="native CelStudio validation failed"):
        import_director_plan_into_episode(
            director_plan(), adapter, "series-root", "ep01", mapping(),
            expected_revision=4,
        )
    assert adapter.saved is False


def test_director_plan_import_refuses_stale_episode_revision():
    from cinestage.celstudio.director_bridge import (
        DirectorEpisodeImportRejected, import_director_plan_into_episode,
    )

    class Adapter:
        def load_episode(self, root, episode_id):
            return {"root": "episode-root", "script": base_script(), "revision": 5}
        def validate(self, root, script):
            return []
        def save_episode(self, *args, **kwargs):
            raise AssertionError("must not save a stale revision")

    with pytest.raises(DirectorEpisodeImportRejected, match="revision conflict"):
        import_director_plan_into_episode(
            director_plan(), Adapter(), "series-root", "ep01", mapping(),
            expected_revision=4,
        )


def test_bridge_maps_director_coverage_to_native_stage_camera_keys():
    plan = director_plan()
    plan["camera"] = {
        "shot_size": "MCU",
        "coverage_role": "speaker_close_up",
        "composition": {"subject_priority": ["alice"]},
    }
    result = compile_director_to_celstudio_script(plan, base_script(), mapping())
    shot = result.script["shots"][0]
    assert shot["camera"]["x"] == [[0.0, 540.0]]
    assert shot["camera"]["y"] == [[0.0, 430.0]]
    assert shot["camera"]["zoom"][0][1] > 1.0
    assert result.findings == ()


def test_bridge_frames_two_shot_camera_around_both_characters():
    plan = director_plan()
    plan["camera"] = {
        "shot_size": "MS",
        "coverage_role": "two_shot",
        "composition": {"subject_priority": ["alice", "bob"]},
    }
    result = compile_director_to_celstudio_script(plan, base_script(), mapping())
    camera = result.script["shots"][0]["camera"]
    assert camera["x"] == [[0.0, 640.0]]
    assert camera["zoom"][0][1] < 1.0
    assert result.findings == ()


def test_sequence_import_is_atomic_and_requires_approval_for_every_shot():
    from types import SimpleNamespace
    from cinestage.celstudio.director_bridge import (
        DirectorEpisodeImportRejected, import_director_sequence_into_episode,
    )

    first = director_plan()
    first["shot_id"] = "coverage-speaker"
    first["camera"] = {
        "shot_size": "MCU", "coverage_role": "speaker_close_up",
        "composition": {"subject_priority": ["alice"]},
    }
    second = director_plan()
    second["shot_id"] = "coverage-two-shot"
    second["camera"] = {
        "shot_size": "MS", "coverage_role": "two_shot",
        "composition": {"subject_priority": ["alice", "bob"]},
    }

    class Adapter:
        def __init__(self):
            self.saved = None
            self.validations = 0
        def load_episode(self, root, episode_id):
            return {"root": "episode-root", "script": base_script(), "revision": 7}
        def validate(self, root, script):
            self.validations += 1
            assert [shot["id"] for shot in script["shots"]] == [
                "coverage-speaker", "coverage-two-shot"
            ]
            assert all("camera" in shot for shot in script["shots"])
            return []
        def save_episode(self, root, episode_id, script, *, expected_revision):
            self.saved = (root, episode_id, script, expected_revision)
            return SimpleNamespace(script=script, revision=8)

    adapter = Adapter()
    with pytest.raises(DirectorEpisodeImportRejected, match="explicitly approved"):
        import_director_sequence_into_episode(
            [first, second], ["coverage-speaker"], adapter, "series-root",
            "ep01", mapping(), expected_revision=7,
        )
    assert adapter.saved is None

    result = import_director_sequence_into_episode(
        [first, second], ["coverage-speaker", "coverage-two-shot"], adapter,
        "series-root", "ep01", mapping(), expected_revision=7,
    )
    assert result["saved"] is True
    assert result["revision"] == 8
    assert result["shot_ids"] == ["coverage-speaker", "coverage-two-shot"]
    assert adapter.validations == 1
    assert adapter.saved[3] == 7


def test_sequence_import_refuses_partial_save_when_any_shot_has_bridge_findings():
    from cinestage.celstudio.director_bridge import (
        DirectorEpisodeImportRejected, import_director_sequence_into_episode,
    )
    first = director_plan()
    first["shot_id"] = "valid-shot"
    first["camera"] = {
        "shot_size": "MCU", "composition": {"subject_priority": ["alice"]},
    }
    second = director_plan()
    second["shot_id"] = "bad-shot"
    second["camera"] = {
        "shot_size": "MCU", "composition": {"subject_priority": ["ghost"]},
    }

    class Adapter:
        saved = False
        def load_episode(self, root, episode_id):
            return {"root": "episode-root", "script": base_script(), "revision": 1}
        def validate(self, root, script):
            return []
        def save_episode(self, *args, **kwargs):
            self.saved = True
            raise AssertionError("invalid sequence must not be saved")

    adapter = Adapter()
    with pytest.raises(DirectorEpisodeImportRejected, match="requires review"):
        import_director_sequence_into_episode(
            [first, second], ["valid-shot", "bad-shot"], adapter, "series-root",
            "ep01", mapping(), expected_revision=1,
        )
    assert adapter.saved is False


def test_bridge_normalizes_integral_float_fps_for_native_celstudio():
    plan = director_plan()
    plan["fps"] = 24.0
    result = compile_director_to_celstudio_script(plan, base_script(), mapping())
    assert result.script["fps"] == 24
    assert isinstance(result.script["fps"], int)
    assert not result.findings


def test_bridge_rejects_fractional_fps_that_native_celstudio_cannot_represent():
    plan = director_plan()
    plan["fps"] = 23.976
    result = compile_director_to_celstudio_script(plan, base_script(), mapping())
    assert any(item["code"] == "celstudio.fps_non_integer" for item in result.findings)
