from __future__ import annotations

import json

import pytest

audio = pytest.importorskip("celstudio.v2.audio")
audio_project = pytest.importorskip("celstudio.v2.audio_project")
AudioClip = audio.AudioClip
AudioTimeline = audio.AudioTimeline
AudioTrack = audio.AudioTrack
AudioProjectError = audio_project.AudioProjectError
load_project = audio_project.load_project
save_project = audio_project.save_project


def test_audio_project_round_trip_and_independent_revision(tmp_path):
    media_dir = tmp_path / "audio"
    media_dir.mkdir()
    media = media_dir / "dialogue.wav"
    media.write_bytes(b"wav-fixture")
    timeline = AudioTimeline(
        fps_num=30000,
        fps_den=1001,
        sample_rate=48000,
        channels=2,
        tracks=(AudioTrack(
            gain_db=-3.0,
            clips=(AudioClip(
                media, start_frame=90, source_in_sample=12,
                source_out_sample=1200, gain_db=-2.0, pan=-0.25,
                fade_in_frames=10, fade_out_frames=20,
            ),),
        ),),
    )

    first = save_project(tmp_path, timeline, expected_revision=0)
    assert first.revision == 1
    stored = json.loads((tmp_path / "audio.json").read_text())
    assert stored["tracks"][0]["clips"][0]["path"] == "audio/dialogue.wav"

    loaded = load_project(tmp_path)
    assert loaded.revision == 1
    assert loaded.timeline.fps_num == 30000
    assert loaded.timeline.fps_den == 1001
    assert loaded.timeline.tracks[0].clips[0].path == media.resolve()
    assert loaded.timeline.tracks[0].clips[0].fade_out_frames == 20

    second = save_project(tmp_path, loaded.timeline, expected_revision=1)
    assert second.revision == 2
    assert (tmp_path / "audio.previous.json").is_file()
    assert load_project(tmp_path).revision == 2


def test_audio_project_rejects_stale_revision_and_external_media(tmp_path):
    media = tmp_path / "inside.wav"
    media.write_bytes(b"wav-fixture")
    timeline = AudioTimeline(
        fps_num=24,
        tracks=(AudioTrack(clips=(AudioClip(media, 0),)),),
    )
    save_project(tmp_path, timeline, expected_revision=0)
    with pytest.raises(AudioProjectError, match="revision conflict"):
        save_project(tmp_path, timeline, expected_revision=0)

    external = tmp_path.parent / "outside.wav"
    external.write_bytes(b"wav-fixture")
    unsafe = AudioTimeline(
        fps_num=24,
        tracks=(AudioTrack(clips=(AudioClip(external, 0),)),),
    )
    with pytest.raises(AudioProjectError, match="inside the project"):
        save_project(tmp_path, unsafe, expected_revision=1)


def test_audio_project_load_rejects_path_traversal(tmp_path):
    (tmp_path / "audio.json").write_text(json.dumps({
        "schema_version": 1,
        "revision": 1,
        "fps_num": 24,
        "fps_den": 1,
        "sample_rate": 48000,
        "channels": 2,
        "tracks": [{"clips": [{"path": "../outside.wav", "start_frame": 0}]}],
    }))
    with pytest.raises(AudioProjectError, match="inside the project"):
        load_project(tmp_path)
