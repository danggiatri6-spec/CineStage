import pytest

from cinestage.director.ai_control_adapter import (
    AIControlAdapterError,
    director_sequence_to_manifests,
)
from cinestage.director.compiler_models import ProviderCapabilities
from cinestage.execution.capability_negotiation import negotiate_shot_controls


def _ref(asset_id="hero-v1", actor_id="hero", sha=None):
    return {
        "asset_id": asset_id,
        "role": "character",
        "content_sha256": sha or "a" * 64,
        "uri": f"asset://project/{asset_id}",
        "actor_id": actor_id,
    }


def _shot(shot_id, scene="scene-1", frames=48, actor="hero", size="MCU"):
    return {
        "shot_id": shot_id,
        "scene_id": scene,
        "duration_frames": frames,
        "shot_size": size,
        "director_plan": {
            "scene_id": scene,
            "scene_summary": "A hero enters the room.",
            "participants": [{"actor_id": actor}],
            "camera": {"shot_size": size},
            "beats": [{"action": "Walks into the room.", "dialogue_text": "I am here."}],
            "prop_state_events": [],
            "hard_constraints": [],
        },
    }


def _sequence(shots):
    cursor = 0
    for shot in shots:
        shot["start_frame"] = cursor
        shot["end_frame"] = cursor + shot["duration_frames"]
        cursor = shot["end_frame"]
    return {
        "fps": 24,
        "timeline": {"unit": "frames", "total_frames": cursor},
        "shots": shots,
    }


def test_builds_frame_accurate_manifests_and_same_scene_continuity_chain():
    bindings = {"hero": [_ref()]}
    result = director_sequence_to_manifests(
        _sequence([_shot("s1"), _shot("s2", frames=24), _shot("s3", scene="scene-2")]),
        project_id="p1", episode_id="e1", asset_bindings=bindings,
    )
    assert [m.duration_seconds for m in result] == [2.0, 1.0, 2.0]
    assert result[0].continuity_next_shot_id == "s2"
    assert result[1].continuity_previous_shot_id == "s1"
    assert result[1].continuity_next_shot_id is None
    assert result[2].continuity_group == "scene:scene-2"
    assert result[0].camera.shot_size == "close_up"
    assert "Dialogue (preserve exact wording): I am here." in result[0].prompt


def test_missing_actor_binding_fails_closed():
    with pytest.raises(AIControlAdapterError, match="missing character asset binding"):
        director_sequence_to_manifests(
            _sequence([_shot("s1")]), project_id="p1", episode_id="e1", asset_bindings={},
        )


def test_no_scene_reference_is_invented_when_no_scene_binding_exists():
    result = director_sequence_to_manifests(
        _sequence([_shot("s1")]), project_id="p1", episode_id="e1",
        asset_bindings={"hero": [_ref()]},
    )
    assert [r.role for r in result[0].references] == ["character"]


def test_invalid_sha256_and_empty_uri_are_rejected():
    with pytest.raises(AIControlAdapterError, match="invalid asset binding"):
        director_sequence_to_manifests(
            _sequence([_shot("s1")]), project_id="p1", episode_id="e1",
            asset_bindings={"hero": [_ref(sha="not-a-hash")]},
        )
    bad = _ref()
    bad["uri"] = " "
    with pytest.raises(AIControlAdapterError, match="invalid asset binding"):
        director_sequence_to_manifests(
            _sequence([_shot("s1")]), project_id="p1", episode_id="e1",
            asset_bindings={"hero": [bad]},
        )


def test_actor_binding_must_match_participant_identity():
    with pytest.raises(AIControlAdapterError, match="actor_id mismatch"):
        director_sequence_to_manifests(
            _sequence([_shot("s1")]), project_id="p1", episode_id="e1",
            asset_bindings={"hero": [_ref(actor_id="someone-else")]},
        )


def test_required_controls_flow_into_fail_closed_provider_negotiation():
    manifest = director_sequence_to_manifests(
        _sequence([_shot("s1")]), project_id="p1", episode_id="e1",
        asset_bindings={"hero": [_ref()]},
        required_controls=frozenset({"depth_map_input"}),
    )[0]
    capabilities = ProviderCapabilities(
        provider_id="provider", model_id="model", capability_version="v1",
        supported_modes=("video",), supported_fields=("character_reference",),
        max_duration_seconds=10, supported_fps=(24,), supported_aspect_ratios=("16:9",),
        max_reference_images=4,
    )
    decision = negotiate_shot_controls(manifest, capabilities)
    assert decision.accepted is False
    assert decision.unsupported_required_controls == ("depth_map_input",)


def test_duplicate_shot_ids_are_rejected():
    with pytest.raises(AIControlAdapterError, match="duplicate shot_id"):
        director_sequence_to_manifests(
            _sequence([_shot("s1"), _shot("s1")]), project_id="p1", episode_id="e1",
            asset_bindings={"hero": [_ref()]},
        )



def test_structured_director_camera_events_are_not_misread_as_provider_tokens():
    shot = _shot("s1")
    shot["director_plan"]["camera"]["movement"] = [
        {"type": "pan", "interval": {"start": 0, "end": 1}}
    ]
    result = director_sequence_to_manifests(
        _sequence([shot]), project_id="p1", episode_id="e1",
        asset_bindings={"hero": [_ref()]},
    )
    assert result[0].camera.movement is None


def test_duplicate_participant_actor_ids_are_rejected():
    shot = _shot("s1")
    shot["director_plan"]["participants"] = [
        {"actor_id": "hero"}, {"actor_id": "hero"}
    ]
    with pytest.raises(AIControlAdapterError, match="duplicate participant"):
        director_sequence_to_manifests(
            _sequence([shot]), project_id="p1", episode_id="e1",
            asset_bindings={"hero": [_ref()]},
        )


def test_rejects_gaps_overlaps_and_duration_frame_mismatches():
    sequence = _sequence([_shot("s1"), _shot("s2")])
    sequence["shots"][1]["start_frame"] += 1
    with pytest.raises(AIControlAdapterError, match="gap, overlap"):
        director_sequence_to_manifests(
            sequence, project_id="p1", episode_id="e1",
            asset_bindings={"hero": [_ref()]},
        )


def test_rejects_sequence_that_does_not_cover_declared_timeline():
    sequence = _sequence([_shot("s1")])
    sequence["timeline"]["total_frames"] += 1
    with pytest.raises(AIControlAdapterError, match="exactly cover"):
        director_sequence_to_manifests(
            sequence, project_id="p1", episode_id="e1",
            asset_bindings={"hero": [_ref()]},
        )


def test_requires_explicit_frame_timebase():
    sequence = _sequence([_shot("s1")])
    sequence["timeline"]["unit"] = "seconds"
    with pytest.raises(AIControlAdapterError, match="frame units"):
        director_sequence_to_manifests(
            sequence, project_id="p1", episode_id="e1",
            asset_bindings={"hero": [_ref()]},
        )



def test_adapter_emits_reciprocal_links_only_for_adjacent_same_scene_shots():
    result = director_sequence_to_manifests(
        _sequence([_shot("s1"), _shot("s2"), _shot("s3", scene="scene-2")]),
        project_id="p1", episode_id="e1", asset_bindings={"hero": [_ref()]},
    )
    assert result[0].continuity_next_shot_id == "s2"
    assert result[1].continuity_previous_shot_id == "s1"
    assert result[1].continuity_next_shot_id is None
    assert result[2].continuity_previous_shot_id is None



def test_explicit_asset_bible_references_are_attached_to_the_exact_shot():
    from cinestage.execution.control_manifest import ReferenceAsset

    refs = {
        "s1": (
            ReferenceAsset(
                asset_id="room-v1", role="scene", version_id="room-version",
                content_sha256="b" * 64, uri="https://media.example.test/room",
            ),
            ReferenceAsset(
                asset_id="coat-v1", role="wardrobe", actor_id="hero",
                version_id="coat-version", content_sha256="c" * 64,
                uri="https://media.example.test/coat",
            ),
            ReferenceAsset(
                asset_id="cup-v1", role="prop", version_id="cup-version",
                content_sha256="d" * 64, uri="https://media.example.test/cup",
            ),
        )
    }
    result = director_sequence_to_manifests(
        _sequence([_shot("s1")]), project_id="p1", episode_id="e1",
        asset_bindings={"hero": [_ref()]},
        references_by_shot_id=refs,
    )
    assert {(ref.asset_id, ref.role) for ref in result[0].references} == {
        ("hero-v1", "character"), ("room-v1", "scene"),
        ("coat-v1", "wardrobe"), ("cup-v1", "prop"),
    }


def test_asset_bible_wardrobe_reference_must_belong_to_shot_participant():
    from cinestage.execution.control_manifest import ReferenceAsset

    wardrobe = ReferenceAsset(
        asset_id="coat-v1", role="wardrobe", actor_id="other-actor",
        version_id="coat-version", content_sha256="c" * 64,
        uri="https://media.example.test/coat",
    )
    with pytest.raises(AIControlAdapterError, match="wardrobe wearer is not a shot participant"):
        director_sequence_to_manifests(
            _sequence([_shot("s1")]), project_id="p1", episode_id="e1",
            asset_bindings={"hero": [_ref()]},
            references_by_shot_id={"s1": [wardrobe]},
        )


def test_asset_bible_scene_reference_rejects_multiple_scenes_in_one_shot():
    from cinestage.execution.control_manifest import ReferenceAsset

    refs = [
        ReferenceAsset(
            asset_id=f"room-{suffix}", role="scene", version_id=f"room-{suffix}",
            content_sha256=digest * 64, uri=f"https://media.example.test/room-{suffix}",
        )
        for suffix, digest in (("a", "b"), ("b", "c"))
    ]
    with pytest.raises(AIControlAdapterError, match="at most one scene reference"):
        director_sequence_to_manifests(
            _sequence([_shot("s1")]), project_id="p1", episode_id="e1",
            asset_bindings={"hero": [_ref()]},
            references_by_shot_id={"s1": refs},
        )


def test_asset_bible_references_cannot_target_unknown_shot_ids():
    with pytest.raises(AIControlAdapterError, match="unknown shot IDs"):
        director_sequence_to_manifests(
            _sequence([_shot("s1")]), project_id="p1", episode_id="e1",
            asset_bindings={"hero": [_ref()]},
            references_by_shot_id={"not-in-sequence": []},
        )


def test_shot_rejects_multiple_distinct_character_identity_refs_for_one_actor():
    duplicate = _ref(asset_id="hero-alt-v1", actor_id="hero", sha="e" * 64)
    with pytest.raises(AIControlAdapterError, match="exactly one character identity reference"):
        director_sequence_to_manifests(
            _sequence([_shot("s1")]), project_id="p1", episode_id="e1",
            asset_bindings={"hero": [_ref(), duplicate]},
        )


def test_shot_rejects_explicit_character_identity_for_nonparticipant():
    from cinestage.execution.control_manifest import ReferenceAsset

    extra = ReferenceAsset(
        asset_id="villain-v1", role="character", actor_id="villain",
        version_id="villain-version", content_sha256="f" * 64,
        uri="https://media.example.test/villain",
    )
    with pytest.raises(AIControlAdapterError, match="character reference is not bound to a shot participant"):
        director_sequence_to_manifests(
            _sequence([_shot("s1")]), project_id="p1", episode_id="e1",
            asset_bindings={"hero": [_ref()]},
            references_by_shot_id={"s1": [extra]},
        )


def test_asset_bible_reference_requires_version_pin_and_signed_https_url():
    from cinestage.execution.control_manifest import ReferenceAsset

    no_version = ReferenceAsset(
        asset_id="room-v1", role="scene", content_sha256="b" * 64,
        uri="https://media.example.test/room",
    )
    with pytest.raises(AIControlAdapterError, match="pin an approved asset version"):
        director_sequence_to_manifests(
            _sequence([_shot("s1")]), project_id="p1", episode_id="e1",
            asset_bindings={"hero": [_ref()]},
            references_by_shot_id={"s1": [no_version]},
        )

    insecure = ReferenceAsset(
        asset_id="room-v1", role="scene", version_id="room-version",
        content_sha256="b" * 64, uri="http://media.example.test/room",
    )
    with pytest.raises(AIControlAdapterError, match="signed HTTPS media URL"):
        director_sequence_to_manifests(
            _sequence([_shot("s1")]), project_id="p1", episode_id="e1",
            asset_bindings={"hero": [_ref()]},
            references_by_shot_id={"s1": [insecure]},
        )
