"""CineStage Template Hub catalog loading and shot-preset application.

Catalog records are inert creative metadata. External workflow graphs are never
executed by this module. Applying a preset only fills unspecified camera fields;
creator-authored shot intent always wins.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from pydantic import ValidationError

from cinestage.execution.structured_prompt_compiler import CameraPlan, StructuredShotIntent


class TemplateHubError(ValueError):
    """Template catalog data is malformed or incompatible."""


def load_jsonl_records(raw_jsonl: str) -> tuple[dict[str, Any], ...]:
    records: list[dict[str, Any]] = []
    for line_number, line in enumerate(raw_jsonl.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError as exc:
            raise TemplateHubError(f"invalid JSONL at line {line_number}: {exc.msg}") from exc
        if not isinstance(value, dict):
            raise TemplateHubError(f"JSONL line {line_number} must be an object")
        records.append(value)
    return tuple(records)


def validate_template_records(
    records: tuple[dict[str, Any], ...] | list[dict[str, Any]],
    schema: dict[str, Any],
) -> tuple[dict[str, Any], ...]:
    validator = Draft202012Validator(schema)
    errors: list[str] = []
    seen: set[tuple[str, str]] = set()
    for index, record in enumerate(records):
        for error in validator.iter_errors(record):
            path = ".".join(str(part) for part in error.absolute_path)
            errors.append(f"record[{index}] {path}: {error.message}")
        identity = (str(record.get("template_id", "")), str(record.get("version", "")))
        if identity in seen:
            errors.append(f"record[{index}] duplicates template identity {identity[0]}@{identity[1]}")
        seen.add(identity)
    if errors:
        raise TemplateHubError("; ".join(errors))
    return tuple(records)


def load_shot_preset_catalog(raw_json: str) -> tuple[dict[str, Any], ...]:
    try:
        document = json.loads(raw_json)
    except json.JSONDecodeError as exc:
        raise TemplateHubError(f"invalid shot preset catalog JSON: {exc.msg}") from exc
    if not isinstance(document, dict) or not isinstance(document.get("records"), list):
        raise TemplateHubError("shot preset catalog must contain a records array")
    records = document["records"]
    ids: set[str] = set()
    for index, record in enumerate(records):
        if not isinstance(record, dict):
            raise TemplateHubError(f"shot preset record[{index}] must be an object")
        template_id = record.get("template_id")
        if not isinstance(template_id, str) or not template_id:
            raise TemplateHubError(f"shot preset record[{index}] has no template_id")
        if template_id in ids:
            raise TemplateHubError(f"duplicate shot preset id: {template_id}")
        ids.add(template_id)
        if not isinstance(record.get("normalized_parameters"), dict):
            raise TemplateHubError(f"shot preset {template_id} has no normalized_parameters")
        if not isinstance(record.get("source_camera_block"), str):
            raise TemplateHubError(f"shot preset {template_id} has no source camera block")
    return tuple(records)


def search_templates(
    records: tuple[dict[str, Any], ...],
    *,
    category: str | None = None,
    tags: tuple[str, ...] = (),
    query: str | None = None,
) -> tuple[dict[str, Any], ...]:
    wanted_tags = set(tags)
    needle = (query or "").casefold()
    matches = []
    for record in records:
        if category and record.get("category") != category:
            continue
        if not wanted_tags.issubset(set(record.get("tags") or [])):
            continue
        haystack = " ".join(
            str(record.get(key, "")) for key in ("template_id", "title", "description")
        ).casefold()
        if needle and needle not in haystack:
            continue
        matches.append(record)
    return tuple(matches)


def apply_shot_preset(
    intent: StructuredShotIntent,
    preset: dict[str, Any],
) -> StructuredShotIntent:
    """Fill missing camera fields from a preset without overriding creator input."""
    params = preset.get("normalized_parameters")
    source_block = preset.get("source_camera_block")
    if not isinstance(params, dict) or not isinstance(source_block, str):
        raise TemplateHubError("preset requires normalized_parameters and source_camera_block")

    current = intent.camera
    lens = params.get("lens_mm")
    aperture = params.get("aperture")
    framing = params.get("shot_size")
    movement = params.get("camera_move")

    updates: dict[str, Any] = {}
    if current.framing is None and isinstance(framing, str):
        updates["framing"] = framing
    if current.movement is None and isinstance(movement, str):
        updates["movement"] = movement.replace("_", " ")
    if current.movement_speed is None and any(
        token in str(movement) for token in ("slow", "push_in", "pull_back", "drift")
    ):
        updates["movement_speed"] = "slow"
    if current.focal_length_mm is None and isinstance(lens, (int, float)):
        updates["focal_length_mm"] = float(lens)
    if current.aperture_f_stop is None and isinstance(aperture, str):
        try:
            updates["aperture_f_stop"] = float(aperture.lower().replace("f/", ""))
        except ValueError:
            pass
    if current.notes is None:
        updates["notes"] = source_block

    camera = current.model_copy(update=updates)
    notes = list(intent.interpretation_notes)
    notes.append(
        f"Camera preset suggestion applied: {preset.get('template_id')}. "
        "Creator-authored camera fields were preserved; review the preset before generation."
    )
    try:
        return intent.model_copy(update={"camera": camera, "interpretation_notes": tuple(notes)})
    except ValidationError as exc:
        raise TemplateHubError(f"could not apply shot preset: {exc}") from exc



def load_workflow_catalog(raw_json: str) -> tuple[dict[str, Any], ...]:
    try:
        document = json.loads(raw_json)
    except json.JSONDecodeError as exc:
        raise TemplateHubError(f"invalid workflow catalog JSON: {exc.msg}") from exc
    if not isinstance(document, dict) or not isinstance(document.get("records"), list):
        raise TemplateHubError("workflow catalog must contain a records array")
    records = document["records"]
    ids: set[str] = set()
    for index, record in enumerate(records):
        if not isinstance(record, dict):
            raise TemplateHubError(f"workflow record[{index}] must be an object")
        workflow_id = record.get("workflow_id")
        if not isinstance(workflow_id, str) or not workflow_id.strip():
            raise TemplateHubError(f"workflow record[{index}] has no workflow_id")
        if workflow_id in ids:
            raise TemplateHubError(f"duplicate workflow id: {workflow_id}")
        ids.add(workflow_id)
        if not isinstance(record.get("preserved_path"), str):
            raise TemplateHubError(f"workflow {workflow_id} has no preserved_path")
        if not isinstance(record.get("source"), dict) or not record["source"].get("commit_sha"):
            raise TemplateHubError(f"workflow {workflow_id} has no pinned source commit")
    return tuple(records)


def _version_key(version: str) -> tuple[tuple[int, int], ...]:
    """Sort numeric semantic versions numerically; keep non-numeric labels deterministic."""
    parts = version.split(".")
    key: list[tuple[int, int]] = []
    for part in parts:
        digits = "".join(character for character in part if character.isdigit())
        if digits and digits == part:
            key.append((1, int(digits)))
        else:
            key.append((0, 0))
    return tuple(key)


class TemplateRepository:
    """Read-only, version-aware facade over normalized templates and inert source catalogs."""

    def __init__(
        self,
        *,
        templates: tuple[dict[str, Any], ...],
        shot_presets: tuple[dict[str, Any], ...],
        workflows: tuple[dict[str, Any], ...],
    ) -> None:
        self.templates = templates
        self.shot_presets = shot_presets
        self.workflows = workflows
        self._template_index = {(item["template_id"], item["version"]): item for item in templates}
        self._preset_index = {item["template_id"]: item for item in shot_presets}
        self._workflow_index = {item["workflow_id"]: item for item in workflows}

    @classmethod
    def from_directory(cls, root: str | Path) -> "TemplateRepository":
        root = Path(root)
        try:
            schema = json.loads((root / "schemas/cinematic-template.schema.json").read_text())
            raw_templates = (root / "data/template-catalog.seed.jsonl").read_text()
            raw_presets = (root / "templates/film-shot-presets.v1.json").read_text()
            raw_workflows = (root / "templates/ai-video-workflows.catalog.json").read_text()
        except OSError as exc:
            raise TemplateHubError(f"template repository file is unavailable: {exc.filename}") from exc
        templates = validate_template_records(load_jsonl_records(raw_templates), schema)
        presets = load_shot_preset_catalog(raw_presets)
        workflows = load_workflow_catalog(raw_workflows)
        return cls(templates=templates, shot_presets=presets, workflows=workflows)

    def get_template(self, template_id: str, version: str | None = None) -> dict[str, Any] | None:
        candidates = [item for (item_id, _), item in self._template_index.items() if item_id == template_id]
        if version is not None:
            return self._template_index.get((template_id, version))
        return max(candidates, key=lambda item: _version_key(item["version"])) if candidates else None

    def get_shot_preset(self, template_id: str) -> dict[str, Any] | None:
        return self._preset_index.get(template_id)

    def get_workflow(self, workflow_id: str) -> dict[str, Any] | None:
        return self._workflow_index.get(workflow_id)

    def search(
        self, *, category: str | None = None, tags: tuple[str, ...] = (),
        query: str | None = None,
    ) -> tuple[dict[str, Any], ...]:
        return search_templates(self.templates, category=category, tags=tags, query=query)

    def search_shot_presets(
        self, *, query: str | None = None, tags: tuple[str, ...] = (),
    ) -> tuple[dict[str, Any], ...]:
        wanted_tags = set(tags)
        needle = (query or "").casefold()
        matches = []
        for record in self.shot_presets:
            if not wanted_tags.issubset(set(record.get("tags") or [])):
                continue
            haystack = " ".join(str(record.get(key, "")) for key in ("template_id", "title", "creator_stated_use")).casefold()
            if needle and needle not in haystack:
                continue
            matches.append(record)
        return tuple(matches)

    def search_workflows(self, *, query: str | None = None, task: str | None = None) -> tuple[dict[str, Any], ...]:
        needle = (query or "").casefold()
        matches = []
        for record in self.workflows:
            if task and record.get("workflow_task") != task:
                continue
            haystack = " ".join(str(record.get(key, "")) for key in ("workflow_id", "title", "workflow_task")).casefold()
            if needle and needle not in haystack:
                continue
            matches.append(record)
        return tuple(matches)

    def search_all(self, *, query: str | None = None) -> tuple[dict[str, Any], ...]:
        """Search all catalogs and label each result with its artifact type."""
        results = [
            {**item, "record_type": "method_template"}
            for item in search_templates(self.templates, query=query)
        ]
        results.extend(
            {**item, "record_type": "shot_preset"}
            for item in self.search_shot_presets(query=query)
        )
        results.extend(
            {**item, "record_type": "comfyui_workflow"}
            for item in self.search_workflows(query=query)
        )
        return tuple(results)

    def recommend_templates(
        self,
        *,
        category: str | None = None,
        required_tags: tuple[str, ...] = (),
        available_inputs: tuple[str, ...] = (),
        limit: int = 10,
    ) -> tuple[dict[str, Any], ...]:
        """Rank structured templates against explicit shot requirements.

        This is deterministic retrieval, not an LLM judgment. A recommendation
        never executes a template; missing required inputs are surfaced so the
        caller can request assets or creator decisions before applying it.
        """
        if limit < 1 or limit > 100:
            raise TemplateHubError("recommendation limit must be between 1 and 100")
        wanted_tags = set(required_tags)
        available = set(available_inputs)
        ranked: list[dict[str, Any]] = []
        for template in self.templates:
            if template.get("status") not in {"structured", "reviewed", "tested"}:
                continue
            if category and template.get("category") != category:
                continue
            template_tags = set(template.get("tags") or ())
            matched = sorted(wanted_tags & template_tags)
            if wanted_tags and not matched:
                continue
            required_inputs = {
                item.get("name")
                for item in template.get("inputs", ())
                if item.get("required") is True and isinstance(item.get("name"), str)
            }
            missing = sorted(required_inputs - available)
            score = (len(matched) * 10) + (len(required_inputs & available) * 2)
            if category:
                score += 5
            ranked.append({
                "template": template,
                "score": score,
                "matched_tags": matched,
                "missing_required_inputs": missing,
                "inputs_complete": not missing,
                "selection_status": "ready_for_review" if not missing else "needs_inputs",
            })
        ranked.sort(key=lambda item: (-item["score"], item["template"]["template_id"]))
        return tuple(ranked[:limit])

    def recommend_for_shot(
        self,
        intent: StructuredShotIntent,
        *,
        available_inputs: tuple[str, ...] = (),
        limit: int = 10,
    ) -> tuple[dict[str, Any], ...]:
        """Derive retrieval tags from explicit structured shot fields only."""
        tags: set[str] = set()
        if intent.source_reference_ids:
            tags.update({"continuity", "reference-image", "image-to-video"})
        if intent.scene_context:
            tags.update({"scene", "location", "continuity"})
        if intent.subjects:
            tags.update({"character", "identity-lock"})
        if intent.action_beats:
            tags.update({"physical-action", "beat", "timecode", "acting", "micro-action"})
        if intent.camera.framing or intent.camera.movement or intent.camera.focal_length_mm:
            tags.update({"camera", "cinematography"})
        if intent.dialogue or intent.sound.dialogue:
            tags.add("dialogue")
        if intent.sound.ambience or intent.sound.effects or intent.sound.music_direction:
            tags.add("sound")
        if intent.locked_visual_facts or intent.creator_constraints or intent.forbidden_changes:
            tags.update({"visual-bible", "continuity"})
        return self.recommend_templates(
            required_tags=tuple(sorted(tags)),
            available_inputs=available_inputs,
            limit=limit,
        )

    def compose_for_shot(
        self,
        intent: StructuredShotIntent,
        *,
        available_inputs: tuple[str, ...] = (),
        limit_per_role: int = 10,
    ) -> dict[str, Any]:
        """Compose a deterministic, reviewable template stack for one shot.

        The composition is a recommendation plan only. It does not mutate the
        intent, create assets, execute ComfyUI graphs, or generate media.
        """
        candidates = self.recommend_for_shot(
            intent, available_inputs=available_inputs, limit=limit_per_role
        )
        role_tags = {
            "continuity": {"continuity", "previous-frame", "state-ledger", "shot-handoff"},
            "scene": {"scene", "location", "lighting-lock", "scene-assets"},
            "character": {"character", "identity-lock", "reference-sheet"},
            "performance": {"physical-action", "micro-action", "acting", "expression", "gaze"},
            "camera": {"camera", "cinematography", "lens"},
            "sound": {"sound", "dialogue"},
            "shot_structure": {"beat", "timecode", "task-card"},
        }
        roles: dict[str, dict[str, Any] | None] = {}
        selected_ids: set[str] = set()
        missing_inputs: set[str] = set()
        for role, tags in role_tags.items():
            eligible = [
                item for item in candidates
                if tags.intersection(item["matched_tags"])
            ]
            # Prefer role-specific templates over broad cross-cutting templates.
            eligible.sort(
                key=lambda item: (
                    0 if role in set(item["template"].get("tags") or ()) else 1,
                    -len(tags.intersection(set(item["template"].get("tags") or ()))),
                    item["template"]["template_id"],
                )
            )
            choice = next(
                (item for item in eligible if item["template"]["template_id"] not in selected_ids),
                None,
            )
            if choice is None:
                roles[role] = None
                continue
            template = choice["template"]
            template_id = template["template_id"]
            selected_ids.add(template_id)
            missing_inputs.update(choice["missing_required_inputs"])
            roles[role] = {
                "template_id": template_id,
                "version": template["version"],
                "title": template["title"],
                "matched_tags": choice["matched_tags"],
                "missing_required_inputs": choice["missing_required_inputs"],
                "selection_status": choice["selection_status"],
                "source_url": template["provenance"]["source_url"],
                "source_commit": template["provenance"].get("commit_sha"),
            }
        selected = [value for value in roles.values() if value is not None]

        # A role is required only when the creator's structured intent actually
        # calls for it. Optional domains (for example sound on a silent shot)
        # must not create false blockers.
        required_roles: set[str] = set()
        if intent.source_reference_ids or intent.locked_visual_facts or intent.creator_constraints or intent.forbidden_changes:
            required_roles.add("continuity")
        if intent.scene_context:
            required_roles.add("scene")
        if intent.subjects:
            required_roles.add("character")
        if intent.action_beats:
            required_roles.update({"performance", "shot_structure"})
        if any((
            intent.camera.framing, intent.camera.movement, intent.camera.movement_speed,
            intent.camera.focus_behavior, intent.camera.camera_axis,
            intent.camera.focal_length_mm, intent.camera.aperture_f_stop, intent.camera.notes,
        )):
            required_roles.add("camera")
        if any((
            intent.dialogue, intent.sound.dialogue, intent.sound.ambience,
            intent.sound.effects, intent.sound.music_direction,
        )):
            required_roles.add("sound")
        missing_roles = sorted(
            role for role in required_roles if roles.get(role) is None
        )
        if missing_inputs:
            status = "needs_inputs"
        elif missing_roles:
            status = "needs_templates"
        elif selected:
            status = "ready_for_review"
        else:
            status = "no_match"

        return {
            "shot_id": intent.source_shot_id,
            "schema_version": 1,
            "status": status,
            "required_roles": sorted(required_roles),
            "missing_roles": missing_roles,
            "roles": roles,
            "selected_template_ids": [item["template_id"] for item in selected],
            "missing_required_inputs": sorted(missing_inputs),
            "creator_locks": {
                "locked_visual_facts": list(intent.locked_visual_facts),
                "creator_constraints": list(intent.creator_constraints),
                "forbidden_changes": list(intent.forbidden_changes),
                "source_reference_ids": list(intent.source_reference_ids),
            },
            "execution_performed": False,
            "review_required": True,
        }

    def compose_for_shot_with_assets(
        self,
        intent: StructuredShotIntent,
        *,
        bible: Any,
        asset_bindings: tuple[Any, ...] = (),
        media_uri_by_reference_id: Any,
        creator_decisions: Any = None,
        limit_per_role: int = 10,
    ) -> dict[str, Any]:
        """Compose a shot and validate every selected template input against Asset Bible.

        Unlike compose_for_shot(), this entry point never accepts caller-asserted
        available input names. It derives requirements from the selected templates
        and lets the fail-closed Asset Bible binder produce the available-input set.
        """
        from cinestage.execution.template_asset_binding import bind_template_inputs
        from cinestage.execution.template_input_contracts import compile_template_input_contracts

        draft = self.compose_for_shot(intent, limit_per_role=limit_per_role)
        selected_templates = []
        for template_id in draft["selected_template_ids"]:
            template = self.get_template(template_id)
            if template is None:
                raise TemplateHubError(f"selected template disappeared: {template_id}")
            selected_templates.append(template)
        try:
            contracts = compile_template_input_contracts(selected_templates)
        except ValueError as exc:
            raise TemplateHubError(f"template input contract is invalid: {exc}") from exc
        required_names = tuple(item.name for item in contracts if item.required)
        optional_names = tuple(item.name for item in contracts if not item.required)
        declared_media_names = tuple(item.name for item in contracts if item.media)
        expected_kinds = {
            item.name: item.expected_asset_kind
            for item in contracts if item.media and item.expected_asset_kind is not None
        }
        contract_by_name = {item.name: item for item in contracts}
        binding_counts: dict[str, int] = {}
        for asset_binding in asset_bindings:
            contract = contract_by_name.get(asset_binding.input_name)
            if contract is None or not contract.media:
                raise TemplateHubError(
                    f"asset binding {asset_binding.input_name!r} is not a declared media input"
                )
            binding_counts[asset_binding.input_name] = binding_counts.get(asset_binding.input_name, 0) + 1
            if asset_binding.allow_multiple != contract.allow_multiple:
                raise TemplateHubError(
                    f"asset binding multiplicity for {asset_binding.input_name!r} "
                    f"must match template kind {contract.kind!r}"
                )
            expected = expected_kinds.get(asset_binding.input_name)
            if expected is not None and asset_binding.expected_kind != expected:
                raise TemplateHubError(
                    f"asset binding for {asset_binding.input_name!r} must use asset kind {expected.value!r}"
                )
        for input_name, count in binding_counts.items():
            if count > 1 and not contract_by_name[input_name].allow_multiple:
                raise TemplateHubError(
                    f"template input {input_name!r} does not permit multiple references"
                )
        binding = bind_template_inputs(
            bible,
            required_input_names=required_names,
            optional_input_names=optional_names,
            asset_bindings=asset_bindings,
            media_uri_by_reference_id=media_uri_by_reference_id,
            creator_decisions=creator_decisions,
            media_input_names=declared_media_names,
        )
        plan = self.compose_for_shot(
            intent, available_inputs=binding.available_inputs,
            limit_per_role=limit_per_role,
        )
        plan["asset_binding"] = {
            "ready": binding.ready,
            "available_inputs": list(binding.available_inputs),
            "missing_inputs": list(binding.missing_inputs),
            "bound_assets": [
                {
                    "input_name": item.input_name, "asset_id": item.asset_id,
                    "entity_id": item.entity_id, "asset_version_id": item.asset_version_id,
                    "reference_id": item.reference_id, "content_sha256": item.content_sha256,
                    "provider_uri": item.provider_uri, "asset_kind": item.asset_kind,
                }
                for item in binding.bound_assets
            ],
            "creator_decisions": [
                {"input_name": name, "decision": value}
                for name, value in binding.creator_decisions
            ],
        }
        if not binding.ready and plan["status"] not in {"needs_templates", "no_match"}:
            plan["status"] = "needs_inputs"
        plan["review_required"] = True
        plan["execution_performed"] = False
        return plan

    def summary(self) -> dict[str, int]:
        return {
            "structured_templates": len(self.templates),
            "shot_presets": len(self.shot_presets),
            "imported_workflows": len(self.workflows),
            "workflow_execution_tested": sum(
                1 for item in self.workflows if item.get("status") == "tested"
            ),
        }
