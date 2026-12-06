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
    assert "celstudio.hand_ik_not_yet_mapped" in codes
    assert "celstudio.contact_solver_required" in codes


def test_bridge_rejects_unknown_character_asset_mapping():
    bad = CelStudioDirectorMapping(
        set_name="room", character_by_actor={"alice": "alice_rig", "bob": "not-in-project"},
        projection=mapping().projection,
    )
    with pytest.raises(ValueError, match="not in base project"):
        compile_director_to_celstudio_script(director_plan(), base_script(), bad)
