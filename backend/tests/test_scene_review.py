from datetime import datetime, timezone

import pytest

from cinestage.execution.scene_review import review_contact_sheet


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
        context={"project_id": "p1", "shot_ids": ["s1", "s2"], "asset_snapshot_id": "b1:r2"},\n        allowed_media_hosts=frozenset({"media.example"}),
    )
    assert result.provider_id == "remote-vlm"
    assert result.findings[0].category == "wardrobe"
    assert client.calls[0]["response_schema"]["title"] == "ContinuityReview"


def test_remote_vlm_rejects_non_https_and_missing_server_context():
    client = FakeVLM({})
    with pytest.raises(ValueError, match="HTTPS"):
        review_contact_sheet(image_uri="file:///tmp/sheet.jpg", client=client,
                             context={"project_id": "p", "shot_ids": ["s"]},\n                             allowed_media_hosts=frozenset({"media.example"}))
    with pytest.raises(ValueError, match="server-resolved"):
        review_contact_sheet(image_uri="https://media.example/s.jpg", client=client,
                             context={"project_id": "p"},\n                             allowed_media_hosts=frozenset({"media.example"}))
