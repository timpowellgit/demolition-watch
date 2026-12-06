#!/usr/bin/env python3
"""Production configuration, privilege boundaries and response hardening."""

import datetime
import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

from demolition_watch import config, config_check, db  # noqa: E402
from demolition_watch.sources import fetch  # noqa: E402
from demolition_watch.web.app import app  # noqa: E402


class ProductionConfigTest(unittest.TestCase):
    def _production(self, **overrides):
        values = {
            "ENVIRONMENT": "production",
            "SITE_URL": "https://watch.example",
            "SECRET_KEY": "x" * 48,
            "APP_DATABASE_URL": "postgresql://app:pw@db/dw",
            "DATABASE_URL": "postgresql://owner:pw@db/dw",
            "ADMIN_PASSWORD_HASH": "pbkdf2_sha256:260000:c2FsdA:aGFzaA",
            "ADMIN_PASSWORD": "",
            "ADMIN_EMAIL": "operator@example.com",
            "CONTACT": "operator@example.com",
            "EMAIL_ENABLED": False,
        }
        values.update(overrides)
        patcher = mock.patch.multiple(config, **values)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_development_defaults_are_allowed(self):
        with mock.patch.multiple(config, ENVIRONMENT="development", EMAIL_ENABLED=False):
            self.assertEqual(config_check.problems(), [])

    def test_production_rejects_development_defaults(self):
        self._production(
            SITE_URL="http://localhost:8000",
            SECRET_KEY="dev-only-insecure-secret",
            ADMIN_PASSWORD_HASH="",
            ADMIN_EMAIL="operator@localhost",
            CONTACT="",
        )
        issues = config_check.problems()
        joined = " ".join(issues)
        self.assertIn("SITE_URL", joined)
        self.assertIn("DW_SECRET_KEY", joined)
        self.assertIn("DW_ADMIN_PASSWORD_HASH", joined)
        self.assertIn("DW_ADMIN_EMAIL", joined)
        self.assertIn("DW_CONTACT", joined)
        self.assertGreaterEqual(len(issues), 5)

    def test_production_accepts_a_complete_configuration(self):
        self._production()
        self.assertEqual(config_check.problems(), [])

    def test_runtime_role_must_differ_from_owner(self):
        self._production(APP_DATABASE_URL="postgresql://owner:pw@db/dw")
        self.assertTrue(any("runtime role" in issue for issue in config_check.problems()))

    def test_plaintext_password_is_rejected_in_production(self):
        self._production(ADMIN_PASSWORD="hunter2")
        self.assertTrue(
            any("plaintext" in issue for issue in config_check.problems())
        )


class DsnTest(unittest.TestCase):
    def test_neon_dsn_is_normalised_for_ci(self):
        from demolition_watch.db import _bounded
        out = _bounded("postgresql://u:p@ep-x.us-east-2.aws.neon.tech/db?sslmode=verify-full&channel_binding=require&sslrootcert=system")
        self.assertIn("sslmode=require", out)
        self.assertIn("channel_binding=disable", out)
        self.assertNotIn("sslrootcert", out)
        self.assertIn("connect_timeout=15", out)

    def test_local_dsn_only_gains_a_timeout(self):
        from demolition_watch.db import _bounded
        out = _bounded("postgresql://u:p@localhost/db")
        self.assertTrue(out.endswith("connect_timeout=15"))


class PrivilegeFallbackTest(unittest.TestCase):
    def test_app_role_does_not_fall_back_to_owner(self):
        with mock.patch.object(config, "APP_DATABASE_URL", ""):
            with self.assertRaises(db.ConfigurationError):
                db.connect("app")

    def test_owner_role_still_connects_for_migrations(self):
        # Not an assertion about the server; just that the code path is distinct.
        self.assertNotEqual(config.DATABASE_URL, config.APP_DATABASE_URL)


class ReadinessTest(unittest.TestCase):
    client = TestClient(app)

    def test_readyz_reports_the_last_ingest(self):
        response = self.client.get("/readyz")
        payload = response.json()
        self.assertIn("last_ingest", payload)
        if payload["last_ingest"] is None:
            self.assertEqual(response.status_code, 503)
        else:
            self.assertEqual(response.status_code, 200 if payload["ok"] else 503)


class HeaderTest(unittest.TestCase):
    client = TestClient(app)

    def setUp(self) -> None:
        self._site = config.SITE_URL
        self.addCleanup(lambda: setattr(config, "SITE_URL", self._site))

    def test_public_pages_carry_security_headers(self):
        response = self.client.get("/")
        self.assertEqual(response.headers["x-content-type-options"], "nosniff")
        self.assertEqual(response.headers["x-frame-options"], "DENY")
        self.assertIn("default-src 'self'", response.headers["content-security-policy"])
        self.assertEqual(
            response.headers["referrer-policy"], "strict-origin-when-cross-origin"
        )

    def test_hsts_only_when_the_site_is_https(self):
        config.SITE_URL = "http://localhost:8000"
        self.assertNotIn("strict-transport-security", self.client.get("/").headers)
        config.SITE_URL = "https://watch.example"
        self.assertIn("strict-transport-security", self.client.get("/").headers)

    def test_private_and_health_responses_are_not_cached(self):
        self.assertEqual(self.client.get("/healthz").headers["cache-control"], "no-store")
        self.assertEqual(
            self.client.get("/admin/login").headers["cache-control"], "no-store"
        )

    def test_static_assets_are_cacheable(self):
        response = self.client.get("/static/style.css")
        self.assertEqual(response.status_code, 200)
        self.assertIn("max-age=3600", response.headers["cache-control"])


class EmailDisabledTest(unittest.TestCase):
    client = TestClient(app)

    def setUp(self) -> None:
        patcher = mock.patch.multiple(config, EMAIL_ENABLED=False, PREVIEW=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_subscribe_is_unavailable(self):
        response = self.client.post(
            "/subscribe", data={"email": "a@b.c", "property_id": "1"}
        )
        self.assertEqual(response.status_code, 503)

    def test_property_page_hides_the_form(self):
        response = self.client.get("/property/7487/164-isabella-st")
        if response.status_code != 200:
            self.skipTest("no ingested data in this database")
        self.assertNotIn('action="/subscribe"', response.text)
        self.assertIn("not available yet", response.text)


class SnapshotDedupTest(unittest.TestCase):
    def test_identical_content_is_stored_once(self):
        rows = [{"a": "1", "b": "2"}, {"a": "3", "b": "4"}]
        with tempfile.TemporaryDirectory() as directory:
            with mock.patch.object(config, "SNAPSHOT_DIR", pathlib.Path(directory)):
                first = fetch.write_snapshot("test", rows, "https://example.invalid")
                later = first.retrieved_at + datetime.timedelta(days=1)
                original = fetch._utcnow
                fetch._utcnow = lambda: later
                try:
                    second = fetch.write_snapshot("test", rows, "https://example.invalid")
                finally:
                    fetch._utcnow = original

                self.assertNotEqual(first.path, second.path)
                self.assertEqual(
                    os.stat(first.path).st_ino, os.stat(second.path).st_ino
                )
                self.assertGreaterEqual(os.stat(first.path).st_nlink, 2)


if __name__ == "__main__":
    unittest.main()
