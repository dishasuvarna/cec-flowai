from types import SimpleNamespace as R
from django.test import SimpleTestCase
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
