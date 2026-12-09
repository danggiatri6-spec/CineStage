from cinestage.director.native_capabilities import build_native_capability_manifest


class FakeNativeAdapter:
    def load_episode(self, *args):
        pass

    def save_episode(self, *args, **kwargs):
        pass

    def validate(self, *args):
        pass

    def compile_episode_timeline(self, *args):
        pass

    def patch_episode_timeline(self, *args, **kwargs):
        pass

    def action_catalogue(self):
        return {
            "verbs": {"walk": {}, "wave": {}},
            "channels": {"x": {}, "y": {}},
            "expressions": ["smile"],
            "eases": ["linear"],
        }


def test_native_capability_manifest_is_derived_from_adapter_and_catalogue():
    manifest = build_native_capability_manifest(FakeNativeAdapter())
    assert manifest["runtime"] == "celstudio"
    assert manifest["capabilities"]["patch_episode_timeline"] is True
    assert manifest["catalogue"]["verbs"] == ["walk", "wave"]
    assert manifest["catalogue"]["channels"] == ["x", "y"]
    assert manifest["execution_policy"]["preview_is_read_only"] is True
