import csv
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

from deadlines.calendar import deadline_events, to_ics
from deadlines.rules import add_business_days, business_days_between, due
from deadlines.tracker import run, status_for, track

CFG = {"asap_target_working_days": 1, "due_soon_days": 3, "subdivisions": {}}


def case(code, start, **extra):
    c = {"case_id": "X-1", "report_type": code, "clock_start": start, "institution_type": "",
         "suspect_identified": "", "continuing_activity": "", "filed_on": "", "analyst": "Test"}
    c.update(extra)
    return c


class UnitedStatesTests(unittest.TestCase):
    def test_sar_is_30_calendar_days_from_detection(self):
        _, d, _ = due(case("US_SAR", "2026-11-01", institution_type="msb", suspect_identified="yes"))
        self.assertEqual(d, date(2026, 12, 1))

    def test_bank_sar_without_suspect_gets_60_days(self):
        _, d, note = due(case("US_SAR", "2026-11-01", institution_type="bank", suspect_identified="no"))
        self.assertEqual(d, date(2026, 12, 31))
        self.assertIn("60", note)

    def test_msb_sar_without_suspect_stays_at_30_days(self):
        _, d, _ = due(case("US_SAR", "2026-11-01", institution_type="msb", suspect_identified="no"))
        self.assertEqual(d, date(2026, 12, 1))

    def test_ctr_is_15_calendar_days(self):
        _, d, _ = due(case("US_CTR", "2026-11-20"))
        self.assertEqual(d, date(2026, 12, 5))

    def test_continuing_sar_is_120_days_after_previous_filing(self):
        _, d, _ = due(case("US_SAR_CONTINUING", "2026-08-01"))
        self.assertEqual(d, date(2026, 11, 29))


class CanadaTests(unittest.TestCase):
    def test_lvctr_skips_canada_day(self):
        # Received Fri June 26, 2026. July 1 is Canada Day, so day 5 is Mon July 6.
        _, d, _ = due(case("CA_LVCTR", "2026-06-26"))
        self.assertEqual(d, date(2026, 7, 6))

    def test_lctr_is_15_calendar_days(self):
        _, d, _ = due(case("CA_LCTR", "2026-11-20"))
        self.assertEqual(d, date(2026, 12, 5))

    def test_province_holidays_apply_when_configured(self):
        # Victoria Day (May 18, 2026) is an Ontario holiday but not a national one.
        self.assertEqual(add_business_days(date(2026, 5, 15), 5, "CA"), date(2026, 5, 22))
        self.assertEqual(add_business_days(date(2026, 5, 15), 5, "CA", "ON"), date(2026, 5, 25))

    def test_str_uses_internal_target_not_a_legal_deadline(self):
        rule, d, note = due(case("CA_STR", "2026-11-27"), asap_target_days=1)
        self.assertEqual(rule.unit, "asap")
        self.assertEqual(d, date(2026, 11, 30))   # next working day after a Friday
        self.assertIn("internal target", note)


class AustraliaTests(unittest.TestCase):
    def test_smr_skips_good_friday_and_easter_monday(self):
        # Formed Wed March 24, 2027: Thu 25 (1), Good Friday, weekend, Easter Monday, Tue 30 (2), Wed 31 (3).
        _, d, _ = due(case("AU_SMR", "2027-03-24"))
        self.assertEqual(d, date(2027, 3, 31))

    def test_smr_over_christmas(self):
        # National holidays only: Dec 25 and 26. NSW also observes Mon Dec 28 for Boxing Day.
        self.assertEqual(add_business_days(date(2026, 12, 24), 3, "AU"), date(2026, 12, 30))
        self.assertEqual(add_business_days(date(2026, 12, 24), 3, "AU", "NSW"), date(2026, 12, 31))

    def test_terrorism_financing_smr_is_24_hours(self):
        _, d, _ = due(case("AU_SMR_TF", "2026-12-01T09:30"))
        self.assertEqual(d, datetime(2026, 12, 2, 9, 30))

    def test_ttr_is_10_business_days(self):
        _, d, _ = due(case("AU_TTR", "2026-11-02"))
        self.assertEqual(d, date(2026, 11, 16))

    def test_business_days_between(self):
        self.assertEqual(business_days_between(date(2026, 12, 24), date(2026, 12, 31), "AU"), 4)
        self.assertEqual(business_days_between(date(2026, 12, 31), date(2026, 12, 24), "AU"), -4)


class StatusTests(unittest.TestCase):
    AS_OF = datetime(2026, 12, 1, 9, 0)

    def status(self, c):
        rule, d, _ = due(c)
        return status_for(c, rule, d, self.AS_OF, 3)

    def test_statuses(self):
        self.assertEqual(self.status(case("US_CTR", "2026-11-10")), "Overdue")            # due Nov 25
        self.assertEqual(self.status(case("US_CTR", "2026-11-16")), "Due today")          # due Dec 1
        self.assertEqual(self.status(case("US_CTR", "2026-11-18")), "Due soon")           # due Dec 3
        self.assertEqual(self.status(case("US_CTR", "2026-11-30")), "Open")               # due Dec 15

    def test_filed_on_time_and_late(self):
        self.assertEqual(self.status(case("US_CTR", "2026-11-10", filed_on="2026-11-25")), "Filed on time")
        self.assertEqual(self.status(case("US_CTR", "2026-11-10", filed_on="2026-11-27")), "Filed late (2 days)")

    def test_hourly_deadline_compares_to_the_hour(self):
        on_time = case("AU_SMR_TF", "2026-11-30T10:00", filed_on="2026-12-01T09:59")
        late = case("AU_SMR_TF", "2026-11-30T10:00", filed_on="2026-12-01T13:00")
        self.assertEqual(self.status(on_time), "Filed on time")
        self.assertEqual(self.status(late), "Filed late (3 hours)")

    def test_continuing_activity_schedule(self):
        rows = track([case("US_SAR", "2026-09-01", institution_type="msb", suspect_identified="yes",
                           filed_on="2026-09-20", continuing_activity="yes")], self.AS_OF, CFG)
        self.assertEqual(rows[0]["next_continuing_sar_due"], "2027-01-18")

    def test_end_to_end_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "data").mkdir()
            cases = [case("US_CTR", "2026-11-10"), case("AU_SMR", "2026-11-25", filed_on="2026-11-27")]
            with open(tmp / "data" / "cases.csv", "w", newline="") as f:
                w = csv.DictWriter(f, fieldnames=list(cases[0]))
                w.writeheader()
                w.writerows(cases)
            run(self.AS_OF, tmp / "data", tmp / "out", CFG)
            text = (tmp / "out" / "summary.md").read_text()
            self.assertIn("Needs attention", text)
            self.assertIn("Overdue", text)


class CalendarTests(unittest.TestCase):
    AS_OF = datetime(2026, 12, 1, 9, 0)

    def ics(self, cases, cfg=CFG):
        rows = track(cases, self.AS_OF, cfg)
        return to_ics(deadline_events(rows), self.AS_OF)

    def test_title_is_case_id_and_due_only(self):
        text = self.ics([case("US_SAR", "2026-11-20", case_id="US-2701", institution_type="msb",
                              suspect_identified="yes", analyst="J. Rivera")])
        self.assertIn("SUMMARY:Case US-2701 - Due", text)
        # nothing that hints at the report type or who's on the case
        for word in ["SAR", "Suspicious", "FinCEN", "Rivera"]:
            self.assertNotIn(word, text.replace("SAR STR SMR Deadline Tracker", ""))

    def test_all_day_event_on_due_date_with_two_reminders(self):
        text = self.ics([case("US_CTR", "2026-11-30")])           # due Dec 15
        self.assertIn("DTSTART;VALUE=DATE:20261215", text)
        self.assertIn("TRIGGER:-P2DT15H", text)                    # 9:00 a.m., 3 days before
        self.assertIn("TRIGGER:PT9H", text)                        # 9:00 a.m. on the day

    def test_hourly_deadline_is_a_timed_event(self):
        text = self.ics([case("AU_SMR_TF", "2026-12-01T16:45")])
        self.assertIn("DTSTART:20261202T164500", text)
        self.assertIn("TRIGGER:-PT1H", text)

    def test_filed_cases_are_left_off_but_next_continuing_sar_is_added(self):
        events = deadline_events(track([
            case("US_CTR", "2026-11-10", filed_on="2026-11-20"),
            case("US_SAR", "2026-09-01", case_id="US-2702", institution_type="msb",
                 suspect_identified="yes", filed_on="2026-09-20", continuing_activity="yes"),
        ], self.AS_OF, CFG))
        self.assertEqual([(e["case_id"], str(e["when"])) for e in events], [("US-2702", "2027-01-18")])

    def test_one_file_per_analyst(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "data").mkdir()
            cases = [case("US_CTR", "2026-11-30", case_id="A-1", analyst="M. Chen"),
                     case("US_CTR", "2026-11-30", case_id="A-2", analyst="S. Patel")]
            with open(tmp / "data" / "cases.csv", "w", newline="") as f:
                w = csv.DictWriter(f, fieldnames=list(cases[0]))
                w.writeheader()
                w.writerows(cases)
            run(self.AS_OF, tmp / "data", tmp / "out", CFG)
            folder = tmp / "out" / "calendar"
            self.assertEqual(sorted(p.name for p in folder.glob("*.ics")),
                             ["M_Chen.ics", "S_Patel.ics", "all_open_deadlines.ics"])
            chen = (folder / "M_Chen.ics").read_text()
            self.assertIn("Case A-1", chen)
            self.assertNotIn("Case A-2", chen)


if __name__ == "__main__":
    unittest.main()
