import pytest

from cinestage.director.continuity import validate_film_continuity


def shot(shot_id, *, actor_version="char-v1", axis_side="A", prop_events=None):
    return {
        "shot_id": shot_id, "scene_id": "scene-1",
        "participants": [{"actor_id": "alice", "character_version_id": actor_version}],
        "blocking": [{"actor_id": "alice", "character_version_id": actor_version}],
        "camera": {"axis_id": "axis-1", "axis_side": axis_side},
        "prop_state_events": prop_events or [],
    }


def event(time, state="owned_by_actor", actor="alice", **extra):
    return {"event_id": f"e-{time}", "prop_id": "phone", "time": time,
            "state": state, "actor_id": actor, "hand": "right", **extra}


def codes(findings):
    return {item.code for item in findings}


def test_same_character_asset_and_axis_have_no_findings():
    findings = validate_film_continuity([shot("s1"), shot("s2")])
    assert findings == []


def test_character_asset_version_change_is_an_error():
    findings = validate_film_continuity([shot("s1"), shot("s2", actor_version="char-v2")])
    assert "continuity.character_asset_changed" in codes(findings)


def test_prop_owner_carries_across_shot_boundary():
    first = shot("s1", prop_events=[event(0), event(4)])
    second = shot("s2", prop_events=[event(0)])
    assert "continuity.prop_state_discontinuity" not in codes(validate_film_continuity([first, second]))


def test_prop_owner_change_without_handoff_is_an_error():
    first = shot("s1", prop_events=[event(0), event(4)])
    second = shot("s2", prop_events=[event(0, actor="bob")])
    assert "continuity.prop_state_discontinuity" in codes(validate_film_continuity([first, second]))


def test_prop_missing_zero_time_state_is_a_warning():
    first = shot("s1", prop_events=[event(0), event(4)])
    second = shot("s2", prop_events=[event(1)])
    assert "continuity.prop_initial_state_missing" in codes(validate_film_continuity([first, second]))


def test_camera_axis_crossing_is_flagged_within_same_scene():
    findings = validate_film_continuity([shot("s1", axis_side="A"), shot("s2", axis_side="B")])
    assert "continuity.camera_axis_crossing" in codes(findings)


def test_axis_side_change_is_not_compared_across_scenes():
    first, second = shot("s1", axis_side="A"), shot("s2", axis_side="B")
    second["scene_id"] = "scene-2"
    assert "continuity.camera_axis_crossing" not in codes(validate_film_continuity([first, second]))


def test_blocking_character_version_conflict_is_reported():
    item = shot("s1")
    item["blocking"][0]["character_version_id"] = "other-version"
    assert "continuity.character_version_conflict" in codes(validate_film_continuity([item]))

def test_prop_omitted_from_next_shot_is_not_silently_dropped():
    first = shot("s1", prop_events=[event(0), event(4)])
    second = shot("s2")
    assert "continuity.prop_initial_state_missing" in codes(validate_film_continuity([first, second]))


def test_explicit_unassigned_state_allows_prop_to_leave_scene():
    first = shot("s1", prop_events=[event(0), event(4)])
    second = shot("s2", prop_events=[event(0, state="unassigned", actor=None)])
    assert "continuity.prop_initial_state_missing" not in codes(validate_film_continuity([first, second]))
    assert "continuity.prop_state_discontinuity" not in codes(validate_film_continuity([first, second]))


def test_explicit_placed_prop_state_allows_prop_to_leave_actor_hand():
    first = shot("s1", prop_events=[event(0), event(4)])
    second = shot("s2", prop_events=[event(0, state="placed_at", actor=None, anchor_id="table-center")])
    assert "continuity.prop_initial_state_missing" not in codes(validate_film_continuity([first, second]))
    assert "continuity.prop_state_discontinuity" not in codes(validate_film_continuity([first, second]))
