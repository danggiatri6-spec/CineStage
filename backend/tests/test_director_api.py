import pytest
import json
from copy import deepcopy
from pathlib import Path
from fastapi.testclient import TestClient
from cinestage.director.api import app
from cinestage.execution.principal import ExecutionPrincipal

class _CompileTestAuthenticator:
    def authenticate(self, request):
        return ExecutionPrincipal(user_id="test-user", tenant_id="test-tenant",
                                  project_id="test-project", scopes=frozenset({"director:compile"}))

app.state.execution_authenticator = _CompileTestAuthenticator()

FIXTURE = json.loads((Path(__file__).parent / "fixtures/director_intent_two_person_handoff.v1.json").read_text())
FIXTURE["status"] = "approved"

def payload():
    return {
        "intent": deepcopy(FIXTURE),
        "asset_snapshot": {"snapshot_id": "assets-r1", "version": "1", "assets": [
            {"entity_id": "woman", "asset_id": "char-w", "version_id": "char-woman-v3", "asset_type": "character", "name": "Woman", "reference_images": ["asset://woman/front.png"]},
            {"entity_id": "man", "asset_id": "char-m", "version_id": "char-man-v2", "asset_type": "character", "name": "Man", "reference_images": ["asset://man/front.png"]},
            {"entity_id": "cup-v1", "asset_id": "prop-cup", "version_id": "cup-v1", "asset_type": "prop", "name": "Cup"},
        ]},
        "provider_capabilities": {"provider_id": "test", "model_id": "test-video", "capability_version": "1", "supported_modes": ["keyframe", "video"]},
        "compilation_request": {"mode": "video"},
    }

def test_health_endpoint():
    response = TestClient(app).get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"

def test_compile_endpoint_returns_versioned_plan():
    response = TestClient(app).post("/api/v1/director/compile", json=payload())
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["routes"][0]["route"] == "video"
    assert data["routes"][0]["prompt_package"]["asset_snapshot_id"] == "assets-r1"
    assert any("Prop cup-v1 transfers" in x for x in data["plan"]["continuity_requirements"])

def test_compile_endpoint_rejects_unapproved_intent():
    data = payload()
    data["intent"]["status"] = "draft"
    assert TestClient(app).post("/api/v1/director/compile", json=data).status_code == 422

def test_compile_endpoint_reports_missing_character_asset_as_blocking():
    data = payload()
    data["asset_snapshot"]["assets"] = [a for a in data["asset_snapshot"]["assets"] if a["entity_id"] != "woman"]
    response = TestClient(app).post("/api/v1/director/compile", json=data)
    assert response.status_code == 200, response.text
    assert response.json()["compilation_blocked"] is True
    assert response.json()["requires_director_review"] is True


def test_create_app_mounts_series_routes_and_configures_trusted_series(tmp_path):
    from cinestage.director.api import create_app, configure_celstudio_series
    from cinestage.execution.principal import ExecutionPrincipal

    root = tmp_path / "series"
    root.mkdir()
    (root / "series.json").write_text('{"kind":"series","id":"demo"}', encoding="utf-8")
    class Adapter:
        def action_catalogue(self):
            return {"verbs": {"shot": [{"name": "cam"}]}, "channels": {},
                    "expressions": [], "eases": []}
    class Authenticator:
        def authenticate(self, request):
            return ExecutionPrincipal(user_id="u1", tenant_id="t1", project_id="demo",
                                      scopes=frozenset({"scripts:read"}))
    app = create_app()
    configure_celstudio_series(app, {"demo": root}, adapter=Adapter())
    app.state.execution_authenticator = Authenticator()
    response = TestClient(app).get("/api/v1/celstudio/series/demo/action-catalogue")
    assert response.status_code == 200, response.text
    assert response.json()["verbs"]["shot"][0]["name"] == "cam"
    assert app.state.celstudio_series["demo"] == root.resolve()


def test_configure_celstudio_series_rejects_non_series_directory(tmp_path):
    from cinestage.director.api import configure_celstudio_series, create_app
    app = create_app()
    with pytest.raises(ValueError, match="Not a CelStudio Series directory"):
        configure_celstudio_series(app, {"demo": tmp_path}, adapter=object())




def test_configure_generated_video_store_requires_supported_store(tmp_path):
    import pytest
    from cinestage.director.api import configure_generated_video_store, create_app
    from cinestage.execution.ltx_output import LocalGeneratedVideoStore

    app = create_app()
    store = LocalGeneratedVideoStore(tmp_path / "generated")
    configure_generated_video_store(app, store)
    assert app.state.generated_video_store is store

    class CloudReader:
        def read_video(self, content_sha256):
            return b"cloud-video"

    cloud = CloudReader()
    configure_generated_video_store(app, cloud)
    assert app.state.generated_video_store is cloud
    with pytest.raises(TypeError, match="read_video"):
        configure_generated_video_store(create_app(), object())



def test_configure_generation_provider_registers_exact_model_in_app_registry():
    from cinestage.director.api import create_app, configure_generation_provider
    from cinestage.director.compiler_models import ProviderCapabilities
    from cinestage.execution.providers import MockGenerationProvider

    app = create_app()
    provider = MockGenerationProvider(provider_id="comfyui", model_id="ltx-2.5")
    capabilities = ProviderCapabilities(
        provider_id="comfyui", model_id="ltx-2.5", capability_version="workflow-v1",
        supported_modes=("video",), supported_fields=("scene_reference", "camera_movement"),
        max_duration_seconds=10, min_duration_seconds=1,
        supported_fps=(24,), supported_aspect_ratios=("16:9",), max_reference_images=1,
    )
    configure_generation_provider(app, provider, capabilities)
    registry = app.state.generation_provider_registry
    assert registry.provider_for("comfyui", "ltx-2.5") is provider
    assert registry.capabilities_for("comfyui", "ltx-2.5") == capabilities


def test_configure_generation_provider_rejects_mismatched_capability_identity():
    from cinestage.director.api import create_app, configure_generation_provider
    from cinestage.director.compiler_models import ProviderCapabilities
    from cinestage.execution.providers import MockGenerationProvider

    app = create_app()
    provider = MockGenerationProvider(provider_id="comfyui", model_id="ltx-2.5")
    capabilities = ProviderCapabilities(
        provider_id="comfyui", model_id="wan-2.2", capability_version="v1",
    )
    with pytest.raises(ValueError, match="does not match"):
        configure_generation_provider(app, provider, capabilities)



def test_configure_ltx_provider_registers_exact_model_and_rejects_wrong_identity(tmp_path):
    from cinestage.director.api import create_app, configure_ltx_provider, configure_first_frame_approval_store
    from cinestage.execution.first_frame_approval_store import FirstFrameApprovalStore
    from cinestage.director.compiler_models import ProviderCapabilities
    from cinestage.execution.ltx_provider import LtxVideoProvider

    class Client:
        def request_json(self, method, path, *, body=None, headers=None):
            return {}

    app = create_app()
    approval_store = FirstFrameApprovalStore(tmp_path / "approvals.sqlite3")
    configure_first_frame_approval_store(app, approval_store)
    provider = LtxVideoProvider(
        model_id="ltx-2-5-fast", client=Client(),
        output_persister=lambda result: {"asset_uri": "asset://generated/1"},
    )
    capabilities = ProviderCapabilities(
        provider_id="ltx", model_id="ltx-2-5-fast", capability_version="ltx25-v1",
        supported_modes=("video",), supported_fields=("first_frame", "negative_prompt"),
        max_duration_seconds=20, min_duration_seconds=6, supported_fps=(24, 25),
        supported_aspect_ratios=("16:9", "9:16", "1:1"), max_reference_images=1,
    )
    configure_ltx_provider(app, provider, capabilities)
    assert app.state.generation_provider_registry.provider_for("ltx", "ltx-2-5-fast") is provider
    assert provider.first_frame_approval_verifier == approval_store.verify_approved_reference

    wrong = ProviderCapabilities(
        provider_id="other", model_id="ltx-2-5-fast", capability_version="v1",
        supported_modes=("video",),
    )
    with pytest.raises(ValueError, match="identify the same model"):
        configure_ltx_provider(create_app(), provider, wrong)


def test_director_compile_requires_authenticated_identity():
    from cinestage.director.api import create_app
    response = TestClient(create_app()).post("/api/v1/director/compile", json=payload())
    assert response.status_code == 401


def test_production_app_factory_fails_closed_without_oidc(monkeypatch):
    from cinestage.director.api import create_app_from_env
    for key in ("CINESTAGE_OIDC_ISSUER", "CINESTAGE_OIDC_AUDIENCE", "CINESTAGE_OIDC_JWKS_URL"):
        monkeypatch.delenv(key, raising=False)
    with pytest.raises(RuntimeError, match="required for production startup"):
        create_app_from_env()


def test_director_compile_requires_dedicated_scope():
    from cinestage.director.api import create_app
    from cinestage.execution.principal import ExecutionPrincipal

    class ReadOnlyAuthenticator:
        def authenticate(self, request):
            return ExecutionPrincipal(user_id="u", tenant_id="t", project_id="p",
                                      scopes=frozenset({"execution:read"}))

    app = create_app()
    app.state.execution_authenticator = ReadOnlyAuthenticator()
    response = TestClient(app).post("/api/v1/director/compile", json=payload())
    assert response.status_code == 403


def test_configure_first_frame_composer_requires_prepare_contract():
    from cinestage.director.api import create_app, configure_first_frame_composer

    class Composer:
        def prepare(self, request, *, review_id):
            return None

    app = create_app()
    composer = Composer()
    configure_first_frame_composer(app, composer)
    assert app.state.first_frame_composer is composer
    with pytest.raises(TypeError, match="prepare"):
        configure_first_frame_composer(create_app(), object())


def test_first_frame_review_api_persists_and_requires_separate_approval_scope(tmp_path):
    from cinestage.director.api import (
        create_app, configure_first_frame_composer, configure_first_frame_approval_store,
        configure_first_frame_reference_authorizer,
    )
    from cinestage.execution.first_frame_approval_store import FirstFrameApprovalStore
    from cinestage.execution.first_frame_composer import (
        CompositeArtifact, MultiReferenceFirstFrameComposer,
    )
    from cinestage.execution.principal import ExecutionPrincipal

    class Renderer:
        renderer_id = "api-renderer"
        renderer_version = "1"
        workflow_version = "wf1"
        def render(self, request):
            return CompositeArtifact(
                uri="https://media.example/first-frame.png", content_sha256="c" * 64,
                mime_type="image/png", width=request.width, height=request.height,
                renderer_id=self.renderer_id, renderer_version=self.renderer_version,
                workflow_version=self.workflow_version,
                source_reference_ids=tuple(x.reference_id for x in request.references),
                source_reference_hashes=tuple(x.content_sha256 for x in request.references),
            )

    class Authenticator:
        scopes = frozenset({"first_frame:compose"})
        tenant_id = "tenant-a"
        project_id = "project-a"
        user_id = "creator-a"
        def authenticate(self, request):
            return ExecutionPrincipal(
                user_id=self.user_id, tenant_id=self.tenant_id, project_id=self.project_id,
                scopes=self.scopes,
            )

    app = create_app()
    auth = Authenticator()
    app.state.execution_authenticator = auth
    configure_first_frame_composer(app, MultiReferenceFirstFrameComposer(Renderer()))
    from cinestage.execution.first_frame_composer import FrameReference
    def resolve_reference(principal, bible_id, selection):
        # Simulate a tenant-scoped asset repository lookup. No client media fields exist.
        return FrameReference(
            reference_id=selection.reference_id,
            asset_id=f"trusted-{selection.reference_id}",
            asset_version_id="server-active-v7",
            role="character" if selection.reference_id == "character" else "scene",
            content_sha256=("f" if selection.reference_id == "character" else "e") * 64,
            uri=f"https://trusted-assets.example/{selection.reference_id}.png",
            approved=True,
        )
    configure_first_frame_reference_authorizer(app, resolve_reference)
    store = FirstFrameApprovalStore(tmp_path / "first-frame.sqlite3")
    configure_first_frame_approval_store(app, store)
    client = TestClient(app)

    request = {
        "bible_id": "bible-a", "project_id": "project-a", "episode_id": "episode-a", "shot_id": "shot-a",
        "references": [
            {"reference_id": "character"},
            {"reference_id": "scene"},
        ],
        "composition_instruction": "Keep the character identity and scene layout consistent.",
    }
    created = client.post("/api/v1/first-frames/reviews", json=request)
    assert created.status_code == 200, created.text
    review = created.json()
    review_id = review["review_id"]
    assert review["status"] == "pending_review"
    assert review["source_reference_hashes"] == ["f" * 64, "e" * 64]
    assert review["source_reference_ids"] == ["character", "scene"]
    assert client.get(f"/api/v1/first-frames/reviews/{review_id}").status_code == 200

    denied = client.post(f"/api/v1/first-frames/reviews/{review_id}/approve")
    assert denied.status_code == 403

    auth.scopes = frozenset({"first_frame:approve"})
    approved = client.post(f"/api/v1/first-frames/reviews/{review_id}/approve")
    assert approved.status_code == 200, approved.text
    descriptor = approved.json()
    assert descriptor["tenant_id"] == "tenant-a"
    assert descriptor["project_id"] == "project-a"
    assert descriptor["approval_token"]
    assert store.verify_descriptor(descriptor)
    current = client.get(f"/api/v1/first-frames/reviews/{review_id}")
    assert current.status_code == 200, current.text
    assert current.json()["status"] == "approved"
    assert current.json()["artifact"]["content_sha256"] == "c" * 64
    assert client.post(f"/api/v1/first-frames/reviews/{review_id}/approve").status_code == 404


def test_first_frame_review_api_enforces_project_and_tenant_isolation(tmp_path):
    from cinestage.director.api import (
        create_app, configure_first_frame_composer, configure_first_frame_approval_store,
    )
    from cinestage.execution.first_frame_approval_store import FirstFrameApprovalStore
    from cinestage.execution.principal import ExecutionPrincipal

    class Authenticator:
        def authenticate(self, request):
            return ExecutionPrincipal(
                user_id="u", tenant_id="tenant-a", project_id="project-a",
                scopes=frozenset({"first_frame:compose", "first_frame:approve"}),
            )

    app = create_app()
    app.state.execution_authenticator = Authenticator()
    configure_first_frame_approval_store(app, FirstFrameApprovalStore(tmp_path / "reviews.sqlite3"))
    class Composer:
        def prepare(self, request, *, review_id):
            raise AssertionError("composer must not run for a different project")
    configure_first_frame_composer(app, Composer())
    client = TestClient(app)
    payload = {
        "bible_id": "bible-a", "project_id": "project-b", "episode_id": "e", "shot_id": "s",
        "references": [
            {"reference_id": "r1"},
            {"reference_id": "r2"},
        ],
        "composition_instruction": "x",
    }
    assert client.post("/api/v1/first-frames/reviews", json=payload).status_code == 404


def test_first_frame_review_create_rejects_client_supplied_media_metadata(tmp_path):
    from cinestage.director.api import create_app
    from cinestage.execution.principal import ExecutionPrincipal

    class Authenticator:
        def authenticate(self, request):
            return ExecutionPrincipal(user_id="u", tenant_id="t", project_id="p",
                scopes=frozenset({"first_frame:compose"}))

    app = create_app()
    app.state.execution_authenticator = Authenticator()
    response = TestClient(app).post("/api/v1/first-frames/reviews", json={
        "bible_id": "bible-a", "project_id": "p", "episode_id": "e", "shot_id": "s",
        "references": [
            {"reference_id": "r1", "uri": "https://attacker.example/a.png"},
            {"reference_id": "r2"},
        ],
        "composition_instruction": "preserve the scene",
    })
    assert response.status_code == 422


def test_approved_first_frame_video_authorization_binds_server_record_to_director_shot(tmp_path):
    from cinestage.director.api import create_app
    from cinestage.execution.first_frame_approval_store import FirstFrameApprovalStore
    from cinestage.execution.first_frame_composer import CompositeArtifact, FirstFrameReview
    from cinestage.execution.principal import ExecutionPrincipal

    store = FirstFrameApprovalStore(tmp_path / "approvals.sqlite3")
    review = FirstFrameReview(
        review_id="review-1", project_id="project-a", episode_id="episode-a", shot_id="shot-a",
        artifact=CompositeArtifact(uri="https://media.example/frame.png", content_sha256="c" * 64,
            mime_type="image/png", width=1280, height=720, renderer_id="r",
            renderer_version="1", workflow_version="1",
            source_reference_ids=("char", "scene"), source_reference_hashes=("a" * 64, "b" * 64)),
        source_reference_ids=("char", "scene"), source_reference_hashes=("a" * 64, "b" * 64),
        composition_instruction="compose", locked_facts=(), forbidden_changes=(),
    )
    store.save_pending_review(review, tenant_id="tenant-a", created_at="2026-12-10T00:00:00Z")
    store.approve(review, tenant_id="tenant-a", reviewer_id="creator", approved_at="2026-12-10T00:01:00Z")

    class Authenticator:
        def authenticate(self, request):
            return ExecutionPrincipal(user_id="u", tenant_id="tenant-a", project_id="project-a",
                scopes=frozenset({"first_frame:use", "execution:create"}))
    class Service:
        def issue_authorization(self, plan, **kwargs):
            self.plan = plan
            return {"receipt": "receipt-1", "plan_sha256": "hash-1", "route": "video"}

    app = create_app()
    app.state.execution_authenticator = Authenticator()
    app.state.first_frame_approval_store = store
    app.state.execution_service = Service()
    class Revision:
        status = "approved"
        tenant_id = "tenant-a"
        content = {"project_id": "project-a", "shot_id": "shot-a"}
    class RevisionStore:
        def get_revision(self, revision_id):
            return Revision()
        def verify_integrity(self, revision_id):
            return True
    app.state.revision_store = RevisionStore()
    client = TestClient(app)
    plan = {"plan": {"shot_id": "shot-a"}, "routes": [{
        "route": "video", "enabled": True, "prompt_package": {
            "provider_id": "ltx", "model_id": "ltx-2-5-fast", "positive_prompt": "actor turns"
        }
    }]}
    response = client.post("/api/v1/first-frames/reviews/review-1/video-authorization", json={
        "execution_plan": plan, "revision_id": "revision-1"
    })
    assert response.status_code == 200, response.text
    data = response.json()
    bound = data["execution_plan"]["routes"][0]["prompt_package"]["approved_first_frame"]
    assert bound["review_id"] == "review-1"
    assert bound["content_sha256"] == "c" * 64
    assert "approval_token" not in bound
    assert data["receipt"] == "receipt-1"


def test_approved_first_frame_video_authorization_rejects_wrong_shot(tmp_path):
    from cinestage.director.api import create_app
    from cinestage.execution.principal import ExecutionPrincipal
    class Authenticator:
        def authenticate(self, request):
            return ExecutionPrincipal(user_id="u", tenant_id="t", project_id="p",
                scopes=frozenset({"first_frame:use", "execution:create"}))
    app = create_app()
    app.state.execution_authenticator = Authenticator()
    class Store:
        def get_approved_reference(self, **kwargs):
            return {"shot_id": "shot-1"}
    app.state.first_frame_approval_store = Store()
    response = TestClient(app).post("/api/v1/first-frames/reviews/r/video-authorization", json={
        "execution_plan": {"plan": {"shot_id": "shot-2"}, "routes": []}, "revision_id": "rev"
    })
    assert response.status_code == 409

def test_approved_first_frame_video_authorization_rejects_revision_shot_mismatch(tmp_path):
    from cinestage.director.api import create_app
    from cinestage.execution.principal import ExecutionPrincipal
    class Authenticator:
        def authenticate(self, request):
            return ExecutionPrincipal(user_id="u", tenant_id="t", project_id="p",
                scopes=frozenset({"first_frame:use", "execution:create"}))
    app = create_app()
    app.state.execution_authenticator = Authenticator()
    class Store:
        def get_approved_reference(self, **kwargs):
            return {"shot_id": "shot-1"}
    class Revision:
        status = "approved"
        tenant_id = "t"
        content = {"project_id": "p", "shot_id": "shot-other"}
    class RevisionStore:
        def get_revision(self, revision_id):
            return Revision()
        def verify_integrity(self, revision_id):
            return True
    app.state.first_frame_approval_store = Store()
    app.state.revision_store = RevisionStore()
    app.state.execution_service = object()
    response = TestClient(app).post("/api/v1/first-frames/reviews/r/video-authorization", json={
        "execution_plan": {"plan": {"shot_id": "shot-1"}, "routes": []}, "revision_id": "rev"
    })
    assert response.status_code == 409

    Revision.content = {"project_id": "different-project", "shot_id": "shot-1"}
    cross_project = TestClient(app).post("/api/v1/first-frames/reviews/r/video-authorization", json={
        "execution_plan": {"plan": {"shot_id": "shot-1"}, "routes": []}, "revision_id": "rev"
    })
    assert cross_project.status_code == 404


def test_configure_asset_services_installs_tenant_scoped_first_frame_reference_resolver(tmp_path):
    from cinestage.director.api import (
        create_app, configure_asset_services, configure_first_frame_composer,
        configure_first_frame_approval_store,
    )
    from cinestage.assets.bible import (
        AssetBible, AssetRecord, AssetVersion, AssetReferenceImage, AssetKind, ReferenceRole,
    )
    from cinestage.assets.media import LocalAssetMediaStore
    from cinestage.assets.repository import LocalJsonAssetBibleRepository
    from cinestage.execution.first_frame_approval_store import FirstFrameApprovalStore
    from cinestage.execution.first_frame_composer import MultiReferenceFirstFrameComposer, CompositeArtifact
    from cinestage.execution.principal import ExecutionPrincipal

    repository = LocalJsonAssetBibleRepository(tmp_path / "bibles")
    media_store = LocalAssetMediaStore(tmp_path / "media")
    assets = []
    for asset_id, version_id, image_bytes in (
        ("character", "character-v1", b"\x89PNG\r\n\x1a\ncharacter"),
        ("scene", "scene-v1", b"\x89PNG\r\n\x1a\nscene"),
    ):
        stored = media_store.put_image(image_bytes, mime_type="image/png")
        reference = AssetReferenceImage(
            reference_id=stored.reference_id, asset_version_id=version_id,
            role=ReferenceRole.IDENTITY if asset_id == "character" else ReferenceRole.ENVIRONMENT,
            content_sha256=stored.content_sha256, approved=True,
        )
        version = AssetVersion(
            version_id=version_id, version_number=1, approved=True,
            reference_images=(reference,),
        )
        assets.append(AssetRecord(
            asset_id=asset_id, entity_id=asset_id, kind=AssetKind.CHARACTER if asset_id == "character" else AssetKind.ENVIRONMENT,
            canonical_name=asset_id, versions=(version,), active_version_id=version_id,
        ))
    bible = AssetBible(project_id="project-a", bible_id="bible-a", revision=1, assets=tuple(assets))
    repository.save(bible, tenant_id="tenant-a", project_id="project-a", expected_revision=0)

    app = create_app()
    configure_asset_services(
        app, repository=repository, media_store=media_store,
        provider_media_public_base_url="https://media.example",
        provider_media_signing_secret=b"s" * 32,
    )
    class Authenticator:
        def authenticate(self, request):
            return ExecutionPrincipal(
                user_id="u", tenant_id="tenant-a", project_id="project-a",
                scopes=frozenset({"first_frame:compose"}),
            )
    app.state.execution_authenticator = Authenticator()
    class Renderer:
        renderer_id = "trusted-renderer"
        renderer_version = "1"
        workflow_version = "1"
        def render(self, request):
            assert all(ref.uri.startswith("https://media.example/api/v1/assets/provider-media/") for ref in request.references)
            assert all(ref.approved for ref in request.references)
            return CompositeArtifact(
                uri="https://media.example/composite.png", content_sha256="c" * 64,
                mime_type="image/png", width=request.width, height=request.height,
                renderer_id=self.renderer_id, renderer_version=self.renderer_version,
                workflow_version=self.workflow_version,
                source_reference_ids=tuple(ref.reference_id for ref in request.references),
                source_reference_hashes=tuple(ref.content_sha256 for ref in request.references),
            )
    configure_first_frame_composer(app, MultiReferenceFirstFrameComposer(Renderer()))
    configure_first_frame_approval_store(app, FirstFrameApprovalStore(tmp_path / "reviews.sqlite3"))
    response = TestClient(app).post("/api/v1/first-frames/reviews", json={
        "bible_id": "bible-a", "project_id": "project-a", "episode_id": "e", "shot_id": "s",
        "references": [{"reference_id": item.reference_id}
                       for asset in assets for item in asset.versions[0].reference_images],
        "composition_instruction": "preserve approved source identity and layout",
    })
    assert response.status_code == 200, response.text
    assert response.json()["source_reference_hashes"] == [
        asset.versions[0].reference_images[0].content_sha256 for asset in assets
    ]


def test_director_revision_listing_is_tenant_project_and_shot_scoped(tmp_path):
    import copy, json
    from pathlib import Path
    from uuid import uuid4
    from cinestage.director.api import create_app
    from cinestage.director.revisions import RevisionStore
    from cinestage.execution.principal import ExecutionPrincipal

    fixture = json.loads((Path(__file__).parent / "fixtures/director_intent_two_person_handoff.v1.json").read_text())
    store = RevisionStore(tmp_path / "revisions.sqlite3")
    for tenant, project, shot in (
        ("tenant-a", "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"),
        ("tenant-b", "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"),
        ("tenant-a", "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"),
        ("tenant-a", "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"),
    ):
        intent = copy.deepcopy(fixture)
        intent.update(revision_id=str(uuid4()), project_id=project, shot_id=shot, status="draft")
        record = store.create_revision(intent, created_by="director", tenant_id=tenant)
        store.approve_revision(record.revision_id, approved_by="reviewer")

    class Authenticator:
        def authenticate(self, request):
            return ExecutionPrincipal(user_id="u", tenant_id="tenant-a", project_id="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
                scopes=frozenset({"first_frame:use"}))
    app = create_app()
    app.state.execution_authenticator = Authenticator()
    app.state.revision_store = store
    response = TestClient(app).get("/api/v1/director/revisions?shot_id=aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
    assert response.status_code == 200, response.text
    revisions = response.json()["revisions"]
    assert len(revisions) == 1
    assert revisions[0]["shot_id"] == "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    assert revisions[0]["project_id"] == "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    assert revisions[0]["status"] == "approved"


def test_director_revision_approval_endpoint_is_tenant_project_scoped(tmp_path):
    import json
    from pathlib import Path
    from uuid import uuid4
    from cinestage.director.api import create_app, configure_revision_store
    from cinestage.director.revisions import RevisionStore
    from cinestage.execution.principal import ExecutionPrincipal

    intent = json.loads((Path(__file__).parent / "fixtures/director_intent_two_person_handoff.v1.json").read_text())
    intent.update(revision_id=str(uuid4()), project_id="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", status="draft")
    store = RevisionStore(tmp_path / "revisions.sqlite3")
    record = store.create_revision(intent, created_by="director", tenant_id="tenant-a")

    class Authenticator:
        def authenticate(self, request):
            return ExecutionPrincipal(user_id="reviewer", tenant_id="tenant-b", project_id="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
                scopes=frozenset({"director:approve"}))
    app = create_app()
    app.state.execution_authenticator = Authenticator()
    configure_revision_store(app, store)
    denied = TestClient(app).post(f"/api/v1/director/revisions/{record.revision_id}/approve")
    assert denied.status_code == 404
    assert store.get_revision(record.revision_id).status == "draft"


def test_execution_plan_compiles_from_tenant_scoped_approved_revision_and_asset_bible(tmp_path):
    import copy, json
    from pathlib import Path
    from cinestage.director.api import create_app, configure_revision_store, configure_generation_provider
    from cinestage.director.revisions import RevisionStore
    from cinestage.assets.bible import AssetBible, AssetRecord, AssetVersion, AssetKind
    from cinestage.director.compiler_models import ProviderCapabilities
    from cinestage.execution.providers import MockGenerationProvider
    from cinestage.execution.principal import ExecutionPrincipal

    fixture = json.loads((Path(__file__).parent / "fixtures/director_intent_two_person_handoff.v1.json").read_text())
    store = RevisionStore(tmp_path / "revisions.sqlite3")
    record = store.create_revision(copy.deepcopy(fixture), created_by="director", tenant_id="tenant-a")
    store.approve_revision(
        record.revision_id, approved_by="reviewer",
        tenant_id="tenant-a", project_id=fixture["project_id"],
    )

    bible = AssetBible(
        project_id=fixture["project_id"], bible_id="bible-a", revision=1,
        assets=(
            AssetRecord(asset_id="char-w", entity_id="woman", kind=AssetKind.CHARACTER,
                canonical_name="Woman", versions=(AssetVersion(version_id="char-woman-v3", version_number=3, approved=True, locked=True),),
                active_version_id="char-woman-v3"),
            AssetRecord(asset_id="char-m", entity_id="man", kind=AssetKind.CHARACTER,
                canonical_name="Man", versions=(AssetVersion(version_id="char-man-v2", version_number=2, approved=True, locked=True),),
                active_version_id="char-man-v2"),
            AssetRecord(asset_id="prop-cup", entity_id="cup-v1", kind=AssetKind.PROP,
                canonical_name="Ceramic cup", versions=(AssetVersion(version_id="cup-v1", version_number=1, approved=True, locked=True),),
                active_version_id="cup-v1"),
        ),
    )
    class Repository:
        def get(self, *, tenant_id, project_id, bible_id):
            assert (tenant_id, project_id, bible_id) == ("tenant-a", fixture["project_id"], "bible-a")
            return bible
    class Authenticator:
        def authenticate(self, request):
            return ExecutionPrincipal(user_id="u", tenant_id="tenant-a", project_id=fixture["project_id"],
                scopes=frozenset({"director:compile"}))

    app = create_app()
    app.state.execution_authenticator = Authenticator()
    app.state.asset_bible_repository = Repository()
    configure_revision_store(app, store)
    configure_generation_provider(
        app, MockGenerationProvider("ltx", "ltx-2-5-fast"),
        ProviderCapabilities(provider_id="ltx", model_id="ltx-2-5-fast",
            capability_version="test-v1", supported_modes=("video",)),
    )
    response = TestClient(app).post(
        f"/api/v1/director/revisions/{record.revision_id}/execution-plan",
        json={"bible_id": "bible-a", "provider_id": "ltx", "model_id": "ltx-2-5-fast", "mode": "video"},
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["plan"]["intent_revision_id"] == record.revision_id
    assert result["plan"]["shot_id"] == fixture["shot_id"]
    assert result["routes"][0]["prompt_package"]["model_id"] == "ltx-2-5-fast"
