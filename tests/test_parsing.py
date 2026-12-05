#!/usr/bin/env python3
"""Hermetic tests for value parsing and identifiers."""

import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from demolition_watch.ingest.store import (  # noqa: E402
    normalise_application_number,
    record_hash,
    to_date,
    to_int,
)


class ParsingTest(unittest.TestCase):
    def test_to_int_handles_blank_and_padded_values(self):
        self.assertEqual(to_int(" 22 "), 22)
        self.assertEqual(to_int("1,204"), 1204)
        self.assertIsNone(to_int(""))
        self.assertIsNone(to_int("N/A"))

    def test_to_date_parses_iso_and_epoch_millis(self):
        self.assertEqual(str(to_date("2014-11-13T00:00:00")), "2014-11-13")
        self.assertEqual(str(to_date("2014-11-13")), "2014-11-13")
        self.assertEqual(str(to_date("942192000000")), "1999-11-10")
        self.assertIsNone(to_date("not a date"))

    def test_application_number_is_space_insensitive(self):
        self.assertEqual(
            normalise_application_number("25210128 STE 13 OZ"), "25210128STE13OZ"
        )
        self.assertEqual(
            normalise_application_number("99108861000ccMV"), "99108861000CCMV"
        )

    def test_record_hash_is_stable_and_order_sensitive(self):
        first = record_hash("100", "HIGH PARK", "AVE")
        self.assertEqual(first, record_hash("100", "HIGH PARK", "AVE"))
        self.assertNotEqual(first, record_hash("HIGH PARK", "100", "AVE"))


if __name__ == "__main__":
    unittest.main()
