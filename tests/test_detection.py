#!/usr/bin/env python3
"""Detection engine tests against the real database.

Exercises the same loader and assessment code the command line uses; each test
rolls back, so the populated development database is untouched.
"""

import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import psycopg  # noqa: E402

from demolition_watch import db  # noqa: E402
from demolition_watch.detection import engine  # noqa: E402
from demolition_watch.detection.signals import classify  # noqa: E402
from demolition_watch.ingest import loaders  # noqa: E402


class ClassifyTest(unittest.TestCase):
    def test_rental_and_redevelopment_is_level_two(self):
        level, signals, reason = classify(
            application_code="OZ",
            description="Demolition of the existing rental building to construct a 40-storey tower",
            rentsafe=False,
            subsidized=False,
            permit_count=0,
        )
        self.assertEqual(level, 2)
        self.assertTrue(signals["rental_language"])
        self.assertIn("rental housing", reason)

    def test_redevelopment_without_rental_evidence_is_level_one(self):
        level, _, reason = classify(
            application_code="OZ",
            description="Demolition of a detached house",
            rentsafe=False,
            subsidized=False,
            permit_count=0,
        )
        self.assertEqual(level, 1)
        self.assertIn("No rental evidence", reason)

    def test_registered_building_plus_residential_proposal_is_level_two(self):
        level, signals, _ = classify(
            application_code="SA",
            description="Site plan approval for a 30 storey apartment building",
            rentsafe=True,
            subsidized=False,
            permit_count=0,
        )
        self.assertEqual(level, 2)
        self.assertTrue(signals["residential_proposal"])

    def test_minor_variance_is_not_a_proposal(self):
        level, _, _ = classify(
            application_code="MV",
            description="Minor variance for a 20 storey apartment building",
            rentsafe=True,
            subsidized=False,
            permit_count=0,
        )
        self.assertEqual(level, 1)

    def test_classifier_never_returns_level_three(self):
        _, _, _ = classify(
            application_code="OZ",
            description="Demolition and replacement of 300 rental units",
            rentsafe=True,
            subsidized=True,
            permit_count=5,
        )
        level, _, _ = classify(
            application_code="OZ",
            description="Demolition and replacement of 300 rental units",
            rentsafe=True,
            subsidized=True,
            permit_count=5,
        )
        self.assertEqual(level, 2)


class AssessTest(unittest.TestCase):
    conn: psycopg.Connection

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

    def setUp(self) -> None:
        self.conn.rollback()
        with self.conn.cursor() as cursor:
            cursor.execute("insert into ingestion_run (source) values ('test') returning id")
            self.run_id = cursor.fetchone()[0]

    def tearDown(self) -> None:
        self.conn.rollback()

    def _application(self, number: str, address: str, description: str) -> int:
        loaders.load_aic(
            self.conn,
            [
                {
                    "FOLDERRSN": "9901",
                    "PROPERTYRSN": "8801",
                    "FULL_ADDRESS": address,
                    "FOLDERTYPE_DESC": "Community Planning",
                    "STATUS_DESC": "Under Review",
                    "SUBMIT_DATE": "1750000000000",
                    "FOLDERDESCRIPTION": description,
                    "AIC_URL": "https://example.invalid/aic",
                    "APPLICATION_TYPE": "Community planning",
                    "APPLICATION_NUMBER": number,
                    "WARD_NAME": "Test Ward",
                    "LATITUDE": "43.65",
                    "LONGITUDE": "-79.38",
                }
            ],
            self.run_id,
        )
        with self.conn.cursor() as cursor:
            cursor.execute(
                "select id from application where application_number = %s",
                (number.replace(" ", "").upper(),),
            )
            return cursor.fetchone()[0]

    def test_assessment_uses_rental_building_evidence(self):
        application_id = self._application(
            "TEST 1001 STE 01 OZ",
            "500 TESTING ST",
            "Demolition of the existing building to construct a 30 storey tower",
        )
        loaders.load_rentsafe(
            self.conn,
            [
                {
                    "RSN": "TESTRSN1001",
                    "SITE_ADDRESS": "500 TESTING ST",
                    "CONFIRMED_UNITS": "40",
                    "CONFIRMED_STOREYS": "8",
                    "YEAR_BUILT": "1965",
                    "WARD": "10",
                    "PROP_MANAGEMENT_COMPANY_NAME": "Test",
                }
            ],
            self.run_id,
        )

        result = engine.assess(self.conn, application_ids=[application_id], commit=False)
        self.assertEqual(result["written"], 1)

        with self.conn.cursor() as cursor:
            cursor.execute(
                "select evidence_level, classification, reason, signals "
                "from candidate_assessment where application_id = %s and is_current",
                (application_id,),
            )
            level, classification, reason, signals = cursor.fetchone()
        self.assertEqual(level, 2)
        self.assertEqual(classification, "possible_rental_displacement")
        self.assertTrue(signals["rentsafe"])
        self.assertIn("registered rental building", reason)

    def test_reassessment_is_idempotent(self):
        application_id = self._application(
            "TEST 1002 STE 01 OZ",
            "501 TESTING ST",
            "Demolition of a rental building for a 20 storey apartment",
        )
        first = engine.assess(self.conn, application_ids=[application_id], commit=False)
        second = engine.assess(self.conn, application_ids=[application_id], commit=False)
        self.assertEqual(first["written"], 1)
        self.assertEqual(second["written"], 0)

    def test_a_published_level_three_is_never_overwritten(self):
        application_id = self._application(
            "TEST 1004 STE 01 OZ",
            "503 TESTING ST",
            "Demolition of 30 rental units to build a new apartment",
        )
        with self.conn.cursor() as cursor:
            cursor.execute(
                "insert into document_evidence "
                "(application_id, document_url, retrieved_at, title, sha256, "
                " stored_path, reviewer, units_demolished) "
                "values (%s, 'https://example.invalid/r.pdf', now(), 'Report', %s, "
                " '/tmp/x.pdf', 'operator@example.com', 30) returning id",
                (application_id, "test-sha-level3"),
            )
            document_id = cursor.fetchone()[0]
            cursor.execute(
                "insert into candidate_assessment "
                "(application_id, evidence_level, classification, reason, signals, "
                " source_refs, input_hash, document_evidence_id, is_current) "
                "values (%s, 3, 'documented_demolition_proposal', 'reviewed', "
                " '{}'::jsonb, '{}'::jsonb, 'reviewed-level3', %s, true)",
                (application_id, document_id),
            )
        engine.assess(self.conn, application_ids=[application_id], commit=False)
        with self.conn.cursor() as cursor:
            cursor.execute(
                "select evidence_level, is_current from candidate_assessment "
                "where application_id = %s order by id",
                (application_id,),
            )
            history = cursor.fetchall()
        self.assertEqual(history, [(3, True)])

    def test_changed_input_supersedes_the_previous_assessment(self):
        application_id = self._application(
            "TEST 1003 STE 01 OZ",
            "502 TESTING ST",
            "Demolition of a detached house",
        )
        engine.assess(self.conn, application_ids=[application_id], commit=False)

        loaders.load_aic(
            self.conn,
            [
                {
                    "FOLDERRSN": "9901",
                    "PROPERTYRSN": "8801",
                    "FULL_ADDRESS": "502 TESTING ST",
                    "FOLDERTYPE_DESC": "Community Planning",
                    "STATUS_DESC": "Under Review",
                    "SUBMIT_DATE": "1750000000000",
                    "FOLDERDESCRIPTION": "Demolition of 30 rental units to build a new apartment",
                    "AIC_URL": "https://example.invalid/aic",
                    "APPLICATION_TYPE": "Community planning",
                    "APPLICATION_NUMBER": "TEST 1003 STE 01 OZ",
                    "WARD_NAME": "Test Ward",
                    "LATITUDE": "43.65",
                    "LONGITUDE": "-79.38",
                }
            ],
            self._new_run(),
        )
        engine.assess(self.conn, application_ids=[application_id], commit=False)

        with self.conn.cursor() as cursor:
            cursor.execute(
                "select evidence_level, is_current from candidate_assessment "
                "where application_id = %s order by id",
                (application_id,),
            )
            history = cursor.fetchall()
        self.assertEqual(len(history), 2)
        self.assertEqual(history[0], (1, False))
        self.assertEqual(history[1], (2, True))

    def _new_run(self) -> int:
        with self.conn.cursor() as cursor:
            cursor.execute("insert into ingestion_run (source) values ('test') returning id")
            return cursor.fetchone()[0]


if __name__ == "__main__":
    unittest.main()
