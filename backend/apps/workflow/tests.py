from datetime import date

from django.core.management import call_command
from django.test import TestCase

from apps.accounts.models import FacultyProfile, StudentProfile
from apps.audit.models import AuditLog
from apps.audit.service import verify_chain
from apps.events.models import EventApplication, TeamMember
from apps.notifications.models import Notification
from . import service


def make_app(lead_usn="4CB24CS001", extra=(), financial=True, amount=5000):
    lead = StudentProfile.objects.get(usn=lead_usn)
    extra = [StudentProfile.objects.get(usn=u) if isinstance(u, str) else u for u in extra]
    app = EventApplication.objects.create(applicant=lead, team_name="T", event_name="E", organizer="O",
                                          start_date=date(2026, 12, 14), end_date=date(2026, 12, 14),
                                          financial_support_requested=financial, amount_requested=amount)
    TeamMember.objects.create(application=app, student=lead, is_lead=True, eligible=True)
    for s in extra:
        TeamMember.objects.create(application=app, student=s, eligible=True)
    service.build_chain(app)
    return app


def approve_all(app):
    while True:
        pending = app.steps.filter(status="PENDING")
        if not pending:
            break
        for s in pending:
            service.act(s.id, s.approver.user, "APPROVE")
    app.refresh_from_db()


class WorkflowTests(TestCase):
    def setUp(self):
        call_command("seed_mock")
        self.app = make_app()

    def test_order_and_conditional_steps(self):
        roles = [s.role for s in self.app.steps.all()]
        self.assertEqual(roles[0], "CLASS_ADVISOR")
        self.assertEqual(roles[-2:], ["DEAN", "PRINCIPAL"])
        self.assertEqual([s.role for s in self.app.steps.all() if s.role in ("HOD", "TECH_COORD", "MENTOR")],
                         ["TECH_COORD", "MENTOR", "HOD"])

    def test_nine_step_flow(self):
        flow = service.build_flow(self.app)
        self.assertEqual([f["step"] for f in flow], list(range(1, 10)))
        self.assertEqual([f["key"] for f in flow], ["SUBMISSION", "IMS_ATTENDANCE", "CLASS_ADVISOR", "SUBJECT_FACULTY",
                                                    "TECH_COORD", "MENTOR", "HOD", "DEAN_PRINCIPAL", "FINAL"])
        self.assertEqual(flow[0]["status"], "DONE")
        self.assertEqual(flow[2]["status"], "PENDING")      # first human step is open
        self.assertEqual(flow[3]["status"], "WAITING")
        self.assertEqual(len(flow[7]["approvals"]), 2)      # Dean + Principal share flow step 8
        self.assertEqual(flow[8]["status"], "WAITING")

    def test_dean_principal_not_required_without_financial_support(self):
        app = make_app(lead_usn="4CB24CS025", financial=False, amount=0)
        self.assertNotIn("DEAN", [s.role for s in app.steps.all()])
        self.assertEqual(service.build_flow(app)[7]["status"], "NOT_REQUIRED")

    def test_only_assigned_approver_and_full_run(self):
        wrong = FacultyProfile.objects.get(employee_id="F900").user
        first = self.app.steps.first()
        with self.assertRaises(service.ApprovalError):
            service.act(first.id, wrong, "APPROVE")
        approve_all(self.app)
        self.assertEqual(self.app.status, "APPROVED")

    def test_step_cannot_be_skipped(self):
        hod = self.app.steps.get(role="HOD")
        with self.assertRaises(service.ApprovalError):  # not PENDING yet
            service.act(hod.id, hod.approver.user, "APPROVE")

    def test_final_notification_and_audit_record(self):
        approve_all(self.app)
        flow = service.build_flow(self.app)
        self.assertEqual(flow[8]["status"], "DONE")
        rec = AuditLog.objects.get(action="APPLICATION_FINALIZED", entity_id=str(self.app.id))
        self.assertEqual(rec.data["outcome"], "APPROVED")
        self.assertGreater(rec.data["notifications_queued"], 0)
        self.assertTrue(Notification.objects.filter(template="APPROVED").exists())
        self.assertTrue(verify_chain()[0])

    def test_reject_finalizes_and_skips_rest(self):
        first = self.app.steps.first()
        with self.assertRaises(service.ApprovalError):
            service.act(first.id, first.approver.user, "REJECT", "")  # remarks mandatory
        service.act(first.id, first.approver.user, "REJECT", "Not eligible")
        self.app.refresh_from_db()
        self.assertEqual(self.app.status, "REJECTED")
        self.assertEqual(self.app.steps.filter(status="SKIPPED").count(), self.app.steps.count() - 1)
        self.assertTrue(AuditLog.objects.filter(action="APPLICATION_FINALIZED", data__outcome="REJECTED").exists())
        flow = service.build_flow(self.app)
        self.assertEqual(flow[2]["status"], "REJECTED")
        self.assertEqual(flow[8]["status"], "DONE")


def names(app, role):
    return {st.approver.name for st in app.steps.filter(role=role)}


class DatasetRoutingTests(TestCase):
    """Routing driven by the real time tables / mentor list (event on Monday 2026-12-14)."""

    def setUp(self):
        call_command("seed_mock")

    def test_subject_faculty_come_from_the_timetable_for_that_weekday(self):
        app = make_app(financial=False, amount=0)  # V-A, Monday
        self.assertEqual(names(app, "SUBJECT_FACULTY"), {
            "Mr. Sandeep Kini M", "Mr. Pradeep M", "Ms. Geethalaxmi", "Mr. Gagan Bangera",   # AI, SE&PM, TOC, ES
            "Mr. Stanley Pradeep D Souza", "Ms. Namitha Arun", "Ms. Deepthi Preethika D'Souza"})  # DV Lab / Mini Project

    def test_mentors_follow_the_allotment_list(self):
        app = make_app(extra=["4CB24CS025"], financial=False, amount=0)  # two different mentors
        self.assertEqual(names(app, "MENTOR"), {"Dr. Rakshith M D", "Dr. Gurudeva S Hiremath"})
        service.act(app.steps.first().id, app.steps.first().approver.user, "APPROVE")

    def test_one_ca_step_per_advisor_across_sections(self):
        app = make_app(extra=["4CB24CS066"], financial=False, amount=0)  # V-A lead + V-B member
        cas = list(app.steps.filter(role="CLASS_ADVISOR"))
        self.assertEqual({s.approver.name for s in cas}, {"Ms. Aishwarya K", "Ms. Yashaswini K L"})
        self.assertTrue(all(s.status == "PENDING" for s in cas))   # both open in parallel
        self.assertIn("4CB24CS066", next(s for s in cas if s.approver.name == "Ms. Yashaswini K L").context)
        # V-B Monday faculty are routed too
        self.assertIn("Ms. Shilpa B", names(app, "SUBJECT_FACULTY"))
        # next stage opens only after BOTH advisors approve
        service.act(cas[0].id, cas[0].approver.user, "APPROVE")
        self.assertFalse(app.steps.filter(role="SUBJECT_FACULTY", status="PENDING").exists())
        service.act(cas[1].id, cas[1].approver.user, "APPROVE")
        self.assertTrue(app.steps.filter(role="SUBJECT_FACULTY", status="PENDING").exists())
        approve_all(app)
        self.assertEqual(app.status, "APPROVED")

    def test_section_without_advisor_is_a_config_error(self):
        from apps.academics.models import ClassSection
        cs = ClassSection.objects.create(department=StudentProfile.objects.get(usn="4CB24CS001").class_section.department,
                                         semester=5, section="C")
        lead = StudentProfile.objects.get(usn="4CB24CS001")
        lead.class_section = cs; lead.save()
        with self.assertRaises(service.WorkflowConfigError):
            make_app()
