import pytest

from cinestage.director.screenplay_planner import (
    ScreenplayPlanningError,
    plan_screenplay,
)


def screenplay():
    return {
        "screenplay_id": "pilot",
        "scenes": [{
            "scene_id": "kitchen",
            "set_id": "kitchen_set",
            "characters": ["alice", "bob"],
            "beats": [
                {"type": "dialogue", "speaker": "alice", "text": "Where were you last night?"},
                {"type": "dialogue", "speaker": "bob", "text": "I was at home.", "duration_seconds": 2.0},
                {"type": "action", "actor_id": "alice", "text": "Alice puts the key on the table.", "duration_seconds": 1.5},
            ],
        }],
    }


def test_plans_one_reviewable_director_shot_per_script_beat():
    result = plan_screenplay(screenplay())
    assert result["status"] == "review_required"
    assert len(result["plans"]) == 3
    first = result["plans"][0]
    assert first["status"] == "review_required"
    assert first["shot_id"]
    assert first["timebase"]["fps"] == 24.0
    assert first["beats"][0]["dialogue_text"] == "Where were you last night?"
    assert first["performances"][0]["actor_id"] == "alice"
    emotional = screenplay()
    emotional["scenes"][0]["beats"][0]["emotion"] = "anxious"
    emotional_plan = plan_screenplay(emotional)["plans"][0]
    assert emotional_plan["performances"][0]["emotional_state"] == "anxious"
    assert first["performances"][1]["gaze_target"]["entity"]["entity_id"] == "alice"
    assert first["constraints"][0]["status"] == "unresolved"
    roles = [item["coverage_role"] for item in first["coverage_options"]]
    assert roles == ["speaker_close_up", "listener_reaction", "two_shot"]
    assert first["coverage_options"][0]["dialogue_owner"] == "alice"
    assert first["coverage_options"][1]["recommended"] is False
    assert result["plans"][2]["coverage_options"][0]["coverage_role"] == "action_master"


def test_dialogue_duration_is_deterministic_and_configurable():
    script = screenplay()
    script["scenes"][0]["beats"] = [{"type": "dialogue", "speaker": "alice", "text": "one two three four five six"}]
    normal = plan_screenplay(script, words_per_second=2.0, pause_seconds=0.5)
    faster = plan_screenplay(script, words_per_second=4.0, pause_seconds=0.5)
    assert normal["plans"][0]["timebase"]["duration"] == 3.5
    assert faster["plans"][0]["timebase"]["duration"] == 2.0


def test_rejects_missing_scene_characters_and_unknown_speaker():
    script = screenplay()
    script["scenes"][0]["beats"][0]["speaker"] = "unknown"
    with pytest.raises(ScreenplayPlanningError, match="unknown actors"):
        plan_screenplay(script)


def test_rejects_invalid_fps_and_duplicate_shot_ids():
    with pytest.raises(ScreenplayPlanningError, match="fps"):
        plan_screenplay(screenplay(), fps=0)
    script = screenplay()
    script["scenes"][0]["beats"][1]["shot_id"] = script["scenes"][0]["beats"][0].get("shot_id", "same")
    script["scenes"][0]["beats"][0]["shot_id"] = "same"
    script["scenes"][0]["beats"][1]["shot_id"] = "same"
    with pytest.raises(ScreenplayPlanningError, match="duplicate"):
        plan_screenplay(script)


def test_generated_director_plan_compiles_through_native_celstudio_bridge():
    from cinestage.celstudio.director_bridge import (
        CelStudioDirectorMapping, CelStudioProjection,
        compile_director_to_celstudio_script,
    )

    plan = plan_screenplay(screenplay())["plans"][0]
    native_project = {
        "schema_version": 2, "kind": "script", "id": "pilot", "fps": 24,
        "width": 1920, "height": 1080,
        "characters": {"alice_rig": {}, "bob_rig": {}},
        "sets": {"kitchen_set": {}}, "props": {}, "shots": [],
    }
    mapping = CelStudioDirectorMapping(
        set_name="kitchen_set",
        character_by_actor={"alice": "alice_rig", "bob": "bob_rig"},
        projection=CelStudioProjection(
            pixels_per_meter=100, origin_x=640, ground_y=600,
            screen_right_axis="x", depth_axis="z",
        ),
    )
    compiled = compile_director_to_celstudio_script(plan, native_project, mapping)
    assert not compiled.findings
    assert compiled.script["shots"][0]["id"] == plan["shot_id"]
    assert len(compiled.script["shots"][0]["actors"]) == 2
