import pytest

from cinestage.director.screenplay_text import (
    ScreenplayTextParseError, parse_screenplay_text,
)


def test_parses_explicit_scene_and_character_cues_in_english_and_chinese():
    result = parse_screenplay_text("""
INT. KITCHEN - NIGHT
ALICE: Where were you?
BOB: At home.
Alice puts the key on the table.

内景：客厅 - 夜
张三：你去哪了？
李四：我在家。
""", screenplay_id="pilot")
    assert len(result["scenes"]) == 2
    first, second = result["scenes"]
    assert len(first["characters"]) == 2
    assert first["beats"][0]["type"] == "dialogue"
    assert first["beats"][0]["text"] == "Where were you?"
    assert first["beats"][2]["type"] == "action"
    assert second["beats"][0]["text"] == "你去哪了？"
    assert result["parse_metadata"]["status"] == "review_required"


def test_rejects_text_without_scene_heading_or_explicit_cast():
    with pytest.raises(ScreenplayTextParseError, match="no scene headings"):
        parse_screenplay_text("ALICE: Hello")
    with pytest.raises(ScreenplayTextParseError, match="no explicit character cues"):
        parse_screenplay_text("INT. ROOM - DAY\nA door opens.")


def test_rejects_content_before_first_scene():
    with pytest.raises(ScreenplayTextParseError, match="before the first scene"):
        parse_screenplay_text("A person enters.\nINT. ROOM - DAY\nALICE: Hi")


def test_repeated_character_cues_share_stable_actor_id():
    result = parse_screenplay_text(
        "EXT. STREET - DAY\nALICE: Hi\nBOB: Hello\nALICE: Bye"
    )
    scene = result["scenes"][0]
    assert len(scene["characters"]) == 2
    assert scene["beats"][0]["speaker"] == scene["beats"][2]["speaker"]


def test_rejects_empty_scene():
    with pytest.raises(ScreenplayTextParseError, match="no action or dialogue"):
        parse_screenplay_text("INT. EMPTY ROOM - NIGHT\n")
