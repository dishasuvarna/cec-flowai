from datetime import timedelta

from django.conf import settings
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.events.letter import make_token
from apps.events.models import EventApplication
from apps.notifications.models import Notification
from apps.workflow.sla import run_sla
from apps.workflow.tests import approve_all


class SubmissionFlowTests(TestCase):
    def setUp(self):
        call_command("seed_mock")
        self.c = APIClient()
        self.c.force_authenticate(User.objects.get(username="4CB24CS001"))
        self.body = {"team_name": "T", "event_name": "Hackathon X", "organizer": "Org", "start_date": "2026-12-14",
                     "end_date": "2026-12-14", "member_usns": ["4CB24CS025"], "financial_support_requested": True,
                     "amount_requested": 900}

    @override_settings(POLICY={**settings.POLICY, "ATTENDANCE_MODE": "strict"})
    def test_step2_ims_blocks_ineligible_member_in_strict_mode(self):
        r = self.c.post("/api/events/", {**self.body, "member_usns": ["4CB24CS030"]}, format="json")
        self.assertEqual(r.status_code, 422)
        self.assertIn("4CB24CS030", r.json()["ineligible"])

    def test_submission_returns_nine_step_flow_and_audits_ims(self):
        r = self.c.post("/api/events/", self.body, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        flow = r.json()["flow"]
        self.assertEqual(len(flow), 9)
        self.assertEqual([f["status"] for f in flow[:3]], ["DONE", "DONE", "PENDING"])
        actions = list(AuditLog.objects.order_by("id").values_list("action", flat=True))
        self.assertLess(actions.index("APPLICATION_SUBMITTED"), actions.index("IMS_ATTENDANCE_VERIFIED"))


class AttendanceBandTests(TestCase):
    """Feature 32 + snapshot mismatch: the blueprint's worked example team (005, 033, 401) from the uploaded PDF."""

    def setUp(self):
        call_command("seed_mock")
        self.c = APIClient()
        self.c.force_authenticate(User.objects.get(username="4CB24CS001"))
        self.body = {"team_name": "T", "event_name": "Smart India Hackathon", "organizer": "Org",
                     "start_date": "2026-12-14", "end_date": "2026-12-14", "mode": "ONLINE",
                     "member_usns": ["4CB24CS005", "4CB24CS033"]}

    def post(self, **kw):
        r = self.c.post("/api/events/", {**self.body, **kw}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()

    def test_bands_and_dean_escalation(self):
        d = self.post()
        band = {m["usn"]: m["band"] for m in d["members"]}
        self.assertEqual(band, {"4CB24CS001": "CLEAR", "4CB24CS005": "WARN", "4CB24CS033": "ESCALATE"})
        low = next(m for m in d["members"] if m["usn"] == "4CB24CS033")
        self.assertEqual(low["attendance"]["lowest"], 65.0)              # Form 11C BRMK557, worse than dashboard 71
        dean = next(s for s in d["steps"] if s["role"] == "DEAN")
        self.assertIn("4CB24CS033", dean["context"])
        self.assertNotIn("PRINCIPAL", [s["role"] for s in d["steps"]])  # no money asked
        self.assertIn("1 escalate", d["flow"][1]["detail"])

    def test_snapshot_mismatch_is_flagged_not_hidden(self):
        d = self.post()
        flags = next(m for m in d["members"] if m["usn"] == "4CB24CS033")["flags"]
        self.assertTrue(any("BRMK557: dashboard 71% vs Form 11C 65%" in f for f in flags), flags)
        f005 = next(m for m in d["members"] if m["usn"] == "4CB24CS005")["flags"]
        self.assertTrue(any(f.startswith("BCSL504") and "lists no shortage" in f for f in f005), f005)
        self.assertIn("SNAPSHOT_MISMATCH", [c["code"] for c in d["checks"]])

    @override_settings(POLICY={**settings.POLICY, "ATTENDANCE_BLOCK_BELOW": 70.0})
    def test_optional_hard_floor_blocks(self):
        r = self.c.post("/api/events/", self.body, format="json")
        self.assertEqual(r.status_code, 422)
        self.assertIn("4CB24CS033", r.json()["ineligible"])

    def test_hosteller_offline_adds_warden_and_checks(self):
        d = self.post(member_usns=["4CB25CS401"], mode="OFFLINE", venue="NITK", end_date="2026-12-15")
        warden = next(s for s in d["steps"] if s["role"] == "WARDEN")
        self.assertIn("4CB25CS401", warden["context"])
        codes = {c["code"]: c for c in d["checks"]}
        self.assertEqual(codes["HOSTEL_OUTPASS"]["level"], "WARN")
        self.assertIn("OVERNIGHT", codes)
        self.assertIn("DEVICE_EXEMPTION", codes)                  # hackathon -> camera-phone rule
        online = self.post(member_usns=["4CB25CS401"], start_date="2026-12-21", end_date="2026-12-21")
        self.assertNotIn("WARDEN", [s["role"] for s in online["steps"]])


class MissedClassLetterSlaTests(TestCase):
    def setUp(self):
        call_command("seed_mock")
        self.c = APIClient()
        self.c.force_authenticate(User.objects.get(username="4CB24CS001"))
        r = self.c.post("/api/events/", {"team_name": "T", "event_name": "Hackathon X", "organizer": "Org",
                                         "start_date": "2026-12-14", "end_date": "2026-12-14", "mode": "ONLINE"},
                        format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.data = r.json()
        self.app = EventApplication.objects.get(pk=self.data["id"])

    def test_missed_classes_list_periods_and_instructors(self):  # feature 33
        m = self.data["missed_classes"]
        first = m["periods"][0]
        self.assertEqual((first["date"], first["day"], first["start"], first["subject"]), ("2026-12-14", "Mon", "09:00", "BCS515B"))
        self.assertEqual(first["faculty"], ["Mr. Sandeep Kini M"])
        lab = next(p for p in m["periods"] if p["subject"] == "BAIL504")
        self.assertEqual(len(lab["faculty"]), 3)                  # all lab instructors listed once
        self.assertEqual(m["total_periods"], len(m["periods"]))

    def test_letter_qr_verification_and_staff_notices(self):  # features 38 + 37
        self.assertEqual(self.c.get(f"/api/events/{self.app.id}/letter/").status_code, 409)  # not approved yet
        approve_all(self.app)
        r = self.c.get(f"/api/events/{self.app.id}/letter/")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.content.startswith(b"%PDF"))
        pub = APIClient()
        v = pub.get(f"/api/verify/od/{make_token(self.app)}/")
        self.assertEqual(v.status_code, 200, v.content)
        self.assertTrue(v.json()["valid"])
        self.assertEqual(v.json()["usns"], ["4CB24CS001"])
        self.assertEqual(pub.get(f"/api/verify/od/{make_token(self.app)[:-2]}xx/").status_code, 400)
        sandeep = User.objects.get(faculty__name="Mr. Sandeep Kini M")
        n = Notification.objects.get(recipient_user=sandeep, template="OD_MISSED_CLASS_NOTICE", channel="INAPP")
        self.assertTrue(any(p["subject"] == "BCS515B" for p in n.payload["periods"]))
        self.assertTrue(Notification.objects.filter(template="OD_GRANTED_NOTICE").exists())
        self.assertTrue(AuditLog.objects.filter(action="OD_LETTER_ISSUED").exists())

    def test_sla_reminder_then_escalation_once(self):  # feature 12
        step = self.app.steps.get(role="CLASS_ADVISOR")
        self.assertIsNotNone(step.pending_since)
        step.pending_since = timezone.now() - timedelta(hours=30); step.save()      # CA SLA = 24h
        self.assertEqual(run_sla(), {"checked": 1, "reminded": 1, "escalated": 0})
        step.refresh_from_db(); step.pending_since = timezone.now() - timedelta(hours=50); step.save()
        self.assertEqual(run_sla()["escalated"], 1)
        self.assertEqual(run_sla(), {"checked": 1, "reminded": 0, "escalated": 0})    # no duplicates
        hod = User.objects.get(username="F001")
        self.assertTrue(Notification.objects.filter(recipient_user=hod, template="SLA_ESCALATION").exists())
        self.assertEqual(self.app.steps.get(pk=step.pk).status, "PENDING")          # never auto-decides
        d = self.c.get(f"/api/events/{self.app.id}/").json()
        self.assertTrue(next(s for s in d["steps"] if s["role"] == "CLASS_ADVISOR")["sla"]["overdue"])

    def test_next_stage_starts_its_own_sla_clock(self):
        ca = self.app.steps.get(role="CLASS_ADVISOR")
        from apps.workflow import service
        service.act(ca.id, ca.approver.user, "APPROVE")
        self.assertTrue(all(s.pending_since for s in self.app.steps.filter(role="SUBJECT_FACULTY")))
