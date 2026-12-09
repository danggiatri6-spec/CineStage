from __future__ import annotations

import json
import shutil
import subprocess
import wave

import pytest

audio = pytest.importorskip("celstudio.v2.audio")
audio_project = pytest.importorskip("celstudio.v2.audio_project")
AudioClip = audio.AudioClip
AudioTimeline = audio.AudioTimeline
AudioTrack = audio.AudioTrack
AudioProjectError = audio_project.AudioProjectError
load_project = audio_project.load_project
save_project = audio_project.save_project
render_project_audio = audio_project.render_project_audio
import_media = audio_project.import_media
edit_project = audio_project.edit_project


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



def test_native_audio_export_muxes_without_reencoding_picture(tmp_path):
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        pytest.skip("FFmpeg and ffprobe are required for the native mux integration test")

    video = tmp_path / "silent.mp4"
    output = tmp_path / "final.mp4"
    subprocess.run([
        ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", "color=c=black:s=160x120:r=24:d=1",
        "-frames:v", "24", "-an", "-c:v", "mpeg4", str(video),
    ], check=True, capture_output=True, text=True)

    media = tmp_path / "music.wav"
    with wave.open(str(media), "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(48000)
        writer.writeframes(b"".join(
            int(5000).to_bytes(2, "little", signed=True) for _ in range(48000)
        ))
    timeline = AudioTimeline(
        fps_num=24,
        tracks=(AudioTrack(clips=(AudioClip(media, 0),)),),
    )
    saved = save_project(tmp_path, timeline, expected_revision=0)

    report = render_project_audio(tmp_path, video, output, duration_frames=24)
    probe = subprocess.run([
        ffprobe, "-v", "error", "-show_streams", "-of", "json", str(output),
    ], check=True, capture_output=True, text=True)
    streams = json.loads(probe.stdout)["streams"]
    video_stream = next(stream for stream in streams if stream["codec_type"] == "video")
    audio_stream = next(stream for stream in streams if stream["codec_type"] == "audio")

    assert saved.revision == report["audio_revision"] == 1
    assert report["audio_samples"] == 48000
    assert video_stream["codec_name"] == "mpeg4"
    assert audio_stream["codec_name"] == "aac"
    assert audio_stream["channels"] == 2


def test_native_celstudio_api_module_loads_with_audio_render_integration():
    from celstudio.v2 import api

    assert api is not None



def test_native_audio_import_normalizes_source_rate_and_owns_project_media(tmp_path):
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        pytest.skip("FFmpeg and ffprobe are required for native audio import")

    source = tmp_path.parent / "upload-source.wav"
    with wave.open(str(source), "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(44100)
        writer.writeframes((1200).to_bytes(2, "little", signed=True) * 4410)

    project_root = tmp_path / "episode"
    project_root.mkdir()
    imported = import_media(
        project_root, source, "audio/imports/dialogue.wav", ffmpeg=ffmpeg
    )
    target = project_root / imported["path"]

    assert target.is_file()
    assert imported["sample_rate"] == 48000
    assert imported["channels"] == 2
    assert imported["encoding"] == "pcm_s16le"
    assert imported["duration_seconds"] == pytest.approx(0.1, abs=0.002)
    with wave.open(str(target), "rb") as reader:
        assert reader.getframerate() == 48000
        assert reader.getnchannels() == 2
        assert reader.getsampwidth() == 2

    with pytest.raises(AudioProjectError, match="already exists"):
        import_media(project_root, source, "audio/imports/dialogue.wav", ffmpeg=ffmpeg)

    with pytest.raises(AudioProjectError, match="safe project-relative"):
        import_media(project_root, source, "../escape.wav", ffmpeg=ffmpeg)



def test_native_waveform_peaks_are_bounded_channel_separated_and_project_scoped(tmp_path):
    media_dir = tmp_path / "audio" / "imports"
    media_dir.mkdir(parents=True)
    media = media_dir / "stereo.wav"
    with wave.open(str(media), "wb") as writer:
        writer.setnchannels(2)
        writer.setsampwidth(2)
        writer.setframerate(48000)
        frames = [
            (1000, -2000), (2000, -1000), (-3000, 4000), (500, 600),
            (1200, -700), (-800, 900), (100, 200), (300, 400),
        ]
        writer.writeframes(b"".join(
            int(v).to_bytes(2, "little", signed=True) for pair in frames for v in pair
        ))

    result = audio_project.waveform_peaks(tmp_path, "audio/imports/stereo.wav", buckets=2)
    assert result["sample_rate"] == 48000
    assert result["channels"] == 2
    assert result["total_samples"] == 8
    assert result["bucket_count"] == 2
    assert result["peaks"][0]["channels"][0]["max"] == pytest.approx(round(2000 / 32768, 6))
    assert result["peaks"][0]["channels"][1]["min"] == pytest.approx(round(-2000 / 32768, 6))
    assert result["peaks"][1]["channels"][0]["min"] == pytest.approx(round(-800 / 32768, 6))

    with pytest.raises(AudioProjectError, match="inside the project"):
        audio_project.waveform_peaks(tmp_path, "../outside.wav")
    with pytest.raises(AudioProjectError, match="between 1 and 4096"):
        audio_project.waveform_peaks(tmp_path, "audio/imports/stereo.wav", buckets=5000)



def test_native_audio_edit_operations_move_trim_split_and_persist_stable_ids(tmp_path):
    media = tmp_path / "source.wav"
    with wave.open(str(media), "wb") as writer:
        writer.setnchannels(2)
        writer.setsampwidth(2)
        writer.setframerate(48000)
        writer.writeframes(b"".join(
            int(1000).to_bytes(2, "little", signed=True) for _ in range(48000 * 2)
        ))
    track_id = "track-main"
    clip_id = "clip-main"
    timeline = AudioTimeline(
        fps_num=24,
        tracks=(AudioTrack(
            track_id=track_id,
            clips=(AudioClip(path=media, start_frame=0, clip_id=clip_id),),
        ),),
    )
    initial = save_project(tmp_path, timeline, expected_revision=0)
    moved = edit_project(tmp_path, [
        {"type": "move_clip", "track_id": track_id, "clip_id": clip_id, "start_frame": 12},
        {"type": "set_clip", "track_id": track_id, "clip_id": clip_id,
         "gain_db": -6.0, "fade_in_frames": 3, "fade_out_frames": 4},
    ], expected_revision=initial.revision)
    assert moved.revision == 2
    stored = load_project(tmp_path)
    clip = stored.timeline.tracks[0].clips[0]
    assert clip.clip_id == clip_id
    assert clip.start_frame == 12
    assert clip.gain_db == -6.0
    assert clip.fade_in_frames == 3

    split = edit_project(tmp_path, [
        {"type": "split_clip", "track_id": track_id, "clip_id": clip_id, "at_frame": 24}
    ], expected_revision=2)
    assert split.revision == 3
    clips = load_project(tmp_path).timeline.tracks[0].clips
    assert len(clips) == 2
    assert clips[0].clip_id == clip_id
    assert clips[1].clip_id != clip_id
    assert clips[1].start_frame == 24
    assert clips[0].source_out_sample == clips[1].source_in_sample


def test_native_audio_edit_operations_reject_invalid_and_stale_edits(tmp_path):
    media = tmp_path / "source.wav"
    with wave.open(str(media), "wb") as writer:
        writer.setnchannels(2)
        writer.setsampwidth(2)
        writer.setframerate(48000)
        writer.writeframes(b"\x00\x00\x00\x00" * 4800)
    timeline = AudioTimeline(fps_num=24, tracks=(AudioTrack(
        clips=(AudioClip(path=media, start_frame=0),)),))
    save_project(tmp_path, timeline, expected_revision=0)
    with pytest.raises(AudioProjectError, match="revision conflict"):
        edit_project(tmp_path, [{"type": "add_track"}], expected_revision=0)
    with pytest.raises(AudioProjectError, match="unsupported"):
        edit_project(tmp_path, [{"type": "teleport_clip"}], expected_revision=1)



def test_native_audio_edit_operations_reject_duplicate_ids(tmp_path):
    with pytest.raises(ValueError, match="track IDs"):
        save_project(tmp_path, AudioTimeline(
            fps_num=24,
            tracks=(AudioTrack(track_id="same"), AudioTrack(track_id="same")),
        ), expected_revision=0)



def test_native_audio_history_undo_redo_are_revisioned_and_bounded(tmp_path):
    media = tmp_path / "history.wav"
    with wave.open(str(media), "wb") as writer:
        writer.setnchannels(2)
        writer.setsampwidth(2)
        writer.setframerate(48000)
        writer.writeframes(b"\x00\x00\x00\x00" * 48000)
    timeline = AudioTimeline(fps_num=24, tracks=(AudioTrack(
        track_id="track-history",
        clips=(AudioClip(path=media, start_frame=0, clip_id="clip-history"),),
    ),))
    save_project(tmp_path, timeline, expected_revision=0)
    edited = edit_project(tmp_path, [{
        "type": "move_clip", "track_id": "track-history",
        "clip_id": "clip-history", "start_frame": 24,
    }], expected_revision=1)
    assert edited.revision == 2
    undone = audio_project.restore_history(tmp_path, "undo", expected_revision=2)
    assert undone.revision == 3
    assert load_project(tmp_path).timeline.tracks[0].clips[0].start_frame == 0
    redone = audio_project.restore_history(tmp_path, "redo", expected_revision=3)
    assert redone.revision == 4
    assert load_project(tmp_path).timeline.tracks[0].clips[0].start_frame == 24
    with pytest.raises(AudioProjectError, match="revision conflict"):
        audio_project.restore_history(tmp_path, "undo", expected_revision=2)



def test_native_audio_edit_batch_rolls_back_when_later_operation_is_invalid(tmp_path):
    media = tmp_path / "rollback.wav"
    with wave.open(str(media), "wb") as writer:
        writer.setnchannels(2)
        writer.setsampwidth(2)
        writer.setframerate(48000)
        writer.writeframes(b"\x00\x00\x00\x00" * 4800)
    timeline = AudioTimeline(fps_num=24, tracks=(AudioTrack(
        track_id="track-rollback",
        clips=(AudioClip(path=media, start_frame=0, clip_id="clip-rollback"),),
    ),))
    save_project(tmp_path, timeline, expected_revision=0)
    with pytest.raises(AudioProjectError, match="unsupported"):
        edit_project(tmp_path, [
            {"type": "move_clip", "track_id": "track-rollback",
             "clip_id": "clip-rollback", "start_frame": 48},
            {"type": "not_a_real_operation"},
        ], expected_revision=1)
    unchanged = load_project(tmp_path)
    assert unchanged.revision == 1
    assert unchanged.timeline.tracks[0].clips[0].start_frame == 0
