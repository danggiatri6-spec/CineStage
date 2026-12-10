from copy import deepcopy
from types import SimpleNamespace

import pytest

from cinestage.editorial.dialogue import AlignmentStatus, DialogueLine, SpeechAlignment, SpeechTake, TakeReviewStatus
from cinestage.celstudio.speech_bridge import (
    SpeechLipSyncImportRejected,
    import_speech_take_lipsync_into_episode,
)


def line():
    return DialogueLine(
        line_id="line-api", character_id="hero", text="你好",
        locale="zh-CN", voice_profile_id="voice-1",
        start_frame=0, end_frame=48,
    )


def take():
    return SpeechTake(
        take_id="take-api", line_id="line-api",
        media_uri="asset://speech/take-api.wav", content_sha256="d" * 64,
        duration_samples=48000, sample_rate=48000, channels=1,
        voice_profile_revision=1, alignment_status=AlignmentStatus.MANUAL,
        review_status=TakeReviewStatus.APPROVED,
        alignment=(
            SpeechAlignment(start_sample=0, end_sample=12000, label="AA",
                            phoneme="a", viseme="AA"),
            SpeechAlignment(start_sample=12000, end_sample=24000, label="MBP",
                            phoneme="m", viseme="MBP"),
        ),
    )


class FakeAdapter:
    def __init__(self, *, revision=3, actions=None):
        self.revision = revision
        self.script = {
            "fps": 24,
            "shots": [{
                "id": "shot-1", "duration": 4.0,
                "actors": [{"id": "actor-1", "character": "hero"}],
                "actions": deepcopy(actions or []),
            }],
        }
        self.saved = None

    def load_episode(self, root, episode_id):
        return {"revision": self.revision, "script": deepcopy(self.script)}

    def patch_episode_timeline(self, root, episode_id, operations, *, expected_revision):
        assert expected_revision == self.revision
        script = deepcopy(self.script)
        shot = script["shots"][0]
        for operation in operations:
            if operation["type"] == "remove_action":
                shot["actions"].pop(operation["index"])
            else:
                shot["actions"].append(operation["action"])
        self.saved = script
        self.script = deepcopy(script)
        self.revision += 1
        return {"revision": self.revision, "shots": script["shots"]}


def test_episode_import_commits_native_lip_sync_actions_once():
    adapter = FakeAdapter()
    result = import_speech_take_lipsync_into_episode(
        line(), take(), adapter, "series-root", "ep1",
        shot_id="shot-1", actor_id="actor-1", expected_revision=3,
    )
    assert result == {
        "saved": True, "episode_id": "ep1", "shot_id": "shot-1",
        "actor_id": "actor-1", "action_count": 9,
        "replaced_action_count": 0, "revision": 4,
    }
    assert len(adapter.saved["shots"][0]["actions"]) == 9
    assert {item["channel"] for item in adapter.saved["shots"][0]["actions"]} == {
        "mouth_open", "mouth_w", "mouth_round",
    }


def test_episode_import_requires_explicit_replace_for_existing_mouth_keys():
    old = [{"on": "actor-1", "do": "key", "t": 0.0,
            "channel": "mouth_open", "value": 0.2, "ease": "linear"}]
    adapter = FakeAdapter(actions=old)
    with pytest.raises(SpeechLipSyncImportRejected, match="explicit replacement"):
        import_speech_take_lipsync_into_episode(
            line(), take(), adapter, "series-root", "ep1",
            shot_id="shot-1", actor_id="actor-1", expected_revision=3,
        )
    assert adapter.saved is None


def test_episode_import_replaces_only_target_actor_mouth_keys_when_approved():
    old = [
        {"on": "actor-1", "do": "key", "t": 0.0,
         "channel": "mouth_open", "value": 0.2, "ease": "linear"},
        {"on": "actor-2", "do": "key", "t": 0.0,
         "channel": "mouth_open", "value": 0.4, "ease": "linear"},
    ]
    adapter = FakeAdapter(actions=old)
    result = import_speech_take_lipsync_into_episode(
        line(), take(), adapter, "series-root", "ep1",
        shot_id="shot-1", actor_id="actor-1", expected_revision=3,
        replace_existing_mouth_keys=True,
    )
    remaining = adapter.saved["shots"][0]["actions"]
    assert result["replaced_action_count"] == 1
    assert len(remaining) == 10
    assert any(item["on"] == "actor-2" for item in remaining)


def test_episode_import_rejects_wrong_actor_character_and_stale_revision():
    adapter = FakeAdapter()
    with pytest.raises(SpeechLipSyncImportRejected, match="character_id"):
        import_speech_take_lipsync_into_episode(
            line().model_copy(update={"character_id": "villain"}), take(),
            adapter, "series-root", "ep1", shot_id="shot-1",
            actor_id="actor-1", expected_revision=3,
        )
    with pytest.raises(SpeechLipSyncImportRejected, match="revision conflict"):
        import_speech_take_lipsync_into_episode(
            line(), take(), adapter, "series-root", "ep1",
            shot_id="shot-1", actor_id="actor-1", expected_revision=2,
        )
    assert adapter.saved is None


def test_episode_import_refuses_non_native_fps_and_invalid_shot():
    adapter = FakeAdapter()
    adapter.script["fps"] = 23.976
    with pytest.raises(SpeechLipSyncImportRejected, match="integer FPS"):
        import_speech_take_lipsync_into_episode(
            line(), take(), adapter, "series-root", "ep1",
            shot_id="shot-1", actor_id="actor-1", expected_revision=3,
        )
    with pytest.raises(SpeechLipSyncImportRejected, match="exactly one"):
        import_speech_take_lipsync_into_episode(
            line(), take(), adapter, "series-root", "ep1",
            shot_id="missing", actor_id="actor-1", expected_revision=3,
        )


def test_episode_import_requires_explicit_take_approval():
    adapter = FakeAdapter()
    unreviewed = take().model_copy(update={"review_status": TakeReviewStatus.NEEDS_REVIEW})
    with pytest.raises(SpeechLipSyncImportRejected, match="explicitly approved"):
        import_speech_take_lipsync_into_episode(
            line(), unreviewed, adapter, "series-root", "ep1",
            shot_id="shot-1", actor_id="actor-1", expected_revision=3,
        )
    assert adapter.saved is None


def test_episode_import_rejects_line_bound_to_another_shot():
    adapter = FakeAdapter()
    other_shot_line = line().model_copy(update={"shot_id": "shot-2"})
    with pytest.raises(SpeechLipSyncImportRejected, match="different shot"):
        import_speech_take_lipsync_into_episode(
            other_shot_line, take(), adapter, "series-root", "ep1",
            shot_id="shot-1", actor_id="actor-1", expected_revision=3,
        )
    assert adapter.saved is None


def test_episode_import_preserves_other_dialogue_lines_in_the_same_shot():
    adapter = FakeAdapter()
    first_result = import_speech_take_lipsync_into_episode(
        line(), take(), adapter, "series-root", "ep1",
        shot_id="shot-1", actor_id="actor-1", expected_revision=3,
    )
    first_line_actions = deepcopy(adapter.saved["shots"][0]["actions"])
    second_line = DialogueLine(
        line_id="line-api-2", character_id="hero", text="再见",
        locale="zh-CN", voice_profile_id="voice-1",
        start_frame=48, end_frame=96, shot_id="shot-1",
    )
    second_take = take().model_copy(update={"take_id": "take-api-2", "line_id": "line-api-2"})
    second_result = import_speech_take_lipsync_into_episode(
        second_line, second_take, adapter, "series-root", "ep1",
        shot_id="shot-1", actor_id="actor-1", expected_revision=first_result["revision"],
    )
    final_actions = adapter.saved["shots"][0]["actions"]
    first_interval = [a for a in final_actions if a["t"] < 2.0]
    second_interval = [a for a in final_actions if 2.0 <= a["t"] <= 4.0]
    assert first_interval == [a for a in first_line_actions if a["t"] < 2.0]
    assert second_interval
    assert second_result["replaced_action_count"] == 3  # safe neutral start-boundary keys


def test_replacing_one_line_does_not_remove_other_line_mouth_keys():
    old = [
        {"on": "actor-1", "do": "key", "t": 0.5,
         "channel": "mouth_open", "value": 0.4, "ease": "linear"},
        {"on": "actor-1", "do": "key", "t": 3.0,
         "channel": "mouth_open", "value": 0.7, "ease": "linear"},
    ]
    adapter = FakeAdapter(actions=old)
    import_speech_take_lipsync_into_episode(
        line(), take(), adapter, "series-root", "ep1",
        shot_id="shot-1", actor_id="actor-1", expected_revision=3,
        replace_existing_mouth_keys=True,
    )
    retained = adapter.saved["shots"][0]["actions"]
    assert any(item["t"] == 3.0 and item["value"] == 0.7 for item in retained)
    assert not any(item["t"] == 0.5 and item["value"] == 0.4 for item in retained)
