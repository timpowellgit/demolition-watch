import datetime as dt
import unittest

from demolition_watch import register


class RegisterTest(unittest.TestCase):
    def test_direction_type_and_suffix_survive(self):
        for display, actual in (
            ("250 Dundas St W", "239-255 Dundas Street East"),
            ("1920 Eglinton Ave E", "1920 Eglinton Avenue West"),
            ("1421 Yonge St", "1404-1428 Yonge Street"),
            ("9 Cosburn Ave", "5-19 Cosburn Avenue"),
            ("2 Spadina Ave", "2 Spadina Road"),
            ("171 Balmoral Ave", "171B Balmoral Avenue"),
            ("12 Test St", None),
        ):
            self.assertFalse(register.matches(display, {"rental_address": actual}))
        self.assertEqual(register.explicit_addresses("221, 225 and 227 Sterling Road"),
                         {"221 STERLING RD", "225 STERLING RD", "227 STERLING RD"})
        self.assertTrue(register.matches("55 Brownlow Ave", {"rental_address": "55-75 Brownlow Avenue"}))

    def test_fractional_address_does_not_become_the_whole_number(self):
        self.assertEqual(register.explicit_addresses("359 1/2 Sackville St"), {"359½ SACKVILLE ST"})
        self.assertFalse(register.matches("359 Sackville St", {"rental_address": "359½ Sackville St"}))

    def test_spaced_range_suffixes_and_numbered_streets(self):
        self.assertEqual(register.explicit_addresses("2523 B-2539 B Lake Shore Blvd W"),
                         {"2523B LAKE SHORE BLVD W", "2539B LAKE SHORE BLVD W"})
        self.assertEqual(register.explicit_addresses("15 43rd Street"), {"15 43RD ST"})
        self.assertFalse(register.explicit_addresses("1 IBMS OLD WARD 39"))
        self.assertEqual(register.explicit_addresses("1801-1807 Eglinton Avenue WestÂ"),
                         {"1801 EGLINTON AVE W", "1807 EGLINTON AVE W"})

    def test_decision_history_and_dates(self):
        row = dict(id=1, rh_file_number="21 123 RH", approval_type="Demolition",
                   raw={"_id": 1, register.FIRST:"09/30/2025", register.SECOND:"05-May-26"},
                   approval_date=dt.date(2025,1,1), ward="1", staff_report_url="javascript:void(0)")
        for kind in ("demolished", "replaced"):
            for suffix in ("", "_affordable", "_mid_range", "_high_end"):
                row[f"units_{kind}{suffix}"] = 9
        result = register.dashboard([
            row, dict(row, id=2, raw={**row["raw"], "_id": 2}),
            dict(row, id=3, raw={"date":"older"}, approval_date=dt.date(2024,1,1), rh_file_number="21123RH"),
            dict(row, id=4, raw={"type":"other"}, approval_type="Conversion", rh_file_number="B"),
        ])
        self.assertEqual(len(result["records"]), 3)
        self.assertEqual(result["totals"]["demolished"], 9)
        self.assertEqual(result["totals"]["check_bands"], 1)
        self.assertEqual(result["years"][0]["year"], 2025)
        self.assertEqual(row["demolition_permit_issued"], dt.date(2025,9,30))
        self.assertEqual(row["second_demolition_permit_issued"], dt.date(2026,5,5))
        self.assertIsNone(row["staff_report_url"])
        self.assertIsNone(register.permit_date("N/A"))
        self.assertIsNone(register.permit_date("02/30/2024"))
