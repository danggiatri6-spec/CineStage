import copy
import pytest
from cinestage.director.screenplay_planner import plan_screenplay
from cinestage.director.scene_coverage import SceneCoverageError, build_scene_coverage

def screenplay():
    return {"screenplay_id": "coverage-test", "scenes": [{
        "scene_id": "kitchen", "set_id": "kitchen", "characters": ["alice", "bob"],
        "beats": [
            {"type": "dialogue", "speaker": "alice", "text": "Where were you?", "duration_seconds": 3.0},
            {"type": "action", "actor_id": "alice", "text": "Alice puts down the cup.", "duration_seconds": 1.0},
        ],
    }]}

def test_builds_ordered_multishot_timeline_with_continuous_dialogue_audio():
    planned = plan_screenplay(screenplay(), fps=24)
    sequence = build_scene_coverage(planned)
    dialogue_shots = sequence["shots"][:3]
    assert [item["coverage_role"] for item in dialogue_shots] == ["speaker_close_up", "listener_reaction", "two_shot"]
    assert [item["shot_size"] for item in dialogue_shots] == ["MCU", "CU", "MS"]
    assert len(sequence["shots"]) == 4
    assert sequence["timeline"]["total_frames"] == 96
    assert sequence["timeline"]["duration_seconds"] == 4.0
    assert sum(item["duration_frames"] for item in dialogue_shots) == 72
    assert all(item["audio"]["policy"] == "continuous_source" for item in dialogue_shots)
    assert all(item["audio"]["source_shot_id"] == planned["plans"][0]["shot_id"] for item in dialogue_shots)
    assert len({item["shot_id"] for item in sequence["shots"]}) == 4
    assert sequence["shots"][0]["director_plan"]["camera"]["composition"]["subject_priority"] == ["alice"]

def test_frame_allocation_is_deterministic_and_exact():
    planned = plan_screenplay(screenplay(), fps=25)
    first, second = build_scene_coverage(planned), build_scene_coverage(planned)
    assert first == second
    assert sum(item["duration_frames"] for item in first["shots"]) == 100
    assert first["timeline"]["total_frames"] == 100
    assert all(item["duration_frames"] >= 1 for item in first["shots"])

def test_director_can_select_a_subset_and_order_of_coverage():
    planned = plan_screenplay(screenplay())
    source_id = planned["plans"][0]["shot_id"]
    result = build_scene_coverage(planned, selections={source_id: ["two_shot", "speaker_close_up"]})
    assert [item["coverage_role"] for item in result["shots"][:2]] == ["two_shot", "speaker_close_up"]
    assert len(result["shots"]) == 3

def test_rejects_unknown_roles_and_too_many_cuts_for_short_beats():
    planned = plan_screenplay(screenplay())
    source_id = planned["plans"][0]["shot_id"]
    with pytest.raises(SceneCoverageError, match="unavailable coverage roles"):
        build_scene_coverage(planned, selections={source_id: ["extreme_close_up"]})
    short = copy.deepcopy(planned)
    short["plans"][0]["duration_seconds"] = 0.05
    short["plans"][0]["timebase"]["duration"] = 0.05
    with pytest.raises(SceneCoverageError, match="select fewer shots"):
        build_scene_coverage(short)
