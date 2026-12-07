import base64

import pytest

from cinestage.execution.worker_media import (
    PUBLIC_URL_ENV, SIGNING_SECRET_ENV, TTL_ENV,
    configure_worker_media_resolver,
)


class FakeExecutionService:
    media_resolver = "old-resolver"


class FakeRepository:
    pass


class FakeMediaStore:
    pass


def test_worker_bootstrap_configures_signed_resolver_from_environment():
    service = FakeExecutionService()
    secret = b"worker-secret-material-" + b"x" * 16
    resolver = configure_worker_media_resolver(
        service,
        repository=FakeRepository(),
        media_store=FakeMediaStore(),
        environ={
            PUBLIC_URL_ENV: "https://media.example.test",
            SIGNING_SECRET_ENV: base64.b64encode(secret).decode("ascii"),
            TTL_ENV: "180",
        },
    )
    assert resolver is service.media_resolver
    assert resolver.public_base_url == "https://media.example.test"
    assert resolver.ttl_seconds == 180


def test_worker_bootstrap_disables_resolver_when_not_configured():
    service = FakeExecutionService()
    result = configure_worker_media_resolver(
        service, repository=FakeRepository(), media_store=FakeMediaStore(), environ={},
    )
    assert result is None
    assert service.media_resolver is None


def test_worker_bootstrap_rejects_partial_configuration():
    with pytest.raises(ValueError, match="configured together"):
        configure_worker_media_resolver(
            FakeExecutionService(), repository=FakeRepository(),
            media_store=FakeMediaStore(), environ={PUBLIC_URL_ENV: "https://media.example.test"},
        )


def test_worker_bootstrap_rejects_weak_or_invalid_secret():
    with pytest.raises(ValueError, match="32 bytes"):
        configure_worker_media_resolver(
            FakeExecutionService(), repository=FakeRepository(),
            media_store=FakeMediaStore(),
            environ={
                PUBLIC_URL_ENV: "https://media.example.test",
                SIGNING_SECRET_ENV: base64.b64encode(b"short").decode("ascii"),
            },
        )
    with pytest.raises(ValueError, match="valid base64"):
        configure_worker_media_resolver(
            FakeExecutionService(), repository=FakeRepository(),
            media_store=FakeMediaStore(),
            environ={
                PUBLIC_URL_ENV: "https://media.example.test",
                SIGNING_SECRET_ENV: "not base64!",
            },
        )


def test_worker_bootstrap_rejects_invalid_ttl():
    with pytest.raises(ValueError, match="must be an integer"):
        configure_worker_media_resolver(
            FakeExecutionService(), repository=FakeRepository(),
            media_store=FakeMediaStore(),
            environ={
                PUBLIC_URL_ENV: "https://media.example.test",
                SIGNING_SECRET_ENV: base64.b64encode(b"s" * 32).decode("ascii"),
                TTL_ENV: "soon",
            },
        )
