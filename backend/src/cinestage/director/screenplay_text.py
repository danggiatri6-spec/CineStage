"""Conservative, deterministic screenplay text ingestion.

This parser handles a deliberately small screenplay convention (INT./EXT.
scene headings, uppercase character cues, dialogue, parentheticals, and action
paragraphs). It never invents actor IDs or set IDs: callers must supply explicit
character-name mappings and may supply scene-to-set mappings.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any


class ScreenplayTextError(ValueError):
    """Screenplay text is ambiguous or cannot be safely normalized."""


_SCENE = re.compile(r"^(INT\.|EXT\.|INT/EXT\.|I/E\.)\s+(.+?)(?:\s+-\s+(DAY|NIGHT|DAWN|DUSK|CONTINUOUS|LATER))?$", re.I)
_CHARACTER = re.compile(r"^[A-Z][A-Z0-9 ._'()-]{0,39}$"), re.I)
_PAREN = re.compile(r"^\((.{1,160})\)$")


def _key(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).strip().upper().split())


def parse_screenplay_text(
    text: str,
    *,
    screenplay_id: str = "screenplay",
    actor_id_by_name: dict[str, str],
    set_id_by_scene: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Normalize a constrained screenplay text into the structured planner input.

    Character cue resolution is explicit and exact after Unicode/case/whitespace
    normalization. A cue without a supplied actor ID is rejected rather than
    creating a fictional character record.
    """
    if not isinstance(text, str) or not text.strip():
        raise ScreenplayTextError("screenplay text is required")
    if not isinstance(actor_id_by_name, dict) or not actor_id_by_name:
        raise ScreenplayTextError("actor_id_by_name must explicitly map screenplay character names to actor IDs")
    mapping: dict[str, str] = {}
    for name, actor_id in actor_id_by_name.items():
        if not isinstance(name, str) or not name.strip() or not isinstance(actor_id, str) or not actor_id.strip():
            raise ScreenplayTextError("character mappings must contain non-empty names and actor IDs")
        normalized = _key(name)
        if normalized in mapping:
            raise ScreenplayTextError(f"duplicate normalized character mapping: {name}")
        mapping[normalized] = actor_id.strip()

    lines = [line.rstrip() for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    scenes: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    mode = "action"
    cue_name: str | None = None
    dialogue_lines: list[str] = []
    delivery_lines: list[str] = []
    action_lines: list[str] = []
    used_names: set[str] = set()

    def flush_action() -> None:
        nonlocal action_lines
        value = " ".join(part.strip() for part in action_lines if part.strip()).strip()
        if value and current is not None:
            current["beats"].append({"type": "action", "text": value})
        action_lines = []

    def flush_dialogue() -> None:
        nonlocal dialogue_lines, delivery_lines, cue_name
        value = " ".join(part.strip() for part in dialogue_lines if part.strip()).strip()
        if value and current is not None and cue_name is not None:
            actor_id = mapping.get(_key(cue_name))
            if actor_id is None:
                raise ScreenplayTextError(f"unmapped screenplay character cue: {cue_name}")
            used_names.add(_key(cue_name))
            beat: dict[str, Any] = {"type": "dialogue", "speaker": actor_id, "text": value}
            if delivery_lines:
                beat["delivery"] = " ".join(delivery_lines)
            current["beats"].append(beat)
        dialogue_lines = []
        delivery_lines = []
        cue_name = None

    def flush_block() -> None:
        if mode == "dialogue":
            flush_dialogue()
        else:
            flush_action()

    for line_number, raw in enumerate(lines, start=1):
        line = raw.strip()
        if not line:
            flush_block()
            mode = "action"
            continue
        scene_match = _SCENE.match(line)
        if scene_match:
            flush_block()
            if current is not None:
                if not current["beats"]:
                    raise ScreenplayTextError(f"scene {current['scene_id']} contains no dialogue or action")
                scenes.append(current)
            slug = scene_match.group(2).strip()
            scene_id = f"scene-{len(scenes) + 1:03d}"
            set_id = (set_id_by_scene or {}).get(scene_id)
            current = {
                "scene_id": scene_id,
                "summary": slug,
                "set_id": set_id,
                "characters": [],
                "beats": [],
            }
            mode = "action"
            continue
        if current is None:
            raise ScreenplayTextError(f"line {line_number}: content must follow an INT./EXT. scene heading")

        if mode == "dialogue":
            paren = _PAREN.match(line)
            if paren:
                delivery_lines.append(paren.group(1).strip())
            else:
                dialogue_lines.append(line)
            continue

        if _CHARACTER.match(line) and not line.endswith((".", "!", "?", ":")):
            flush_action()
            cue_name = re.sub(
                r"\s+\((?:V\.O\.|O\.S\.|CONT'D|CONTINUED)\)$",
                "",
                line,
                flags=re.IGNORECASE,
            ).strip()
            mode = "dialogue"
            continue

        action_lines.append(line)

    flush_block()
    if current is not None:
        if not current["beats"]:
            raise ScreenplayTextError(f"scene {current['scene_id']} contains no dialogue or action")
        scenes.append(current)
    if not scenes:
        raise ScreenplayTextError("no supported INT./EXT. scene headings found")

    scene_ids = {scene["scene_id"] for scene in scenes}
    unknown_set_scenes = sorted(set(set_id_by_scene or {}) - scene_ids)
    if unknown_set_scenes:
        raise ScreenplayTextError(
            "set_id_by_scene references unknown scene IDs: " + ", ".join(unknown_set_scenes)
        )
    for scene in scenes:
        speakers = list(dict.fromkeys(
            beat["speaker"] for beat in scene["beats"] if beat["type"] == "dialogue"
        ))
        # Only speakers are certain participants. Action paragraphs do not
        # identify an actor unless a later reviewed edit adds one.
        scene["characters"] = speakers
        if not speakers:
            raise ScreenplayTextError(
                f"{scene['scene_id']} has no explicitly mapped dialogue character; "
                "add a character cue or use the structured screenplay endpoint"
            )
    return {"screenplay_id": screenplay_id, "scenes": scenes}
