"""Webhook secret resolution and constant-time signature verification."""

from __future__ import annotations

import hashlib
import hmac
from collections.abc import Mapping

from polymd.config import CourseEntry, resolve_env_secret

_SHA256_PREFIX = "sha256="


def resolve_webhook_secret(
    course: CourseEntry,
    *,
    environ: Mapping[str, str] | None = None,
) -> str | None:
    """Resolve ``course.webhook_secret_env`` via ``resolve_env_secret``.

    Returns ``None`` if unconfigured, unset, empty, or whitespace-only.
    """
    return resolve_env_secret(course.webhook_secret_env, required=False, environ=environ)


def verify_webhook_signature(
    secret: str | None,
    payload_bytes: bytes,
    headers: Mapping[str, str],
) -> bool:
    """Verify an incoming Forgejo or GitHub push webhook request in constant time.

    Rejects immediately if ``secret`` is ``None``, empty, or whitespace-only.
    Performs case-insensitive header lookup and accepts ANY valid match:

    1. ``X-Hub-Signature-256``: ``sha256=<hex_digest>`` (prefix required).
    2. ``X-Forgejo-Signature``: ``<hex_digest>`` or ``sha256=<hex_digest>``.
    3. ``Authorization``: ``Bearer <secret>`` (case-insensitive scheme).
    """
    if secret is None or not secret.strip():
        return False

    lowered = {key.lower(): value for key, value in headers.items()}
    expected_hex = hmac.new(secret.encode("utf-8"), payload_bytes, hashlib.sha256).hexdigest()

    # 1. X-Hub-Signature-256 (prefix strictly required)
    hub_sig = lowered.get("x-hub-signature-256")
    if hub_sig is not None:
        hub_stripped = hub_sig.strip()
        if hub_stripped.lower().startswith(_SHA256_PREFIX):
            provided = hub_stripped[len(_SHA256_PREFIX) :].lower()
            if provided and hmac.compare_digest(provided, expected_hex):
                return True

    # 2. X-Forgejo-Signature (bare hex or sha256= prefix)
    forgejo_sig = lowered.get("x-forgejo-signature")
    if forgejo_sig is not None:
        forgejo_stripped = forgejo_sig.strip()
        if forgejo_stripped.lower().startswith(_SHA256_PREFIX):
            provided = forgejo_stripped[len(_SHA256_PREFIX) :].lower()
        else:
            provided = forgejo_stripped.lower()
        if provided and hmac.compare_digest(provided, expected_hex):
            return True

    # 3. Authorization: Bearer <secret>
    auth_header = lowered.get("authorization")
    if auth_header is not None:
        parts = auth_header.strip().split()
        if (
            len(parts) == 2
            and parts[0].lower() == "bearer"
            and hmac.compare_digest(parts[1], secret)
        ):
            return True

    return False
