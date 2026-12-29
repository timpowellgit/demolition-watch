"""Batch exports must keep evidence and event limits isolated by address."""

import unittest

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

from demolition_watch import db
from demolition_watch.web import export, queries


class PropertyBatchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.conn = db.connect('owner')
            db.migrate(cls.conn)
        except psycopg.OperationalError as error:
            raise unittest.SkipTest(f'no database: {error}') from error
        # Session-local fixtures shadow the public tables and disappear on close.
        for table in ('property', 'application', 'property_link', 'candidate_assessment',
                      'demolition_approval', 'rental_building', 'application_event'):
            cls.conn.execute(sql.SQL('create temp table {} as select * from public.{} with no data')
                             .format(sql.Identifier(table), sql.Identifier(table)))
        cls.conn.execute("alter table property add primary key (id)")
        cls.conn.execute("insert into property (id,display_address) values (1,'1 TEST ST'),(2,'2 TEST ST'),(3,'3 TEST ST'),(4,'4 TEST ST')")
        cls.conn.execute("insert into application (id,application_number) values (10,'ONE'),(20,'TWO'),(30,'SHARED'),(31,'UNASSESSED')")
        cls.conn.execute("insert into candidate_assessment (application_id,evidence_level,is_current) values (10,2,true),(20,1,true),(30,1,true)")
        cls.conn.execute("""
            insert into property_link (entity_type,entity_id,property_id) values
                ('application',10,1), ('application',20,2), ('application',30,1), ('application',30,2),
                ('demolition_approval',40,2), ('rental_building',50,1), ('rental_building',51,3),
                ('application',31,4)
        """)
        cls.conn.execute("insert into demolition_approval (id,approval_type,rental_address) values (40,'Demolition','2 TEST ST')")
        cls.conn.execute("insert into rental_building (id,source,units) values (50,'rentsafe',12),(51,'rentsafe',8)")
        cls.conn.execute("insert into application_event (id,application_id,event_type,detected_at) select n,10,'status_changed','2026-01-01'::timestamptz + n * interval '1 minute' from generate_series(1,26) n")
        cls.conn.execute("insert into application_event (id,application_id,event_type,detected_at) values (27,20,'status_changed','2026-01-02'),(28,30,'description_changed','2026-01-03'),(29,10,'application_first_seen','2026-01-04')")
        cls.conn.commit()
        cls.conn.row_factory = dict_row

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()

    def test_multiple_addresses_keep_their_own_evidence_and_25_latest_events(self):
        details = queries.property_details(self.conn, [1, 2, 3, 4, 999])
        self.assertEqual(set(details), {1, 2, 3, 4})
        self.assertEqual([details[i]['level'] for i in (1, 2, 3, 4)], [2, 3, 0, 1])
        self.assertEqual({row['id']: row['level'] for row in export.public_index(self.conn)},
                         {1: 2, 2: 3, 3: 0, 4: 1})
        self.assertEqual({a['application_number'] for a in details[1]['applications']}, {'ONE', 'SHARED'})
        self.assertEqual({a['application_number'] for a in details[2]['applications']}, {'TWO', 'SHARED'})
        self.assertEqual(details[1]['approvals'], [])
        self.assertEqual(details[2]['approvals'][0]['id'], 40)
        self.assertEqual(details[1]['buildings'][0]['units'], 12)
        self.assertEqual(details[2]['buildings'], [])
        self.assertEqual([e['id'] for e in details[1]['events']], [28] + list(range(26, 2, -1)))
        self.assertEqual([e['id'] for e in details[2]['events']], [28, 27])
        self.assertEqual(details[3]['events'], [])
        self.assertEqual(queries.property_detail(self.conn, 2), details[2])
        self.assertIsNone(queries.property_detail(self.conn, 999))
        self.assertEqual(queries.property_details(self.conn, []), {})
