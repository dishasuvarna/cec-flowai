from datetime import date

from django.conf import settings
from django.db import transaction
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import StudentProfile
from apps.accounts.permissions import IsStudent
from apps.audit.service import log
from apps.eligibility.service import evaluate
from apps.ims.providers import get_provider
from apps.notifications.service import notify_parents
from apps.workflow import service as wf
from apps.workflow.models import ApprovalStep
from apps.agents.pipeline import run_pipeline
from .models import EventApplication, TeamMember


def app_to_dict(a, with_steps=True):
    d = {
        "id": a.id, "team_name": a.team_name, "event_name": a.event_name, "organizer": a.organizer,
        "event_type": a.event_type, "mode": a.mode, "venue": a.venue,
        "start_date": a.start_date, "end_date": a.end_date, "description": a.description,
        "financial_support_requested": a.financial_support_requested,
        "amount_requested": str(a.amount_requested), "status": a.status,
        "applicant": a.applicant.usn, "created_at": a.created_at, "ai_advisory": a.ai_advisory,
        "members": [{"usn": m.student.usn, "name": m.student.name, "is_lead": m.is_lead,
                     "eligible": m.eligible, "reasons": m.ineligible_reasons,
                     "attendance": m.attendance_snapshot} for m in a.members.select_related("student")],
    }
    if with_steps:
        d["flow"] = wf.build_flow(a)  # the 9-step timeline
        d["steps"] = [{"id": s.id, "stage": s.stage, "flow_step": wf.ROLE_FLOW_STEP[s.role], "role": s.role,
                       "approver": s.approver.name,
                       "status": s.status, "remarks": s.remarks, "context": s.context,
                       "conditional": s.is_conditional, "acted_at": s.acted_at}
                      for s in a.steps.select_related("approver")]
    return d


class VerifyUSN(APIView):
    permission_classes = [IsStudent]

    def get(self, request):
        usn = request.query_params.get("usn", "").strip().upper()
        s = StudentProfile.objects.filter(usn=usn).select_related("class_section").first()
        if not s:
            return Response({"valid": False}, status=404)
        return Response({"valid": True, "usn": s.usn, "name": s.name, "class": str(s.class_section)})


class EventListCreate(APIView):
    permission_classes = [IsStudent]

    def get(self, request):
        member_apps = EventApplication.objects.filter(members__student=request.user.student).distinct()
        return Response([app_to_dict(a) for a in member_apps.order_by("-created_at")])

    def post(self, request):
        d, lead = request.data, request.user.student
        required = ["team_name", "event_name", "organizer", "start_date", "end_date"]
        missing = [k for k in required if not d.get(k)]
        if missing:
            return Response({"error": f"Missing: {', '.join(missing)}"}, status=400)
        try:
            start, end = date.fromisoformat(d["start_date"]), date.fromisoformat(d["end_date"])
        except ValueError:
            return Response({"error": "Dates must be YYYY-MM-DD"}, status=400)
        if end < start:
            return Response({"error": "end_date before start_date"}, status=400)

        usns = {lead.usn} | {u.strip().upper() for u in d.get("member_usns", []) if u.strip()}
        if len(usns) > settings.POLICY["MAX_TEAM_SIZE"]:
            return Response({"error": "Team too large"}, status=400)
        students = {s.usn: s for s in StudentProfile.objects.filter(usn__in=usns)}
        unknown = sorted(usns - set(students))
        if unknown:
            return Response({"error": "Unknown USN(s)", "usns": unknown}, status=400)
        # one team application per student per overlapping event window
        clash = TeamMember.objects.filter(student__usn__in=usns, application__status__in=["IN_REVIEW", "APPROVED"],
                                          application__start_date__lte=end, application__end_date__gte=start)
        if clash.exists():
            return Response({"error": "A member is already in another application for these dates",
                             "usns": sorted({c.student.usn for c in clash})}, status=400)

        # step 2: automatic IMS attendance verification (blocks submission if any member is ineligible)
        ims, checks = get_provider(), {}
        for usn, s in students.items():
            checks[usn] = evaluate(ims.get_attendance(usn))
        bad = {u: c[1] for u, c in checks.items() if not c[0]}
        if bad:  # deterministic rule: ineligible members block submission
            return Response({"error": "Attendance eligibility failed", "ineligible": bad}, status=422)

        financial = bool(d.get("financial_support_requested"))
        with transaction.atomic():
            app = EventApplication.objects.create(
                applicant=lead, team_name=d["team_name"], event_name=d["event_name"], organizer=d["organizer"],
                event_type=d.get("event_type", "OTHER"), mode=d.get("mode", "OFFLINE"), venue=d.get("venue", ""),
                start_date=start, end_date=end, description=d.get("description", ""),
                financial_support_requested=financial, amount_requested=d.get("amount_requested") or 0)
            for usn, s in students.items():
                ok, reasons, snap = checks[usn]
                TeamMember.objects.create(application=app, student=s, is_lead=(s == lead), eligible=ok,
                                          ineligible_reasons=reasons, attendance_snapshot=snap)
            try:
                wf.build_chain(app)
            except wf.WorkflowConfigError as e:
                transaction.set_rollback(True)
                return Response({"error": str(e)}, status=409)
            log(request.user, "APPLICATION_SUBMITTED", "EventApplication", app.id, {"usns": sorted(usns)})  # step 1
            wf.record_ims_verification(app)  # step 2
        try:  # advisory only; never blocks or decides
            app.ai_advisory = run_pipeline(app)
            app.save(update_fields=["ai_advisory"])
        except Exception as e:  # noqa
            log(request.user, "AI_PIPELINE_ERROR", "EventApplication", app.id, {"error": str(e)})
        notify_parents(app, "SUBMITTED")
        return Response(app_to_dict(app), status=status.HTTP_201_CREATED)


class EventDetail(APIView):
    def get(self, request, pk):
        app = EventApplication.objects.filter(pk=pk).first()
        if not app:
            return Response(status=404)
        u = request.user
        allowed = (u.role == "ADMIN"
                   or (u.role == "STUDENT" and app.members.filter(student__user=u).exists())
                   or (u.role == "FACULTY" and app.steps.filter(approver__user=u).exists()))
        if not allowed:
            return Response(status=403)
        return Response(app_to_dict(app))
