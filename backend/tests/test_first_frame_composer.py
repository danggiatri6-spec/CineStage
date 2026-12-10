import pytest

from cinestage.execution.first_frame_composer import (
    CompositeArtifact, FirstFrameRequest, FrameReference,
    MultiReferenceFirstFrameComposer,
)


class FakeRenderer:
    renderer_id = "test-renderer"
    renderer_version = "1.2"
    workflow_version = "wf-7"

    def __init__(self, *, tamper=False):
        self.tamper = tamper

    def render(self, request):
        refs = request.references
        return CompositeArtifact(
            uri="https://media.example/frames/composite.png",
            content_sha256="f" * 64, mime_type="image/png",
            width=request.width, height=request.height,
            renderer_id=self.renderer_id, renderer_version=self.renderer_version,
            workflow_version=self.workflow_version,
            source_reference_ids=tuple(x.reference_id for x in refs) if not self.tamper else ("ref-a",),
            source_reference_hashes=tuple(x.content_sha256 for x in refs),
        )


def request():
    return FirstFrameRequest(
        project_id="project-1", episode_id="ep-1", shot_id="shot-12",
        references=(
            FrameReference(reference_id="ref-a", asset_id="hero", asset_version_id="hero-v3",
                role="identity", content_sha256="a" * 64, uri="https://media.example/a.png", approved=True),
            FrameReference(reference_id="ref-b", asset_id="room", asset_version_id="room-v2",
                role="environment", content_sha256="b" * 64, uri="https://media.example/b.png", approved=True),
        ),
        composition_instruction="Hero stands by the window, medium-wide framing.",
        locked_facts=("hero face and costume", "window position"),
        forbidden_changes=("do not add another person",),
    )


def test_prepare_creates_review_and_approval_yields_single_ltx_reference():
    composer = MultiReferenceFirstFrameComposer(FakeRenderer())
    review = composer.prepare(request(), review_id="review-1")
    assert review.status == "pending_review"
    assert review.source_reference_ids == ("ref-a", "ref-b")
    approved = composer.approve(review, reviewer_id="director-1", approved_at="2026-12-10T10:00:00Z")
    ltx_ref = approved.as_ltx_reference()
    assert ltx_ref["reference_id"] == "composite:" + "f" * 64
    assert ltx_ref["approved"] is True
    assert ltx_ref["source_reference_ids"] == ["ref-a", "ref-b"]


def test_prepare_rejects_renderer_that_drops_a_reference():
    composer = MultiReferenceFirstFrameComposer(FakeRenderer(tamper=True))
    with pytest.raises(ValueError, match="provenance"):
        composer.prepare(request(), review_id="review-2")


def test_unapproved_or_insecure_source_reference_is_rejected():
    with pytest.raises(ValueError, match="approved"):
        FrameReference(reference_id="x", asset_id="a", asset_version_id="v1",
            role="identity", content_sha256="a" * 64,
            uri="https://media.example/a.png", approved=False)
    with pytest.raises(ValueError, match="HTTPS"):
        FrameReference(reference_id="x", asset_id="a", asset_version_id="v1",
            role="identity", content_sha256="a" * 64,
            uri="http://media.example/a.png", approved=True)


def test_composite_provenance_hash_must_match_pinned_asset_versions():
    class BadHashRenderer(FakeRenderer):
        def render(self, request):
            artifact = super().render(request)
            return artifact.model_copy(update={"source_reference_hashes": ("c" * 64, "b" * 64)})
    with pytest.raises(ValueError, match="hashes"):
        MultiReferenceFirstFrameComposer(BadHashRenderer()).prepare(request(), review_id="review-3")


def test_approval_requires_human_reviewer_and_timestamp():
    composer = MultiReferenceFirstFrameComposer(FakeRenderer())
    review = composer.prepare(request(), review_id="review-4")
    with pytest.raises(ValueError, match="reviewer"):
        composer.approve(review, reviewer_id="", approved_at="2026-12-10T10:00:00Z")
