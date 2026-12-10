"""Deterministic multi-category template composition for a single shot.

This layer proposes a set of compatible templates and surfaces field collisions.
It never mutates StructuredShotIntent or overrides creator-authored constraints.
"""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from cinestage.execution.creative_templates import CreativeTemplate, CreativeTemplateRegistry, TemplateKind


class CompositionModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ShotTemplateCompositionRequest(CompositionModel):
    task: str = Field(min_length=1)
    tags: tuple[str, ...] = ()
    required_reference_roles: tuple[str, ...] = ()
    required_kinds: tuple[TemplateKind, ...] = ("shot", "action", "style", "continuity")
    creator_locked_fields: tuple[str, ...] = ()
    max_per_kind: int = Field(default=2, ge=1, le=10)


class TemplateSuggestion(CompositionModel):
    template_id: str
    kind: TemplateKind
    score: int
    suggested_fields: dict[str, Any]


class TemplateFieldConflict(CompositionModel):
    field_path: str
    template_ids: tuple[str, ...]
    values: tuple[Any, ...]
    resolution: str = "requires_director_review"


class ShotTemplateComposition(CompositionModel):
    selected: tuple[TemplateSuggestion, ...]
    merged_suggestions: dict[str, Any]
    conflicts: tuple[TemplateFieldConflict, ...]
    locked_field_suggestions: tuple[str, ...]
    requires_director_review: bool


def compose_shot_templates(
    registry: CreativeTemplateRegistry,
    request: ShotTemplateCompositionRequest,
) -> ShotTemplateComposition:
    """Rank compatible templates and merge only non-conflicting, unlocked suggestions."""
    selected: list[TemplateSuggestion] = []
    locked = set(request.creator_locked_fields)
    for kind in request.required_kinds:
        candidates = []
        for template in registry._templates.values():
            if template.kind != kind or request.task not in template.compatible_tasks:
                continue
            roles = set(request.required_reference_roles)
            if not roles.issubset(set(template.reference_asset_roles)):
                continue
            template_tags = set(template.tags)
            overlap = len(template_tags.intersection(request.tags))
            missing = len(set(request.tags) - template_tags)
            if missing:
                continue
            score = 100 + overlap * 10 + (0 if template.experimental else 5)
            candidates.append((score, template))
        candidates.sort(key=lambda item: (-item[0], item[1].name.casefold(), item[1].template_id))
        for score, template in candidates[:request.max_per_kind]:
            selected.append(TemplateSuggestion(
                template_id=template.template_id,
                kind=template.kind,
                score=score,
                suggested_fields=dict(template.fields),
            ))

    values_by_field: dict[str, list[tuple[str, Any]]] = {}
    locked_suggestions: set[str] = set()
    for suggestion in selected:
        for field_path, value in suggestion.suggested_fields.items():
            if field_path in locked:
                locked_suggestions.add(field_path)
                continue
            values_by_field.setdefault(field_path, []).append((suggestion.template_id, value))

    merged: dict[str, Any] = {}
    conflicts: list[TemplateFieldConflict] = []
    for field_path, proposals in sorted(values_by_field.items()):
        distinct: list[Any] = []
        for _, value in proposals:
            if value not in distinct:
                distinct.append(value)
        if len(distinct) > 1:
            conflicts.append(TemplateFieldConflict(
                field_path=field_path,
                template_ids=tuple(template_id for template_id, _ in proposals),
                values=tuple(distinct),
            ))
        else:
            merged[field_path] = distinct[0]

    return ShotTemplateComposition(
        selected=tuple(selected),
        merged_suggestions=merged,
        conflicts=tuple(conflicts),
        locked_field_suggestions=tuple(sorted(locked_suggestions)),
        requires_director_review=bool(conflicts or locked_suggestions),
    )
