import hashlib

import pytest

from cinestage.execution.take_history import (
    ShotTake, ShotTakeStore, TakeHistoryConflict, TakeReference, TakeStatus,
)


def make_take(**overrides):
    prompt = "A woman turns toward the rain-streaked window."
    data = dict(
        tenant_id="tenant-a", project_id="project-a", episode_id="episode-1",
        shot_id="shot-12", generation_job_id="job-1", provider_id="provider-x",
        model_id="model-y", attempt_number=1, status=TakeStatus.SUCCEEDED,
        prompt=prompt, prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest(),
        prompt_recipe_id="i2v-cinematic", prompt_recipe_version=3,
        style_bible_id="style-main", style_bible_version=2,
        workflow_id="comfy-i2v", workflow_version=4,
        references=(TakeReference(
            asset_id="hero-front", version_id="hero-v2", role="character",
            content_sha256="a" * 64,
        ),),
        output_uri="asset://sha256/" + "b" * 64,
        output_sha256="b" * 64,
    )
    data.update(overrides)
    if "prompt" in overrides and "prompt_sha256" not in overrides:
        data["prompt_sha256"] = hashlib.sha256(data["prompt"].encode()).hexdigest()
    return ShotTake(**data)


def test_take_ledger_appends_immutable_take_and_reads_with_scope(tmp_path):
    store = ShotTakeStore(tmp_path / "takes.sqlite")
    take = make_take()
    saved, created = store.append(take)

    assert created is True
    assert saved == take
    assert store.get(tenant_id="tenant-a", project_id="project-a", take_id=take.take_id) == take
    assert store.get(tenant_id="tenant-b", project_id="project-a", take_id=take.take_id) is None
    assert store.list_shot_takes(
        tenant_id="tenant-a", project_id="project-a", episode_id="episode-1", shot_id="shot-12"
    ) == (take,)


def test_exact_duplicate_append_is_idempotent_but_mutated_attempt_conflicts(tmp_path):
    store = ShotTakeStore(tmp_path / "takes.sqlite")
    take = make_take()
    assert store.append(take)[1] is True
    assert store.append(take) == (take, False)

    changed = make_take(prompt="Changed prompt")
    with pytest.raises(TakeHistoryConflict, match="different immutable"):
        store.append(changed)


def test_retry_must_point_to_same_shot_and_preserves_prior_take(tmp_path):
    store = ShotTakeStore(tmp_path / "takes.sqlite")
    first = make_take()
    store.append(first)
    second = make_take(
        take_id="take-2", generation_job_id="job-2", attempt_number=1,
        retry_of_take_id=first.take_id, status=TakeStatus.FAILED,
        output_uri=None, output_sha256=None, failure_code="motion_drift",
    )
    store.append(second)
    history = store.list_shot_takes(
        tenant_id="tenant-a", project_id="project-a", episode_id="episode-1", shot_id="shot-12"
    )
    assert history == (first, second)
    assert history[0].status == TakeStatus.SUCCEEDED
    assert history[1].retry_of_take_id == first.take_id

    wrong_shot = make_take(
        take_id="take-3", generation_job_id="job-3", attempt_number=1,
        retry_of_take_id=first.take_id, shot_id="shot-99",
    )
    with pytest.raises(ValueError, match="same tenant, project, episode, and shot"):
        store.append(wrong_shot)


def test_failed_take_requires_failure_reason_and_success_requires_output():
    with pytest.raises(ValueError, match="failure code or detail"):
        make_take(status=TakeStatus.FAILED, output_uri=None, output_sha256=None)
    with pytest.raises(ValueError, match="output URI"):
        make_take(status=TakeStatus.SUCCEEDED, output_uri=None)


def test_prompt_hash_and_versioned_provenance_are_verified():
    with pytest.raises(ValueError, match="does not match"):
        make_take(prompt_sha256="0" * 64)
    with pytest.raises(ValueError, match="ID and version"):
        make_take(prompt_recipe_id="recipe", prompt_recipe_version=None)
    with pytest.raises(ValueError, match="ID and version"):
        make_take(style_bible_id="style", style_bible_version=None)


def test_take_references_and_output_uri_are_validated():
    with pytest.raises(ValueError, match="unique"):
        make_take(references=(
            TakeReference(asset_id="hero", version_id="v1", role="character", content_sha256="a" * 64),
            TakeReference(asset_id="hero", version_id="v1", role="character", content_sha256="a" * 64),
        ))
    with pytest.raises(ValueError, match="asset:// or HTTPS"):
        make_take(output_uri="/tmp/result.mp4")
