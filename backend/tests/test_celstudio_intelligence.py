from cinestage.celstudio.intelligence import build_celstudio_intelligence


class FakeAdapter:
    def action_catalogue(self):
        return {"verbs": {"to": {}, "look_at": {}}, "channels": {"x": {}, "y": {}},
                "expressions": ["neutral", "happy"], "eases": ["linear"]}

    def load_episode(self, root, episode_id):
        return {}

    def compile_episode_timeline(self, root, episode_id):
        return {}

    def patch_episode_timeline(self, root, episode_id, operations, *, expected_revision):
        return {}


def test_intelligence_uses_only_callable_adapter_operations_and_native_catalogue():
    result = build_celstudio_intelligence(FakeAdapter())
    assert result["schema_version"] == "cinestage.celstudio-intelligence.v1"
    assert result["runtime_catalogue"]["verbs"] == {"to": {}, "look_at": {}}
    ids = {item["id"] for item in result["operations"]}
    assert ids == {"project.read", "timeline.compile", "timeline.patch", "actions.catalogue"}
    assert result["execution_policy"]["ai_may_bypass_adapter"] is False


def test_intelligence_reports_catalogue_failure_without_fabricating_verbs():
    class BrokenAdapter(FakeAdapter):
        def action_catalogue(self):
            raise RuntimeError("native runtime unavailable")

    result = build_celstudio_intelligence(BrokenAdapter())
    assert result["runtime_catalogue"] == {"available": False, "reason": "RuntimeError"}
    assert "verbs" not in result["runtime_catalogue"]


def test_intelligence_rejects_missing_adapter():
    import pytest

    with pytest.raises(ValueError, match="configured CelStudio adapter"):
        build_celstudio_intelligence(None)


def test_intelligence_exposes_additional_native_series_and_library_operations():
    class ExpandedAdapter(FakeAdapter):
        def load_series(self, root):
            return {}

        def list_episodes(self, root):
            return []

        def create_episode(self, root, episode_id, title=""):
            return {}

        def series_library_catalogue(self, root, **kwargs):
            return {}

        def series_library_usage(self, root):
            return {}

        def render_episode_frame(self, root, episode_id, shot_id, time_seconds=0.0, width=None):
            return b"frame"

    result = build_celstudio_intelligence(ExpandedAdapter())
    operations = {item["id"]: item for item in result["operations"]}
    assert {
        "series.read", "series.episodes.list", "series.episode.create",
        "library.catalogue", "library.usage", "render.episode_frame",
    }.issubset(operations)
    assert operations["series.episode.create"]["mode"] == "write"
    assert operations["library.catalogue"]["mode"] == "read"
