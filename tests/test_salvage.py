import datetime as dt
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse
from xml.etree import ElementTree

from demolition_watch import salvage


def permit(**changes):
    return {
        "_id": 1,
        "PERMIT_NUM": "26 123456 DEM",
        "REVISION_NUM": "00",
        "PERMIT_TYPE": "Demolition Folder (DM)",
        "WORK": "Demolition",
        "STREET_NUM": "12",
        "STREET_NAME": "EXAMPLE",
        "STREET_TYPE": "ST",
        "GEO_ID": "9701",
        "APPLICATION_DATE": "2026-08-20",
        "ISSUED_DATE": "2026-12-03",
        "STATUS": "Permit Issued",
        **changes,
    }


class SalvageTest(unittest.TestCase):
    today = dt.date(2026, 12, 5)

    def test_extra_check_considers_other_cities_before_skipping_publication(self):
        today = dt.datetime.now(salvage.TORONTO).date().isoformat()
        toronto = permit(ISSUED_DATE=today)
        brampton = {"city": "Brampton", "address": "1 EXAMPLE STREET", "activity": today, "number": "BP-1"}
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(salvage.config, "DATA_DIR", Path(directory)), \
             patch.object(salvage, "download_permits", return_value=[toronto]), \
             patch.object(salvage, "download_points", return_value={}), \
             patch.object(salvage, "companion_permits", return_value={}), \
             patch.object(salvage, "heritage_register", return_value={}), \
             patch.object(salvage, "download_mississauga_permits", return_value=[]), \
             patch.object(salvage, "download_brampton_permits", return_value=[brampton]) as download, \
             patch.object(salvage, "brampton_record", side_effect=lambda row: row), \
             patch.object(salvage, "download_oakville_permits", return_value=[]), \
             patch.object(salvage.http, "get_json") as get_json:
            initial = salvage.refresh()
            get_json.return_value = {"salvage_source_version": initial["source_version"], "preview": False}
            self.assertIsNone(salvage.refresh(skip_if_current=True))
            download.return_value = [{**brampton, "status": "Issued"}]
            updated = salvage.refresh(skip_if_current=True)
            self.assertNotEqual(updated["source_version"], initial["source_version"])
            download.side_effect = ValueError("Brampton returned an invalid demolition permit response")
            degraded = salvage.refresh(skip_if_current=True)
            self.assertEqual(degraded["failed_cities"], ["Brampton"])
            self.assertEqual(degraded["city_as_of"]["Brampton"], updated["city_as_of"]["Brampton"])
            self.assertNotEqual(degraded["city_as_of"]["Toronto"], updated["city_as_of"]["Toronto"])
            self.assertEqual(degraded["records"], updated["records"])
            self.assertNotEqual(degraded["source_version"], updated["source_version"])
            download.side_effect = None
            self.assertEqual(salvage.refresh()["failed_cities"], [])
            with patch.object(salvage, "download_permits", side_effect=TimeoutError):
                self.assertEqual(salvage.refresh()["failed_cities"], ["Toronto"])

    def test_arcgis_error_does_not_turn_into_an_empty_city_feed(self):
        with patch.object(salvage.http, "get_json", return_value={"error": {"code": 500}}):
            for city, download in (
                ("Mississauga", salvage.download_mississauga_permits),
                ("Brampton", salvage.download_brampton_permits),
                ("Oakville", salvage.download_oakville_permits),
            ):
                with self.subTest(city=city), self.assertRaisesRegex(ValueError, city):
                    download(self.today)

    def test_recent_activity_uses_latest_revision_and_excludes_unrelated_work(self):
        revised = permit(_id=2, REVISION_NUM="01", ISSUED_DATE="2026-12-04", STATUS="Revision Issued")
        interior = permit(_id=3, PERMIT_NUM="26 000003 ALT", PERMIT_TYPE="Building Additions/Alterations",
                          WORK="Interior Demolition")
        stale = permit(_id=4, PERMIT_NUM="26 000004 DEM", ISSUED_DATE=None,
                       APPLICATION_DATE="2025-06-01")
        unrelated = permit(_id=5, PERMIT_NUM="26 000005 ALT", PERMIT_TYPE="Building Additions/Alterations",
                           WORK="New Construction", DESCRIPTION="Near a demolished building")
        result = salvage.recent_permits([revised, permit(), interior, stale, unrelated], self.today)
        self.assertEqual([(row["_id"], date.isoformat()) for row, _, date in result],
                         [(2, "2026-12-04"), (3, "2026-12-03")])

    def test_public_record_keeps_cues_and_omits_private_contact_text(self):
        point = {"ADDRESS_FULL": "12 Example St", "WARD_NAME": "Ward A",
                 "geometry": '{"type":"Point","coordinates":[-79.4,43.7]}'}
        row = permit(BUILDER_NAME="Example Demolition Ltd.",
                     DESCRIPTION="Remove brick wall to build a new house. Call 416-555-0100.",
                     PROPOSED_USE="House with a garden suite", PRIVATE_NOTES="Hidden")
        record = salvage.public_record(row, "12 EXAMPLE ST", self.today, point)
        self.assertEqual(record["stage"], "issued")
        self.assertEqual(record["builder"], "Example Demolition Ltd.")
        self.assertEqual(record["purpose"], "New construction")
        self.assertTrue(record["masonry_mentioned"])
        self.assertNotIn("416", str(record))
        self.assertNotIn("Hidden", str(record))
        query = parse_qs(urlparse(record["street_view"]).query)
        self.assertEqual(query["map_action"], ["pano"])
        self.assertEqual(query["viewpoint"], ["43.700000,-79.400000"])

    def test_unmatched_address_and_person_name_are_not_published_as_a_pin_or_company(self):
        point = {"ADDRESS_FULL": "12 Example St W", "WARD_NAME": "Ward B",
                 "geometry": '{"type":"Point","coordinates":[-79.4,43.7]}'}
        record = salvage.public_record(permit(BUILDER_NAME="Jane Example", PROPOSED_USE="Demo - NH"),
                                       "12 EXAMPLE ST E", self.today, point)
        self.assertIsNone(record["street_view"])
        self.assertIsNone(record["latitude"])
        self.assertIsNone(record["builder"])
        self.assertIsNone(record["proposed_use"])
        self.assertIn("12+EXAMPLE+ST+E", record["maps"])

    def test_feed_only_includes_recent_issued_permits(self):
        rows = [
            salvage.public_record(permit(), "12 EXAMPLE ST", self.today, {}),
            salvage.public_record(permit(ISSUED_DATE=None, STATUS="Under Review"), "20 EXAMPLE ST", self.today, {}),
            salvage.public_record(permit(ISSUED_DATE="2026-11-01"), "30 EXAMPLE ST", self.today, {}),
        ]
        feed = ElementTree.fromstring(salvage.issued_feed({"today": self.today.isoformat(), "records": rows},
                                                         "https://example.org"))
        self.assertEqual([item.findtext("title") for item in feed.findall("./channel/item")],
                         ["12 EXAMPLE ST — Demolition"])

    def test_scope_material_context_and_area_preserve_uncertainty(self):
        description = "Demolish existing brick garage to construct a new house with stone siding."
        record = salvage.public_record(permit(DESCRIPTION=description, DEMOLITION=65),
                                       "12 EXAMPLE ST", self.today, {})
        self.assertEqual(record["demolition_area"], 65)
        self.assertEqual(record["scope"], "Partial or accessory structure")
        self.assertEqual(record["existing_materials"], ["Brick / masonry"])
        self.assertEqual(record["other_materials"], ["Stone"])
        self.assertIsNone(salvage.area_square_metres(0))
        self.assertEqual(salvage.demolition_scope("Demolition", "Demolition permit"), "Scope unspecified")

    def test_cleared_record_has_its_own_date_and_is_not_an_issued_lead(self):
        row = permit(_cleared=True, ISSUED_DATE="2026-03-01", COMPLETED_DATE="2026-12-04", STATUS="Closed")
        found = salvage.recent_permits([row], self.today)
        self.assertEqual(found[0][2].isoformat(), "2026-12-04")
        record = salvage.public_record(*found[0], {})
        self.assertEqual(record["stage"], "cleared")
        self.assertEqual(record["closed"], "2026-12-04")
        self.assertNotIn("12 EXAMPLE ST", salvage.issued_feed({"today": self.today.isoformat(), "records": [record]},
                                                              "https://example.org"))

    def test_related_permits_require_the_same_address_and_keep_newest_revision(self):
        rows = [permit(PERMIT_NUM="26 100001 BLD", REVISION_NUM="00", STATUS="Under Review"),
                permit(PERMIT_NUM="26 100001 BLD", REVISION_NUM="01", STATUS="Permit Issued"),
                permit(PERMIT_NUM="26 100002 BLD", STREET_DIRECTION="W")]
        related = salvage.related_permits(rows, "12 EXAMPLE ST", "26 123456 DEM")
        self.assertEqual([(item["number"], item["status"]) for item in related],
                         [("26 100001 BLD", "Permit Issued")])

    def test_multiple_contacts_are_ordered_labelled_and_deduplicated(self):
        project = {
            "project": "Test project",
            "permits": {"26 000001 DEM": "1 TEST ST"},
            "contacts": [
                {"role": "Developer office", "business": "Example Developments Inc.",
                 "website": "https://example.org",
                 "evidence": "https://example.org/e", "verified": "2026-12-05"},
                {"role": "Demolition contractor", "business": "1234567 Ontario Inc.",
                 "phone": "+1-416-555-0100"},
                {"role": "Developer office", "business": "Example Developments Inc."},
            ],
        }
        people = salvage.project_contacts(project)
        self.assertEqual([person["role"] for person in people],
                         ["Demolition contractor", "Developer office"])
        self.assertEqual(people[0]["type"], "numbered")
        self.assertEqual(people[1]["type"], "named")

    def test_flat_contact_entry_still_normalises(self):
        project = {
            "project": "Legacy",
            "role": "Developer office",
            "business": "Example Corp.",
            "permits": {"26 000002 DEM": "2 TEST ST"},
        }
        people = salvage.project_contacts(project)
        self.assertEqual(len(people), 1)
        self.assertEqual(people[0]["role"], "Developer office")
        self.assertEqual(people[0]["type"], "named")

    def test_attachment_exposes_roles_and_types_for_filtering(self):
        record = {"address": "255 VIEWMOUNT AVE", "number": "26 159914 DEM"}
        salvage.attach_project_contacts([record])
        self.assertEqual(record["contact_roles"], ["developer office"])
        self.assertEqual(record["contact_types"], ["named"])
        self.assertEqual(record["project_name"], "Viewmount and Romar development")

    def test_public_award_adds_activity_without_changing_permit_issuance(self):
        record = {"address": "721 ROYAL YORK RD", "number": "25 261592 DEM",
                  "stage": "issued", "issued": "2026-01-06", "activity": "2026-01-06"}
        closed = {**record, "stage": "cleared"}
        salvage.attach_project_contacts([record, closed])
        self.assertEqual(record["contact_roles"], ["awarded prime contractor for demolition"])
        self.assertEqual(record["demolition_awarded"], "2026-11-23")
        self.assertEqual(record["issued"], "2026-01-06")
        self.assertNotIn("demolition_awarded", closed)

    def test_mississauga_demolition_maps_with_coordinates(self):
        record = salvage.mississauga_record({
            "BP_NO": "HOUSDEMO 26-4021",
            "ADDRESS": "580 ARBOR RD",
            "STATUS": "COMPLETED -ALL INSP SIGNED OFF",
            "DESCRIPTION": "DEMOLITION OF EXISTING DETACHED DWELLING & DETACHED GARAGE",
            "BLDG_TYPE": "DETACHED DWELLING",
            "APPLICATION_DATE": 1791417600000,
            "ISSUE_DATE": 1792540800000,
            "COMPLETE_DATE": 1793145600000,
            "LATITUDE": 43.5,
            "LONGITUDE": -79.7,
            "WARD": 8,
        })
        self.assertEqual(record["city"], "Mississauga")
        self.assertEqual(record["address"], "580 ARBOR RD, MISSISSAUGA")
        self.assertEqual(record["stage"], "cleared")
        self.assertEqual(record["latitude"], 43.5)
        self.assertIsNotNone(record["street_view"])

    def test_hamilton_permits_map_to_salvage_records(self):
        record = salvage.hamilton_record({
            "PERMITNUMBER": "C3-21-103216-00",
            "ORIGINALADDRESS1": "350 KING E",
            "WORKCLASS": "Partial Demolition",
            "PERMITCLASS": "Multiple Dwelling",
            "STATUSCURRENT": "Closed",
            "APPLIEDDATE": 1611532800000,
            "ISSUEDDATE": 1611810000000,
            "COMPLETEDDATE": 1651726800000,
            "DESCRIPTION": "Demolition of existing partitions and brick walls",
        })
        self.assertEqual(record["city"], "Hamilton")
        self.assertEqual(record["address"], "350 KING E, HAMILTON")
        self.assertEqual(record["scope"], "Partial or accessory structure")
        self.assertEqual(record["stage"], "cleared")
        self.assertTrue(record["masonry_mentioned"])
        self.assertIsNone(record["latitude"])

    def test_hamilton_record_without_a_date_is_dropped(self):
        self.assertIsNone(salvage.hamilton_record(
            {"PERMITNUMBER": "X", "ORIGINALADDRESS1": "1 TEST ST"}
        ))

    def test_public_business_referral_is_tied_to_verified_permit_and_address(self):
        matching = {"address": "255 VIEWMOUNT AVE", "number": "26 159914 DEM"}
        unrelated = {"address": "255 VIEWMOUNT AVE", "number": "26 999999 DEM"}
        wrong_address = {"address": "257 VIEWMOUNT AVE", "number": "26 159914 DEM"}
        salvage.attach_project_contacts([matching, unrelated, wrong_address])
        self.assertEqual(matching["project_contact"]["role"], "Developer office")
        self.assertEqual(len(matching["project_addresses"]), 8)
        self.assertNotIn("project_contact", unrelated)
        self.assertNotIn("project_contact", wrong_address)
