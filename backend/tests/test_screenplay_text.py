import pytest

from cinestage.director.screenplay_text import ScreenplayTextError, parse_screenplay_text


def test_parses_scene_action_dialogue_and_parenthetical_with_explicit_actor_mapping():
    raw = """INT. KITCHEN - NIGHT

A small kitchen. Rain taps against the window.

ALICE
(quietly)
Where were you last night?

BOB
I was at home.

Alice puts a key on the table.
"""
    parsed = parse_screenplay_text(
        raw,
        screenplay_id="pilot",
        actor_id_by_name={"Alice": "actor-alice", "Bob": "actor-bob"},
        set_id_by_scene={"scene-001": "kitchen-set"},
    )
    scene = parsed["scenes"][0]
    assert scene["scene_id"] == "scene-001"
    assert scene["set_id"] == "kitchen-set"
    assert scene["characters"] == ["actor-alice", "actor-bob"]
    assert scene["beats"][0] == {"type": "action", "text": "A small kitchen. Rain taps against the window."}
    assert scene["beats"][1]["speaker"] == "actor-alice"
    assert scene["beats"][1]["delivery"] == "quietly"
    assert scene["beats"][1]["text"] == "Where were you last night?"
    assert scene["beats"][2]["speaker"] == "actor-bob"
    assert scene["beats"][3]["type"] == "action"


def test_rejects_unmapped_character_instead_of_inventing_actor_id():
    raw = "INT. OFFICE - DAY\n\nMYSTERY PERSON\nHello.\n"
    with pytest.raises(ScreenplayTextError, match="unmapped"):
        parse_screenplay_text(raw, actor_id_by_name={"Alice": "actor-alice"})


def test_requires_scene_heading_and_explicit_character_mapping():
    with pytest.raises(ScreenplayTextError, match="scene heading"):
        parse_screenplay_text("A man enters.", actor_id_by_name={"Man": "man"})
    with pytest.raises(ScreenplayTextError, match="explicitly map"):
        parse_screenplay_text("INT. ROOM - DAY\n\nALICE\nHi.", actor_id_by_name={})


def test_rejects_scene_without_dialogue_character_because_participants_are_unknown():
    raw = "EXT. STREET - NIGHT\n\nA car passes through the rain."
    with pytest.raises(ScreenplayTextError, match="no explicitly mapped dialogue character"):
        parse_screenplay_text(raw, actor_id_by_name={"Alice": "actor-alice"})


def test_normalizes_character_cue_case_and_whitespace():
    raw = "INT. ROOM - DAY\n\n  alice  \nHello."
    parsed = parse_screenplay_text(raw, actor_id_by_name={"ALICE": "actor-alice"})
    assert parsed["scenes"][0]["beats"][0]["speaker"] == "actor-alice"


def test_supports_voiceover_cue_suffix_without_changing_actor_identity():
    raw = "INT. ROOM - NIGHT\\n\\nALICE (V.O.)\\nI remember that night."
    parsed = parse_screenplay_text(raw, actor_id_by_name={"ALICE": "actor-alice"})
    assert parsed["scenes"][0]["beats"][0]["speaker"] == "actor-alice"


def test_rejects_unknown_scene_set_binding_instead_of_silently_ignoring_it():
    raw = "INT. ROOM - NIGHT\\n\\nALICE\\nHello."
    with pytest.raises(ScreenplayTextError, match="unknown scene IDs"):
        parse_screenplay_text(
            raw,
            actor_id_by_name={"ALICE": "actor-alice"},
            set_id_by_scene={"scene-999": "wrong-set"},
        )
