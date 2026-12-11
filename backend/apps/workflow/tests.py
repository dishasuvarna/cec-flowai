from django.test import TestCase
from django.core.management import call_command
from datetime import date
from apps.accounts.models import FacultyProfile, StudentProfile
from apps.events.models import EventApplication, TeamMember
from . import service


class WorkflowTests(TestCase):
    def setUp(self):
        call_command("seed_mock")
        lead = StudentProfile.objects.get(usn="1CE22CS001")
        self.app = EventApplication.objects.create(applicant=lead, team_name="T", event_name="E", organizer="O",
                                                   start_date=date(2026, 12, 14), end_date=date(2026, 12, 14),
                                                   financial_support_requested=True, amount_requested=5000)
        TeamMember.objects.create(application=self.app, student=lead, is_lead=True, eligible=True)
        service.build_chain(self.app)

    def test_order_and_conditional_steps(self):
        roles = [s.role for s in self.app.steps.all()]
        self.assertEqual(roles[0], "CLASS_ADVISOR"); self.assertEqual(roles[-2:], ["DEAN", "PRINCIPAL"])

    def test_only_assigned_approver_and_full_run(self):
        wrong = FacultyProfile.objects.get(employee_id="F900").user
        first = self.app.steps.first()
        with self.assertRaises(service.ApprovalError):
            service.act(first.id, wrong, "APPROVE")
        while True:
            pending = self.app.steps.filter(status="PENDING")
            if not pending: break
            for s in pending: service.act(s.id, s.approver.user, "APPROVE")
        self.app.refresh_from_db(); self.assertEqual(self.app.status, "APPROVED")
