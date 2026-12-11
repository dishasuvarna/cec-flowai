from types import SimpleNamespace as R
from datetime import date

from django.test import SimpleTestCase
from .bands import band_for
from .checks import office_working_days
from .service import evaluate


class EligibilityTests(SimpleTestCase):
    def test_eligible(self):
        ok, reasons, _ = evaluate([R(subject_code="A", held=10, attended=9)], 75, 75)
        self.assertTrue(ok); self.assertEqual(reasons, [])

    def test_low_subject(self):
        ok, reasons, _ = evaluate([R(subject_code="A", held=10, attended=5), R(subject_code="B", held=10, attended=10)], 75, 75)
        self.assertFalse(ok); self.assertTrue(any("A" in x for x in reasons))

    def test_no_data_is_ineligible(self):
        self.assertFalse(evaluate([], 75, 75)[0])


class BandAndCalendarTests(SimpleTestCase):
    def test_band_thresholds(self):
        self.assertEqual([band_for(x) for x in (90, 85, 84.9, 75, 74.9, None)],
                         ["CLEAR", "CLEAR", "WARN", "WARN", "ESCALATE", "BLOCK"])

    def test_office_working_days_skip_weekends(self):
        self.assertEqual(office_working_days(date(2026, 12, 11), date(2026, 12, 14)), 0)  # Fri -> Mon
        self.assertEqual(office_working_days(date(2026, 12, 7), date(2026, 12, 14)), 4)   # Tue..Fri
