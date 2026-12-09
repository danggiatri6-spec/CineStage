from __future__ import annotations

import wave

import pytest

audio = pytest.importorskip("celstudio.v2.audio")
AudioClip = audio.AudioClip
AudioTimeline = audio.AudioTimeline
AudioTrack = audio.AudioTrack
frame_to_sample = audio.frame_to_sample
mixdown = audio.mixdown


def write_wav(path, values, *, rate=48000, channels=1, width=2):
    with wave.open(str(path), "wb") as writer:
        writer.setnchannels(channels)
        writer.setsampwidth(width)
        writer.setframerate(rate)
        if width == 2:
            writer.writeframes(b"".join(
                int(value).to_bytes(2, "little", signed=True) for value in values
            ))
        else:
            writer.writeframes(bytes(values))


def read_wav(path):
    with wave.open(str(path), "rb") as reader:
        return reader.getparams(), reader.readframes(reader.getnframes())


def test_frame_to_sample_uses_rational_clock_and_rounds_ties_up():
    assert frame_to_sample(30000, 30000, 1001, 48000) == 48048000
    assert frame_to_sample(1, 2, 1, 1) == 1
    with pytest.raises(ValueError):
        frame_to_sample(-1, 24, 1, 48000)


def test_mixdown_places_pcm16_audio_on_frame_timeline(tmp_path):
    source = tmp_path / "voice.wav"
    output = tmp_path / "mix.wav"
    write_wav(source, [12000] * 48000)
    timeline = AudioTimeline(
        fps_num=24,
        tracks=(AudioTrack(clips=(AudioClip(source, start_frame=24),)),),
    )

    report = mixdown(timeline, output, duration_frames=48)
    params, raw = read_wav(output)
    assert params.nchannels == 2
    assert params.framerate == 48000
    assert params.nframes == 96000
    assert report.duration_samples == 96000
    assert report.clip_count == 1
    assert raw[:48000 * 2 * 2] == bytes(48000 * 2 * 2)
    assert int.from_bytes(raw[48000 * 2 * 2:48000 * 2 * 2 + 2], "little", signed=True) > 0


def test_mixdown_applies_gain_and_saturates_overlapping_tracks(tmp_path):
    source = tmp_path / "hot.wav"
    output = tmp_path / "mix.wav"
    write_wav(source, [30000] * 100)
    timeline = AudioTimeline(
        fps_num=48000,
        sample_rate=48000,
        channels=1,
        tracks=(
            AudioTrack(clips=(AudioClip(source, 0),)),
            AudioTrack(clips=(AudioClip(source, 0),)),
        ),
    )
    report = mixdown(timeline, output, duration_frames=100)
    _, raw = read_wav(output)
    assert report.clipped_values > 0
    assert int.from_bytes(raw[:2], "little", signed=True) == 32767


def test_mixdown_fades_and_respects_muted_tracks(tmp_path):
    source = tmp_path / "tone.wav"
    output = tmp_path / "mix.wav"
    write_wav(source, [16000] * 48000)
    timeline = AudioTimeline(
        fps_num=48000,
        sample_rate=48000,
        channels=1,
        tracks=(
            AudioTrack(clips=(AudioClip(source, 0, fade_in_frames=48000),)),
            AudioTrack(muted=True, clips=(AudioClip(source, 0),)),
        ),
    )
    mixdown(timeline, output, duration_frames=48000)
    _, raw = read_wav(output)
    first = int.from_bytes(raw[:2], "little", signed=True)
    middle = int.from_bytes(raw[len(raw) // 2:len(raw) // 2 + 2], "little", signed=True)
    assert first == 0
    assert middle > first


def test_mixdown_rejects_sample_rate_mismatch_and_unsupported_width(tmp_path):
    source = tmp_path / "wrong-rate.wav"
    output = tmp_path / "mix.wav"
    write_wav(source, [1] * 10, rate=44100)
    timeline = AudioTimeline(
        fps_num=48000, sample_rate=48000, channels=1,
        tracks=(AudioTrack(clips=(AudioClip(source, 0),)),),
    )
    with pytest.raises(ValueError, match="sample-rate mismatch"):
        mixdown(timeline, output, duration_frames=10)

    unsupported = tmp_path / "u8.wav"
    write_wav(unsupported, [1] * 10, width=1)
    timeline = AudioTimeline(
        fps_num=48000, sample_rate=48000, channels=1,
        tracks=(AudioTrack(clips=(AudioClip(unsupported, 0),)),),
    )
    with pytest.raises(ValueError, match="PCM16"):
        mixdown(timeline, output, duration_frames=10)
