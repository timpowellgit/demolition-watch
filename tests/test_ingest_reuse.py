"""A download checksum alone must not hide failed imports or changed loaders."""

import json
import unittest
from unittest import mock

import psycopg
from psycopg import sql

from demolition_watch import db
from demolition_watch.ingest import runner


class ImportReuseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.conn = db.connect('owner')
            db.migrate(cls.conn)
        except psycopg.OperationalError as error:
            raise unittest.SkipTest(f'no database: {error}') from error
        for table in ('source_snapshot', 'ingestion_run', 'ingestion_error'):
            cls.conn.execute(sql.SQL('create temp table {} as select * from public.{} with no data')
                             .format(sql.Identifier(table), sql.Identifier(table)))
        cls.conn.commit()

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()

    def setUp(self):
        for table in ('source_snapshot', 'ingestion_run', 'ingestion_error'):
            self.conn.execute(sql.SQL('delete from {}').format(sql.Identifier(table)))
        self.conn.execute("insert into source_snapshot (id,source) values (1,'test')")
        self.conn.execute("insert into ingestion_run (id,source,status,snapshot_id,finished_at) values (1,'test','succeeded',1,now())")

    def tearDown(self):
        self.conn.rollback()

    def test_initial_import_requires_the_exact_original_loader(self):
        self.assertTrue(runner.reusable_import(self.conn, 'test', 1, runner.INITIAL_LOADER_FINGERPRINT))
        self.assertFalse(runner.reusable_import(self.conn, 'test', 1, 'changed-code'))

    def test_versioned_import_is_invalidated_when_code_changes(self):
        self.conn.execute('update ingestion_run set detail=%s', (json.dumps({'loader_fingerprint': 'version-two'}),))
        self.assertTrue(runner.reusable_import(self.conn, 'test', 1, 'version-two'))
        self.assertFalse(runner.reusable_import(self.conn, 'test', 1, 'version-three'))

    def test_changed_bytes_failed_run_or_row_errors_require_processing(self):
        version = runner.INITIAL_LOADER_FINGERPRINT
        self.assertFalse(runner.reusable_import(self.conn, 'test', 2, version))
        self.conn.execute("update ingestion_run set status='failed'")
        self.assertFalse(runner.reusable_import(self.conn, 'test', 1, version))
        self.conn.execute("update ingestion_run set status='succeeded'")
        self.conn.execute('insert into ingestion_error (run_id) values (1)')
        self.assertFalse(runner.reusable_import(self.conn, 'test', 1, version))

    def test_newer_committed_snapshot_cannot_reuse_an_older_import(self):
        self.conn.execute("insert into source_snapshot (id,source) values (2,'test')")
        self.assertFalse(runner.reusable_import(self.conn, 'test', 1, runner.INITIAL_LOADER_FINGERPRINT))

    def test_unfinished_run_without_committed_changes_does_not_hide_success(self):
        self.conn.execute("insert into ingestion_run (id,source,status) values (2,'test','running')")
        self.assertTrue(runner.reusable_import(self.conn, 'test', 1, runner.INITIAL_LOADER_FINGERPRINT))


class ReusedRunTest(unittest.TestCase):
    def test_reuse_still_downloads_and_records_a_fresh_success(self):
        snapshot = mock.Mock()
        conn = mock.Mock()
        with mock.patch.object(runner, '_start_run', return_value=2), \
             mock.patch.object(runner, '_record_snapshot', return_value=1), \
             mock.patch.object(runner, 'reusable_import', return_value=True), \
             mock.patch.object(runner, '_finish_run') as finish, \
             mock.patch.object(runner.fetch, 'acquire', return_value=snapshot) as acquire, \
             mock.patch.object(runner.fetch, 'read_snapshot', return_value=[{}]), \
             mock.patch.dict(runner.loaders.LOADERS, {'aic_applications': mock.Mock()}) as loaders:
            result = runner.run_source(conn, 'aic_applications', refresh=True, reuse_unchanged=True)
            acquire.assert_called_once_with('aic_applications', True, None)
            loaders['aic_applications'].assert_not_called()
            self.assertEqual(result.rows_read, 1)
            self.assertEqual(result.rows_written, 0)
            self.assertEqual(finish.call_args.kwargs['status'], 'succeeded')
            self.assertTrue(json.loads(finish.call_args.kwargs['detail'])['reused_unchanged'])
