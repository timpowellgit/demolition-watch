#!/usr/bin/env python3
"""End-to-end ingestion tests against a real PostgreSQL database.

These are not mocks. Each test writes through the production loaders, asserts
on real rows, then rolls back, so a populated development database is left
untouched. Skipped when no database is reachable.

Run:
    python3 -m unittest discover -s tests
"""

import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import psycopg  # noqa: E402

from demolition_watch import db  # noqa: E402
from demolition_watch.ingest import loaders  # noqa: E402


class IngestionTest(unittest.TestCase):
    conn: psycopg.Connection

    @classmethod
    def setUpClass(cls) -> None:
        try:
            cls.conn = db.connect()
            db.migrate(cls.conn)
        except psycopg.OperationalError as error:
            raise unittest.SkipTest(f"no database: {error}") from error

    @classmethod
    def tearDownClass(cls) -> None:
        cls.conn.close()

    def setUp(self) -> None:
        self.conn.rollback()
        self.run_id = self._start_run()

    def tearDown(self) -> None:
        self.conn.rollback()

    def _start_run(self) -> int:
        with self.conn.cursor() as cursor:
            cursor.execute(
                "insert into ingestion_run (source) values ('test') returning id"
            )
            return cursor.fetchone()[0]

    def _count(self, sql: str, params: tuple = ()) -> int:
        with self.conn.cursor() as cursor:
            cursor.execute(sql, params)
            return cursor.fetchone()[0]

    def _aic_row(self, **overrides) -> dict:
        row = {
            "FOLDERRSN": "9900001",
            "PROPERTYRSN": "8800001",
            "FULL_ADDRESS": "123 TESTING ST",
            "FOLDERTYPE_DESC": "Community Planning",
            "STATUS_DESC": "Application Received",
            "SUBMIT_DATE": "1750000000000",
            "FOLDERDESCRIPTION": "Test application",
            "AIC_URL": "https://example.invalid/aic",
            "APPLICATION_TYPE": "OZ",
            "APPLICATION_NUMBER": "TEST 0001 STE 01 OZ",
            "WARD_NAME": "Test Ward",
            "LATITUDE": "43.65",
            "LONGITUDE": "-79.38",
        }
        row.update(overrides)
        return row

    def test_aic_row_is_normalised_and_linked(self):
        written = loaders.load_aic(self.conn, [self._aic_row()], self.run_id)

        self.assertEqual(written, 1)
        with self.conn.cursor() as cursor:
            cursor.execute(
                "select application_number, status, status_source, submitted_at "
                "from application where application_number = 'TEST0001STE01OZ'"
            )
            number, status, status_source, submitted_at = cursor.fetchone()
        self.assertEqual(number, "TEST0001STE01OZ")
        self.assertEqual(status, "Application Received")
        self.assertEqual(status_source, "aic")
        self.assertEqual(str(submitted_at), "2025-06-15")

        linked = self._count(
            "select count(*) from property_link pl "
            "join application a on a.id = pl.entity_id "
            "where pl.entity_type = 'application' and a.application_number = %s",
            ("TEST0001STE01OZ",),
        )
        self.assertEqual(linked, 1)

    def test_bad_row_is_recorded_and_the_run_continues(self):
        rows = [
            self._aic_row(APPLICATION_NUMBER=""),
            self._aic_row(APPLICATION_NUMBER="TEST 0002 STE 01 OZ"),
        ]
        written = loaders.load_aic(self.conn, rows, self.run_id)

        self.assertEqual(written, 1)
        errors = self._count(
            "select count(*) from ingestion_error where run_id = %s", (self.run_id,)
        )
        self.assertEqual(errors, 1)
        self.assertEqual(
            self._count(
                "select count(*) from application "
                "where application_number = 'TEST0002STE01OZ'"
            ),
            1,
        )

    def test_repeat_load_creates_no_duplicates(self):
        rows = [self._aic_row(APPLICATION_NUMBER="TEST 0003 STE 01 OZ")]
        loaders.load_aic(self.conn, rows, self.run_id)
        before = (
            self._count("select count(*) from application"),
            self._count("select count(*) from property"),
            self._count("select count(*) from property_address"),
        )
        loaders.load_aic(self.conn, rows, self.run_id)
        after = (
            self._count("select count(*) from application"),
            self._count("select count(*) from property"),
            self._count("select count(*) from property_address"),
        )
        self.assertEqual(before, after)

    def test_aic_wins_over_the_lagged_csv(self):
        number = "TEST 0004 STE 01 OZ"
        loaders.load_development_applications(
            self.conn,
            [
                {
                    "APPLICATION#": number,
                    "FOLDERRSN": "7700001",
                    "APPLICATION_TYPE": "OZ",
                    "STATUS": "Under Review",
                    "DATE_SUBMITTED": "2025-01-01T00:00:00",
                    "DESCRIPTION": "Stale description",
                    "WARD_NUMBER": "10",
                    "WARD_NAME": "Test Ward",
                    "STREET_NUM": "200",
                    "STREET_NAME": "TESTING",
                    "STREET_TYPE": "ST",
                    "STREET_DIRECTION": "",
                }
            ],
            self.run_id,
        )
        loaders.load_aic(
            self.conn,
            [
                self._aic_row(
                    APPLICATION_NUMBER=number,
                    STATUS_DESC="Approved",
                    FOLDERDESCRIPTION="Fresh description",
                    FULL_ADDRESS="200 TESTING ST",
                )
            ],
            self.run_id,
        )
        with self.conn.cursor() as cursor:
            cursor.execute(
                "select status, description, source, status_source "
                "from application where application_number = 'TEST0004STE01OZ'"
            )
            status, description, source, status_source = cursor.fetchone()
        self.assertEqual(status, "Approved")
        self.assertEqual(description, "Fresh description")
        self.assertEqual(source, "aic+csv")
        self.assertEqual(status_source, "aic")

    def test_rentsafe_units_and_linkage(self):
        loaders.load_rentsafe(
            self.conn,
            [
                {
                    "RSN": "TESTRSN1",
                    "SITE_ADDRESS": "300 TESTING ST",
                    "CONFIRMED_UNITS": "42",
                    "CONFIRMED_STOREYS": "6",
                    "YEAR_BUILT": "1968",
                    "WARD": "10",
                    "PROP_MANAGEMENT_COMPANY_NAME": "Test Management",
                }
            ],
            self.run_id,
        )
        with self.conn.cursor() as cursor:
            cursor.execute(
                "select units, storeys, year_built from rental_building "
                "where source = 'rentsafe' and external_id = 'TESTRSN1'"
            )
            self.assertEqual(cursor.fetchone(), (42, 6, 1968))
        self.assertEqual(
            self._count(
                "select count(*) from property_link pl "
                "join rental_building rb on rb.id = pl.entity_id "
                "where pl.entity_type = 'rental_building' "
                "and rb.external_id = 'TESTRSN1'"
            ),
            1,
        )

    def test_demolition_approval_keeps_unit_counts_and_report_link(self):
        loaders.load_rental_demolition_approvals(
            self.conn,
            [
                {
                    "_id": "TESTAPPROVAL1",
                    "IBMS Address": "400 TESTING ST",
                    "Address of Existing Rental Building": "400 TESTING ST",
                    "RH File Number": "25 000001 STE 10 RH",
                    "City Council Approval Date": "2026-01-15",
                    "(Post 2018) Ward": "10",
                    "Link to Staff Report": "https://example.invalid/report.pdf",
                    "Type": "Demolition",
                    "Total Rental Homes for Demolition": "15",
                    "Affordable Rental Homes for Demolition": "10",
                    "Total Rental Homes Replaced": "20",
                }
            ],
            self.run_id,
        )
        with self.conn.cursor() as cursor:
            cursor.execute(
                "select approval_date, units_demolished, units_demolished_affordable, "
                "units_replaced, staff_report_url from demolition_approval "
                "where external_id = 'TESTAPPROVAL1'"
            )
            approval_date, demolished, affordable, replaced, url = cursor.fetchone()
        self.assertEqual(str(approval_date), "2026-01-15")
        self.assertEqual((demolished, affordable, replaced), (15, 10, 20))
        self.assertEqual(url, "https://example.invalid/report.pdf")


if __name__ == "__main__":
    unittest.main()
