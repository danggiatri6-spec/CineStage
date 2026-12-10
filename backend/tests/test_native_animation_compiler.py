import copy

import pytest

from cinestage.celstudio.director_bridge import CelStudioDirectorMapping, CelStudioProjection
from cinestage.celstudio.native_animation_compiler import NativeAnimationCompiler
from cinestage.director.compiler_models import DirectorPlan


def plan(**overrides):
    values = dict(
        plan_version="1", compiler_version="1", intent_id="intent-1",
        intent_revision_id="rev-1", intent_sha256="a" * 64,
        task_mode="keyframe", duration_seconds=4, fps=24,
        aspect_ratio="16:9", resolution="1080p", shot_id="shot-1",
        scene_summary="A character reacts to a sound.",
        participants=({"actor_id": "hero"},),
        blocking=({
            "actor_id": "hero",
            "root_transform": {
                "position": {"x": 0, "y": 0, "z": 0},
                "rotation": {"x": 0, "y": 0.7071067811865475, "z": 0, "w": 0.7071067811865476},
            },
            "path": [{
                "time": 1.0,
                "transform": {"position": {"x": 1, "y": 0, "z": 0}},
            }],
        },),
        performances=({"actor_id": "hero", "emotional_state": "surprise"},),
        interactions=(), prop_state_events=(), scene_anchors=(),
        camera={}, beats=(), hard_constraints=(), soft_constraints=(),
        asset_references=(), continuity_requirements=(),
    )
    values.update(overrides)
    return DirectorPlan(**values)


def mapping():
    return CelStudioDirectorMapping(
        set_name="room",
        character_by_actor={"hero": "hero-rig"},
        projection=CelStudioProjection(
            pixels_per_meter=100, origin_x=500, ground_y=700,
        ),
    )


def base_script():
    return {
        "fps": 24,
        "characters": {"hero-rig": {}},
        "sets": {"room": {}},
        "shots": [],
    }


def test_compiles_explicit_blocking_and_emotion_to_native_script_without_mutating_input():
    original = base_script()
    snapshot = copy.deepcopy(original)
    result = NativeAnimationCompiler().compile(plan(), original, mapping())

    assert original == snapshot
    assert result.shot_id == "shot-1"
    assert result.action_count == 2
    shot = result.script["shots"][0]
    assert shot["actors"][0]["character"] == "hero-rig"
    assert shot["actions"][0]["do"] == "to"
    assert shot["actions"][1]["do"] == "face"
    assert result.validated_by_native_runtime is False


def test_requires_native_keyframe_or_hybrid_route():
    with pytest.raises(ValueError, match="keyframe or hybrid"):
        NativeAnimationCompiler().compile(
            plan(task_mode="video"), base_script(), mapping()
        )


def test_requires_explicit_actor_binding_and_never_guesses():
    bad_mapping = CelStudioDirectorMapping(
        set_name="room", character_by_actor={},
        projection=CelStudioProjection(100, 500, 700),
    )
    with pytest.raises(ValueError, match="Missing explicit CelStudio character mapping"):
        NativeAnimationCompiler().compile(plan(), base_script(), bad_mapping)


def test_native_adapter_validates_generated_script_and_catalogue():
    class Adapter:
        def action_catalogue(self):
            return {"verbs": {"to": {}, "face": {}}, "channels": {},
                    "expressions": [], "eases": []}

        def validate(self, root, script):
            assert root == "/project"
            assert script["shots"][0]["id"] == "shot-1"
            return []

    result = NativeAnimationCompiler().compile(
        plan(), base_script(), mapping(),
        native_adapter=Adapter(), project_root="/project",
    )
    assert result.validated_by_native_runtime is True
    assert not result.findings


def test_catalogue_mismatch_is_reported_without_silent_action_rewrite():
    class Adapter:
        def action_catalogue(self):
            return {"verbs": {"to": {}}, "channels": {},
                    "expressions": [], "eases": []}

        def validate(self, root, script):
            return []

    result = NativeAnimationCompiler().compile(
        plan(), base_script(), mapping(),
        native_adapter=Adapter(), project_root="/project",
    )
    assert any(f["code"] == "celstudio.native_verb_unavailable" for f in result.findings)
    assert result.script["shots"][0]["actions"][-1]["do"] == "face"



def test_compiles_time_coded_gaze_event_to_native_look_at():
    hero = plan().blocking[0]
    sidekick = {
        "actor_id": "sidekick",
        "root_transform": {
            "position": {"x": 2, "y": 0, "z": 0},
            "rotation": {"x": 0, "y": 0.7071067811865475, "z": 0, "w": 0.7071067811865476},
        },
        "path": [],
    }
    timed_performance = {
        "actor_id": "hero",
        "emotional_state": "surprise",
        "gaze_events": [{
            "type": "look_at",
            "interval": {"start": 1.0, "end": 2.0},
            "target": {"entity": {"entity_id": "sidekick"}},
            "transition_seconds": 0.4,
        }],
    }
    two_actor_plan = plan(
        participants=({"actor_id": "hero"}, {"actor_id": "sidekick"}),
        blocking=(hero, sidekick),
        performances=(timed_performance,),
    )
    two_actor_mapping = CelStudioDirectorMapping(
        set_name="room",
        character_by_actor={"hero": "hero-rig", "sidekick": "sidekick-rig"},
        projection=CelStudioProjection(100, 500, 700),
    )
    script = base_script()
    script["characters"]["sidekick-rig"] = {}

    result = NativeAnimationCompiler().compile(two_actor_plan, script, two_actor_mapping)
    look_actions = [
        action for action in result.script["shots"][0]["actions"]
        if action["do"] == "look_at" and action["t"] == 1.0
    ]
    assert len(look_actions) == 1
    assert look_actions[0]["on"] == "hero"
    assert look_actions[0]["dur"] == 0.4
    assert look_actions[0]["target"] == [700.0, 700.0]


def test_timed_gaze_outside_shot_is_review_finding_not_silently_clamped():
    timed_performance = {
        "actor_id": "hero",
        "gaze_events": [{
            "type": "look_at",
            "interval": {"start": 3.5, "end": 4.5},
            "target": {"entity": {"entity_id": "hero"}},
        }],
    }
    result = NativeAnimationCompiler().compile(
        plan(performances=(timed_performance,)), base_script(), mapping()
    )
    assert any(
        finding["code"] == "celstudio.gaze_event_time_invalid"
        for finding in result.findings
    )



def test_compiles_time_coded_expression_events_to_native_face_actions():
    performance = {
        "actor_id": "hero",
        "emotional_state": "neutral",
        "expression_events": [{
            "interval": {"start": 1.2, "end": 2.0},
            "expression": "worried",
            "transition_seconds": 0.3,
        }],
    }
    result = NativeAnimationCompiler().compile(
        plan(performances=(performance,)), base_script(), mapping()
    )
    face_actions = [
        action for action in result.script["shots"][0]["actions"]
        if action["do"] == "face" and action.get("name") == "worried"
    ]
    assert len(face_actions) == 1
    assert face_actions[0]["t"] == 1.2
    assert face_actions[0]["dur"] == 0.3


def test_rejects_unknown_expression_without_inventing_a_mapping():
    performance = {
        "actor_id": "hero",
        "expression_events": [{
            "interval": {"start": 1.0, "end": 2.0},
            "expression": "panic_extreme",
        }],
    }
    result = NativeAnimationCompiler().compile(
        plan(performances=(performance,)), base_script(), mapping()
    )
    assert any(
        finding["code"] == "celstudio.expression_event_unmapped"
        for finding in result.findings
    )
    assert not any(
        action.get("name") == "panic_extreme"
        for action in result.script["shots"][0]["actions"]
    )


def test_expression_transition_must_fit_inside_declared_interval():
    performance = {
        "actor_id": "hero",
        "expression_events": [{
            "interval": {"start": 1.0, "end": 1.5},
            "expression": "surprise",
            "transition_seconds": 0.8,
        }],
    }
    result = NativeAnimationCompiler().compile(
        plan(performances=(performance,)), base_script(), mapping()
    )
    assert any(
        finding["code"] == "celstudio.expression_event_transition_invalid"
        for finding in result.findings
    )
