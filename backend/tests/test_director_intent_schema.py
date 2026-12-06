import json
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = json.loads((ROOT / "schemas/director_intent.v1.schema.json").read_text())
FIXTURE = json.loads((Path(__file__).parent / "fixtures/director_intent_two_person_handoff.v1.json").read_text())


def test_fixture_matches_published_draft_2020_12_schema():
    errors = list(Draft202012Validator(SCHEMA, format_checker=FormatChecker()).iter_errors(FIXTURE))
    assert not errors, [error.message for error in errors]
