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

    def test_bulk_comparison_keeps_changes_and_new_property_links(self):
        row = self._aic_row()
        loaders.load_aic(self.conn, [row], self.run_id)
        number = loaders.normalise_application_number(row["APPLICATION_NUMBER"])
        def matches(*rows):
            return loaders._unchanged_applications(self.conn, {number: rows}, "aic")
        self.assertEqual(matches(row), {number})
        self.assertFalse(matches(dict(row, STATUS_DESC="Under Review")))
        self.assertFalse(matches(row, dict(row, FULL_ADDRESS="125 TESTING ST")))
        loaders.load_aic(self.conn, [row, dict(row, FULL_ADDRESS="125 TESTING ST")], self.run_id)
        self.assertEqual(self._count("select count(*) from property_link l join application a "
                                     "on l.entity_id = a.id where l.entity_type = 'application' "
                                     "and a.application_number = %s", (number,)), 2)

    def test_repeated_building_feed_detects_unit_changes(self):
        row = {"RSN": "test-123", "SITE_ADDRESS": "123 TESTING ST", "CONFIRMED_UNITS": "22"}
        loaders.load_rentsafe(self.conn, [row], self.run_id)
        self.assertEqual(loaders._changed_rows(self.conn, [row], "rentsafe", "RSN"), [])
        changed = dict(row, CONFIRMED_UNITS="23")
        loaders.load_rentsafe(self.conn, [changed], self.run_id)
        self.assertEqual(self._count("select units from rental_building where external_id='test-123'"), 23)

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

    def _new_run(self) -> int:
        with self.conn.cursor() as cursor:
            cursor.execute(
                "insert into ingestion_run (source) values ('test') returning id"
            )
            return cursor.fetchone()[0]

    def test_status_change_emits_one_event_with_both_values(self):
        number = "TEST 0005 STE 01 OZ"
        first_run = self._new_run()
        loaders.load_aic(
            self.conn,
            [self._aic_row(APPLICATION_NUMBER=number, STATUS_DESC="Application Received")],
            first_run,
        )
        second_run = self._new_run()
        loaders.load_aic(
            self.conn,
            [self._aic_row(APPLICATION_NUMBER=number, STATUS_DESC="Under Review")],
            second_run,
        )
        with self.conn.cursor() as cursor:
            cursor.execute(
                "select e.event_type, e.old_value, e.new_value "
                "from application_event e "
                "join application a on a.id = e.application_id "
                "where a.application_number = 'TEST0005STE01OZ' "
                "and e.event_type = 'status_changed'"
            )
            rows = cursor.fetchall()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][1], "Application Received")
        self.assertEqual(rows[0][2], "Under Review")

    def test_repeating_the_same_row_emits_no_new_event(self):
        number = "TEST 0006 STE 01 OZ"
        row = self._aic_row(APPLICATION_NUMBER=number, STATUS_DESC="Under Review")
        loaders.load_aic(self.conn, [row], self._new_run())
        loaders.load_aic(self.conn, [row], self._new_run())
        count = self._count(
            "select count(*) from application_event e "
            "join application a on a.id = e.application_id "
            "where a.application_number = 'TEST0006STE01OZ' "
            "and e.event_type = 'status_changed'"
        )
        self.assertEqual(count, 0)
        seen = self._count(
            "select count(*) from application_event e "
            "join application a on a.id = e.application_id "
            "where a.application_number = 'TEST0006STE01OZ' "
            "and e.event_type = 'application_first_seen'"
        )
        self.assertEqual(seen, 1)

    def test_a_row_that_fails_mid_write_does_not_poison_the_run(self):
        good = self._aic_row(APPLICATION_NUMBER="TEST 0007 STE 01 OZ")
        # 23 digits overflows bigint, so this fails after the savepoint opens.
        bad = self._aic_row(
            APPLICATION_NUMBER="TEST 0008 STE 01 OZ", FOLDERRSN="9" * 23
        )
        written = loaders.load_aic(self.conn, [bad, good], self.run_id)
        self.assertEqual(written, 1)
        self.assertEqual(
            self._count(
                "select count(*) from application "
                "where application_number = 'TEST0007STE01OZ'"
            ),
            1,
        )
        self.assertEqual(
            self._count(
                "select count(*) from ingestion_error where run_id = %s",
                (self.run_id,),
            ),
            1,
        )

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
