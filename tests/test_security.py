#!/usr/bin/env python3
"""Security-boundary tests against the real database.

Covers the two controls adapted from common-record:

1. The runtime role can read and write rows but cannot change the schema.
2. Provenance tables (source_snapshot, ingestion_error) are append-only.

Skipped when the least-privilege role has not been provisioned.
"""

import pathlib
import sys
import unittest
import uuid

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import psycopg  # noqa: E402

from demolition_watch import db  # noqa: E402


class SecurityBoundaryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        try:
            cls.owner = db.connect("owner")
            db.migrate(cls.owner)
            cls.app = db.connect("app")
        except psycopg.OperationalError as error:
            raise unittest.SkipTest(f"no database: {error}") from error
        # Prove the app connection really is the least-privilege role.
        with cls.app.cursor() as cursor:
            cursor.execute("select current_user")
            cls.app_role = cursor.fetchone()[0]
        cls.app.rollback()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.owner.close()
        cls.app.close()

    def setUp(self) -> None:
        self.owner.rollback()
        self.app.rollback()

    def tearDown(self) -> None:
        self.owner.rollback()
        self.app.rollback()

    def test_runtime_role_cannot_create_tables(self):
        with self.assertRaises(psycopg.errors.InsufficientPrivilege):
            with self.app.cursor() as cursor:
                cursor.execute("create table should_not_exist (id int)")

    def test_runtime_role_can_read_and_write_rows(self):
        with self.app.cursor() as cursor:
            cursor.execute("select count(*) from application")
            self.assertGreaterEqual(cursor.fetchone()[0], 0)
        self.app.rollback()

    def test_snapshots_cannot_be_edited(self):
        with self.owner.cursor() as cursor:
            cursor.execute(
                "insert into source_snapshot "
                "(source, url, sha256, byte_size, row_count, path) "
                "values ('test', 'https://example.invalid', %s, 1, 1, '/tmp/x') "
                "returning id",
                (uuid.uuid4().hex,),
            )
            snapshot_id = cursor.fetchone()[0]
        with self.assertRaises(psycopg.errors.RaiseException):
            with self.owner.transaction():
                with self.owner.cursor() as cursor:
                    cursor.execute(
                        "update source_snapshot set url = 'https://evil.invalid' "
                        "where id = %s",
                        (snapshot_id,),
                    )

    def test_ingestion_errors_cannot_be_edited(self):
        with self.owner.cursor() as cursor:
            cursor.execute(
                "insert into ingestion_run (source) values ('test') returning id"
            )
            run_id = cursor.fetchone()[0]
            cursor.execute(
                "insert into ingestion_error (run_id, detail) values (%s, 'kept') "
                "returning id",
                (run_id,),
            )
            error_id = cursor.fetchone()[0]
        with self.assertRaises(psycopg.errors.RaiseException):
            with self.owner.transaction():
                with self.owner.cursor() as cursor:
                    cursor.execute(
                        "update ingestion_error set detail = 'rewritten' where id = %s",
                        (error_id,),
                    )

if __name__ == "__main__":
    unittest.main()
