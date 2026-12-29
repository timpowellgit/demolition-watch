#!/usr/bin/env python3
"""End-to-end tests for the public site against the real database.

Split in two: pages that render with no data at all (so CI covers the app even
on an empty database), and pages that need ingested records (skipped when the
database is empty).
"""

import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import psycopg  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from demolition_watch import db  # noqa: E402
from demolition_watch.web.app import app  # noqa: E402


def _database_ready() -> bool:
    conn = db.connect("owner")
    try:
        db.migrate(conn)
        with conn.cursor() as cursor:
            cursor.execute("select count(*) from application")
            return cursor.fetchone()[0] > 0
    finally:
        conn.close()


class SiteShellTest(unittest.TestCase):
    """Works on an empty database: no claims, no data, no crashes."""

    client = TestClient(app)

    @classmethod
    def setUpClass(cls) -> None:
        try:
            conn = db.connect("owner")
            db.migrate(conn)
            conn.close()
        except psycopg.OperationalError as error:
            raise unittest.SkipTest(f"no database: {error}") from error

    def test_home_page_renders_with_the_three_levels(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Check your building", response.text)
        self.assertIn("Application detected", response.text)
        self.assertIn("not an eviction notice", response.text)

    def test_about_page_states_method_and_limits(self):
        response = self.client.get("/about")
        self.assertEqual(response.status_code, 200)
        self.assertIn("82.8%", response.text)
        self.assertIn("Limitations", response.text)
        self.assertIn("Privacy", response.text)

    def test_slugs_are_capped_for_long_multi_address_records(self):
        from demolition_watch.web.templating import slugify
        value = "0 MAIN STREET " * 40
        slug = slugify(value)
        self.assertLessEqual(len(slug), 80)
        self.assertFalse(slug.endswith("-"))

    def test_unknown_property_is_404(self):
        response = self.client.get("/property/99999999/nope")
        self.assertEqual(response.status_code, 404)

    def test_sitemap_and_robots(self):
        self.assertEqual(self.client.get("/robots.txt").status_code, 200)
        sitemap = self.client.get("/sitemap.xml")
        self.assertEqual(sitemap.status_code, 200)
        self.assertIn("<urlset", sitemap.text)

    def test_feed_is_well_formed(self):
        response = self.client.get("/feed.xml")
        self.assertEqual(response.status_code, 200)
        self.assertIn("<rss", response.text)
        self.assertIn("<channel>", response.text)

    def test_health_reports_the_database(self):
        payload = self.client.get("/healthz").json()
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["database"], "up")

    def test_no_unverified_claim_is_worded_as_a_decision(self):
        response = self.client.get("/")
        for unsafe in ("has been approved for demolition at this address", "must vacate"):
            self.assertNotIn(unsafe, response.text.lower())


class SiteDataTest(unittest.TestCase):
    """Needs ingested records; skipped in CI, which does not download data."""

    client = TestClient(app)

    @classmethod
    def setUpClass(cls) -> None:
        try:
            if not _database_ready():
                raise unittest.SkipTest("database has no ingested applications")
        except psycopg.OperationalError as error:
            raise unittest.SkipTest(f"no database: {error}") from error

    def isabella_url(self, slug):
        with db.connect("app") as conn:
            row = conn.execute("select id from property where display_address = '164 ISABELLA ST' "
                               "and municipality='toronto'").fetchone()
        self.assertIsNotNone(row)
        return f"/property/{row[0]}/{slug}"

    def test_search_finds_a_real_address(self):
        response = self.client.get("/search", params={"q": "Isabella"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("/property/", response.text)

    def test_property_page_states_evidence_level_and_safety(self):
        response = self.client.get(self.isabella_url("164-isabella-st"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("164 ISABELLA ST", response.text)
        self.assertIn("not a notice to leave", response.text)
        self.assertIn("Council approval on record", response.text)
        self.assertIn("backgroundfile-288317", response.text)

    def test_wrong_slug_redirects_to_the_canonical_url(self):
        response = self.client.get(self.isabella_url("wrong-slug"), follow_redirects=False)
        self.assertEqual(response.status_code, 301)
        self.assertTrue(response.headers["location"].endswith("/164-isabella-st"))

    def test_geojson_is_a_feature_collection(self):
        response = self.client.get("/api/geojson", params={"level": 2})
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["type"], "FeatureCollection")
        self.assertGreater(len(payload["features"]), 100)

    def test_data_page_shows_approvals_not_demolitions(self):
        response = self.client.get("/data")
        self.assertEqual(response.status_code, 200)
        self.assertIn("These are approvals, not completed demolitions", response.text)


if __name__ == "__main__":
    unittest.main()
