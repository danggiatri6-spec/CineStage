import pytest

from cinestage.director.execution_package import ShotPackageError, attach_shot_manifests


def _manifest(shot_id: str, duration: float = 2.0):
    return {
        "schema_version": 1,
        "project_id": "project-1",
        "episode_id": "episode-1",
        "shot_id": shot_id,
        "duration_seconds": duration,
        "prompt": f"Shot {shot_id}",
        "camera": {"frame_rate": 24, "aspect_ratio": "16:9"},
        "motion": {"strength": 1},
        "references": [],
        "required_controls": [],
    }


def _plan():
    return {
        "plan": {"intent_id": "intent-1"},
        "routes": [{
            "route": "video",
            "enabled": True,
            "prompt_package": {
                "route": "video",
                "task_parameters": {"duration_seconds": 4, "fps": 24},
            },
        }],
    }


def test_attach_shot_manifests_to_compiled_video_package():
    original = _plan()
    result = attach_shot_manifests(original, [_manifest("shot-1"), _manifest("shot-2")])
    package = result["routes"][0]["prompt_package"]
    assert [item["shot_id"] for item in package["shot_control_manifests"]] == ["shot-1", "shot-2"]
    assert "shot_control_manifests" not in original["routes"][0]["prompt_package"]


def test_shot_package_rejects_duration_gap_and_duplicate_ids():
    with pytest.raises(ShotPackageError, match="durations do not cover"):
        attach_shot_manifests(_plan(), [_manifest("shot-1", 1.0)])
    with pytest.raises(ShotPackageError, match="IDs must be unique"):
        attach_shot_manifests(_plan(), [_manifest("same"), _manifest("same")])


def test_shot_package_rejects_mixed_episode_and_disabled_route():
    second = _manifest("shot-2")
    second["episode_id"] = "episode-2"
    with pytest.raises(ShotPackageError, match="one project and episode"):
        attach_shot_manifests(_plan(), [_manifest("shot-1"), second])

    plan = _plan()
    plan["routes"][0]["enabled"] = False
    with pytest.raises(ShotPackageError, match="not enabled"):
        attach_shot_manifests(plan, [_manifest("shot-1", 4.0)])
