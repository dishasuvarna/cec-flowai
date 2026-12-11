from django.core.management import call_command
from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.audit.models import AuditLog


class SubmissionFlowTests(TestCase):
    def setUp(self):
        call_command("seed_mock")
        self.c = APIClient()
        self.c.force_authenticate(User.objects.get(username="1CE22CS001"))
        self.body = {"team_name": "T", "event_name": "Hackathon X", "organizer": "Org", "start_date": "2026-12-14",
                     "end_date": "2026-12-14", "member_usns": ["1CE22CS002"], "financial_support_requested": True,
                     "amount_requested": 900}

    def test_step2_ims_blocks_ineligible_member(self):
        r = self.c.post("/api/events/", {**self.body, "member_usns": ["1CE22CS004"]}, format="json")
        self.assertEqual(r.status_code, 422)
        self.assertIn("1CE22CS004", r.json()["ineligible"])

    def test_submission_returns_nine_step_flow_and_audits_ims(self):
        r = self.c.post("/api/events/", self.body, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        flow = r.json()["flow"]
        self.assertEqual(len(flow), 9)
        self.assertEqual([f["status"] for f in flow[:3]], ["DONE", "DONE", "PENDING"])
        actions = list(AuditLog.objects.order_by("id").values_list("action", flat=True))
        self.assertLess(actions.index("APPLICATION_SUBMITTED"), actions.index("IMS_ATTENDANCE_VERIFIED"))
