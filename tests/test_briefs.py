"""Small, hermetic checks for the public case index's claim boundaries."""

import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from demolition_watch.web import briefs, progress


TODAY = dt.date(2026, 12, 30)


def record(number="25 100001 NNY 08 RH", address="31 Berwick Avenue",
           date="2026-10-01"):
    return dict(counted=True, rh_file_number=number, rental_address=address,
                ibms_address=address, approval_date=date,
                staff_report_url="https://www.toronto.ca/report.pdf",
                amending_staff_report_url=None, units_demolished=5, units_replaced=5,
                approval_type="Demolition", units_demolished_affordable=0,
                units_replaced_affordable=0, units_demolished_mid_range=0,
                units_replaced_mid_range=0, units_demolished_high_end=5,
                units_replaced_high_end=5)


def edition(**updates):
    value = dict(files={}, history=[], proposals=[], leads=[], points={},
                 register={"retrieved": "2026-12-01"}, market={}, extractor="test")
    value.update(updates)
    return value


def assemble(index, rows=None, meetings=None, properties=None):
    with patch.object(progress, "index", return_value=({}, {})):
        return briefs.assemble(index, rows or [], {"pipeline": {}},
                               meetings or [], properties or [], TODAY)


class BriefsTest(unittest.TestCase):
    def test_wider_site_is_not_a_demolition_approval(self):
        row = record(address="100, 102 and 104 West Street")
        row.update(addresses=["100 WEST ST", "102 WEST ST", "104 WEST ST"], project_addresses=[])
        number = briefs.key(row["rh_file_number"])
        checked = {"signature": briefs.version(row), "addresses": ["104 WEST ST"], "held": False}
        snapshot = edition(files={number: checked})
        briefs.scope_decisions(snapshot, [row])
        self.assertEqual(row["addresses"], ["104 WEST ST"])
        self.assertEqual(briefs.rental_label(row), "104 West St")
        self.assertIn("100 WEST ST", row["project_addresses"])
        property_row = dict(municipality="toronto", approved=True, applications=[dict(level=2)])
        detail = dict(approvals=[row], level=3)
        briefs.scope_property(property_row, detail, [dict(category="history")])
        self.assertEqual(detail, dict(approvals=[], level=2))
        self.assertFalse(property_row["approved"])
        briefs.scope_property(property_row, detail, [dict(category="approval", record=row)])
        self.assertTrue(property_row["approved"])
        self.assertEqual(detail["level"], 3)
        row["units_demolished"] += 1
        briefs.scope_decisions(snapshot, [row])
        self.assertEqual(row["addresses"], [])

    def test_hearing_intermediate_numbers_require_same_file_and_notice(self):
        url = "https://secure.toronto.ca/nm/api/individual/notice/12.do"
        snapshot = edition(history=[dict(scope="notice", rh="25 111111 STE 11 RH", finding="110 retained.",
                                        addresses=["100 WEST ST", "104 WEST ST", "110 WEST ST"],
                                        citations=[dict(url=url)])])
        original = dict(kind="Rental demolition public meeting", files=["25111111STE11RH"],
                        url=url, addresses=["100 West Street", "110 West Street"])
        meetings = [original, dict(original, url=url + "?changed"), dict(original, files=["other"])]
        briefs.hearing_aliases(snapshot, meetings)
        self.assertEqual(original["reviewed_addresses"], ["100 WEST ST", "104 WEST ST", "110 WEST ST"])
        self.assertEqual(original["scope_notes"], ["110 retained."])
        self.assertEqual(len(original["addresses"]), 2)
        for meeting in meetings[1:]:
            self.assertNotIn("reviewed_addresses", meeting)

    def test_hold_and_drift_prevent_disputed_terms_from_being_joined(self):
        row = record()
        number = briefs.key(row["rh_file_number"])
        held = dict(signature=briefs.version(row), addresses=["31 BERWICK AVE"],
                    held=True, terms=[], reports=[], companies=[])
        with self.assertRaisesRegex(ValueError, "Ambiguous or disputed terms"):
            briefs.validate(edition(files={number: dict(held, terms=[{"url": "https://city.test/a", "version": "v1", "checked": "2026-12-01"}])},
                                    history=[{}], proposals=[{}]))
        case = assemble(edition(files={number: held}), [row])["approvals"][0]
        self.assertFalse(case["comparable"])
        changed = assemble(edition(files={number: dict(held, signature="old")}), [row])["approvals"][0]
        self.assertTrue(changed["changed"])
        self.assertIsNone(changed["reading"])
        self.assertEqual(changed["citations"], [{"url": row["staff_report_url"], "locator": "Staff report"}])

    def test_duplicate_approval_file_rejected_before_it_can_overwrite_a_case(self):
        row = record()
        with self.assertRaisesRegex(ValueError, "duplicate case"):
            assemble(edition(), [row, dict(row, approval_date="2026-11-01")])

    def test_old_approval_archived_and_site_only_history_cannot_attach_to_it(self):
        row = record(date="2024-01-01")
        item = dict(pin="7", rh=row["rh_file_number"], scope="Site only",
                    site="29–45 Berwick project", addresses=["31 BERWICK AVE"],
                    decision_date="2024-01-01", stage="Hearing", citations=[])
        result = assemble(edition(history=[item]), [row])
        approval, history = result["approvals"][0], result["history"][0]
        self.assertTrue(approval["archive"])
        self.assertEqual(history["status"], "Site match only")
        self.assertIsNone(history["linked"])
        self.assertEqual(approval.get("pins"), None)

    def test_delivery_is_not_a_return_and_reports_keep_provenance(self):
        row = record()
        number = briefs.key(row["rh_file_number"])
        report = dict(category="Delivery", stage="Reported delivery", delivered=5,
                      url="https://www.toronto.ca/occupancy", version="v2",
                      checked="2026-12-12")
        reading = dict(signature=briefs.version(row), addresses=["31 BERWICK AVE"],
                       held=False, terms=[], companies=[], reports=[report])
        case = assemble(edition(files={number: reading}), [row])["approvals"][0]
        self.assertTrue(case["built"])
        self.assertFalse(case["returns"])
        self.assertEqual(case["delivery"][0]["url"], report["url"])
        returned = dict(report, stage="Reported returns", delivered=None)
        reading["reports"] = [returned]
        case = assemble(edition(files={number: reading}), [row])["approvals"][0]
        self.assertTrue(case["returns"])
        self.assertFalse(case["built"])

    def test_proposals_age_out_but_leads_keep_explicit_recheck_label(self):
        proposal = dict(planning="25 123456 NNY 08 OZ", rh="25 123457 NNY 08 RH",
                        site="31 Berwick", addresses=["31 BERWICK AVE"],
                        date="2026-01-01", existing=2, replacements=2, citations=[])
        lead = dict(proposal, planning="25 123458 NNY 08 OZ", rh=None)
        result = assemble(edition(proposals=[proposal], leads=[lead]))
        cases = {case["category"]: case for case in result["cases"]}
        self.assertTrue(cases["proposal"]["archive"])
        self.assertEqual(cases["proposal"]["status"], "Recheck needed")
        self.assertEqual(cases["lead"]["status"], "Lead · check current plan")

    def test_permits_are_only_attached_to_explicit_rental_address(self):
        row = record()
        number = briefs.key(row["rh_file_number"])
        reading = dict(signature=briefs.version(row), addresses=["31 BERWICK AVE"],
                       held=False, terms=[], companies=[], reports=[])
        permits = {"31 BERWICK AVE": [dict(number="A", filed="2026-11-01")],
                   "45 BERWICK AVE": [dict(number="B", filed="2026-11-01")]}
        with patch.object(progress, "index", return_value=({}, permits)):
            case = briefs.assemble(edition(files={number: reading}), [row],
                                   {"pipeline": {}}, [], [], TODAY)["approvals"][0]
        self.assertEqual([p["number"] for p in case["permits"]], ["A"])

    def test_document_validation_requires_reference_and_rejects_private_contact(self):
        base = edition(files={"A": dict(held=False, terms=[dict(url="https://city.test/a")],
                                        companies=[], reports=[])},
                       history=[{}], proposals=[{}])
        with self.assertRaisesRegex(ValueError, "Missing document reference"):
            briefs.validate(base)
        base["files"]["A"]["terms"][0].update(version="v1", checked="2026-12-01")
        briefs.validate(base)
        base["proposals"][0]["note"] = "private@example.org"
        with self.assertRaisesRegex(ValueError, "personal information"):
            briefs.validate(base)


class ProgressTest(unittest.TestCase):
    def test_permit_index_requires_exact_explicit_address(self):
        def permit(number, street, direction=""):
            return dict(STREET_NUM=number, STREET_NAME=street, STREET_TYPE="ST",
                        STREET_DIRECTION=direction, PERMIT_NUM="P-" + number,
                        REVISION_NUM="00", STATUS="Issued", APPLICATION_DATE="2026-01-01",
                        ISSUED_DATE="2026-02-01", STRUCTURE_TYPE="House")
        rows = [permit("250", "DUNDAS", "W"), permit("250", "DUNDAS", "E"),
                permit("251", "DUNDAS", "W")]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "permit-context.json"
            path.write_text(json.dumps({"active": {"rows": rows, "url": "https://city.test", "checked": "2026-12-01"}}))
            with patch.object(progress.config, "DATA_DIR", Path(folder)):
                sources, matches = progress.index({"250 DUNDAS ST W"})
        self.assertEqual(len(matches["250 DUNDAS ST W"]), 1)
        self.assertEqual(matches["250 DUNDAS ST W"][0]["number"], "P-250")
        self.assertNotIn("rows", sources["active"])

    def test_old_first_seen_backfill_is_not_reported_as_recent_news(self):
        class Cursor:
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def execute(self, *args): pass
            def fetchall(self):
                return [dict(application_number="25 1 OZ", event_type="application_first_seen",
                             detected_at=dt.datetime(2026, 12, 20), before=None, after=None),
                        dict(application_number="25 1 OZ", event_type="status_changed",
                             detected_at=dt.datetime(2026, 12, 21), before="Received", after="Under Review")]
        class Connection:
            def cursor(self): return Cursor()
            def rollback(self): pass
        property_row = dict(municipality="toronto", display_address="31 Berwick Avenue",
                            url="/property/1", applications=[dict(number="25 1 OZ", level=2,
                                                                  submitted="2025-01-01", status="Under Review")])
        events = briefs.public_events(Connection(), [property_row], "2026-10-01")
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["change"], "status_changed")


if __name__ == "__main__":
    unittest.main()
