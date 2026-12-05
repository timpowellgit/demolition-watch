#!/usr/bin/env python3
"""Municipal adapters: field mapping and per-city address separation."""

import pathlib
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import psycopg  # noqa: E402

from demolition_watch import db  # noqa: E402
from demolition_watch.ingest.store import PropertyStore  # noqa: E402
from demolition_watch.sources import municipalities  # noqa: E402


class NormaliseTest(unittest.TestCase):
    def test_caledon_feature_maps_to_the_shared_shape(self):
        feature = {
            "attributes": {
                "GISProdPub.GISDBO.Planning_Development_Applications.FOLDERRSN": 80749,
                "GISProdPub.GISDBO.Planning_Development_Applications.FULL_ADDRESS1": "0 Mount Pleasant Road",
                "GISProdPub.GISDBO.Planning_Development_Applications.STATUSDESC": "Draft Approved (parent)",
                "GISProdPub.GISDBO.Planning_Development_Applications.FOLDERTYPE": "SBD",
                "GISProdPub.GISDBO.Planning_Development_Applications.FOLDERDESCRIPTION": "Create an estate residential plan of subdivision",
                "GISProdPub.GISDBO.Planning_Development_Applications.INDATE": 1533041400000,
                "GISProdPub.GISDBO.Planning_Development_Applications.WardNum": "Ward 4",
                "GISProdPub.GISDBO.Planning_Development_Applications.Total_Units": 8,
                "GISProdPub.GISDBO.Planning_Development_Applications.WebsiteLink": "N/A",
            },
            "geometry": {"x": -79.99, "y": 43.85},
        }
        record = municipalities.normalise("caledon", feature)
        self.assertEqual(record["key"], "caledon:80749")
        self.assertEqual(record["address"], "0 MOUNT PLEASANT ROAD")
        self.assertEqual(record["application_code"], "SBD")
        self.assertEqual(record["submitted_at"], "2018-07-31")
        self.assertIsNone(record["aic_url"])  # "N/A" is not a link
        self.assertEqual(record["latitude"], 43.85)

    def test_a_feature_without_an_address_is_dropped(self):
        self.assertIsNone(municipalities.normalise("caledon", {"attributes": {"FOLDERRSN": 1}}))


class AddressSeparationTest(unittest.TestCase):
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

    def tearDown(self) -> None:
        self.conn.rollback()

    def test_the_same_address_in_two_cities_is_two_properties(self):
        store = PropertyStore(self.conn)
        toronto = store.resolve("100 MAIN ST", municipality="toronto")
        caledon = store.resolve("100 MAIN ST", municipality="caledon")
        self.assertEqual(len(toronto), 1)
        self.assertEqual(len(caledon), 1)
        self.assertNotEqual(toronto[0], caledon[0])


if __name__ == "__main__":
    unittest.main()
