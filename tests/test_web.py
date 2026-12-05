#!/usr/bin/env python3
"""End-to-end tests for the public site against the real database.

Runs the actual FastAPI app and asserts on rendered HTML: that pages load, that
the evidence level is stated in words, and that the safety language is present.
"""

import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import psycopg  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from demolition_watch import db  # noqa: E402
from demolition_watch.web.app import app  # noqa: E402


class SiteTest(unittest.TestCase):
    client = TestClient(app)

    @classmethod
    def setUpClass(cls) -> None:
        try:
            conn = db.connect("owner")
            db.migrate(conn)
            conn.close()
        except psycopg.OperationalError as error:
            raise unittest.SkipTest(f"no database: {error}") from error

    def test_home_page_renders(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Toronto rental buildings", response.text)
        self.assertIn("Application detected", response.text)

    def test_search_finds_a_real_address(self):
        response = self.client.get("/search", params={"q": "Isabella"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("/property/", response.text)

    def test_property_page_states_evidence_level_and_safety(self):
        response = self.client.get("/property/7487/164-isabella-st")
        self.assertEqual(response.status_code, 200)
        self.assertIn("164 ISABELLA ST", response.text)
        self.assertIn("not a notice to leave", response.text)
        self.assertIn("Documented demolition proposal", response.text)
        self.assertIn("backgroundfile-288317", response.text)

    def test_wrong_slug_redirects_to_the_canonical_url(self):
        response = self.client.get("/property/7487/wrong-slug", follow_redirects=False)
        self.assertEqual(response.status_code, 301)
        self.assertTrue(response.headers["location"].endswith("/164-isabella-st"))

    def test_unknown_property_is_404(self):
        response = self.client.get("/property/99999999/nope")
        self.assertEqual(response.status_code, 404)

    def test_geojson_is_a_feature_collection(self):
        response = self.client.get("/api/geojson", params={"level": 2})
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["type"], "FeatureCollection")
        self.assertGreater(len(payload["features"]), 100)

    def test_sitemap_and_robots(self):
        self.assertEqual(self.client.get("/robots.txt").status_code, 200)
        sitemap = self.client.get("/sitemap.xml")
        self.assertEqual(sitemap.status_code, 200)
        self.assertIn("<urlset", sitemap.text)

    def test_no_unverified_claim_is_worded_as_a_decision(self):
        response = self.client.get("/")
        for unsafe in ("has been approved for demolition at this address", "must vacate"):
            self.assertNotIn(unsafe, response.text.lower())


if __name__ == "__main__":
    unittest.main()
