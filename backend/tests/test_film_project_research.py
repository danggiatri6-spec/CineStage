import json
import pytest

from cinestage.execution.film_project_research import (
    FilmProjectResearchError, export_film_project_manifest, load_film_project_manifest,
)


def test_project_manifest_preserves_source_prompt_and_links_shot_evidence():
    payload = {
        "project_id": "cast-a-shadow",
        "title": "Cast a Shadow",
        "source_kind": "ai_film",
        "repository_url": "https://github.com/example/project",
        "source_revision": "a" * 40,
        "access_status": "files_downloadable",
        "assets": [
            {"asset_id": "prompt-01", "path": "prompts/shot-01.txt", "kind": "prompt",
             "origin": "creator_file", "extraction_status": "extracted",
             "raw_text": "Original prompt: slow dolly toward the doorway."},
            {"asset_id": "board-01", "path": "storyboard/01.png", "kind": "storyboard",
             "origin": "creator_file", "extraction_status": "extracted"},
            {"asset_id": "analysis-01", "path": "analysis/shot-01.json", "kind": "other",
             "origin": "analyst_inference", "extraction_status": "structured"},
        ],
        "shots": [{
            "shot_id": "shot-01",
            "prompt_asset_ids": ["prompt-01"],
            "storyboard_asset_ids": ["board-01"],
            "analysis_asset_ids": ["analysis-01"],
        }],
    }
    project = load_film_project_manifest(json.dumps(payload))
    assert project.assets[0].raw_text == "Original prompt: slow dolly toward the doorway."
    assert project.shots[0].prompt_asset_ids == ("prompt-01",)
    round_trip = load_film_project_manifest(export_film_project_manifest(project))
    assert round_trip == project


def test_project_manifest_rejects_unknown_shot_asset_links():
    payload = {
        "project_id": "x", "title": "X", "source_kind": "ai_film",
        "access_status": "partial_access", "shots": [{
            "shot_id": "s1", "prompt_asset_ids": ["missing"]
        }]
    }
    with pytest.raises(FilmProjectResearchError, match="unknown assets"):
        load_film_project_manifest(json.dumps(payload))


def test_project_manifest_does_not_allow_claiming_assets_when_unavailable():
    payload = {
        "project_id": "x", "title": "X", "source_kind": "ai_film",
        "access_status": "unavailable",
        "assets": [{"asset_id": "a", "path": "a.txt", "kind": "prompt", "origin": "creator_file"}],
    }
    with pytest.raises(FilmProjectResearchError, match="unavailable"):
        load_film_project_manifest(json.dumps(payload))
