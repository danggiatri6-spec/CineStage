from datetime import datetime, timezone

import pytest

from cinestage.execution.scene_review import (\n    ContinuityReview, evaluate_continuity_review, review_contact_sheet,\n)


class FakeVLM:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def review_image(self, **kwargs):
        self.calls.append(kwargs)
        return self.response


def test_remote_vlm_review_validates_and_records_contract():
    client = FakeVLM({
        "provider_id": "remote-vlm",
        "model_id": "vision-model",
        "overall_assessment": "Two shots appear visually consistent.",
        "findings": [{
            "category": "wardrobe", "severity": "warning",
            "summary": "Jacket color may differ.", "shot_ids": ["s1", "s2"],
            "confidence": 0.72, "evidence": "Visible jacket hue differs.",
        }],
    })
    result = review_contact_sheet(
        image_uri="https://media.example/signed/contact.jpg",
        client=client,
        context={"project_id": "p1", "shot_ids": ["s1", "s2"], "asset_snapshot_id": "b1:r2"},
        allowed_media_hosts=frozenset({"media.example"}),
    )
    assert result.provider_id == "remote-vlm"
    assert result.findings[0].category == "wardrobe"
    assert client.calls[0]["response_schema"]["title"] == "ContinuityReview"


def test_remote_vlm_rejects_non_https_and_missing_server_context():
    client = FakeVLM({})
    with pytest.raises(ValueError, match="HTTPS"):
        review_contact_sheet(image_uri="file:///tmp/sheet.jpg", client=client,
                             context={"project_id": "p", "shot_ids": ["s"]},
                             allowed_media_hosts=frozenset({"media.example"}))
    with pytest.raises(ValueError, match="server-resolved"):
        review_contact_sheet(image_uri="https://media.example/s.jpg", client=client,
                             context={"project_id": "p"},
                             allowed_media_hosts=frozenset({"media.example"}))


def test_vlm_findings_cannot_escape_reviewed_shot_scope():
    client = FakeVLM({
        "provider_id": "remote-vlm", "model_id": "vision-model",
        "overall_assessment": "Finding references another shot.",
        "findings": [{
            "category": "wardrobe", "severity": "critical",
            "summary": "Unknown shot mismatch.", "shot_ids": ["not-in-sheet"],
            "confidence": 0.99,
        }],
    })
    with pytest.raises(ValueError, match="outside the reviewed contact sheet"):
        review_contact_sheet(
            image_uri="https://media.example/signed/contact.jpg",
            client=client,
            context={"project_id": "p1", "shot_ids": ["s1"]},
            allowed_media_hosts=frozenset({"media.example"}),
        )


def _review(findings):
    return ContinuityReview(
        provider_id="remote-vlm", model_id="vision-model",
        findings=findings, overall_assessment="Test assessment.",
        review_timestamp=datetime.now(timezone.utc),
    )


def test_high_confidence_critical_finding_blocks_progression():
    from cinestage.execution.scene_review import ContinuityFinding
    result = evaluate_continuity_review(_review([ContinuityFinding(
        category="character", severity="critical", summary="Identity mismatch.",
        shot_ids=["s1"], confidence=0.94,
    )]))
    assert result.status == "generation_blocked"
    assert result.retry_recommended is True
    assert result.requires_creator_approval is True


def test_warning_requires_creator_review_but_does_not_auto_retry():
    from cinestage.execution.scene_review import ContinuityFinding
    result = evaluate_continuity_review(_review([ContinuityFinding(
        category="wardrobe", severity="warning", summary="Color may differ.",
        shot_ids=["s1"], confidence=0.77,
    )]))
    assert result.status == "review_required"
    assert result.retry_recommended is False
    assert result.requires_creator_approval is True


def test_no_findings_is_not_equivalent_to_creator_approval():
    result = evaluate_continuity_review(_review([]))
    assert result.status == "no_detected_issues"
    assert result.requires_creator_approval is True


def test_blocking_threshold_must_be_valid():
    with pytest.raises(ValueError, match="between 0 and 1"):
        evaluate_continuity_review(_review([]), blocking_confidence=1.1)
