import pytest

from cinestage.director.compiler_models import ProviderCapabilities
from cinestage.execution.providers import ProviderRegistry, MockGenerationProvider


def test_keyframe_and_video_provider_routes_are_independent():
    registry = ProviderRegistry()
    image = MockGenerationProvider("image-only", "image-v1")
    video = MockGenerationProvider("video-only", "video-v1")
    registry.register(image, ProviderCapabilities(
        provider_id="image-only", model_id="image-v1",
        capability_version="1", supported_modes=("keyframe",),
    ))
    registry.register(video, ProviderCapabilities(
        provider_id="video-only", model_id="video-v1",
        capability_version="1", supported_modes=("video",),
    ))

    keyframe = registry.providers_for_route("keyframe")
    direct_video = registry.providers_for_route("video")

    assert [(provider.provider_id, caps.supported_modes) for provider, caps in keyframe] == [
        ("image-only", ("keyframe",))
    ]
    assert [(provider.provider_id, caps.supported_modes) for provider, caps in direct_video] == [
        ("video-only", ("video",))
    ]


def test_provider_route_discovery_rejects_unknown_route():
    with pytest.raises(ValueError, match="keyframe or video"):
        ProviderRegistry().providers_for_route("animation_stage")
