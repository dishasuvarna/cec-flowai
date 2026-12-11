from django.core.management import call_command
from django.test import TestCase

from . import seed_data as D
from .models import ClassAdvisorMapping, ClassSection, Subject, TimetableEntry


class SeedDatasetTests(TestCase):
    def setUp(self):
        call_command("seed_mock")

    def test_six_sections_with_advisors(self):
        self.assertEqual(ClassSection.objects.count(), 6)
        adv = {str(m.class_section): m.advisor.name for m in ClassAdvisorMapping.objects.select_related("class_section", "advisor")}
        self.assertEqual(adv["CSE-5A"], "Ms. Aishwarya K")
        self.assertEqual(adv["CSE-5B"], "Ms. Yashaswini K L")
        self.assertEqual(adv["CSE-7A"], "Dr. Narayan Naik")

    def test_reseed_is_idempotent(self):
        n = TimetableEntry.objects.count()
        call_command("seed_mock")
        self.assertEqual(TimetableEntry.objects.count(), n)

    def test_labs_span_their_slots(self):
        e = TimetableEntry.objects.get(class_section__semester=5, class_section__section="A", weekday=4,
                                       subject__code="BCS502", faculty__name="Mr. Sandeep Kini M", start__hour=13)  # CN Lab Fri 1.00-2.45
        self.assertEqual((e.start.strftime("%H:%M"), e.end.strftime("%H:%M")), ("13:00", "14:45"))
        self.assertTrue(Subject.objects.filter(code="BAIL504").exists())

    def test_mentor_lookup(self):
        self.assertEqual(D.mentor_for_usn("4CB24CS122"), "Ms. Sowmya K")   # explicit single beats Ravikumar's range
        self.assertEqual(D.mentor_for_usn("4CB24CS120"), "Mr. Ravikumar D Kodadal")
        self.assertIsNone(D.mentor_for_usn("4CB23CS055"))
