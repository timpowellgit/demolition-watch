#!/usr/bin/env python3
"""Administrative boundary tests.

These do not write through the HTTP API: writes are verified at the database
boundary and by the end-to-end run recorded in the milestone notes. What is
tested here is that every way of getting past the gate fails closed.
"""

import pathlib
import sys
import unittest
import uuid

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import psycopg  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from demolition_watch import config, db  # noqa: E402
from demolition_watch.web import session  # noqa: E402
from demolition_watch.web.app import app  # noqa: E402

ORIGIN = "http://testserver"


class AdminGateTest(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)
        self._saved = (config.ADMIN_PASSWORD, config.ADMIN_EMAIL, config.ADMIN_PASSWORD_HASH)
        config.ADMIN_PASSWORD = "correct-horse"
        config.ADMIN_PASSWORD_HASH = ""
        config.ADMIN_EMAIL = "operator@example.com"

    def tearDown(self) -> None:
        config.ADMIN_PASSWORD, config.ADMIN_EMAIL, config.ADMIN_PASSWORD_HASH = self._saved

    def _login(self, password: str = "correct-horse"):
        return self.client.post(
            "/admin/login",
            data={"email": "operator@example.com", "password": password},
            headers={"Origin": ORIGIN},
            follow_redirects=False,
        )

    def test_admin_requires_a_session(self):
        response = self.client.get("/admin", follow_redirects=False)
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "/admin/login")

    def test_wrong_password_does_not_create_a_session(self):
        response = self._login("wrong")
        self.assertEqual(response.status_code, 303)
        self.assertIn("error=invalid", response.headers["location"])
        self.assertNotIn(session.COOKIE_NAME, response.cookies)

    def test_login_sets_an_httponly_cookie(self):
        response = self._login()
        self.assertEqual(response.status_code, 303)
        cookie = response.headers["set-cookie"]
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=lax", cookie)
        self.assertIn(session.COOKIE_NAME, response.cookies)

    def test_foreign_origin_is_rejected_on_write(self):
        self._login()
        response = self.client.post(
            "/admin/logout", headers={"Origin": "https://attacker.example"}
        )
        self.assertEqual(response.status_code, 403)

    def test_missing_origin_is_rejected_on_write(self):
        self._login()
        response = self.client.post("/admin/logout")
        self.assertEqual(response.status_code, 403)

    def test_csrf_token_is_required(self):
        login = self._login()
        cookie = login.cookies[session.COOKIE_NAME]
        response = self.client.post(
            "/admin/logout",
            data={"csrf": "not-a-token"},
            headers={"Origin": ORIGIN},
        )
        self.assertEqual(response.status_code, 403)

        response = self.client.post(
            "/admin/logout",
            data={"csrf": session.csrf_token(cookie)},
            headers={"Origin": ORIGIN},
            follow_redirects=False,
        )
        self.assertEqual(response.status_code, 303)

    def test_operator_responses_are_not_cacheable(self):
        self._login()
        response = self.client.get("/admin/login")
        self.assertEqual(response.headers.get("cache-control"), "no-store")

    def test_disabled_admin_reports_unconfigured(self):
        config.ADMIN_PASSWORD = ""
        config.ADMIN_PASSWORD_HASH = ""
        response = self.client.get("/admin/login")
        self.assertIn("not configured", response.text.lower())


class NoticeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)
        self._saved = (config.ADMIN_PASSWORD, config.ADMIN_EMAIL, config.ADMIN_PASSWORD_HASH)
        config.ADMIN_PASSWORD = "correct-horse"
        config.ADMIN_PASSWORD_HASH = ""
        config.ADMIN_EMAIL = "operator@example.com"
        self.client.post(
            "/admin/login",
            data={"email": "operator@example.com", "password": "correct-horse"},
            headers={"Origin": ORIGIN},
        )

    def tearDown(self) -> None:
        config.ADMIN_PASSWORD, config.ADMIN_EMAIL, config.ADMIN_PASSWORD_HASH = self._saved

    def test_notice_requires_a_session(self):
        anonymous = TestClient(app)
        response = anonymous.get("/admin/property/1/notice", follow_redirects=False)
        self.assertEqual(response.status_code, 303)

    def test_unknown_property_has_no_notice(self):
        response = self.client.get("/admin/property/99999999/notice")
        self.assertEqual(response.status_code, 404)

    def test_verified_notice_contains_the_required_parts(self):
        conn = db.connect("owner")
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    "select pl.property_id from candidate_assessment ca "
                    "join property_link pl on pl.entity_type = 'application' "
                    "     and pl.entity_id = ca.application_id "
                    "where ca.is_current and ca.evidence_level = 3 limit 1"
                )
                row = cursor.fetchone()
        finally:
            conn.close()
        if row is None:
            self.skipTest("no verified proposal in this database")

        response = self.client.get(f"/admin/property/{row[0]}/notice")
        self.assertEqual(response.status_code, 200)
        self.assertIn("not an eviction notice", response.text.lower())
        self.assertIn("<svg", response.text)
        self.assertIn("Open Government Licence", response.text)
        self.assertIn("independent", response.text.lower())


class LevelThreeConstraintTest(unittest.TestCase):
    """Level 3 is impossible without a document, even for direct SQL."""

    @classmethod
    def setUpClass(cls) -> None:
        try:
            cls.conn = db.connect("owner")
            db.migrate(cls.conn)
        except psycopg.OperationalError as error:
            raise unittest.SkipTest(f"no database: {error}") from error

    @classmethod
    def tearDownClass(cls) -> None:
        cls.conn.close()

    def tearDown(self) -> None:
        self.conn.rollback()

    def test_level_three_without_a_document_is_rejected(self):
        with self.conn.cursor() as cursor:
            cursor.execute("select id from application limit 1")
            row = cursor.fetchone()
        if row is None:
            self.skipTest("database has no applications")
        application_id = row[0]
        with self.assertRaises(psycopg.errors.CheckViolation):
            with self.conn.transaction():
                with self.conn.cursor() as cursor:
                    cursor.execute(
                        "insert into candidate_assessment "
                        "(application_id, evidence_level, classification, reason, "
                        " signals, source_refs, input_hash) "
                        "values (%s, 3, 'documented_demolition_proposal', 'test', "
                        " '{}'::jsonb, '{}'::jsonb, %s)",
                        (application_id, uuid.uuid4().hex),
                    )


if __name__ == "__main__":
    unittest.main()
