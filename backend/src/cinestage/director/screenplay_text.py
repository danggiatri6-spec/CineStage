"""Conservative plain-text screenplay importer.

This is a deterministic format adapter, not an NLP claim: it recognizes explicit
scene headings and explicit character cues. Ambiguous lines remain action beats
for director review; it never guesses cast members from arbitrary prose.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from typing import Any


class ScreenplayTextParseError(ValueError):
    """The text does not contain enough explicit screenplay structure."""


_CUE_COLON = re.compile(r"^([^:：]{1,48})\s*[:：]\s*(.*)$")
_CUE_STANDALONE = re.compile(r"^([A-Z][A-Z0-9 _.'-]{1,38})(?:\s*\([^)]*\))?$")


def _slug(value: str, prefix: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).strip().lower()
    ascii_part = re.sub(r"[^a-z0-9]+", "-", normalized).strip("-")
    if not ascii_part:
        ascii_part = hashlib.sha1(value.encode("utf-8")).hexdigest()[:10]
    return f"{prefix}-{ascii_part[:48]}"


def _is_scene_heading(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return False
    if re.match(r"^(?:INT\.?|EXT\.?|I/E\.?|内景|內景|外景|場景|场景|地點|地点|日內|日内|夜內|夜内|日外|夜外)(?:\s|[:：]|$)", stripped, re.I):
        return True
    return False


def parse_screenplay_text(text: str, *, screenplay_id: str = "imported-screenplay") -> dict[str, Any]:
    """Convert a screenplay using explicit headings and NAME: dialogue cues.

    Accepted conventions:
      INT. ROOM - NIGHT
      EXT. STREET - DAY
      内景：客厅 - 夜
      ALICE: Where were you?
      张三：你去哪了？

    Uppercase standalone character cues are also accepted. Every other non-empty
    line is retained as an action beat. Results are provisional and require review.
    """
    if not isinstance(text, str) or not text.strip():
        raise ScreenplayTextParseError("screenplay text is empty")
    if len(text) > 1_000_000:
        raise ScreenplayTextParseError("screenplay text exceeds 1,000,000 characters")

    normalized_lines = text.replace("\\r\\n", "\\n").replace("\\r", "\\n").split("\\n")
    if not any(_is_scene_heading(line) for line in normalized_lines):
        raise ScreenplayTextParseError("no scene headings found; use INT., EXT., 内景、外景 or 场景")

    scenes: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    current_speaker: str | None = None
    actor_names: dict[str, str] = {}

    def ensure_scene(line_number: int) -> dict[str, Any]:
        nonlocal current
        if current is None:
            raise ScreenplayTextParseError(
                f"line {line_number}: content appears before the first scene heading"
            )
        return current

    for line_number, raw in enumerate(text.replace("\r\n", "\n").replace("\r", "\n").split("\n"), 1):
        line = raw.strip()
        if not line:
            current_speaker = None
            continue

        if _is_scene_heading(line):
            heading = line
            label = re.sub(
                r"^(?:INT\.?|EXT\.?|INT\.?/EXT\.?|I/E\.?|内景|內景|外景|場景|场景|地點|地点|日內|日内|夜內|夜内|日外|夜外)\s*[:：]?\s*",
                "", heading, flags=re.IGNORECASE,
            ).strip() or f"Scene {len(scenes) + 1}"
            current = {
                "scene_id": f"scene-{len(scenes) + 1:03d}-{_slug(label, 'loc').removeprefix('loc-')[:32]}",
                "summary": heading,
                "set_id": _slug(label, "set"),
                "characters": [],
                "beats": [],
            }
            scenes.append(current)
            current_speaker = None
            continue

        scene = ensure_scene(line_number)
        cue = _CUE_COLON.match(line)
        if cue:
            name, dialogue = cue.group(1).strip(), cue.group(2).strip()
            if not name or len(name) > 48:
                raise ScreenplayTextParseError(f"line {line_number}: invalid character cue")
            actor_id = actor_names.setdefault(name.casefold(), _slug(name, "actor"))
            if actor_id not in scene["characters"]:
                scene["characters"].append(actor_id)
            if dialogue:
                scene["beats"].append({
                    "type": "dialogue", "speaker": actor_id, "text": dialogue,
                })
                current_speaker = actor_id
            else:
                current_speaker = actor_id
            continue

        standalone = _CUE_STANDALONE.match(line)
        if standalone:
            name = standalone.group(1).strip()
            actor_id = actor_names.setdefault(name.casefold(), _slug(name, "actor"))
            if actor_id not in scene["characters"]:
                scene["characters"].append(actor_id)
            current_speaker = actor_id
            continue

        if current_speaker and (line.startswith("(") and line.endswith(")")):
            # Parenthetical delivery is retained as metadata on the next spoken line.
            scene["beats"].append({
                "type": "action", "actor_id": current_speaker,
                "text": line, "duration_seconds": 1.2,
            })
            continue

        scene["beats"].append({"type": "action", "text": line})
        current_speaker = None

    if not scenes:
        raise ScreenplayTextParseError("no scene headings found; use INT., EXT., 内景、外景 or 场景")
    for index, scene in enumerate(scenes, 1):
        if not scene["beats"]:
            raise ScreenplayTextParseError(f"{scene['scene_id']}: scene contains no action or dialogue")
        if not scene["characters"]:
            raise ScreenplayTextParseError(
                f"{scene['scene_id']}: no explicit character cues found; add NAME: dialogue cues"
            )
        # Planner requires a non-empty cast and dialogue speakers to be in that cast.
    return {
        "screenplay_id": _slug(screenplay_id, "script"),
        "scenes": scenes,
        "parse_metadata": {
            "parser": "conservative-screenplay-text-v1",
            "status": "review_required",
            "warnings": [
                "Character cues and scene headings are rule-based; verify names and scene boundaries.",
                "Action beats are not assigned blocking or actors automatically.",
                "Dialogue timing is estimated later by the Director planner; verify it before rendering.",
            ],
        },
    }
