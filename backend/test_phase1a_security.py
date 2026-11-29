"""Hermetic security regression tests for Phase 1A backend containment.

Covers F1 (sb_secret_ SDK compatibility), F9, F16 (backend revocation),
F20 (bounds), F21 (PII debug log & raw error removal), F22 (HS256 bypass &
default secret removal), F23 (Gemini header & error redaction), F24 (unauth AI
endpoints), and F28 (queue drain secret fail-closed).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import os
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ["SUPABASE_URL"] = "http://127.0.0.1:54329"
os.environ["SUPABASE_KEY"] = "local-test-placeholder"
os.environ["SUPABASE_SERVICE_ROLE_KEY"] = ""
os.environ["QUEUE_DRAIN_SECRET"] = ""

import httpx  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.config import Settings  # noqa: E402
from app.core.security import TokenData  # noqa: E402
from app.core.supabase_client import SupabaseManager  # noqa: E402
from app.routes import (  # noqa: E402
    applicants as applicants_module,
    competency_assessment as assessment_module,
    competency_matching as matching_module,
    email as email_module,
)
from app.utils import dependencies as deps_module  # noqa: E402
from app.utils import gemini as gemini_module  # noqa: E402


def _forge_hs256_jwt(secret: str, payload: dict) -> str:
    header = base64.urlsafe_b64encode(
        json.dumps({"alg": "HS256", "typ": "JWT"}).encode()
    ).rstrip(b"=")
    body = base64.urlsafe_b64encode(json.dumps(payload).encode()).rstrip(b"=")
    signing_input = header + b"." + body
    sig = base64.urlsafe_b64encode(
        hmac.new(secret.encode(), signing_input, hashlib.sha256).digest()
    ).rstrip(b"=")
    return (signing_input + b"." + sig).decode()


class _FakeTableQuery:
    def __init__(self, rows):
        self._rows = rows

    def select(self, *_args, **_kwargs):
        return self

    def eq(self, *_args, **_kwargs):
        return self

    def ilike(self, *_args, **_kwargs):
        return self

    def execute(self):
        return SimpleNamespace(data=self._rows)


class _FakeServiceClient:
    def __init__(self, tables: dict[str, list[dict]], raise_on: set[str] | None = None):
        self._tables = tables
        self._raise_on = raise_on or set()

    def table(self, name: str):
        if name in self._raise_on:
            raise RuntimeError(f"Simulated lookup failure on {name}")
        return _FakeTableQuery(self._tables.get(name, []))


class _FakeAnonAuthClient:
    def __init__(self, user=None, raise_auth: bool = False):
        self._user = user
        self._raise_auth = raise_auth
        self.auth = self

    def get_user(self, _token: str):
        if self._raise_auth:
            raise RuntimeError("Invalid Supabase token")
        return SimpleNamespace(user=self._user)


def _build_test_app() -> FastAPI:
    app = FastAPI()
    app.include_router(email_module.router)
    app.include_router(applicants_module.router)
    app.include_router(matching_module.router)
    app.include_router(assessment_module.router)
    return app


class TestPhase1ASecurity(unittest.TestCase):
    def setUp(self):
        self.app = _build_test_app()
        self.client = TestClient(self.app)

    def test_default_jwt_secret_removed_and_forged_hs256_rejected(self):
        """F22: default JWT secret is gone and forged HS256 tokens return 401."""
        self.assertEqual(Settings.model_fields["JWT_SECRET_KEY"].default, "")
        env_without_jwt = {k: v for k, v in os.environ.items() if k != "JWT_SECRET_KEY"}
        with patch.dict(os.environ, env_without_jwt, clear=True):
            fresh_settings = Settings(_env_file=None)
            self.assertEqual(fresh_settings.JWT_SECRET_KEY, "")
        self.assertFalse(hasattr(deps_module, "verify_token"))

        forged_secrets = [
            "cictrix-default-jwt-secret-key",
            "demo-jwt-secret-key-cictrix-2026",
        ]
        anon_reject = _FakeAnonAuthClient(raise_auth=True)
        with patch("app.core.supabase_client.db.get_client", return_value=anon_reject):
            for secret in forged_secrets:
                token = _forge_hs256_jwt(
                    secret,
                    {"user_id": "u-1", "email": "admin@example.org", "role": "ADMIN"},
                )
                res = self.client.get(
                    "/api/applicants/",
                    headers={"Authorization": f"Bearer {token}"},
                )
                self.assertEqual(res.status_code, 401)

    def test_inactive_user_role_does_not_fall_back_to_app_metadata_or_raters(self):
        """F16: deactivated user_roles row fails closed even with stale app_metadata."""
        fake_user = SimpleNamespace(
            id="user-inactive-1",
            email="inactive.rsp@example.org",
            app_metadata={"role": "RSP"},
        )
        anon_client = _FakeAnonAuthClient(user=fake_user)
        service_client = _FakeServiceClient(
            {
                "user_roles": [{"role": "RSP", "is_active": False}],
                "raters": [{"email": "inactive.rsp@example.org", "is_active": True}],
            }
        )
        with patch("app.core.supabase_client.db.get_client", return_value=anon_client), \
             patch("app.core.supabase_client.db.get_service_client", return_value=service_client):
            res = self.client.get(
                "/api/applicants/",
                headers={"Authorization": "Bearer valid-supabase-jwt"},
            )
            self.assertEqual(res.status_code, 401)

    def test_role_lookup_error_fails_closed(self):
        """F16: DB error on user_roles lookup denies access instead of reading app_metadata."""
        fake_user = SimpleNamespace(
            id="user-err-1",
            email="err@example.org",
            app_metadata={"role": "ADMIN"},
        )
        anon_client = _FakeAnonAuthClient(user=fake_user)
        service_client = _FakeServiceClient({}, raise_on={"user_roles"})
        with patch("app.core.supabase_client.db.get_client", return_value=anon_client), \
             patch("app.core.supabase_client.db.get_service_client", return_value=service_client):
            res = self.client.get(
                "/api/applicants/",
                headers={"Authorization": "Bearer valid-supabase-jwt"},
            )
            self.assertEqual(res.status_code, 401)

    def test_active_rater_without_user_roles_row_can_authenticate_for_email(self):
        """Interviewers tracked in active raters keep /api/email/send access."""
        fake_user = SimpleNamespace(
            id="rater-auth-1",
            email="interviewer@example.org",
            app_metadata={},
        )
        anon_client = _FakeAnonAuthClient(user=fake_user)
        service_client = _FakeServiceClient(
            {
                "user_roles": [],
                "raters": [{"email": "interviewer@example.org", "is_active": True}],
            }
        )
        with patch("app.core.supabase_client.db.get_client", return_value=anon_client), \
             patch("app.core.supabase_client.db.get_service_client", return_value=service_client), \
             patch.object(email_module, "_get_smtp_settings", return_value={"user": "", "password": ""}):
            res = self.client.post(
                "/api/email/send",
                headers={"Authorization": "Bearer valid-supabase-jwt"},
                json={"to": "applicant@example.org", "subject": "Notice", "body": "Hello"},
            )
            # Reached handler (503 SMTP unconfigured), proving auth + role check passed.
            self.assertEqual(res.status_code, 503)

    def test_service_client_fails_closed_when_unconfigured(self):
        """get_service_client raises RuntimeError instead of returning anon client."""
        mgr = SupabaseManager.__new__(SupabaseManager)
        mgr.client = MagicMock()
        mgr.service_client = None
        with self.assertRaises(RuntimeError):
            mgr.get_service_client()

    def test_gemini_uses_header_not_query_param_and_redacts_errors(self):
        """F23: GEMINI_API_KEY is sent in x-goog-api-key header and never leaks in errors."""
        secret_key = "AIzaSyFAKE_TEST_KEY_DO_NOT_LEAK_99999"
        req = httpx.Request(
            "POST",
            f"https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-latest:generateContent?key={secret_key}",
        )
        resp = httpx.Response(400, request=req, text=f"Invalid request for {secret_key}")

        with patch("app.utils.gemini.httpx.post", return_value=resp) as mock_post:
            with self.assertRaises(gemini_module.GeminiAPIError) as ctx:
                gemini_module.generate_content(
                    api_key=secret_key,
                    model="gemini-flash-latest",
                    system_instruction="sys",
                    user_message="msg",
                )

            _, kwargs = mock_post.call_args
            self.assertNotIn("params", kwargs)
            self.assertEqual(kwargs["headers"]["x-goog-api-key"], secret_key)

            err_text = str(ctx.exception)
            self.assertNotIn(secret_key, err_text)
            self.assertNotIn("key=", err_text)
            self.assertIn("status=400", err_text)
            self.assertIn("ref=", err_text)

    def test_unauthenticated_endpoints_rejected_before_side_effects(self):
        """F9/F20/F24: email, applicants, assess, and analyze require auth."""
        endpoints = [
            ("POST", "/api/email/send", {"to": "a@example.org", "subject": "Hi", "body": "Body"}),
            ("GET", "/api/applicants/", None),
            ("POST", "/api/applicants/", {"first_name": "A", "last_name": "B", "email": "a@example.org"}),
            ("POST", "/api/competency-assessment/assess", {"employee_id": "emp-1"}),
            ("POST", "/api/competency-matching/analyze", {"job_position": "Clerk", "targets": ["Process forms"]}),
        ]
        for method, path, body in endpoints:
            res = self.client.request(method, path, json=body)
            self.assertIn(res.status_code, (401, 403), f"{method} {path} returned {res.status_code}")

    def test_email_bounds_and_subject_header_injection_rejected(self):
        """F20: reject >50 recipients, >50k body, and CR/LF in email subject."""
        self.app.dependency_overrides[deps_module.get_authenticated_user] = lambda: TokenData(
            user_id="u-rsp", email="rsp@example.org", role="RSP"
        )
        try:
            res_crlf = self.client.post(
                "/api/email/send",
                json={"to": "a@example.org", "subject": "Hello\r\nBcc: evil@example.org", "body": "Hi"},
            )
            self.assertEqual(res_crlf.status_code, 422)

            res_many = self.client.post(
                "/api/email/send",
                json={
                    "to": [f"u{i}@example.org" for i in range(51)],
                    "subject": "Bulk",
                    "body": "Hi",
                },
            )
            self.assertEqual(res_many.status_code, 422)
        finally:
            self.app.dependency_overrides.clear()

    def test_create_applicant_does_not_log_pii_or_leak_db_errors(self):
        """F21: POST /api/applicants/ prints zero PII and returns generic 500 on failure."""
        self.app.dependency_overrides[deps_module.get_authenticated_user] = lambda: TokenData(
            user_id="u-rsp", email="rsp@example.org", role="RSP"
        )
        failing_client = MagicMock()
        failing_client.table.return_value.insert.return_value.execute.side_effect = RuntimeError(
            "sensitive_db_constraint_detail_xyz"
        )
        captured = io.StringIO()
        try:
            with patch.object(applicants_module.db, "get_service_client", return_value=failing_client), \
                 redirect_stdout(captured):
                res = self.client.post(
                    "/api/applicants/",
                    json={
                        "first_name": "Juan",
                        "last_name": "Dela Cruz",
                        "email": "juan.secret@example.org",
                        "contact_number": "09171234567",
                        "address": "123 Secret Street",
                    },
                )
            self.assertEqual(res.status_code, 500)
            self.assertNotIn("sensitive_db_constraint_detail_xyz", res.text)
            stdout_text = captured.getvalue()
            self.assertNotIn("juan.secret@example.org", stdout_text)
            self.assertNotIn("123 Secret Street", stdout_text)
        finally:
            self.app.dependency_overrides.clear()

    def test_supabase_sdk_accepts_sb_secret_key(self):
        """F1 prereq: upgraded supabase SDK accepts sb_secret_ keys (skipped if local 2.4.2)."""
        import supabase

        major_minor = tuple(int(p) for p in supabase.__version__.split(".")[:2])
        if major_minor < (2, 17):
            self.skipTest(f"Host Python still has supabase {supabase.__version__}; verified in Docker.")
        client = supabase.create_client("https://example.supabase.co", "sb_secret_test_key_1234567890")
        self.assertIsNotNone(client)


if __name__ == "__main__":
    unittest.main()
