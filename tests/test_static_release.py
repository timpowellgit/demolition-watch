"""The free build must fail closed and must never copy private state."""

import datetime
import json
import pathlib
import tempfile
import unittest
from unittest import mock

from demolition_watch import config
from demolition_watch.sources import catalog
from demolition_watch.web import export


class FreshnessTest(unittest.TestCase):
    def connection(self, **changes):
        rows = {source: {"source": source, "status": "succeeded",
                         "finished_at": datetime.datetime.now(datetime.UTC)}
                for source in catalog.DATASET_ORDER}
        rows.update(changes)
        conn = mock.MagicMock()
        conn.cursor.return_value.__enter__.return_value.fetchall.return_value = list(rows.values())
        return conn

    def test_one_recent_source_cannot_hide_another_failed_source(self):
        conn = self.connection(aic_applications={"source": "aic_applications", "status": "failed", "finished_at": None})
        with self.assertRaisesRegex(ValueError, 'aic_applications'):
            export.source_status(conn, 36)

    def test_failed_refresh_labels_even_a_recent_fallback(self):
        checked = datetime.datetime.now(datetime.UTC) - datetime.timedelta(hours=4)
        conn = self.connection(aic_applications={"source": "aic_applications", "status": "succeeded",
            "finished_at": checked, "latest_status": "failed"})
        status = export.source_status(conn, 36, allow_stale=True)
        self.assertEqual(status["stale_sources"], ["aic_applications"])
        self.assertEqual(status["sources"]["aic_applications"], checked.isoformat())

    def test_stale_reference_data_blocks_publication(self):
        conn = self.connection(rentsafe_buildings={"source": "rentsafe_buildings", "status": "succeeded",
            "finished_at": datetime.datetime.now(datetime.UTC) - datetime.timedelta(days=3)})
        with self.assertRaisesRegex(ValueError, 'rentsafe_buildings'):
            export.source_status(conn, 36)


class ExportTest(unittest.TestCase):
    def test_generated_site_has_no_private_routes_or_file_copies(self):
        conn = mock.MagicMock()
        now = datetime.datetime.now(datetime.UTC).isoformat()
        row = {"id": 1, "display_address": '1 TEST ST <script>', "ward_name": "Ward",
               "latitude": 43.6, "longitude": -79.4, "approved": False, "level": 2,
               "url": "/property/1/1-test-st-script", "applications": [
                   {"number": "TESTOZ", "level": 2, "year": 2026, "status": "Under Review", "submitted": "2026-12-01"}]}
        detail = {"property": row, "applications": [{"application_number": "TESTOZ", "evidence_level": 2,
            "reason": "Possible rental displacement", "description": "A proposal", "signals": {},
            "updated_at": datetime.datetime.now(datetime.UTC)}], "approvals": [], "buildings": [], "events": [], "level": 2}
        status = {"generated_at": now, "data_as_of": now, "sources": {}}
        counts = {key: 0 for key in ('applications', 'properties', 'candidates', 'recent', 'approvals',
            'demolished', 'replaced', 'projects', 'demolished_affordable', 'demolished_mid',
            'demolished_high', 'replaced_affordable', 'replaced_mid', 'replaced_high')}
        with tempfile.TemporaryDirectory() as folder, \
             mock.patch.object(export.salvage, 'snapshot', return_value=None), \
             mock.patch.object(export.queries, 'connect', return_value=conn), \
             mock.patch.object(export, 'source_status', return_value=status), \
             mock.patch.object(export.tracking, 'context', return_value={
                 "pipeline": {}, "sources": {}, "notices": [], "consultations": {}}), \
             mock.patch.object(export, 'public_index', return_value=[row]), \
             mock.patch.object(export.queries, 'overview', return_value=counts), \
             mock.patch.object(export.queries, 'recent_candidates', return_value=[]), \
             mock.patch.object(export.queries, 'years_with_data', return_value=[2026]), \
             mock.patch.object(export.queries, 'dashboard', return_value={"totals": counts, "years": [], "wards": []}), \
             mock.patch.object(export.queries, 'property_details', return_value={1: detail}), \
             mock.patch.object(export.notify_service, 'recent_feed', return_value=[]), \
             mock.patch.object(config, 'SITE_URL', 'https://watch.example'), \
             mock.patch.object(config, 'EMAIL_ENABLED', True):
            output = pathlib.Path(folder) / 'site'
            export.export_site(output)
            property_html = (output / 'property/1/1-test-st-script.html').read_text()
            self.assertIn('Unverified automatic flag', property_html)
            self.assertIn('&lt;script&gt;', property_html)
            self.assertNotIn('<form', property_html)
            self.assertNotIn('action="/subscribe"', property_html)
            self.assertIn('Upcoming hearings', (output / 'index.html').read_text())
            self.assertFalse((output / 'admin').exists())
            self.assertFalse((output / 'data').exists())
            self.assertFalse((output / 'documents').exists())
            self.assertNotIn('request', json.loads((output / 'public/status.json').read_text()))
            self.assertIn('script-src \'self\'', (output / '_headers').read_text())
            conn.execute.assert_called_once_with('set default_transaction_read_only = on')

    def test_exceeding_free_file_limit_fails_instead_of_changing_plan(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(export, 'MAX_FILES', 1):
            root = pathlib.Path(folder)
            (root / 'one').touch()
            (root / 'two').touch()
            with self.assertRaisesRegex(ValueError, 'free hosting limit'):
                export.validate_assets(root)
