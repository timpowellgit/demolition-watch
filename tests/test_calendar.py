import datetime as dt
import unittest

from demolition_watch import tracking, notices


class CalendarTest(unittest.TestCase):
    def test_consultations_group_by_date_and_application_not_address(self):
        row = {"APPLICATION#": "01 123 abc OZ", "COMMUNITY_MEETING_DATE": "2027-01-04T00:00:00",
               "COMMUNITY_MEETING_TIME": "6pm", "STREET_NUM": "45", "STREET_NAME": "TEST",
               "STREET_TYPE": "RD", "CONTACT_EMAIL": "not-public@example.invalid"}
        result = tracking.planning([row, row, dict(row, STREET_NUM="46")], "consultations")
        data = dict(notices=[], consultations=result,
                    sources={"consultations": {"observed": "2026-12-29"}})
        items = tracking.calendar(data, dt.date(2027, 1, 4))
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["address"], "45 TEST RD, 46 TEST RD")
        self.assertNotIn("example.invalid", str(items))
        self.assertFalse(tracking.calendar(data, dt.date(2027, 1, 5)))

    def test_stage_disagreement_not_last_row_wins(self):
        row = {"Application Number": "12 TEST 34", "Pipeline Status": "Built"}
        self.assertEqual(tracking.planning([row, dict(row, **{"Pipeline Status": "Active"})],
                                           "pipeline"), {"12TEST34": ["Active", "Built"]})
        with self.assertRaises(ValueError):
            tracking.planning([], "pipeline")

    def test_city_notice_meeting_and_speaking_cutoff_are_separate(self):
        from demolition_watch import notices
        row = {"noticeId": 72, "title": "Rental Housing Demolition - 1 Test St",
               "noticeDate": 1796792400000, "eventList": [],
               "planningApplicationNumbers": ["19 123456 NNY 17 RH ", "21 123456 STE 13 OZ"],
               "noticeDescription": "Date: January 4, 2027 <b>Time:</b> 9:30 a.m. "
                   "register by e-mail or phone, no later than 12:00 p.m. on December 31, 2026.",
               "contact": "person@example.invalid", "signedBy": "name"}
        event = notices.extract(row)
        self.assertEqual(event["date"], "2027-01-04")
        self.assertEqual(event["time"], "09:30")
        self.assertEqual(event["deadline"], "2026-12-31T12:00")
        self.assertNotIn("person@", str(event))
        self.assertEqual(event["files"], ["19 123456 NNY 17 RH"])
        cancellation = notices.extract(dict(row, title="Cancellation of Rental Housing Demolition meeting"))
        self.assertIsNone(cancellation["date"])
        data = dict(consultations={}, notices=[], clerk={"1":event, "2":cancellation})
        self.assertFalse(tracking.calendar(data, dt.date(2026, 12, 12)))
        self.assertIsNone(notices.extract(dict(row, noticeDescription="Date to be confirmed"))["date"])

    def test_incomplete_notices_never_replace_snapshot(self):
        with self.assertRaises(ValueError):
            notices.extract_feed(b'{"Records":[{}],"Result":"OK","TotalRecordCount":5}')
