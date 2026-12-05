#!/usr/bin/env python3
"""Hermetic tests for the address normaliser.

Run:
    python3 -m unittest discover -s tests
"""

import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from demolition_watch.addresses import development_key, parse_addresses  # noqa: E402


class ParseAddressesTest(unittest.TestCase):
    def test_simple(self):
        self.assertIn((75, "MUTUAL"), parse_addresses("75 MUTUAL ST"))

    def test_comma_list(self):
        keys = parse_addresses("75, 77, 83 MUTUAL ST")
        self.assertIn((75, "MUTUAL"), keys)
        self.assertIn((83, "MUTUAL"), keys)

    def test_numeric_range(self):
        keys = parse_addresses("871-873 SHEPPARD AVE W")
        self.assertIn((871, "SHEPPARD"), keys)
        self.assertIn((873, "SHEPPARD"), keys)

    def test_saint_is_part_of_name(self):
        self.assertIn((25, "ST MARY"), parse_addresses("25 St. Mary Street"))

    def test_multi_word_name(self):
        self.assertIn((289, "THE KINGSWAY"), parse_addresses("289 THE KINGSWAY"))
        self.assertIn((150, "THE DONWAY"), parse_addresses("150 The Donway West"))

    def test_two_addresses_one_string(self):
        keys = parse_addresses("980-990 BLOOR ST W & 756 DOVERCOURT RD")
        self.assertIn((985, "BLOOR"), keys)
        self.assertIn((756, "DOVERCOURT"), keys)

    def test_and_separated(self):
        keys = parse_addresses("125 Parliament Street and 50 Power Street")
        self.assertIn((125, "PARLIAMENT"), keys)
        self.assertIn((50, "POWER"), keys)

    def test_development_key_takes_range_start(self):
        self.assertEqual((563, "DANFORTH"), development_key("563-565", "DANFORTH"))


if __name__ == "__main__":
    unittest.main()
