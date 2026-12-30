"""Tests for webhook secret resolution and constant-time signature verification."""

from __future__ import annotations

import hashlib
import hmac

import pytest

from polymd.config import CourseEntry, LocalCourseSource
from polymd.sync.webhook import resolve_webhook_secret, verify_webhook_signature


def _hmac_hex(secret: str, payload: bytes) -> str:
    return hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()


def _make_course(webhook_secret_env: str | None = None) -> CourseEntry:
    return CourseEntry(
        slug="demo-course",
        source=LocalCourseSource(type="local", path="."),
        webhook_secret_env=webhook_secret_env,
    )


class TestResolveWebhookSecret:
    def test_returns_none_when_unconfigured(self) -> None:
        course = _make_course(webhook_secret_env=None)
        assert resolve_webhook_secret(course, environ={"HOOK_SECRET": "value"}) is None

    def test_returns_none_when_env_unset_or_blank(self) -> None:
        course = _make_course(webhook_secret_env="HOOK_SECRET")
        assert resolve_webhook_secret(course, environ={}) is None
        assert resolve_webhook_secret(course, environ={"HOOK_SECRET": ""}) is None
        assert resolve_webhook_secret(course, environ={"HOOK_SECRET": "   \t  "}) is None

    def test_returns_secret_when_present(self) -> None:
        course = _make_course(webhook_secret_env="HOOK_SECRET")
        assert resolve_webhook_secret(course, environ={"HOOK_SECRET": "top-secret"}) == "top-secret"


class TestVerifyWebhookSignature:
    PAYLOAD = b'{"ref":"refs/heads/main","repository":{"name":"course"}}'
    SECRET = "my-webhook-secret-123"

    @pytest.mark.parametrize("secret", [None, "", "   "])
    def test_rejects_missing_or_empty_secret(self, secret: str | None) -> None:
        sig = _hmac_hex("anything", self.PAYLOAD)
        headers = {
            "X-Hub-Signature-256": f"sha256={sig}",
            "X-Forgejo-Signature": sig,
            "Authorization": "Bearer anything",
        }
        assert verify_webhook_signature(secret, self.PAYLOAD, headers) is False

    def test_accepts_valid_github_signature_case_insensitive_header(self) -> None:
        digest = _hmac_hex(self.SECRET, self.PAYLOAD)
        assert verify_webhook_signature(
            self.SECRET,
            self.PAYLOAD,
            {"x-hub-signature-256": f"sha256={digest}"},
        )
        assert verify_webhook_signature(
            self.SECRET,
            self.PAYLOAD,
            {"X-Hub-Signature-256": f"sha256={digest.upper()}"},
        )

    def test_rejects_github_signature_without_sha256_prefix(self) -> None:
        digest = _hmac_hex(self.SECRET, self.PAYLOAD)
        assert (
            verify_webhook_signature(
                self.SECRET,
                self.PAYLOAD,
                {"X-Hub-Signature-256": digest},
            )
            is False
        )

    def test_accepts_valid_forgejo_signature_bare_and_prefixed(self) -> None:
        digest = _hmac_hex(self.SECRET, self.PAYLOAD)
        assert verify_webhook_signature(
            self.SECRET,
            self.PAYLOAD,
            {"X-Forgejo-Signature": digest},
        )
        assert verify_webhook_signature(
            self.SECRET,
            self.PAYLOAD,
            {"x-forgejo-signature": f"sha256={digest}"},
        )

    def test_accepts_valid_bearer_token_case_insensitive_scheme(self) -> None:
        assert verify_webhook_signature(
            self.SECRET,
            self.PAYLOAD,
            {"Authorization": f"Bearer {self.SECRET}"},
        )
        assert verify_webhook_signature(
            self.SECRET,
            self.PAYLOAD,
            {"authorization": f"bearer {self.SECRET}"},
        )

    def test_rejects_tampered_payload_wrong_secret_and_malformed_headers(self) -> None:
        digest = _hmac_hex(self.SECRET, self.PAYLOAD)
        tampered = b'{"ref":"refs/heads/evil"}'

        assert (
            verify_webhook_signature(
                self.SECRET, tampered, {"X-Hub-Signature-256": f"sha256={digest}"}
            )
            is False
        )
        assert (
            verify_webhook_signature(
                "wrong-secret", self.PAYLOAD, {"X-Forgejo-Signature": digest}
            )
            is False
        )
        assert (
            verify_webhook_signature(self.SECRET, self.PAYLOAD, {}) is False
        )
        assert (
            verify_webhook_signature(
                self.SECRET, self.PAYLOAD, {"Authorization": f"Basic {self.SECRET}"}
            )
            is False
        )
        assert (
            verify_webhook_signature(
                self.SECRET, self.PAYLOAD, {"Authorization": "Bearer "}
            )
            is False
        )
        assert (
            verify_webhook_signature(
                self.SECRET, self.PAYLOAD, {"Authorization": f"Bearer {self.SECRET} extra"}
            )
            is False
        )
        assert (
            verify_webhook_signature(
                self.SECRET, self.PAYLOAD, {"X-Forgejo-Signature": "sha1=deadbeef"}
            )
            is False
        )
        assert (
            verify_webhook_signature(
                self.SECRET, self.PAYLOAD, {"X-Hub-Signature-256": "md5=deadbeef"}
            )
            is False
        )
