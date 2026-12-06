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
    duplicate = copy.deepcopy(data["participants"][0])
    duplicate["display_name"] = "Woman Duplicate Record"
    data["participants"].append(duplicate)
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

def test_entity_reference_inside_performance_must_exist():
    data = copy.deepcopy(FIXTURE)
    data["performances"][0]["gaze_target"]["entity"]["entity_id"] = "ghost"
    assert "entity.unknown_reference" in codes(data)


def test_sequential_handoffs_must_follow_current_owner():
    data = copy.deepcopy(FIXTURE)
    second = copy.deepcopy(data["interactions"][1])
    second["interaction_id"] = "handoff-2"
    second["interval"] = {"start": 4.1, "end": 5.0}
    second["transfer_complete_at"] = 4.8
    second["source"]["entity_id"] = "man"
    second["target"]["entity_id"] = "man"
    data["interactions"].append(second)
    assert "handoff.owner_chain_discontinuity" in codes(data)

def test_public_parser_returns_typed_intent_after_validation():
    from cinestage.director import DirectorIntent, parse_director_intent

    parsed = parse_director_intent(FIXTURE)
    assert isinstance(parsed, DirectorIntent)
    assert parsed.schema_version == "1.0"

def test_nested_models_are_typed_not_unstructured_dicts():
    from cinestage.director import parse_director_intent
    from cinestage.director.models import Blocking, Performance, Interaction, Beat, Camera

    parsed = parse_director_intent(FIXTURE)
    assert all(isinstance(item, Blocking) for item in parsed.blocking)
    assert all(isinstance(item, Performance) for item in parsed.performances)
    assert all(isinstance(item, Interaction) for item in parsed.interactions)
    assert all(isinstance(item, Beat) for item in parsed.beats)
    assert isinstance(parsed.camera, Camera)
    assert parsed.performances[0].right_hand.target.entity.entity_id == "man"


def test_target_rejects_conflicting_target_forms():
    from cinestage.director.models import Target
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        Target(
            entity={"entity_id": "woman"},
            point={"x": 0, "y": 0, "z": 0},
            frame="world",
        )


def test_quaternion_model_rejects_non_unit_rotation():
    from cinestage.director.models import Quaternion
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        Quaternion(x=0, y=0, z=0, w=0.2)

def test_handoff_has_explicit_initial_and_transfer_state_events():
    from cinestage.director import parse_director_intent
    from cinestage.director.models import PropStateEvent

    parsed = parse_director_intent(FIXTURE)
    assert all(isinstance(event, PropStateEvent) for event in parsed.prop_state_events)
    assert parsed.prop_state_events[0].actor_id == "man"
    assert parsed.prop_state_events[1].time == 3.8


def test_handoff_without_initial_prop_owner_is_rejected():
    data = copy.deepcopy(FIXTURE)
    data["prop_state_events"] = [event for event in data["prop_state_events"] if event["time"] != 0]
    assert "prop_state.missing_initial_state" in codes(data)


def test_handoff_transfer_event_must_match_recipient_and_exact_time():
    data = copy.deepcopy(FIXTURE)
    data["prop_state_events"][1]["actor_id"] = "man"
    assert "prop_state.missing_transfer_event" in codes(data)


def test_prop_state_event_must_reference_known_actor():
    data = copy.deepcopy(FIXTURE)
    data["prop_state_events"][0]["actor_id"] = "unknown"
    assert "prop_state.unknown_actor" in codes(data)
