"""Worker bootstrap for provider-side Asset Bible media resolution.

Secrets are injected by the process environment (normally from a secret manager).
This module deliberately does not create repositories or storage adapters: the
worker must receive the same trusted adapters used by the API deployment.
"""
from __future__ import annotations

import base64
import binascii
import os
from typing import Mapping

from cinestage.assets.media import AssetMediaStore
from cinestage.assets.repository import AssetBibleRepository
from cinestage.assets.signed_media import SignedAssetMediaResolver


PUBLIC_URL_ENV = "CINESTAGE_PROVIDER_MEDIA_PUBLIC_BASE_URL"
SIGNING_SECRET_ENV = "CINESTAGE_PROVIDER_MEDIA_SIGNING_SECRET_B64"
TTL_ENV = "CINESTAGE_PROVIDER_MEDIA_TTL_SECONDS"


def _read_secret(value: str) -> bytes:
    try:
        secret = base64.b64decode(value.encode("ascii"), altchars=b"-_", validate=True)
    except (UnicodeEncodeError, binascii.Error) as exc:
        raise ValueError(f"{SIGNING_SECRET_ENV} must be valid base64") from exc
    if len(secret) < 32:
        raise ValueError(f"{SIGNING_SECRET_ENV} must decode to at least 32 bytes")
    return secret


def configure_worker_media_resolver(
    service,
    *,
    repository: AssetBibleRepository,
    media_store: AssetMediaStore,
    environ: Mapping[str, str] | None = None,
) -> SignedAssetMediaResolver | None:
    """Configure an ExecutionService for a separately running worker process.

    If neither media setting is present, media resolution remains disabled.
    Supplying only one setting is a configuration error (fail closed).
    The signing secret is base64-encoded to avoid shell/environment encoding
    ambiguity; it is decoded only in process memory and is never persisted.
    """
    env = os.environ if environ is None else environ
    public_url = env.get(PUBLIC_URL_ENV)
    encoded_secret = env.get(SIGNING_SECRET_ENV)
    if (public_url is None) != (encoded_secret is None):
        raise ValueError(
            f"{PUBLIC_URL_ENV} and {SIGNING_SECRET_ENV} must be configured together"
        )
    if public_url is None:
        service.media_resolver = None
        return None

    ttl_text = env.get(TTL_ENV, "300")
    try:
        ttl_seconds = int(ttl_text)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{TTL_ENV} must be an integer") from exc

    resolver = SignedAssetMediaResolver(
        repository=repository,
        media_store=media_store,
        public_base_url=public_url,
        signing_secret=_read_secret(encoded_secret),
        ttl_seconds=ttl_seconds,
    )
    service.media_resolver = resolver
    return resolver
