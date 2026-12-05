#!/usr/bin/env python3
"""Notification tests.

Each test builds a subscriber and an application event inside one transaction,
then rolls back. Nothing is emailed: send=False and commit=False.
"""

import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import psycopg  # noqa: E402

from demolition_watch import config, db  # noqa: E402
from demolition_watch.ingest import loaders  # noqa: E402
from demolition_watch.notify import service  # noqa: E402


class NotificationTest(unittest.TestCase):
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
        self.address = "700 TESTING ST"
        loaders.load_rentsafe(
            self.conn,
            [
                {
                    "RSN": "TESTRSN700",
                    "SITE_ADDRESS": self.address,
                    "CONFIRMED_UNITS": "20",
                    "CONFIRMED_STOREYS": "5",
                    "YEAR_BUILT": "1970",
                    "WARD": "10",
                    "PROP_MANAGEMENT_COMPANY_NAME": "Test",
                }
            ],
            self.run_id,
        )
        with self.conn.cursor() as cursor:
            cursor.execute(
                "select id from property where canonical_key = '700|TESTING'"
            )
            self.property_id = cursor.fetchone()[0]
            cursor.execute(
                "insert into subscriber (email, property_id, confirm_token, "
                "unsubscribe_token, confirmed_at) "
                "values ('tenant@example.com', %s, 'ctok', 'utok', now()) returning id",
                (self.property_id,),
            )
            self.subscriber_id = cursor.fetchone()[0]

    def tearDown(self) -> None:
        self.conn.rollback()

    def _new_application(self, number: str, status: str = "Under Review") -> int:
        loaders.load_aic(
            self.conn,
            [
                {
                    "FOLDERRSN": "7700",
                    "PROPERTYRSN": "6600",
                    "FULL_ADDRESS": self.address,
                    "FOLDERTYPE_DESC": "Community Planning",
                    "STATUS_DESC": status,
                    "SUBMIT_DATE": "1750000000000",
                    "FOLDERDESCRIPTION": "Demolition of a rental building",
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

    def test_new_application_generates_exactly_one_notification(self):
        self._new_application("TEST 7001 STE 01 OZ")
        created = service.dispatch(self.conn, send=False, commit=False)
        self.assertEqual(len(created), 1)
        self.assertEqual(created[0]["kind"], "new_application")
        self.assertEqual(created[0]["to"], "tenant@example.com")
        self.assertIn("not an approval", created[0]["level_sentence"])

    def test_second_dispatch_sends_nothing_new(self):
        self._new_application("TEST 7002 STE 01 OZ")
        first = service.dispatch(self.conn, send=False, commit=False)
        second = service.dispatch(self.conn, send=False, commit=False)
        self.assertEqual(len(first), 1)
        self.assertEqual(second, [])

    def test_status_change_notifies_the_update_not_a_new_application(self):
        number = "TEST 7003 STE 01 OZ"
        self._new_application(number, status="Under Review")
        service.dispatch(self.conn, send=False, commit=False)

        with self.conn.cursor() as cursor:
            cursor.execute("insert into ingestion_run (source) values ('test') returning id")
            second_run = cursor.fetchone()[0]
        loaders.load_aic(
            self.conn,
            [
                {
                    "FOLDERRSN": "7700",
                    "PROPERTYRSN": "6600",
                    "FULL_ADDRESS": self.address,
                    "FOLDERTYPE_DESC": "Community Planning",
                    "STATUS_DESC": "Council Approved",
                    "SUBMIT_DATE": "1750000000000",
                    "FOLDERDESCRIPTION": "Demolition of a rental building",
                    "AIC_URL": "https://example.invalid/aic",
                    "APPLICATION_TYPE": "Community planning",
                    "APPLICATION_NUMBER": number,
                    "WARD_NAME": "Test Ward",
                    "LATITUDE": "43.65",
                    "LONGITUDE": "-79.38",
                }
            ],
            second_run,
        )
        created = service.dispatch(self.conn, send=False, commit=False)
        self.assertEqual(len(created), 1)
        self.assertEqual(created[0]["kind"], "application_update")
        with self.conn.cursor() as cursor:
            cursor.execute(
                "select body from notification where id = %s", (created[0]["id"],)
            )
            body = cursor.fetchone()[0]
        self.assertIn("Council Approved", body)
        self.assertIn("Under Review", body)

    def test_unconfirmed_subscriber_gets_nothing(self):
        with self.conn.cursor() as cursor:
            cursor.execute(
                "update subscriber set confirmed_at = null where id = %s",
                (self.subscriber_id,),
            )
        self._new_application("TEST 7004 STE 01 OZ")
        self.assertEqual(service.dispatch(self.conn, send=False, commit=False), [])

    def test_notification_body_never_promises_eviction(self):
        self._new_application("TEST 7005 STE 01 OZ")
        created = service.dispatch(self.conn, send=False, commit=False)
        with self.conn.cursor() as cursor:
            cursor.execute(
                "select body from notification where id = %s", (created[0]["id"],)
            )
            body = cursor.fetchone()[0].lower()
        for unsafe in ("must vacate", "you will be evicted", "approved for demolition"):
            self.assertNotIn(unsafe, body)


if __name__ == "__main__":
    unittest.main()
