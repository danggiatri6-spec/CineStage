import copy
import json
from pathlib import Path

import pytest
from cinestage.director.errors import DirectorIntentSchemaError
from cinestage.director.validation import validate_director_intent

FIXTURE = json.loads((Path(__file__).parent / "fixtures/director_intent_two_person_handoff.v1.json").read_text())


def codes(data):
    return {finding.code for finding in validate_director_intent(data)}


def test_two_person_handoff_fixture_is_semantically_valid():
    assert codes(FIXTURE) == set()


def test_actor_ids_must_be_unique():
    data = copy.deepcopy(FIXTURE)
    data["participants"].append(copy.deepcopy(data["participants"][0]))
    assert "actor.duplicate_id" in codes(data)


def test_interval_must_fit_shot_duration():
    data = copy.deepcopy(FIXTURE)
    data["beats"][0]["interval"]["end"] = 7
    assert "interval.out_of_range" in codes(data)


def test_handoff_transfer_must_be_inside_interval():
    data = copy.deepcopy(FIXTURE)
    data["interactions"][1]["transfer_complete_at"] = 4.5
    assert "handoff.transfer_outside_interval" in codes(data)


def test_unknown_performance_actor_is_rejected_by_schema_or_semantics():
    data = copy.deepcopy(FIXTURE)
    data["performances"][0]["actor_id"] = "ghost"
    assert "actor.unknown_reference" in codes(data)


def test_non_normalized_quaternion_is_reported():
    data = copy.deepcopy(FIXTURE)
    data["blocking"][0]["root_transform"]["rotation"]["w"] = 0.1
    assert "quaternion.not_normalized" in codes(data)


def test_unknown_interaction_actor_is_reported():
    data = copy.deepcopy(FIXTURE)
    data["interactions"][0]["target"]["entity_id"] = "ghost"
    assert "interaction.unknown_actor" in codes(data)


def test_schema_rejects_unknown_top_level_fields():
    data = copy.deepcopy(FIXTURE)
    data["unexpected"] = True
    with pytest.raises(DirectorIntentSchemaError):
        validate_director_intent(data)
